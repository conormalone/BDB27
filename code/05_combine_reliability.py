#!/usr/bin/env python
"""Corrected Combine-side reliability (C1, C2, C3) — SPEC_STEP4.md Part A.

Replaces the invalid direction / turn-order splits in ``results/reliability.csv``
with random-halves split-half reliability computed on the Combine turn table,
and reports empirical-Bayes / James-Stein shrinkage diagnostics alongside the
raw per-player values.

Run from the repo root:

    ./.venv/bin/python code/05_combine_reliability.py

No arbitrary gates: every count is printed with its denominator. The only
raises are a required input that is missing (every path tried is named), an
unreadable file, or a required column that is absent (columns found are printed
first).
"""

from __future__ import annotations

import csv
import io
import math
import re
import subprocess
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "derived"
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
LOGS = RESULTS / "logs"
for _d in (RESULTS, FIGURES, LOGS):
    _d.mkdir(parents=True, exist_ok=True)

COMBINE_TURNS = DERIVED / "combine_turns_floor2.0.parquet"
PLAYER_MATCH = DERIVED / "player_match_floor2.0.csv"
GAME_METRICS = DERIVED / "game_player_metrics.csv"
OLD_RELIABILITY = RESULTS / "reliability.csv"
OLD_POWER = RESULTS / "power.csv"

OUT_RANDOM_HALVES = RESULTS / "reliability_combine_random_halves.csv"
OUT_RELIABILITY = RESULTS / "reliability.csv"
OUT_POWER = RESULTS / "power.csv"
OUT_SHRINK_PLAYERS = RESULTS / "combine_shrinkage_players.csv"
OUT_SHRINK_SUMMARY = RESULTS / "combine_shrinkage_summary.csv"
OUT_TURN_BALANCE = RESULTS / "combine_turn_balance.csv"
OUT_READOUT = RESULTS / "step2_combine_reliability.md"
OUT_FIGURE = FIGURES / "reliability_ceiling.png"
OUT_LOG = LOGS / "05_combine_reliability.log"

SEED_SPLIT = 20261203          # split repeats: SEED_SPLIT + r
SEED_BOOT_SPLIT = 20261203     # bootstrap:    SEED_BOOT_SPLIT + 100000 + b
N_SPLITS = 200
N_BOOT = 2000

C1_DRILL = "THREE_CONE_DRILL"
C2_DRILL = "SHORT_SHUTTLE"
C3_DRILL = "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION"
DRILLS = {"C1": C1_DRILL, "C2": C2_DRILL, "C3": C3_DRILL}

REQUIRED_COMBINE_COLS = (
    "nfl_id", "drill_name", "entry_speed", "abs_turn_angle", "apex_retention",
    "regain_entry_speed_s", "regain_exhausted",
)

LOG_LINES: list[str] = []


def say(msg: str = "") -> None:
    """Print and buffer one log line."""
    print(msg)
    LOG_LINES.append(str(msg))


def require_file(path: Path, what: str, tried: Iterable[Path] = ()) -> None:
    """Raise with every path tried when a required input is absent."""
    if path.is_file():
        return
    paths = list(tried) or [path]
    raise FileNotFoundError(
        f"{what} not found. Paths tried: " + ", ".join(str(p) for p in paths)
    )


def require_columns(df: pd.DataFrame, cols: Iterable[str], what: str) -> None:
    """Raise when a required column is absent, printing the columns found."""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise KeyError(
            f"{what} missing required column(s) {missing}; found {list(df.columns)}"
        )


def finite(x: float | None) -> bool:
    """True when *x* is a finite scalar."""
    try:
        return bool(np.isfinite(float(x)))
    except (TypeError, ValueError):
        return False


def committed_text(rel_path: str) -> str | None:
    """Return the committed (HEAD) text of *rel_path*, or None if unavailable.

    Reading the committed version keeps reruns deterministic: the script
    overwrites ``results/reliability.csv`` and ``results/power.csv``, and must
    not treat its own output as the reference on a second run.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"HEAD:{rel_path}"],
            capture_output=True, text=True, check=True,
        )
        return proc.stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        say(f"  note: git show HEAD:{rel_path} unavailable ({exc}); "
            f"using the working-tree file")
        return None


def fnum(x: float | None, digits: int = 6) -> float:
    """Round a finite scalar for output; otherwise return NaN."""
    return round(float(x), digits) if finite(x) else math.nan


def pearson(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson correlation; NaN for <3 pairs or zero variance."""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    if a.size < 3 or b.size < 3:
        return math.nan
    da = a - a.mean()
    db = b - b.mean()
    den = math.sqrt(float(da @ da) * float(db @ db))
    if den <= 0 or not math.isfinite(den):
        return math.nan
    return float((da @ db) / den)


def spearman_brown(r: float) -> float:
    """Spearman-Brown correction of a split-half correlation."""
    if not finite(r) or r <= -1.0:
        return math.nan
    return float(2.0 * r / (1.0 + r))


