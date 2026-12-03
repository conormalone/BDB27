#!/usr/bin/env python
"""Step 2 — reliability, ceilings, power and the host positive-control status.

Binding spec: ``SPEC_STEP2.md``. Definitions: ``metrics.md`` §1-§3. Reads the
Step 1 artefacts read-only; writes only under this repo.

Run from the repo root:

    /home/conormalone/.openclaw/workspace/BDB27/.venv/bin/python code/02_step2_reliability.py

No arbitrary gates: every threshold is printed with its denominator and yields a
label or an NA-with-reason, never a branch. The only raises are a required input
that is missing or unreadable, or a required column that is absent (columns
found are printed first).
"""

from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BDB27_SRC = Path("/home/conormalone/.openclaw/workspace/BDB27/src")
sys.path.insert(0, str(BDB27_SRC))
sys.path.insert(0, str(ROOT / "code"))

from bdb27.fallback_validation import (  # noqa: E402
    _pearson,
    icc1,
    icc1_bootstrap_ci,
    spearman_brown,
)
from bdb27.kinematics import _savgol, derivatives  # noqa: E402
from bdb27.stats import cluster_bootstrap_median  # noqa: E402  (imported per brief; reserved)

import positive_control as pc  # noqa: E402

DERIVED = ROOT / "derived"
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
LOGS = RESULTS / "logs"
for d in (RESULTS, FIGURES, LOGS):
    d.mkdir(parents=True, exist_ok=True)

COMBINE_TURNS = DERIVED / "combine_turns_floor2.0.parquet"
GAME_TURNS = Path(
    "/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/"
    "bdb27_full_db_turns.parquet"
)
COMBINE_TRACKING = Path("/mnt/project_data/conor_downloads/bdb27/combine_tracking.csv")
MATCH = DERIVED / "player_match_floor2.0.csv"
COMBINE_RESULTS = Path("/mnt/project_data/conor_downloads/bdb27/combine_results.csv")

SEED_GAME = 20261203          # game split-half: 20261203 + repeat
SEED_BOOT = 20261203          # Combine SB bootstrap
ICC_REPS = 2000
SB_REPS = 2000
GAME_REPEATS = 200

BANDS = (("A", 30.0, 60.0), ("B", 60.0, 90.0), ("C", 90.0, 120.0), ("D", 120.0, 180.0))
C1_DRILL = "THREE_CONE_DRILL"
C2_DRILL = "SHORT_SHUTTLE"
C3_DRILL = "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION"
MIN_TURNS_PER_BAND = 10

LOG_LINES: list[str] = []


def say(msg: str = "") -> None:
    print(msg)
    LOG_LINES.append(str(msg))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def require_file(path: Path, what: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"{what} not found: {path} (set the path in code/02_step2_reliability.py)")


def ols_residuals(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def design(df: pd.DataFrame) -> np.ndarray:
    return np.column_stack([
        np.ones(len(df)), df["entry_speed"].to_numpy(float),
        df["abs_turn_angle"].to_numpy(float),
    ])


def finite(x) -> bool:
    try:
        return bool(np.isfinite(float(x)))
    except (TypeError, ValueError):
        return False


def fnum(x, digits: int = 6):
    return round(float(x), digits) if finite(x) else np.nan


def variance_flags(values) -> dict:
    """Classify a full-sample vector of per-player values for degeneracy.

    "Zero between-player variance" is reported when the values collapse to
    fewer than two distinct points, or when all but at most one player share
    the same value (a single deviating player drives any correlation, so
    Pearson r and Spearman-Brown are not meaningful). This is a reporting
    label, never a gate: the row is retained with NA reliability.
    """
    v = np.asarray([float(x) for x in values if finite(x)], float)
    n = int(v.size)
    if n == 0:
        return {"degenerate": True, "n": 0, "distinct": 0, "zero": 0, "modal": 0}
    uniq, counts = np.unique(v, return_counts=True)
    zero = int(np.sum(v == 0.0))
    modal = int(counts.max())
    degenerate = (len(uniq) < 2) or (modal >= n - 1)
    return {"degenerate": bool(degenerate), "n": n, "distinct": int(len(uniq)),
            "zero": zero, "modal": modal}


# --------------------------------------------------------------------- counts
def load_and_check() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, int]:
    for p, what in ((COMBINE_TURNS, "Combine turns parquet"),
                    (GAME_TURNS, "game turns parquet"),
                    (MATCH, "player match table"),
                    (COMBINE_TRACKING, "Combine tracking CSV")):
        require_file(p, what)

    combine = pd.read_parquet(COMBINE_TURNS)
    game_all = pd.read_parquet(GAME_TURNS)
    match = pd.read_csv(MATCH)
    for col in ("nfl_id", "in_game", "position_player", "height_in", "weight_lb"):
        if col not in match.columns:
            raise KeyError(f"player match table missing column {col!r}; found {list(match.columns)}")

    game = game_all[game_all["valid"]].copy()

    # tracking row count is a streamed count (80 MB CSV; never a full load)
    n_tracking = 0
    for chunk in pd.read_csv(COMBINE_TRACKING, usecols=["event_id"], chunksize=500_000):
        n_tracking += len(chunk)

    n_pg = int(game[["nfl_id", "game_id"]].drop_duplicates().shape[0])
    counts = {
        "combine_turns": int(len(combine)),
        "combine_players": int(combine["nfl_id"].nunique()),
        "game_turns": int(len(game)),
        "game_players": int(game["nfl_id"].nunique()),
        "game_player_games": n_pg,
        "match_rows": int(len(match)),
        "match_in_game": int(match["in_game"].astype(bool).sum()),
        "tracking_rows": int(n_tracking),
    }
    say("Input counts:")
    for k, v in counts.items():
        say(f"  {k:22s} {v:,}")

    expected = {
        "combine_turns": 1463, "combine_players": 122, "game_turns": 58664,
        "game_players": 115, "game_player_games": 2234, "match_rows": 122,
        "match_in_game": 115, "tracking_rows": 463189,
    }
    bad = {k: (counts[k], expected[k]) for k in expected if counts[k] != expected[k]}
    if bad:
        for k, (got, exp) in bad.items():
            say(f"  {k}: got {got:,}, expected {exp:,}")
        say("counts differ from the Step 0-2 reference; reported, not gated — continuing")
    else:
        say("counts reconcile to the Step 0-2 reference.")

    for p in (COMBINE_TURNS, GAME_TURNS, COMBINE_TRACKING, MATCH):
        say(f"  sha256 {p.name}: {sha256(p)}")
    return combine, game, match, n_tracking