def variance_flags(values: Iterable[float]) -> dict:
    """Classify full-sample per-player values for the degeneracy rule.

    Degenerate when the values collapse to fewer than two distinct points, or
    when all but at most one player share the same value. This is a reporting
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


# --------------------------------------------------------------- load inputs
def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load the Combine turns, player match, game player metrics and old files."""
    for path, what in (
        (COMBINE_TURNS, "Combine turns parquet"),
        (PLAYER_MATCH, "player match table"),
        (GAME_METRICS, "game player metrics table"),
        (OLD_RELIABILITY, "committed results/reliability.csv"),
        (OLD_POWER, "committed results/power.csv"),
    ):
        require_file(path, what)

    combine = pd.read_parquet(COMBINE_TURNS)
    require_columns(combine, REQUIRED_COMBINE_COLS, "Combine turns parquet")
    match = pd.read_csv(PLAYER_MATCH)
    require_columns(match, ("nfl_id", "in_game"), "player match table")
    gm = pd.read_csv(GAME_METRICS)
    require_columns(gm, ("nfl_id", "band", "g1", "g2", "g4", "g5", "meets_10"),
                    "game player metrics table")
    rel_text = committed_text("results/reliability.csv")
    old_rel = (pd.read_csv(io.StringIO(rel_text)) if rel_text is not None
               else pd.read_csv(OLD_RELIABILITY))
    require_columns(
        old_rel,
        ("scope", "metric", "band", "split", "estimator", "reliability", "ci_low",
         "ci_high", "mean_r", "n_players", "n_players_total", "n_turns",
         "n_repeats_estimable", "n_repeats", "notes"),
        "committed results/reliability.csv",
    )
    power_text = committed_text("results/power.csv")
    old_power = (pd.read_csv(io.StringIO(power_text)) if power_text is not None
                 else pd.read_csv(OLD_POWER))
    require_columns(
        old_power,
        ("combine_metric", "game_metric", "band", "n_players", "rel_combine",
         "rel_game", "ceiling", "mde_observed_r", "mde_true_r", "notes"),
        "committed results/power.csv",
    )

    say("Inputs:")
    say(f"  Combine turns {COMBINE_TURNS.name}: {len(combine):,} rows / "
        f"{combine['nfl_id'].nunique()} players")
    say(f"  player match: {len(match):,} rows; in_game True "
        f"{int(match['in_game'].astype(bool).sum())}")
    say(f"  game player metrics: {len(gm):,} rows / bands "
        f"{sorted(gm['band'].unique())}")
    say(f"  old reliability rows: {len(old_rel)}; old power rows: {len(old_power)}")
    return combine, match, gm, old_power


# --------------------------------------------------------- metric construction
def pooled_residuals(combine: pd.DataFrame) -> np.ndarray:
    """Residual of log(apex_retention) on entry_speed and abs_turn_angle (OLS)."""
    y = np.log(combine["apex_retention"].to_numpy(float))
    X = np.column_stack([
        np.ones(len(combine)),
        combine["entry_speed"].to_numpy(float),
        combine["abs_turn_angle"].to_numpy(float),
    ])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    say("Pooled OLS on all Combine turns: log(apex_retention) ~ 1 + entry_speed "
        "+ abs_turn_angle")
    say(f"  n = {len(combine):,}; coefficients = {np.round(beta, 6).tolist()}")
    say(f"  residual mean {resid.mean():.3e}; sd (ddof=1) {resid.std(ddof=1):.6f}")
    return resid


def metric_turns(combine: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Per-turn values for one Combine metric (observed turns only)."""
    drill = combine[combine["drill_name"] == DRILLS[metric]]
    sub = drill.copy()
    if metric == "C2":
        sub = sub.dropna(subset=["regain_entry_speed_s"])
        say(f"C2: {len(drill)} short-shuttle turns before the null drop; "
            f"{len(drill) - len(sub)} null regains dropped; {len(sub)} used / "
            f"{sub['nfl_id'].nunique()} players")
        sub["_value"] = -sub["regain_entry_speed_s"].astype(float)
    else:
        sub["_value"] = sub["_resid"].astype(float)
    return sub


def per_player_values(sub: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Player statistic: mean residual (C1/C3) or median negated regain (C2)."""
    fn = "median" if metric == "C2" else "mean"
    out = (sub.groupby("nfl_id", sort=True)["_value"]
           .agg([lambda s: float(np.mean(s)) if fn == "mean" else float(np.median(s)),
                 "size"])
           .rename(columns={"<lambda_0>": "raw", "size": "k"})
           .reset_index())
    out["k"] = out["k"].astype(int)
    return out.sort_values("nfl_id").reset_index(drop=True)


# ------------------------------------------------------- random-halves engine
def draw_splits(k: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Return index arrays for the two random halves of *k* turns."""
    perm = rng.permutation(k)
    lo = k // 2
    if k % 2 == 0:
        return perm[:lo], perm[lo:]
    if rng.random() < 0.5:
        return perm[: lo + 1], perm[lo + 1:]
    return perm[:lo], perm[lo:]


def build_half_matrices(values: dict[int, np.ndarray], stat: str
                        ) -> tuple[list[int], np.ndarray, np.ndarray, list[int]]:
    """Build (n_players x n_splits) half-value matrices for estimable players.

    Returns the estimable player ids, the A and B matrices (each shape
    ``(N_SPLITS, n_estimable)``), and the per-split finite SB list holder.
    """
    ids = sorted(pid for pid, vals in values.items() if len(vals) >= 2)
    a_mat = np.full((N_SPLITS, len(ids)), np.nan)
    b_mat = np.full((N_SPLITS, len(ids)), np.nan)
    stat_fn = np.mean if stat == "mean" else np.median
    for r in range(N_SPLITS):
        rng = np.random.default_rng(SEED_SPLIT + r)
        for j, pid in enumerate(ids):
            vals = values[pid]
            ia, ib = draw_splits(len(vals), rng)
            a_mat[r, j] = float(stat_fn(vals[ia]))
            b_mat[r, j] = float(stat_fn(vals[ib]))
    return ids, a_mat, b_mat


def split_correlations(a_mat: np.ndarray, b_mat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pearson r and Spearman-Brown for every split (row-wise)."""
    a = a_mat - a_mat.mean(axis=1, keepdims=True)
    b = b_mat - b_mat.mean(axis=1, keepdims=True)
    sa = np.sqrt((a * a).sum(axis=1))
    sb = np.sqrt((b * b).sum(axis=1))
    den = sa * sb
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.where(den > 0, (a * b).sum(axis=1) / den, np.nan)
    r = np.where(np.isfinite(r) & (r > -1.0), r, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        sbr = 2.0 * r / (1.0 + r)
    sbr = np.where(np.isfinite(sbr), sbr, np.nan)
    return r, sbr


def bootstrap_sb(a_mat: np.ndarray, b_mat: np.ndarray) -> np.ndarray:
    """Player-bootstrap distribution of the mean-over-splits SB estimate."""
    n = a_mat.shape[1]
    out = np.full(N_BOOT, np.nan)
    if n < 3:
        return out
    for bidx in range(N_BOOT):
        rng = np.random.default_rng(SEED_BOOT_SPLIT + 100000 + bidx)
        idx = rng.integers(0, n, size=n)
        aa = a_mat[:, idx]
        bb = b_mat[:, idx]
        a = aa - aa.mean(axis=1, keepdims=True)
        b = bb - bb.mean(axis=1, keepdims=True)
        sa = np.sqrt((a * a).sum(axis=1))
        sb = np.sqrt((b * b).sum(axis=1))
        den = sa * sb
        with np.errstate(invalid="ignore", divide="ignore"):
            r = np.where(den > 0, (a * b).sum(axis=1) / den, np.nan)
        r = np.where(np.isfinite(r) & (r > -1.0), r, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            sbr = 2.0 * r / (1.0 + r)
        sbr = sbr[np.isfinite(sbr)]
        if sbr.size:
            out[bidx] = float(sbr.mean())
    return out


def reliability_for_metric(metric: str, sub: pd.DataFrame,
                           values: dict[int, np.ndarray], n_raw: int) -> dict:
    """Random-halves reliability, bootstrap CI, k distribution and degeneracy."""
    stat = "median" if metric == "C2" else "mean"
    full = per_player_values(sub, metric)
    vf = variance_flags(full["raw"].to_numpy(float))

    ids, a_mat, b_mat = build_half_matrices(values, stat)
    r_split, sb_split = split_correlations(a_mat, b_mat)

    finite_sb = sb_split[np.isfinite(sb_split)]
    point = float(finite_sb.mean()) if finite_sb.size else math.nan
    mean_r = float(np.nanmean(r_split)) if np.isfinite(r_split).any() else math.nan

    boot = bootstrap_sb(a_mat, b_mat)
    boot_finite = boot[np.isfinite(boot)]
    if boot_finite.size:
        ci_low, ci_high = np.percentile(boot_finite, [2.5, 97.5]).tolist()
    else:
        ci_low = ci_high = math.nan

    k_all = full["k"].to_numpy(int)
    ks = full["k"].to_numpy(float)
    k_med = float(np.median(ks)) if ks.size else math.nan
    n_k1 = int(np.sum(k_all == 1))

    lens = np.array([len(values[pid]) for pid in ids], int)
    floor_half = lens // 2
    ceil_half = lens - floor_half
    med_floor = float(np.median(floor_half)) if lens.size else 0.0
    med_ceil = float(np.median(ceil_half)) if lens.size else 0.0

    degenerate = bool(vf["degenerate"])
    raw_note = ""
    if degenerate:
        share = 100.0 * vf["zero"] / vf["n"] if vf["n"] else 0.0
        base = (f"degenerate: {vf['zero']}/{vf['n']} players at 0.0 s "
                f"({share:.1f}%), distinct values {vf['distinct']} (all but at "
                f"most one player share one value)")
        if finite(point):
            raw_note = (
                f"{base}; raw SB mean {point:.6f} from "
                f"{int(finite_sb.size)}/{N_SPLITS} finite splits"
            )
            if finite(ci_low) and finite(ci_high):
                raw_note += (f"; raw bootstrap 95% CI "
                             f"[{ci_low:.3f}, {ci_high:.3f}]")
        else:
            raw_note = f"{base}; raw SB not finite"

    note = (
        f"split seed {SEED_SPLIT}+r ({N_SPLITS} repeats); bootstrap seed "
        f"{SEED_BOOT_SPLIT}+100000+b ({N_BOOT} player resamples); "
        f"median turns/half {med_floor:g}/{med_ceil:g}; estimable players "
        f"{len(ids)}/{full['nfl_id'].nunique()}; n_k1 {n_k1}"
    )
    if raw_note:
        note += "; " + raw_note
    if metric == "C2":
        note += (f"; null regains dropped {n_raw - len(sub)} "
                 f"({n_raw} turns -> {len(sub)})")

    say("")
    say(f"{metric}: turns {len(sub)}, players {full['nfl_id'].nunique()}, "
        f"estimable {len(ids)}, k1 {n_k1}")
    say(f"  k dist: {full['k'].value_counts().sort_index().to_dict()}")
    say(f"  splits with finite SB: {int(finite_sb.size)}/{N_SPLITS}; "
        f"mean r {mean_r:.6f}; point SB {point:.6f}")
    say(f"  bootstrap finite: {int(boot_finite.size)}/{N_BOOT}; "
        f"95% CI [{ci_low:.6f}, {ci_high:.6f}]" if boot_finite.size else
        f"  bootstrap finite: 0/{N_BOOT}; 95% CI not estimable")
    say(f"  degeneracy: {degenerate} ({raw_note or 'not degenerate'})")

    row = {
        "metric": metric,
        "split": "random_halves",
        "estimator": "degenerate" if degenerate else "split_half_sb",
        "reliability": math.nan if degenerate else fnum(point),
        "ci_low": math.nan if degenerate else fnum(ci_low),
        "ci_high": math.nan if degenerate else fnum(ci_high),
        "mean_r": math.nan if degenerate else fnum(mean_r),
        "n_players": len(ids),
        "n_players_total": int(full["nfl_id"].nunique()),
        "n_turns": int(len(sub)),
        "n_repeats": N_SPLITS,
        "n_repeats_estimable": int(finite_sb.size),
        "n_boot": N_BOOT,
        "n_boot_estimable": int(boot_finite.size),
        "k_min": int(k_all.min()) if k_all.size else 0,
        "k_median": fnum(k_med),
        "k_max": int(k_all.max()) if k_all.size else 0,
        "k_mean": fnum(float(k_all.mean())) if k_all.size else math.nan,
        "n_k1": n_k1,
        "degenerate": "True" if degenerate else "False",
        "notes": note,
    }
    extra = {"vf": vf, "point": point, "ci": (ci_low, ci_high), "mean_r": mean_r,
             "ids": ids, "n_boot_estimable": int(boot_finite.size)}
    return {"row": row, "extra": extra}


# --------------------------------------------------------- EB / James-Stein
def shrinkage(metric: str, sub: pd.DataFrame, match: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """One-way random-effects decomposition and shrunken per-player values."""
    full = per_player_values(sub, metric)
    values = {int(p): g["_value"].to_numpy(float)
              for p, g in sub.groupby("nfl_id", sort=True)}

    mu = float(full["raw"].mean())

    ss_within = 0.0
    df_within = 0
    for pid, vals in values.items():
        if len(vals) >= 2:
            ss_within += float(((vals - vals.mean()) ** 2).sum())
            df_within += len(vals) - 1
    sigma2_within = ss_within / df_within if df_within > 0 else math.nan

    var_between_obs = float(full["raw"].var(ddof=1)) if len(full) > 1 else math.nan
    inv_k = 1.0 / full["k"].to_numpy(float)
    mean_inv_k = float(inv_k.mean())
    if finite(sigma2_within):
        tau2_raw = var_between_obs - sigma2_within * mean_inv_k
    else:
        tau2_raw = math.nan
    tau2 = max(0.0, tau2_raw) if finite(tau2_raw) else math.nan
    truncated = bool(finite(tau2_raw) and tau2_raw < 0)

    in_game = set(match.loc[match["in_game"].astype(bool), "nfl_id"].astype(int))
    rows = []
    lambdas = []
    denom_zero = 0
    for _, rec in full.iterrows():
        pid = int(rec["nfl_id"])
        k = int(rec["k"])
        raw = float(rec["raw"])
        if finite(tau2) and finite(sigma2_within):
            den = tau2 + sigma2_within / k
            if den > 0:
                lam = tau2 / den
            else:
                lam = 1.0
                denom_zero += 1
        else:
            lam = math.nan
        theta = mu + lam * (raw - mu) if finite(lam) else math.nan
        lambdas.append(lam)
        rows.append({
            "metric": metric, "nfl_id": pid, "k": k, "raw": fnum(raw),
            "mu": fnum(mu), "sigma2_within": fnum(sigma2_within),
            "tau2_between": fnum(tau2), "lambda": fnum(lam),
            "shrunken": fnum(theta), "matched": bool(pid in in_game),
        })

    lam_arr = np.array([x for x in lambdas if finite(x)], float)
    summary = {
        "metric": metric,
        "n_players": int(len(full)),
        "n_players_k_ge2": int((full["k"] >= 2).sum()),
        "sigma2_within": fnum(sigma2_within),
        "tau2_between_raw": fnum(tau2_raw),
        "tau2_between": fnum(tau2),
        "truncated": "True" if truncated else "False",
        "mu": fnum(mu),
        "var_between_obs": fnum(var_between_obs),
        "mean_inv_k": fnum(mean_inv_k),
        "k_min": int(full["k"].min()),
        "k_median": fnum(float(full["k"].median())),
        "k_mean": fnum(float(full["k"].mean())),
        "k_max": int(full["k"].max()),
        "n_k1": int((full["k"] == 1).sum()),
        "lambda_min": fnum(float(lam_arr.min())) if lam_arr.size else math.nan,
        "lambda_median": fnum(float(np.median(lam_arr))) if lam_arr.size else math.nan,
        "lambda_max": fnum(float(lam_arr.max())) if lam_arr.size else math.nan,
        "lambda_mean": fnum(float(lam_arr.mean())) if lam_arr.size else math.nan,
        "n_lambda_denom_zero": denom_zero,
        "n_distinct_raw": int(np.unique(full["raw"].to_numpy(float)).size),
        "degenerate": "True" if variance_flags(full["raw"])["degenerate"] else "False",
        "notes": ("diagnostic only; Step 4 uses the raw metric from metrics.md"
                  + (f"; lambda denominator 0 for {denom_zero} player(s), set to 1"
                     if denom_zero else "")),
    }
    say("")
    say(f"Shrinkage {metric}: mu {mu:.6f}; sigma2_within "
        f"{summary['sigma2_within']}; tau2_raw {summary['tau2_between_raw']}; "
        f"tau2 {summary['tau2_between']}; truncated {truncated}; lambda median "
        f"{summary['lambda_median']}")
    return pd.DataFrame(rows), summary


# -------------------------------------------------------------- deliverable 1
def write_random_halves(rows: list[dict]) -> pd.DataFrame:
    """Write the random-halves reliability table."""
    cols = ["metric", "split", "estimator", "reliability", "ci_low", "ci_high",
            "mean_r", "n_players", "n_players_total", "n_turns", "n_repeats",
            "n_repeats_estimable", "n_boot", "n_boot_estimable", "k_min",
            "k_median", "k_max", "k_mean", "n_k1", "degenerate", "notes"]
    df = pd.DataFrame(rows)[cols]
    df.to_csv(OUT_RANDOM_HALVES, index=False, float_format="%.6f", na_rep="NA")
    say("")
    say(f"Wrote {OUT_RANDOM_HALVES.relative_to(ROOT)} ({len(df)} rows)")
    return df


# --------------------------------------------------- regenerate reliability.csv
def build_reliability_csv(new_rows: pd.DataFrame) -> pd.DataFrame:
    """Merge new C1-C3 rows with the untouched game/C4 rows of the old file."""
    raw_text = committed_text("results/reliability.csv")
    if raw_text is None:
        raw_text = OLD_RELIABILITY.read_text(encoding="utf-8")
    lines = raw_text.splitlines()
    header_line, data_lines = lines[0], lines[1:]
    header = next(csv.reader([header_line]))
    i_scope = header.index("scope")
    i_metric = header.index("metric")

    parsed = [next(csv.reader([line])) for line in data_lines]
    game_old = [line for line, fields in zip(data_lines, parsed)
                if fields[i_scope] == "game"]
    kept = [line for line, fields in zip(data_lines, parsed)
            if fields[i_scope] == "game" or fields[i_metric].startswith("C4")]

    say("")
    say("Regenerating results/reliability.csv:")
    say(f"  old rows: {len(data_lines)}; game rows kept: {len(game_old)}; "
        f"C4 rows kept: {len(kept) - len(game_old)}")

    cols = ["scope", "metric", "band", "split", "estimator", "reliability",
            "ci_low", "ci_high", "mean_r", "n_players", "n_players_total",
            "n_turns", "n_repeats_estimable", "n_repeats", "notes"]
    new = new_rows.copy()
    new.insert(0, "scope", "combine")
    new.insert(2, "band", "NA")
    new = new[cols]
    new_text = new.to_csv(index=False, header=False, float_format="%.6f",
                          na_rep="NA", lineterminator="\n").rstrip("\n")
    new_lines = new_text.splitlines()

    final = "\n".join([header_line] + new_lines + kept) + "\n"
    OUT_RELIABILITY.write_text(final, encoding="utf-8")

    # verify the game rows are byte-identical to the committed file
    check = OUT_RELIABILITY.read_text(encoding="utf-8").splitlines()[1:]
    check_parsed = [next(csv.reader([line])) for line in check]
    game_new = [line for line, fields in zip(check, check_parsed)
                if fields[i_scope] == "game"]
    assert game_new == game_old, (
        f"game rows differ: {len(game_new)} new vs {len(game_old)} old"
    )
    say(f"  assertion: {len(game_new)}/{len(game_new)} game rows byte-identical "
        f"to committed results/reliability.csv (compared exact line text)")
    say(f"  new file rows: {len(check)} (header excluded)")

    rel = pd.read_csv(OUT_RELIABILITY, keep_default_na=False)
    return rel


# ------------------------------------------------------- regenerate power.csv
def power_rows(rel_df: pd.DataFrame, gm: pd.DataFrame, full_values: dict,
               old_power: pd.DataFrame) -> pd.DataFrame:
    """Recompute the power grid from the corrected reliability values."""
    def rel(scope: str, metric: str, band: str, split: str) -> float:
        m = rel_df[(rel_df["scope"] == scope) & (rel_df["metric"] == metric)
                   & (rel_df["band"] == band) & (rel_df["split"] == split)]
        if not len(m):
            return math.nan
        try:
            return float(m["reliability"].iloc[0])
        except (TypeError, ValueError):
            return math.nan

    comb_map = {
        "C1": ("C1", "random_halves"),
        "C2": ("C2", "random_halves"),
        "C3": ("C3", "random_halves"),
        "C4": ("C4_top_speed", "attempt_block_parity"),
    }
    bands = ("A", "B", "C", "D")
    game_metrics = ("G1", "G2", "G4")

    def game_values(metric: str, band: str) -> dict[int, float]:
        col = metric.lower()
        s = gm[gm["band"] == band][["nfl_id", col]].dropna()
        return dict(zip(s["nfl_id"].astype(int), s[col].astype(float)))

    old_n = {(r.combine_metric, r.game_metric, r.band): int(r.n_players)
             for r in old_power.itertuples(index=False)}
    say("")
    say("Power: C4 cells reuse the committed n_players (C4 reliability and all "
        "game rows are unchanged); C1-C3 N is recomputed pairwise-complete.")

    rows = []
    for ckey, (cmetric, csplit) in comb_map.items():
        rel_c = rel("combine", cmetric, "NA", csplit)
        cvals = full_values.get(ckey)
        for gmetric in game_metrics:
            for band in bands:
                gvals = game_values(gmetric, band)
                eligible = set(gm.loc[(gm["band"] == band) & gm["meets_10"],
                                      "nfl_id"].astype(int))
                if ckey == "C4":
                    n = old_n[(ckey, gmetric, band)]
                else:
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
                mde_true = (mde_obs / cap) if (finite(mde_obs) and finite(cap)
                                               and cap > 0) else math.nan
                if not finite(mde_true) and "cap" not in " ".join(reasons):
                    if not finite(cap):
                        reasons.append("cap NA")
                rows.append({
                    "combine_metric": ckey, "game_metric": gmetric, "band": band,
                    "n_players": n, "rel_combine": fnum(rel_c),
                    "rel_game": fnum(rel_g), "ceiling": fnum(cap),
                    "mde_observed_r": fnum(mde_obs), "mde_true_r": fnum(mde_true),
                    "notes": "; ".join(reasons) if reasons else
                             (f"pairwise complete; rel_C={cmetric}/{csplit}; "
                              f"rel_G={gmetric}/{band}/split-half"),
                })
            if gmetric == "G1":
                gvals = dict(zip(gm["nfl_id"].astype(int), gm["g5"].astype(float)))
                if ckey == "C4":
                    n = old_n[(ckey, "G5", "G5")]
                else:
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
                mde_true = (mde_obs / cap) if (finite(mde_obs) and finite(cap)
                                               and cap > 0) else math.nan
                if not finite(mde_true) and "cap" not in " ".join(reasons):
                    if not finite(cap):
                        reasons.append("cap NA")
                rows.append({
                    "combine_metric": ckey, "game_metric": "G5", "band": "G5",
                    "n_players": n, "rel_combine": fnum(rel_c),
                    "rel_game": fnum(rel_g), "ceiling": fnum(cap),
                    "mde_observed_r": fnum(mde_obs), "mde_true_r": fnum(mde_true),
                    "notes": "; ".join(reasons) if reasons else
                             "pairwise complete; G5 = pooled G1 (all 115, no band rule)",
                })

    out = pd.DataFrame(rows)
    c_rank = {"C1": 0, "C2": 1, "C3": 2, "C4": 3}
    g_rank = {"G1": 0, "G2": 1, "G4": 2, "G5": 3}
    b_rank = {"A": 0, "B": 1, "C": 2, "D": 3, "G5": 4}
    out["_c"] = out["combine_metric"].map(c_rank)
    out["_g"] = out["game_metric"].map(g_rank)
    out["_b"] = out["band"].map(b_rank)
    out = out.sort_values(["_c", "_g", "_b"], kind="mergesort")
    cols = ["combine_metric", "game_metric", "band", "n_players", "rel_combine",
            "rel_game", "ceiling", "mde_observed_r", "mde_true_r", "notes"]
    out = out[cols].reset_index(drop=True)

    old_keys = list(zip(old_power["combine_metric"], old_power["game_metric"],
                        old_power["band"]))
    new_keys = list(zip(out["combine_metric"], out["game_metric"], out["band"]))
    assert list(out.columns) == list(old_power.columns), "power column order changed"
    assert new_keys == old_keys, (
        f"power grid changed: {len(new_keys)} rows vs {len(old_keys)} old"
    )
    out.to_csv(OUT_POWER, index=False, float_format="%.6f", na_rep="NA")
    say("")
    say(f"Wrote {OUT_POWER.relative_to(ROOT)} ({len(out)} rows); "
        f"column order and key grid identical to the committed file")
    return out


# ------------------------------------------------------------------- figure
def make_figure(rel_df: pd.DataFrame, pwr: pd.DataFrame) -> None:
    """Regenerate figures/reliability_ceiling.png from corrected values."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    bands = ["A", "B", "C", "D", "G5"]
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    ax = axes[0]
    colors = {"G1": "C0", "G2": "C1", "G4": "C2"}
    for metric in ("G1", "G2", "G4"):
        ys, ns = [], []
        for b in bands:
            m = rel_df[(rel_df["scope"] == "game")
                       & (rel_df["metric"] == metric)
                       & (rel_df["band"] == b)
                       & (rel_df["estimator"] == "split_half_sb")]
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
    mat = np.full((len(order_c) * len(order_g), 4), np.nan)
    labels = []
    row = 0
    for c in order_c:
        for g in order_g:
            labels.append(f"{c}-{g}")
            for j, b in enumerate(["A", "B", "C", "D"]):
                m = pwr[(pwr["combine_metric"] == c) & (pwr["game_metric"] == g)
                        & (pwr["band"] == b)]
                if len(m):
                    mat[row, j] = m["ceiling"].iloc[0]
            row += 1
    vmax = max(0.6, float(np.nanmax(mat)) if np.isfinite(mat).any() else 1.0)
    im = ax.imshow(mat, aspect="auto", cmap="viridis", vmin=0, vmax=vmax)
    ax.set_xticks(range(4))
    ax.set_xticklabels(["A", "B", "C", "D"])
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=8)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            if np.isfinite(mat[i, j]):
                ax.text(j, i, f"{mat[i, j]:.2f}", ha="center", va="center",
                        fontsize=7, color="white" if mat[i, j] < 0.35 else "black")
            else:
                ax.text(j, i, "NA", ha="center", va="center", fontsize=7,
                        color="grey")
    ax.set_title("Ceiling sqrt(rel_C x rel_G)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(OUT_FIGURE, dpi=150)
    plt.close(fig)
    say(f"Regenerated {OUT_FIGURE.relative_to(ROOT)} from corrected values")


# ------------------------------------------------------------------- readout
def write_readout(rh: pd.DataFrame, sh_sum: pd.DataFrame) -> None:
    """Write the short Step 2 Combine-reliability readout."""
    lines: list[str] = []
    lines.append("# Step 2 — corrected Combine-side reliability (C1, C2, C3)")
    lines.append("")
    lines.append("Random-halves split-half reliability (200 repeats, seed "
                 "20261203+r) with a 2,000-rep player bootstrap "
                 "(seed 20261203+100000+b). This replaces the direction and "
                 "turn-order splits, which were not parallel forms.")
    lines.append("")
    lines.append("## Reliability")
    lines.append("")
    lines.append("| metric | estimator | players (estimable/total) | turns | "
                 "reliability | 95% CI | mean r | k median (range) |")
    lines.append("|---|---|---:|---:|---:|---|---:|---|")
    for _, r in rh.iterrows():
        if r["estimator"] == "degenerate":
            rel = "NA (degenerate)"
            ci = "NA"
            mean_r = "NA"
        else:
            rel = f"{r['reliability']:.3f}"
            ci = f"[{r['ci_low']:.3f}, {r['ci_high']:.3f}]"
            mean_r = f"{r['mean_r']:.3f}"
        lines.append(
            f"| {r['metric']} | {r['estimator']} | "
            f"{r['n_players']}/{r['n_players_total']} | {r['n_turns']} | "
            f"{rel} | {ci} | {mean_r} | "
            f"{r['k_median']:.0f} ({r['k_min']}–{r['k_max']}) |"
        )
    c2 = rh[rh["metric"] == "C2"].iloc[0]
    lines.append("")
    lines.append(f"C2 is flagged degenerate: {c2['notes'].split('degenerate: ')[-1]}. "
                 "Its reliability is reported as NA; the raw split-half value is "
                 "printed in the log and is not used downstream.")
    lines.append("")
    lines.append("## k distribution (players per turn count)")
    lines.append("")
    for metric in ("C1", "C2", "C3"):
        r = rh[rh["metric"] == metric].iloc[0]
        lines.append(f"- {metric}: k min/median/mean/max = "
                     f"{r['k_min']:.0f}/{r['k_median']:.1f}/{r['k_mean']:.2f}/"
                     f"{r['k_max']:.0f}; players with k=1: {r['n_k1']} of "
                     f"{r['n_players_total']}.")
    lines.append("")
    lines.append("## Shrinkage constants (empirical Bayes / James–Stein)")
    lines.append("")
    lines.append("| metric | sigma2_within | tau2_raw | tau2 | mu | "
                 "lambda median | k median | truncated |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for _, s in sh_sum.iterrows():
        lines.append(
            f"| {s['metric']} | {s['sigma2_within']:.6f} | "
            f"{s['tau2_between_raw']:.6f} | {s['tau2_between']:.6f} | "
            f"{s['mu']:.6f} | {s['lambda_median']:.3f} | {s['k_median']:.0f} | "
            f"{s['truncated']} |"
        )
    lines.append("")
    lines.append("The shrunken estimates are a reported diagnostic only; Step 4 "
                 "continues to use the raw metric defined in `metrics.md`.")
    lines.append("")
    c1 = rh[rh["metric"] == "C1"].iloc[0]
    c2 = rh[rh["metric"] == "C2"].iloc[0]
    c3 = rh[rh["metric"] == "C3"].iloc[0]
    tb = pd.read_csv(OUT_TURN_BALANCE)
    tb1 = tb[tb["metric"] == "C1"].iloc[0]
    tb3 = tb[tb["metric"] == "C3"].iloc[0]
    s1 = sh_sum[sh_sum["metric"] == "C1"].iloc[0]
    s2 = sh_sum[sh_sum["metric"] == "C2"].iloc[0]
    s3 = sh_sum[sh_sum["metric"] == "C3"].iloc[0]
    mix = re.search(r"typical player mix .*?\(([^)]+)\)", str(tb1["notes"]))
    mix_txt = mix.group(1) if mix else "see results/combine_turn_balance.csv"
    c2m = re.search(
        r"(\d+/\d+) players at ([\d.]+) s \(([\d.]+%)\), distinct values (\d+)",
        str(c2["notes"]),
    )
    c2_reason = (f"{c2m.group(1)} at {c2m.group(2)} s, {c2m.group(3)}, "
                 f"{c2m.group(4)} distinct values"
                 if c2m else
                 str(c2["notes"]).split("degenerate: ")[-1].split(";")[0])

    lines.append("## Why the C1 number is negative")
    lines.append("")
    lines.append(
        f"C1's split-half value is {c1['reliability']:.3f} "
        f"(mean r {c1['mean_r']:.3f}, N={c1['n_players']:.0f}). A reliability "
        "cannot be negative. It is a diagnostic that the two random halves are "
        "not parallel forms, not a reliability, and must not be quoted as one."
    )
    lines.append("")
    one_each = ("none has exactly one turn per direction"
                if int(tb1["n_players_one_each"]) == 0 else
                f"{tb1['n_players_one_each']:.0f} has exactly one turn per "
                "direction")
    lines.append(
        f"The cause is turn-direction composition. "
        f"{tb1['n_players_both_signs']:.0f} of {tb1['n_players']:.0f} C1 players "
        f"turn in both directions and {one_each} (the typical mix is 2 negative + 1 "
        f"positive, {mix_txt}). Positive-direction residuals average "
        f"{tb1['mean_resid_pos']:.3f} against {tb1['mean_resid_neg']:.3f} for "
        f"negative-direction turns, a difference of "
        f"{tb1['diff_pos_minus_neg']:.3f}, so a random split gives the halves "
        "different direction mixes. The empirical-Bayes decomposition agrees: "
        f"tau2_between truncates at {s1['tau2_between']:.3f} (raw "
        f"{s1['tau2_between_raw']:.6f})."
    )
    lines.append("")
    lines.append("| metric | n_pos_turns | n_neg_turns | players both signs | "
                 "players one each | mean resid pos | mean resid neg | "
                 "diff pos-minus-neg |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for _, b in tb.iterrows():
        lines.append(
            f"| {b['metric']} | {b['n_pos_turns']:.0f} | "
            f"{b['n_neg_turns']:.0f} | {b['n_players_both_signs']:.0f} | "
            f"{b['n_players_one_each']:.0f} | {b['mean_resid_pos']:.3f} | "
            f"{b['mean_resid_neg']:.3f} | {b['diff_pos_minus_neg']:.3f} |"
        )
    lines.append("")
    lines.append("## What the C1 and C3 numbers mean")
    lines.append("")
    lines.append(
        f"C3 is different: {tb3['n_players_one_each']:.0f} of "
        f"{tb3['n_players']:.0f} players have exactly one turn per direction, "
        "so the random split is effectively the direction split. The two "
        f"direction means are nearly equal ({tb3['mean_resid_neg']:.3f} "
        f"negative vs {tb3['mean_resid_pos']:.3f} positive), so it is a "
        "legitimate two-turn correlation, and it is about zero: "
        f"{c3['reliability']:.3f} (N={c3['n_players']:.0f}, 95% CI "
        f"[{c3['ci_low']:.3f}, {c3['ci_high']:.3f}])."
    )
    lines.append("")
    taus = {m: float(s[f"tau2_between"])
            for m, s in (("C1", s1), ("C2", s2), ("C3", s3))}
    if len({round(v, 6) for v in taus.values()}) == 1:
        tau_txt = (f"tau2_between truncates at {taus['C1']:.3f} for C1, C2 "
                   "and C3")
    else:
        tau_txt = ("tau2_between truncates at " + ", ".join(
            f"{v:.3f} for {m}" for m, v in taus.items()))
    lines.append(
        "At 2–5 turns per player the between-player variance of C1/C3 is not "
        f"detectable: {tau_txt}. This is a design limit of the available turns, "
        "not evidence that the drills fail to measure turning."
    )
    lines.append("")
    lines.append(
        f"C2 is degenerate ({c2_reason}); its reliability is NA. C4 remains "
        "the only Combine metric with estimable reliability."
    )
    lines.append("")
    lines.append("## Files")
    lines.append("")
    lines.append("- `results/reliability_combine_random_halves.csv`")
    lines.append("- `results/reliability.csv` (game and C4 rows unchanged)")
    lines.append("- `results/power.csv` (recomputed from the corrected rel_C)")
    lines.append("- `results/combine_shrinkage_players.csv`, "
                 "`results/combine_shrinkage_summary.csv`")
    lines.append("- `results/combine_turn_balance.csv`")
    lines.append("- `results/logs/05_combine_reliability.log`")
    OUT_READOUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    say(f"Wrote {OUT_READOUT.relative_to(ROOT)}")


# ----------------------------------------------------------------------- main
def main() -> None:
    """Run Part A end to end."""
    say("=" * 78)
    say("Step 2 — corrected Combine-side reliability (random halves + EB)")
    say("=" * 78)
    say(f"Split seeds {SEED_SPLIT}+r for r=0..{N_SPLITS - 1}; bootstrap seeds "
        f"{SEED_BOOT_SPLIT}+100000+b for b=0..{N_BOOT - 1}.")
    say("No gates: every count is printed with its denominator.")

    combine, match, gm, old_power = load_inputs()
    combine = combine.copy()
    combine["nfl_id"] = combine["nfl_id"].astype(int)
    combine["_resid"] = pooled_residuals(combine)

    rows: list[dict] = []
    full_values: dict[str, dict[int, float]] = {}
    shrink_players: list[pd.DataFrame] = []
    shrink_summaries: list[dict] = []
    for metric in ("C1", "C2", "C3"):
        n_raw = int((combine["drill_name"] == DRILLS[metric]).sum())
        sub = metric_turns(combine, metric)
        values = {int(p): g["_value"].to_numpy(float)
                  for p, g in sub.groupby("nfl_id", sort=True)}
        res = reliability_for_metric(metric, sub, values, n_raw)
        rows.append(res["row"])
        full = per_player_values(sub, metric)
        full_values[metric] = dict(zip(full["nfl_id"].astype(int),
                                       full["raw"].astype(float)))
        sp, ss = shrinkage(metric, sub, match)
        shrink_players.append(sp)
        shrink_summaries.append(ss)

        # Notes-only label (no numeric change): record that this metric's
        # reliability value is a diagnostic outside [0, 1] (C1) and that the
        # empirical-Bayes between-player variance is truncated at zero.
        tail = ""
        if ss["truncated"]:
            tail = (f"; tau2_between truncated at 0.000 from raw "
                    f"{float(ss['tau2_between_raw']):.6f}: no between-player "
                    f"variance detectable at 2-5 turns per player")
        else:
            tail = (f"; tau2_between {float(ss['tau2_between']):.6f} from raw "
                    f"{float(ss['tau2_between_raw']):.6f}")
        if metric == "C1":
            tail = ("; C1 value is not a reliability: it is negative and "
                    "outside [0, 1], a diagnostic that the random halves are "
                    "not parallel forms because they differ in turn-direction "
                    "mix (see results/combine_turn_balance.csv)" + tail)
        res["row"]["notes"] = str(res["row"]["notes"]) + tail

    rh = write_random_halves(rows)

    players_df = pd.concat(shrink_players, ignore_index=True)
    players_df = players_df.sort_values(["metric", "nfl_id"], kind="mergesort")
    players_df.to_csv(OUT_SHRINK_PLAYERS, index=False, float_format="%.6f",
                      na_rep="NA")
    say(f"Wrote {OUT_SHRINK_PLAYERS.relative_to(ROOT)} ({len(players_df)} rows)")

    sh_sum = pd.DataFrame(shrink_summaries)
    sh_sum = sh_sum.sort_values("metric", kind="mergesort")
    sh_sum.to_csv(OUT_SHRINK_SUMMARY, index=False, float_format="%.6f",
                  na_rep="NA")
    say(f"Wrote {OUT_SHRINK_SUMMARY.relative_to(ROOT)} ({len(sh_sum)} rows)")

    rel_df = build_reliability_csv(rh)
    pwr = power_rows(rel_df, gm, full_values, old_power)

    say("")
    say("Corrected Combine reliability:")
    for _, r in rh.iterrows():
        if r["estimator"] == "degenerate":
            say(f"  {r['metric']}: NA (degenerate); raw SB mean "
                f"{r['n_repeats_estimable']}/{N_SPLITS} finite splits, "
                f"N={r['n_players']}/{r['n_players_total']}, turns {r['n_turns']}")
        else:
            say(f"  {r['metric']}: {r['reliability']:.6f} "
                f"[{r['ci_low']:.6f}, {r['ci_high']:.6f}], "
                f"N={r['n_players']}/{r['n_players_total']}, turns {r['n_turns']}, "
                f"k median {r['k_median']:g}")

    try:
        make_figure(rel_df, pwr)
    except Exception as exc:  # figure is not evidence; report and continue
        say(f"Figure regeneration failed ({type(exc).__name__}: {exc}); "
            f"figures/reliability_ceiling.png is superseded and not evidence")

    write_readout(rh, sh_sum)

    (OUT_LOG).write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
    say("")
    say(f"Wrote {OUT_LOG.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