# ------------------------------------------------------------- C4 top speed
def build_c4(match: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    ids = set(match["nfl_id"].astype(int))
    cols = ["event_id", "nfl_id", "entity_type", "time", "drill_name",
            "attempt", "x", "y", "s"]
    parts = []
    for chunk in pd.read_csv(COMBINE_TRACKING, usecols=cols, chunksize=200_000):
        keep = chunk[(chunk["entity_type"] == "PLAYER") & (chunk["nfl_id"].isin(ids))]
        if len(keep):
            parts.append(keep)
    track = pd.concat(parts, ignore_index=True)
    track["_t"] = pd.to_datetime(track["time"])

    rows = []
    for (event_id, attempt), sub in track.groupby(["event_id", "attempt"], sort=False):
        sub = sub.sort_values("_t")
        tsec = (sub["_t"] - sub["_t"].iloc[0]).dt.total_seconds().to_numpy(float)
        xs = _savgol(sub["x"].to_numpy(float), 9, 3)
        ys = _savgol(sub["y"].to_numpy(float), 9, 3)
        speed = derivatives(tsec, xs, ys)["speed"]
        rows.append({
            "nfl_id": int(sub["nfl_id"].iloc[0]),
            "event_id": str(event_id),
            "attempt": int(attempt),
            "drill_name": str(sub["drill_name"].iloc[0]),
            "top_speed": float(np.nanmax(speed)),
            "n_frames": int(len(sub)),
            "t_first": float(sub["_t"].iloc[0].timestamp()),
        })
    attempts = pd.DataFrame(rows).sort_values(
        ["nfl_id", "event_id", "attempt"], kind="mergesort").reset_index(drop=True)

    per_player = (attempts.groupby("nfl_id", sort=True)
                  .agg(top_speed=("top_speed", "max"), n_attempts=("event_id", "size"))
                  .reset_index())

    # height / weight from the match table (confirmed above); fallback documented
    hw = match[["nfl_id", "height_in", "weight_lb"]].rename(
        columns={"height_in": "height", "weight_lb": "weight"})
    per_player = per_player.merge(hw, on="nfl_id", how="left")

    n_frames = int(attempts["n_frames"].sum())
    say("")
    say("C4 top speed (savgol_g9_p3 on x/y, max over frames, max over attempts):")
    say(f"  players built: {per_player['nfl_id'].nunique()} / 122 Combine DBs")
    say(f"  attempt blocks: {len(attempts):,}; frames in those blocks: {n_frames:,} "
        f"of {463189:,} tracking rows (subset: {n_frames <= 463189})")
    say(f"  player top-speed range: {per_player['top_speed'].min():.6f} .. "
        f"{per_player['top_speed'].max():.6f} yd/s (max < 13: {per_player['top_speed'].max() < 13})")
    say(f"  height/weight merged: {int(per_player['height'].notna().sum())} / "
        f"{int(per_player['weight'].notna().sum())} non-null")

    in_game_ids = set(match.loc[match["in_game"].astype(bool), "nfl_id"].astype(int))
    written = per_player[per_player["nfl_id"].isin(in_game_ids)].copy()
    written = written[["nfl_id", "top_speed", "n_attempts", "height", "weight"]]
    written = written.sort_values("nfl_id").reset_index(drop=True)
    say(f"  combine_top_speed.csv rows: {len(written)} (the 115 matched players)")
    return attempts, written


# ------------------------------------------------------------ game metrics
def build_game_metrics(game: pd.DataFrame, match: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    pos = dict(zip(match["nfl_id"].astype(int), match["position_player"]))
    work = game.copy()
    work["nfl_id"] = work["nfl_id"].astype(int)

    store: dict[str, dict] = {}

    def add_band(label: str, sub: pd.DataFrame, lo, hi) -> None:
        sub = sub.copy()
        sub["_resid"] = ols_residuals(np.log(sub["apex_retention"].to_numpy(float)), design(sub))
        store[label] = {"turns": sub, "lo": lo, "hi": hi}

    for label, lo, hi in BANDS:
        sub = work[(work["abs_turn_angle"] >= lo) & (work["abs_turn_angle"] < hi)]
        add_band(label, sub, lo, hi)

    g5 = work.copy()
    g5["_resid"] = ols_residuals(np.log(g5["apex_retention"].to_numpy(float)), design(g5))
    store["G5"] = {"turns": g5, "lo": -np.inf, "hi": np.inf}

    # per-player values
    rows = []
    g5_vals = (g5.groupby("nfl_id", sort=True)["_resid"].mean()
               .rename("g5").reset_index())
    for label, _, _ in BANDS:
        t = store[label]["turns"]
        t = t.assign(
            _elig=(t["entry_speed"] >= 3.0).astype(int),
            _obs=(t["regain_entry_speed_s"].notna()
                  & ~t["regain_exhausted"].astype(bool)).astype(int),
        )
        store[label]["turns"] = t
        tab = (t.groupby("nfl_id", sort=True)
               .agg(g1=("_resid", "mean"), n_turns=("_resid", "size"),
                    n_eligible=("_elig", "sum"), n_observed=("_obs", "sum")))
        elig = t[t["entry_speed"] >= 3.0].groupby("nfl_id", sort=True)["peak_lateral_accel_yd_s2"]
        tab["g2"] = elig.apply(lambda s: float(np.percentile(s, 90)) if len(s) else np.nan)
        tab["g2"] = tab["g2"].astype(float)
        obs = t[t["regain_entry_speed_s"].notna() & ~t["regain_exhausted"].astype(bool)]
        tab["g4"] = -obs.groupby("nfl_id", sort=True)["regain_entry_speed_s"].median()
        tab = tab.reset_index()
        tab["band"] = label
        rows.append(tab)

    gm = pd.concat(rows, ignore_index=True)
    gm = gm.merge(g5_vals, on="nfl_id", how="left")
    gm["pos"] = gm["nfl_id"].map(pos)
    gm["meets_10"] = gm["n_turns"] >= MIN_TURNS_PER_BAND
    gm = gm[["nfl_id", "band", "g1", "g2", "g4", "n_turns", "n_eligible",
             "n_observed", "meets_10", "g5", "pos"]]
    gm = gm.sort_values(["nfl_id", "band"], kind="mergesort").reset_index(drop=True)

    say("")
    say("Game band groups (valid turns; >=10-turn inclusion rule):")
    for label, _, _ in BANDS:
        t = store[label]["turns"]
        n_players = int(t["nfl_id"].nunique())
        n_ge10 = int((t.groupby("nfl_id").size() >= MIN_TURNS_PER_BAND).sum())
        say(f"  {label}: turns {len(t):,}; players {n_players}; >=10 turns {n_ge10}; "
            f"dropped {n_players - n_ge10}; eligible (entry>=3) "
            f"{int((t['entry_speed'] >= 3.0).sum()):,}; observed regain "
            f"{int((t['regain_entry_speed_s'].notna() & ~t['regain_exhausted'].astype(bool)).sum()):,}")
    say(f"  G5: turns {len(g5):,}; players {g5['nfl_id'].nunique()} (no band rule)")
    return gm, store


# ------------------------------------------------- game split-half reliability
def game_split_half(turns: pd.DataFrame, value_col: str, stat: str,
                    analysis_ids: list[int], band: str, *, seed_base: int = SEED_GAME,
                    reps: int = GAME_REPEATS) -> dict:
    d = turns[turns["nfl_id"].isin(analysis_ids)][["nfl_id", "game_id", value_col]]
    d = d.dropna(subset=[value_col])
    by: dict[int, tuple] = {}
    for pid, sub in d.groupby("nfl_id", sort=True):
        gids = np.sort(sub["game_id"].unique())
        gidx = np.searchsorted(gids, sub["game_id"].to_numpy())
        by[int(pid)] = (gidx, sub[value_col].to_numpy(float), int(len(gids)))

    stat_fn = {"mean": np.mean, "p90": lambda v: float(np.percentile(v, 90)),
               "median": np.median}[stat]

    sb_vals, r_vals, used = [], [], []
    for r in range(reps):
        rng = np.random.default_rng(seed_base + r)
        A, B = [], []
        for pid in sorted(by):
            gidx, vals, k = by[pid]
            perm = rng.permutation(k)
            mask_a = np.isin(gidx, perm[: int(math.ceil(k / 2))])
            va, vb = vals[mask_a], vals[~mask_a]
            if va.size == 0 or vb.size == 0:
                continue
            A.append(stat_fn(va))
            B.append(stat_fn(vb))
        if len(A) >= 3:
            rr = _pearson(np.array(A, float), np.array(B, float))
        else:
            rr = math.nan
        r_vals.append(rr)
        sb_vals.append(spearman_brown(rr) if finite(rr) else math.nan)
        used.append(len(A) if finite(rr) else 0)

    r_arr = np.array(r_vals, float)
    sb_arr = np.array(sb_vals, float)
    good = np.isfinite(sb_arr)
    n_est = int(good.sum())
    if n_est:
        rel = float(np.nanmean(sb_arr))
        lo, hi = np.nanpercentile(sb_arr, [2.5, 97.5]).tolist()
        mean_r = float(np.nanmean(r_arr))
        used_good = np.array(used, float)[good]
        u_med, u_min, u_max = (float(np.median(used_good)), int(used_good.min()),
                               int(used_good.max()))
    else:
        rel = lo = hi = mean_r = math.nan
        u_med = u_min = u_max = 0

    return {
        "reliability": fnum(rel), "ci_low": fnum(lo), "ci_high": fnum(hi),
        "mean_r": fnum(mean_r),
        "n_players": int(round(u_med)) if n_est else len(analysis_ids),
        "n_turns": int(len(d)), "n_repeats": reps,
        "n_repeats_estimable": n_est,
        "notes": (f"analysis sample N={len(analysis_ids)}; seed {seed_base}+r; "
                  f"players used per repeat median/min/max "
                  f"{u_med:g}/{u_min}/{u_max}; {stat} of {value_col}"),
        "band": band,
    }


def reliability_rows_game(game: pd.DataFrame, store: dict, gm: pd.DataFrame) -> list[dict]:
    rows = []
    n_total = int(game["nfl_id"].nunique())
    for label, _, _ in BANDS:
        t = store[label]["turns"]
        sizes = t.groupby("nfl_id").size()
        analysis = sorted(int(p) for p in sizes[sizes >= MIN_TURNS_PER_BAND].index)
        dropped = int(t["nfl_id"].nunique() - len(analysis))
        for metric, col, stat in (("G1", "_resid", "mean"),
                                  ("G2", "peak_lateral_accel_yd_s2", "p90"),
                                  ("G4", "regain_entry_speed_s", "median")):
            if metric == "G4":
                sub = t[t["regain_entry_speed_s"].notna()
                        & ~t["regain_exhausted"].astype(bool)]
                sub = sub.assign(regain_entry_speed_s=-sub["regain_entry_speed_s"])
                # full-sample per-player G4 over the band's analysis sample
                vals = gm[(gm["band"] == label) & gm["meets_10"]]["g4"].dropna()
                vf = variance_flags(vals)
                if vf["degenerate"]:
                    share = (100.0 * vf["zero"] / vf["n"]) if vf["n"] else 0.0
                    note = (
                        f"analysis sample N={len(analysis)}; zero between-player "
                        f"variance; {vf['zero']}/{vf['n']} analysis players "
                        f"({share:.1f}%) have G4 == 0.0 s (distinct values "
                        f"{vf['distinct']}); reliability not estimable (zero "
                        f"between-player variance); n_repeats={GAME_REPEATS} "
                        f"(none estimable); band drops (>=10 rule): {dropped} of "
                        f"{t['nfl_id'].nunique()}; G4 turn-level ICC row is "
                        f"descriptive only"
                    )
                    row = {
                        "reliability": np.nan, "ci_low": np.nan, "ci_high": np.nan,
                        "mean_r": np.nan, "n_players": len(analysis),
                        "n_turns": int(len(sub[sub["nfl_id"].isin(analysis)])),
                        "n_repeats": GAME_REPEATS,
                        "n_repeats_estimable": 0, "notes": note, "band": label,
                    }
                    row.update({"scope": "game", "metric": "G4",
                                "split": "player_game_random",
                                "estimator": "degenerate", "n_players_total": n_total})
                    rows.append(row)
                    continue
            sub = t
            if metric == "G2":
                sub = t[t["entry_speed"] >= 3.0]
            elif metric == "G4":
                sub = t[t["regain_entry_speed_s"].notna()
                        & ~t["regain_exhausted"].astype(bool)]
                sub = sub.assign(regain_entry_speed_s=-sub["regain_entry_speed_s"])
            r = game_split_half(sub, col, stat, analysis, label)
            r.update({"scope": "game", "metric": metric, "split": "player_game_random",
                      "estimator": "split_half_sb", "n_players_total": n_total})
            r["notes"] = (r["notes"] + f"; band drops (>=10 rule): {dropped} of "
                          f"{t['nfl_id'].nunique()}")
            rows.append(r)

    all_ids = sorted(int(p) for p in game["nfl_id"].unique())
    r = game_split_half(store["G5"]["turns"], "_resid", "mean", all_ids, "G5")
    r.update({"scope": "game", "metric": "G5", "split": "player_game_random",
              "estimator": "split_half_sb", "n_players_total": n_total})
    r["notes"] += "; G5 has no >=10 rule (all 115)"
    rows.append(r)
    return rows


# ------------------------------------------------------------------- ICC rows
def icc_rows(game: pd.DataFrame, store: dict) -> list[dict]:
    rows = []

    def add(metric: str, band: str, y: np.ndarray, groups: np.ndarray,
            note: str) -> None:
        res = icc1(y, groups)
        boot = icc1_bootstrap_ci(y, groups, reps=ICC_REPS, stream="icc1")
        rows.append({
            "scope": "game", "metric": metric, "band": band, "split": "turn_level",
            "estimator": "icc1", "reliability": fnum(res.get("icc")),
            "ci_low": fnum(boot.get("lo")), "ci_high": fnum(boot.get("hi")),
            "mean_r": np.nan, "n_players": int(res.get("n_groups") or 0),
            "n_players_total": int(game["nfl_id"].nunique()),
            "n_turns": int(res.get("n_obs") or 0),
            "n_repeats": ICC_REPS,
            "n_repeats_estimable": int(boot.get("n_estimable_reps") or 0),
            "notes": (f"{note}; k min/median/max "
                      f"{res.get('min_turns_per_group')}/{res.get('median_turns_per_group')}/"
                      f"{res.get('max_turns_per_group')}; clamped="
                      f"{res.get('clamped')}; bootstrap seed {boot.get('seed')} "
                      f"(bdb27 SEED); status={res.get('status')}"),
        })

    for label, _, _ in BANDS:
        t = store[label]["turns"]
        add("G1", label, t["_resid"].to_numpy(float), t["nfl_id"].to_numpy(),
            "band residual log apex_ret ~ entry_speed + abs_turn_angle")
    t5 = store["G5"]["turns"]
    add("G1", "G5", t5["_resid"].to_numpy(float), t5["nfl_id"].to_numpy(),
        "all-band residual (G5 outcome)")

    for label, _, _ in BANDS:
        t = store[label]["turns"]
        e = t[t["entry_speed"] >= 3.0]
        add("G2", label, e["peak_lateral_accel_yd_s2"].to_numpy(float),
            e["nfl_id"].to_numpy(), "raw peak lateral accel, entry>=3 (descriptive)")
    for label, _, _ in BANDS:
        t = store[label]["turns"]
        o = t[t["regain_entry_speed_s"].notna() & ~t["regain_exhausted"].astype(bool)]
        add("G4", label, o["regain_entry_speed_s"].to_numpy(float),
            o["nfl_id"].to_numpy(), "raw observed regain (descriptive, seconds)")
    return rows


# ------------------------------------------------------- Combine reliability
def sb_with_bootstrap(a: np.ndarray, b: np.ndarray, *, reps: int = SB_REPS,
                      seed: int = SEED_BOOT) -> dict:
    r = _pearson(a, b)
    sb = spearman_brown(r) if finite(r) else math.nan
    rng = np.random.default_rng(seed)
    n = len(a)
    draws = np.full(reps, np.nan)
    if n >= 3:
        for i in range(reps):
            idx = rng.integers(0, n, size=n)
            rr = _pearson(a[idx], b[idx])
            draws[i] = spearman_brown(rr) if finite(rr) else math.nan
    good = draws[np.isfinite(draws)]
    if good.size:
        lo, hi = np.quantile(good, [0.025, 0.975]).tolist()
    else:
        lo = hi = math.nan
    return {"r": r, "sb": sb, "lo": lo, "hi": hi, "n_players": int(n),
            "n_estimable": int(good.size), "reps": reps, "seed": seed}


def combine_rows(combine: pd.DataFrame, attempts: pd.DataFrame) -> tuple[list[dict], dict]:
    comb = combine.copy()
    comb["nfl_id"] = comb["nfl_id"].astype(int)
    comb["_resid"] = ols_residuals(np.log(comb["apex_retention"].to_numpy(float)),
                                   design(comb))
    resid_all = comb[["nfl_id", "_resid", "event_id", "attempt", "frame_start",
                      "t_start", "turn_angle"]].copy()

    rows = []
    full_values: dict[str, dict[int, float]] = {}

    def direction_case(metric: str, drill: str, value_col: str, stat: str,
                       negate: bool, full: dict[int, float]) -> None:
        sub = comb[comb["drill_name"] == drill].copy()
        sub = sub.dropna(subset=[value_col])
        if negate:
            sub[value_col] = -sub[value_col]
        A, B, unest = [], [], 0
        halves = []
        stat_fn = {"mean": np.mean, "median": np.median}[stat]
        for pid, g in sub.groupby("nfl_id", sort=True):
            full[int(pid)] = stat_fn(g[value_col].to_numpy(float))
            pos = g[g["turn_angle"] > 0][value_col].to_numpy(float)
            neg = g[g["turn_angle"] < 0][value_col].to_numpy(float)
            if pos.size == 0 or neg.size == 0:
                unest += 1
                continue
            A.append(stat_fn(pos))
            B.append(stat_fn(neg))
            halves.append((len(pos), len(neg)))

        # odd/even turn-order sensitivity halves (computed for both paths)
        ordv = sub.sort_values(["nfl_id", "event_id", "attempt", "frame_start", "t_start"],
                              kind="mergesort")
        A2, B2, unest2 = [], [], 0
        for pid, g in ordv.groupby("nfl_id", sort=True):
            vals = g[value_col].to_numpy(float)
            idx = np.arange(len(vals))
            va, vb = vals[idx % 2 == 0], vals[idx % 2 == 1]
            if va.size == 0 or vb.size == 0:
                unest2 += 1
                continue
            A2.append(stat_fn(va))
            B2.append(stat_fn(vb))

        # zero between-player variance over the full-sample per-player values?
        vf = variance_flags(full.values())
        if vf["degenerate"]:
            share = (100.0 * vf["zero"] / vf["n"]) if vf["n"] else 0.0
            base = (f"zero between-player variance in full sample "
                    f"({vf['zero']}/{vf['n']} players at 0.0 s, {share:.1f}%; "
                    f"distinct values {vf['distinct']}); reliability not estimable "
                    f"(zero between-player variance)")
            rows.append({
                "scope": "combine", "metric": metric, "band": "NA",
                "split": "direction", "estimator": "degenerate",
                "reliability": np.nan, "ci_low": np.nan, "ci_high": np.nan,
                "mean_r": np.nan, "n_players": len(A),
                "n_players_total": int(comb["nfl_id"].nunique()),
                "n_turns": int(len(sub)), "n_repeats": SB_REPS,
                "n_repeats_estimable": 0,
                "notes": (f"split sign(turn_angle); unestimable players {unest}; "
                          f"{base}; bootstrap seed {SEED_BOOT}"),
            })
            rows.append({
                "scope": "combine", "metric": metric, "band": "NA",
                "split": "turn_order_odd_even", "estimator": "degenerate",
                "reliability": np.nan, "ci_low": np.nan, "ci_high": np.nan,
                "mean_r": np.nan, "n_players": len(A2),
                "n_players_total": int(comb["nfl_id"].nunique()),
                "n_turns": int(len(sub)), "n_repeats": SB_REPS,
                "n_repeats_estimable": 0,
                "notes": (f"sensitivity: order event_id,attempt,frame_start,t_start; "
                          f"unestimable players {unest2}; {base}; bootstrap seed {SEED_BOOT}"),
            })
            return

        res = sb_with_bootstrap(np.array(A, float), np.array(B, float))
        h = np.array(halves, float)
        dir_notes = (f"split sign(turn_angle); unestimable players {unest}; "
                     f"turns/half median {np.median(h[:,0]) if len(h) else 0:g}"
                     f"/{np.median(h[:,1]) if len(h) else 0:g}; bootstrap seed {res['seed']}")
        if metric in ("C1", "C3"):
            pos_ang = float(sub.loc[sub["turn_angle"] > 0, "abs_turn_angle"].mean())
            neg_ang = float(sub.loc[sub["turn_angle"] < 0, "abs_turn_angle"].mean())
            dir_notes += (
                f"; parallel-forms check: halves are turn-direction subsets with "
                f"different turn-angle composition (mean |angle| {pos_ang:.1f}° vs "
                f"{neg_ang:.1f}°), so they are not parallel forms; Spearman-Brown is "
                f"descriptive")
            say(f"  {metric} parallel-forms mean |angle| pos/neg: "
                f"{pos_ang:.1f}° / {neg_ang:.1f}°")
        if not finite(res["r"]):
            dir_notes += "; degenerate: zero variance in one or both halves"
        rows.append({
            "scope": "combine", "metric": metric, "band": "NA",
            "split": "direction", "estimator": "split_half_sb",
            "reliability": fnum(res["sb"]), "ci_low": fnum(res["lo"]),
            "ci_high": fnum(res["hi"]), "mean_r": fnum(res["r"]),
            "n_players": res["n_players"], "n_players_total": int(comb["nfl_id"].nunique()),
            "n_turns": int(len(sub)), "n_repeats": res["reps"],
            "n_repeats_estimable": res["n_estimable"],
            "notes": dir_notes,
        })

        res2 = sb_with_bootstrap(np.array(A2, float), np.array(B2, float))
        rows.append({
            "scope": "combine", "metric": metric, "band": "NA",
            "split": "turn_order_odd_even", "estimator": "split_half_sb",
            "reliability": fnum(res2["sb"]), "ci_low": fnum(res2["lo"]),
            "ci_high": fnum(res2["hi"]), "mean_r": fnum(res2["r"]),
            "n_players": res2["n_players"], "n_players_total": int(comb["nfl_id"].nunique()),
            "n_turns": int(len(sub)), "n_repeats": res2["reps"],
            "n_repeats_estimable": res2["n_estimable"],
            "notes": (f"sensitivity: order event_id,attempt,frame_start,t_start; "
                      f"unestimable players {unest2}; bootstrap seed {res2['seed']}"),
        })

    # C1 and C3 retention; C2 negated median observed regain
    direction_case("C1", C1_DRILL, "_resid", "mean", False, full_values.setdefault("C1", {}))
    direction_case("C2", C2_DRILL, "regain_entry_speed_s", "median", True,
                   full_values.setdefault("C2", {}))
    direction_case("C3", C3_DRILL, "_resid", "mean", False, full_values.setdefault("C3", {}))

    # C4 attempt-block parity
    A, B, unest = [], [], 0
    full4 = full_values.setdefault("C4", {})
    k_a, k_b = [], []
    for pid, g in attempts.groupby("nfl_id", sort=True):
        g = g.sort_values("t_first", kind="mergesort")
        vals = g["top_speed"].to_numpy(float)
        full4[int(pid)] = float(vals.max())
        if len(vals) < 2:
            unest += 1
            continue
        idx = np.arange(len(vals))
        va, vb = vals[idx % 2 == 0], vals[idx % 2 == 1]
        A.append(float(va.max()))
        B.append(float(vb.max()))
        k_a.append(len(va))
        k_b.append(len(vb))
    res4 = sb_with_bootstrap(np.array(A, float), np.array(B, float))
    rows.append({
        "scope": "combine", "metric": "C4_top_speed", "band": "NA",
        "split": "attempt_block_parity", "estimator": "split_half_sb",
        "reliability": fnum(res4["sb"]), "ci_low": fnum(res4["lo"]),
        "ci_high": fnum(res4["hi"]), "mean_r": fnum(res4["r"]),
        "n_players": res4["n_players"], "n_players_total": int(attempts["nfl_id"].nunique()),
        "n_turns": int(len(attempts)), "n_repeats": res4["reps"],
        "n_repeats_estimable": res4["n_estimable"],
        "notes": (f"attempt blocks ordered by first frame time; odd/even; "
                  f"players with <2 blocks unestimable {unest}; blocks/half median "
                  f"{np.median(k_a) if k_a else 0:g}/{np.median(k_b) if k_b else 0:g}; "
                  f"bootstrap seed {res4['seed']}"),
    })

    for metric, label in (("C4_height", "height"), ("C4_weight", "weight")):
        rows.append({
            "scope": "combine", "metric": metric, "band": "NA",
            "split": "single_measurement", "estimator": "none",
            "reliability": np.nan, "ci_low": np.nan, "ci_high": np.nan,
            "mean_r": np.nan, "n_players": int(comb["nfl_id"].nunique()),
            "n_players_total": int(comb["nfl_id"].nunique()), "n_turns": 0,
            "n_repeats": 0, "n_repeats_estimable": 0,
            "notes": f"{label} is a static single measurement per player: reliability not estimated",
        })

    say("")
    say("Combine-side reliability (direction split; attempt parity for C4):")
    for r in rows:
        if r["estimator"] == "split_half_sb":
            say(f"  {r['metric']:13s} {r['split']:22s} SB={r['reliability']} "
                f"r={r['mean_r']} n={r['n_players']} estimable={r['n_repeats_estimable']}")
        elif r["estimator"] == "degenerate":
            say(f"  {r['metric']:13s} {r['split']:22s} DEGENERATE "
                f"(reliability NA, n_players={r['n_players']})")
    return rows, full_values


# --------------------------------------------------------------------- power
def power_rows(rel_df: pd.DataFrame, gm: pd.DataFrame, full_values: dict,
               game: pd.DataFrame) -> pd.DataFrame:
    def rel(scope: str, metric: str, band: str, split: str) -> float:
        m = rel_df[(rel_df["scope"] == scope) & (rel_df["metric"] == metric)
                   & (rel_df["band"] == band) & (rel_df["split"] == split)]
        return float(m["reliability"].iloc[0]) if len(m) else math.nan

    comb_map = {"C1": ("C1", "direction"), "C2": ("C2", "direction"),
                "C3": ("C3", "direction"), "C4": ("C4_top_speed", "attempt_block_parity")}
    game_metrics = ("G1", "G2", "G4")

    gm_idx = gm.set_index(["nfl_id", "band"])

    def game_values(metric: str, band: str) -> dict[int, float]:
        col = metric.lower()
        s = gm[(gm["band"] == band)][["nfl_id", col]].dropna()
        return dict(zip(s["nfl_id"].astype(int), s[col].astype(float)))

    rows = []
    for ckey, (cmetric, csplit) in comb_map.items():
        rel_c = rel("combine", cmetric, "NA", csplit)
        cvals = full_values.get(ckey, {})
        for gmetric in game_metrics:
            for band, _, _ in BANDS:
                gvals = game_values(gmetric, band)
                eligible = set(gm.loc[(gm["band"] == band) & gm["meets_10"], "nfl_id"].astype(int))
                ids = sorted(set(cvals) & set(gvals) & eligible)
                n = len(ids)
                rel_g = rel("game", gmetric, band, "player_game_random")
                reasons = []
                if not finite(rel_c) or rel_c <= 0:
                    cap = math.nan
                    reasons.append("rel_combine NA or <=0")
                elif not finite(rel_g) or rel_g <= 0:
                    cap = math.nan
                    reasons.append("rel_game NA or <=0")
                else:
                    cap = math.sqrt(rel_c * rel_g)
                if n <= 4:
                    mde_obs = math.nan
                    reasons.append(f"N={n}<=4")
                else:
                    mde_obs = math.tanh(2.8016 / math.sqrt(n - 3))
                mde_true = (mde_obs / cap) if (finite(mde_obs) and finite(cap) and cap > 0) else math.nan
                if not finite(mde_true) and "cap" not in " ".join(reasons):
                    if not finite(cap):
                        reasons.append("cap NA")
                rows.append({
                    "combine_metric": ckey, "game_metric": gmetric, "band": band,
                    "n_players": n, "rel_combine": fnum(rel_c),
                    "rel_game": fnum(rel_g), "ceiling": fnum(cap),
                    "mde_observed_r": fnum(mde_obs), "mde_true_r": fnum(mde_true),
                    "notes": "; ".join(reasons) if reasons else
                             f"pairwise complete; rel_C={cmetric}/{csplit}; rel_G={gmetric}/{band}/split-half",
                })
            # G5 cell: G5 is pooled retention (a G1-type outcome)
            if gmetric == "G1":
                gvals = dict(zip(gm["nfl_id"].astype(int), gm["g5"].astype(float)))
                ids = sorted(set(cvals) & set(gvals))
                n = len(ids)
                rel_g = rel("game", "G5", "G5", "player_game_random")
                reasons = []
                if not finite(rel_c) or rel_c <= 0:
                    cap = math.nan
                    reasons.append("rel_combine NA or <=0")
                elif not finite(rel_g) or rel_g <= 0:
                    cap = math.nan
                    reasons.append("rel_game NA or <=0")
                else:
                    cap = math.sqrt(rel_c * rel_g)
                if n <= 4:
                    mde_obs = math.nan
                    reasons.append(f"N={n}<=4")
                else:
                    mde_obs = math.tanh(2.8016 / math.sqrt(n - 3))
                mde_true = (mde_obs / cap) if (finite(mde_obs) and finite(cap) and cap > 0) else math.nan
                rows.append({
                    "combine_metric": ckey, "game_metric": "G5", "band": "G5",
                    "n_players": n, "rel_combine": fnum(rel_c),
                    "rel_game": fnum(rel_g), "ceiling": fnum(cap),
                    "mde_observed_r": fnum(mde_obs), "mde_true_r": fnum(mde_true),
                    "notes": "; ".join(reasons) if reasons else
                             "pairwise complete; G5 = pooled G1 (all 115, no band rule)",
                })
    return pd.DataFrame(rows)


# ------------------------------------------------------------------- figure
def make_figure(rel_df: pd.DataFrame, pwr: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    ax = axes[0]
    bands = [b[0] for b in BANDS] + ["G5"]
    colors = {"G1": "C0", "G2": "C1", "G4": "C2"}
    for metric in ("G1", "G2", "G4"):
        ys = []
        ns = []
        for b in bands:
            m = rel_df[(rel_df["scope"] == "game") & (rel_df["metric"] == metric)
                       & (rel_df["band"] == b) & (rel_df["estimator"] == "split_half_sb")]
            ys.append(float(m["reliability"].iloc[0]) if len(m) else np.nan)
            ns.append(int(m["n_players"].iloc[0]) if len(m) else 0)
        x = np.arange(len(bands)) + ({"G1": -0.2, "G2": 0.0, "G4": 0.2}[metric])
        ax.plot(x, ys, "o-", color=colors[metric], label=f"{metric} split-half")
        for xi, yi, ni in zip(x, ys, ns):
            if np.isfinite(yi):
                ax.annotate(f"{ni}", (xi, yi), textcoords="offset points",
                            xytext=(0, 7), ha="center", fontsize=7)
    ax.axhline(0, color="grey", lw=0.8)
    ax.set_xticks(np.arange(len(bands)))
    ax.set_xticklabels(bands)
    ax.set_ylabel("split-half reliability (Spearman-Brown)")
    ax.set_title("Game-side reliability by band (labels = N players)")
    ax.legend()

    ax = axes[1]
    order_c = ["C1", "C2", "C3", "C4"]
    order_g = ["G1", "G2", "G4"]
    mat = np.full((len(order_c) * len(order_g), len(BANDS)), np.nan)
    labels = []
    row = 0
    for c in order_c:
        for g in order_g:
            labels.append(f"{c}-{g}")
            for j, b in enumerate([b[0] for b in BANDS]):
                m = pwr[(pwr["combine_metric"] == c) & (pwr["game_metric"] == g)
                        & (pwr["band"] == b)]
                if len(m):
                    mat[row, j] = m["ceiling"].iloc[0]
            row += 1
    im = ax.imshow(mat, aspect="auto", cmap="viridis", vmin=0,
                   vmax=max(0.6, float(np.nanmax(mat)) if np.isfinite(mat).any() else 1.0))
    ax.set_xticks(range(len(BANDS)))
    ax.set_xticklabels([b[0] for b in BANDS])
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=8)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            if np.isfinite(mat[i, j]):
                ax.text(j, i, f"{mat[i, j]:.2f}", ha="center", va="center",
                        fontsize=7, color="white" if mat[i, j] < 0.35 else "black")
            else:
                ax.text(j, i, "NA", ha="center", va="center", fontsize=7, color="grey")
    ax.set_title("Ceiling sqrt(rel_C x rel_G)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(FIGURES / "reliability_ceiling.png", dpi=150)
    plt.close(fig)


# ----------------------------------------------------------- positive control
def write_positive_control_md(attempts: pd.DataFrame, c4: pd.DataFrame) -> None:
    dirs = [
        "/mnt/project_data/conor_downloads/bdb27",
        "/mnt/project_data/conor_downloads/bdb27_interim",
        "/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111",
        str(Path.cwd() / "data"),
        str(Path.cwd() / "data" / "raw"),
        str(Path.home() / "Downloads"),
        str(Path.home() / "bdb27"),
        str(Path.home() / "bdb27" / "data"),
    ]
    loc = pc.locate_game_tracking(dirs, pc.GAME_TRACKING_FILES)
    say("")
    say("Positive control (game top speed vs C4):")
    say(f"  files found: {len(loc['found'])}")
    if not loc["found"]:
        say("  NOT COMPUTABLE ON THIS HOST")
        for p in loc["tried"]:
            say(f"    tried: {p}")
    dist = c4["top_speed"]
    lines = []
    lines.append("# Positive control — game top speed vs Combine top speed (C4)")
    lines.append("")
    lines.append("**Status: NOT COMPUTABLE ON THIS HOST.** The full game-tracking "
                 "files are not present here (only a partial 2023 sample, which "
                 "ruling 1 excludes). The compute path is implemented in "
                 "`code/positive_control.py` and exercised end-to-end by the "
                 "laptop notebook.")
    lines.append("")
    lines.append("## Paths tried (exact names, no glob on this host)")
    lines.append("")
    for p in loc["tried"]:
        lines.append(f"- `{p}`")
    lines.append("")
    lines.append("## What to set")
    lines.append("")
    lines.append("Place `game_tracking_2023.csv`, `game_tracking_2024.csv` and "
                 "`game_tracking_2025.csv` in one of the directories above (or "
                 "edit `GAME_TRACKING_DIRS` in the notebook's config cell). The "
                 "host script itself never globs, so a `*_sample.csv` cannot be "
                 "mistaken for the full data.")
    lines.append("")
    lines.append("## C4 side computed here")
    lines.append("")
    lines.append(f"- matched players: {len(c4)} (of the 122 Combine DBs) — n=115 as required")
    lines.append(f"- attempt blocks: {len(attempts):,}; frames: "
                 f"{int(attempts['n_frames'].sum()):,} of 463,189 tracking rows")
    lines.append(f"- top speed (yd/s): min {dist.min():.6f}, q25 {dist.quantile(.25):.6f}, "
                 f"median {dist.median():.6f}, q75 {dist.quantile(.75):.6f}, "
                 f"max {dist.max():.6f} (max < 13: {dist.max() < 13})")
    lines.append("")
    lines.append("## Laptop instructions")
    lines.append("")
    lines.append("Open `notebooks/02_positive_control_laptop.ipynb` and Run All. "
                 "It reads `derived/combine_top_speed.csv` and "
                 "`derived/player_match_floor2.0.csv`, locates the full tracking "
                 "with the printed candidate list, computes per-player in-play "
                 "p95/p99 speed, correlates with C4 top speed, writes "
                 "`results/positive_control_laptop.md` and "
                 "`figures/positive_control.png`, and prints r/CI/N as "
                 "descriptive output (reported, not gated).")
    lines.append("")
    lines.append("## Interpretation (ruling 2026-12-03)")
    lines.append("")
    lines.append('Conor ruling 2026-12-03: "Remove any arbitrary limits that '
                 'stops it from running."')
    lines.append("")
    lines.append("The positive control is reported, not gated: `r`, its bootstrap "
                 "CI and `N` are printed with the 0.3 bar as a descriptive "
                 "reference (and `r - 0.3`), but no value of `r` halts any cell, "
                 "script or the project.")
    lines.append("")
    (RESULTS / "positive_control.md").write_text("\n".join(lines), encoding="utf-8")


# ----------------------------------------------------------------------- main
def main() -> None:
    say("=" * 78)
    say("Step 2 — reliability, ceilings, power, positive-control status")
    say("=" * 78)
    say(f"Seeds: game split-half {SEED_GAME}+repeat ({GAME_REPEATS} repeats); "
        f"Combine SB bootstrap {SEED_BOOT} ({SB_REPS} resamples); "
        f"ICC bootstrap uses the committed bdb27 SEED 20261115 ({ICC_REPS} resamples).")
    say("Thresholds are printed with their denominators; none aborts a cell.")

    combine, game, match, _ = load_and_check()
    attempts, c4 = build_c4(match)
    attempts.to_csv(DERIVED / "combine_attempt_top_speed.csv", index=False,
                    float_format="%.6f")
    c4.to_csv(DERIVED / "combine_top_speed.csv", index=False, float_format="%.6f")

    gm, store = build_game_metrics(game, match)
    gm.to_csv(DERIVED / "game_player_metrics.csv", index=False, float_format="%.6f",
              na_rep="NA")

    rel_rows = reliability_rows_game(game, store, gm)
    rel_rows += icc_rows(game, store)
    comb_rows, full_values = combine_rows(combine, attempts)
    rel_rows += comb_rows

    rel_df = pd.DataFrame(rel_rows)
    rel_df["reliability"] = rel_df["reliability"].astype(float)
    metric_rank = {"C1": 0, "C2": 1, "C3": 2, "C4_top_speed": 3, "C4_height": 4,
                   "C4_weight": 5, "G1": 6, "G2": 7, "G4": 8, "G5": 9}
    band_rank = {"A": 0, "B": 1, "C": 2, "D": 3, "G5": 4, "NA": 5}
    split_rank = {"direction": 0, "turn_order_odd_even": 1,
                  "attempt_block_parity": 2, "single_measurement": 3,
                  "player_game_random": 4, "turn_level": 5}
    scope_rank = {"combine": 0, "game": 1}
    rel_df["_s"] = rel_df["scope"].map(scope_rank)
    rel_df["_m"] = rel_df["metric"].map(metric_rank)
    rel_df["_b"] = rel_df["band"].map(band_rank)
    rel_df["_p"] = rel_df["split"].map(split_rank)
    rel_df["_e"] = rel_df["estimator"].map({"split_half_sb": 0, "degenerate": 1,
                                              "icc1": 2, "none": 3})
    rel_df = rel_df.sort_values(["_s", "_m", "_b", "_p", "_e"], kind="mergesort")
    rel_cols = ["scope", "metric", "band", "split", "estimator", "reliability",
                "ci_low", "ci_high", "mean_r", "n_players", "n_players_total",
                "n_turns", "n_repeats_estimable", "n_repeats", "notes"]
    rel_df[rel_cols].to_csv(RESULTS / "reliability.csv", index=False,
                            float_format="%.6f", na_rep="NA")

    pwr = power_rows(rel_df, gm, full_values, game)
    c_rank = {"C1": 0, "C2": 1, "C3": 2, "C4": 3}
    g_rank = {"G1": 0, "G2": 1, "G4": 2, "G5": 3}
    pwr["_c"] = pwr["combine_metric"].map(c_rank)
    pwr["_g"] = pwr["game_metric"].map(g_rank)
    pwr["_b"] = pwr["band"].map(band_rank)
    pwr = pwr.sort_values(["_c", "_g", "_b"], kind="mergesort")
    pwr_cols = ["combine_metric", "game_metric", "band", "n_players", "rel_combine",
                "rel_game", "ceiling", "mde_observed_r", "mde_true_r", "notes"]
    pwr[pwr_cols].to_csv(RESULTS / "power.csv", index=False, float_format="%.6f",
                         na_rep="NA")

    write_positive_control_md(attempts, c4)
    make_figure(rel_df, pwr)

    say("")
    say("Game-side split-half reliability (200 repeats, seed 20261203+r):")
    g = rel_df[(rel_df["scope"] == "game")
               & rel_df["estimator"].isin(["split_half_sb", "degenerate"])]
    for _, r in g.iterrows():
        if r["estimator"] == "degenerate":
            say(f"  {r['metric']} {r['band']:2s} DEGENERATE (reliability NA) "
                f"N={r['n_players']} est=0/200")
        else:
            say(f"  {r['metric']} {r['band']:2s} SB={r['reliability']:.6f} "
                f"[{r['ci_low']:.3f},{r['ci_high']:.3f}] N={r['n_players']} "
                f"est={r['n_repeats_estimable']}/200")
    say("")
    say("Power / MDE table (first rows and G5):")
    show = pd.concat([pwr.head(12), pwr[pwr["band"] == "G5"]])
    for _, r in show.iterrows():
        say(f"  {r['combine_metric']}-{r['game_metric']} {r['band']:2s} "
            f"N={r['n_players']:3d} cap={r['ceiling']:.3f} "
            f"mde_obs={r['mde_observed_r']:.3f} mde_true={r['mde_true_r']:.3f}")

    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / "02_step2_reliability.log").write_text("\n".join(LOG_LINES) + "\n",
                                                   encoding="utf-8")
    print("\nWrote results/reliability.csv, results/power.csv, "
          "results/positive_control.md, figures/reliability_ceiling.png")


if __name__ == "__main__":
    main()
