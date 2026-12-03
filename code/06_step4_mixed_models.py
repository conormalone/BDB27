#!/usr/bin/env python
"""Step 4 mixed models — SPEC_STEP4.md Part B.

Fits the turn-level mixed models for G1 (band-specific) and G5 (pooled) and the
player-level G2 regressions for the Combine metrics C1, C3 and C4_top_speed.
C2 is degenerate (Part A) and is reported as nine NA cells.

Run from the repo root:

    ./.venv/bin/python code/06_step4_mixed_models.py

Every model fit runs in a forked child process with a hard 120 s wall cap so a
single non-converging fit can never hang the run. Random effects are simplified
in the order the task gives: full -> drop random slope -> drop game intercept.
The fixed effects are never changed.

No arbitrary gates: every count is printed with its denominator. The only
raises are a required input that is missing, unreadable, or missing a required
column, or a fixed-effect parameter that cannot be found by name (named).
"""

from __future__ import annotations

import os

# Keep each fit single-threaded: the matrices are small, and concurrent fits
# otherwise oversubscribe the 4-core host (observed load > 9) and slow down.
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import multiprocessing as mp
import time
import warnings
from collections import deque
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "derived"
RESULTS = ROOT / "results"
LOGS = RESULTS / "logs"
LOGS.mkdir(parents=True, exist_ok=True)

GAME_TURNS = Path(
    "/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/"
    "bdb27_full_db_turns.parquet"
)
COMBINE_TURNS = DERIVED / "combine_turns_floor2.0.parquet"
PLAYER_MATCH = DERIVED / "player_match_floor2.0.csv"
GAME_METRICS = DERIVED / "game_player_metrics.csv"
COMBINE_TOP_SPEED = DERIVED / "combine_top_speed.csv"
RELIABILITY = RESULTS / "reliability.csv"

OUT_CSV = RESULTS / "mixed_models.csv"
OUT_READOUT = RESULTS / "step4_readout.md"
OUT_LOG = LOGS / "06_step4_mixed_models.log"

SEED = 20261203
CAP_SECONDS = 120.0          # hard wall cap per fit (attempt and bootstrap refit)
BOOT_MODELS = 200            # player cluster-bootstrap resamples per model
BOOT_BUDGET_SECONDS = 900.0  # total budget per model for all bootstrap refits
N_BOOT_PLAYER = 2000         # player bootstrap for the G2 OLS cells
N_WORKERS = 3                # concurrent capped fits during the bootstrap
BANDS = ("A", "B", "C", "D")
TURN_METRICS = ("C1", "C3", "C4_top_speed")
C2_NOTE = (
    "C2 degenerate: 27/28 players at 0.0 s (96.4%), 2 distinct values; "
    "reliability NA; no model fit"
)

COLS = [
    "combine_metric", "game_metric", "band", "estimate", "ci_low", "ci_high",
    "n_players", "n_turns", "level", "converged", "notes",
    "model_structure", "elapsed_s", "boot_ci_low", "boot_ci_high",
    "n_boot_estimable", "reliability_combine",
    "estimate_disattenuated", "ci_low_disattenuated", "ci_high_disattenuated",
    "secondary",
]

STRUCTURES = (
    ("full", {"re_formula": "~entry_speed_z",
              "vc_formula": {"game_id": "0+C(game_id)"}}),
    ("no_random_slope", {"re_formula": "~1",
                         "vc_formula": {"game_id": "0+C(game_id)"}}),
    ("player_intercept_only", {"re_formula": "~1", "vc_formula": None}),
)

_LOG_FH = OUT_LOG.open("w", encoding="utf-8")
_LOG_LINES: list[str] = []


def say(msg: str = "") -> None:
    """Print and append one line to the log file, flushed immediately."""
    print(msg, flush=True)
    _LOG_LINES.append(str(msg))
    _LOG_FH.write(str(msg) + "\n")
    _LOG_FH.flush()


def require_file(path: Path, what: str) -> None:
    """Raise naming the path when a required input is absent."""
    if not path.is_file():
        raise FileNotFoundError(f"{what} not found: {path}")


def require_columns(df: pd.DataFrame, cols: Iterable[str], what: str) -> None:
    """Raise listing the columns found when a required column is absent."""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise KeyError(
            f"{what} missing required column(s) {missing}; found {list(df.columns)}"
        )


def finite(x: Any) -> bool:
    """True when *x* is a finite scalar."""
    try:
        return bool(np.isfinite(float(x)))
    except (TypeError, ValueError):
        return False


def zscore(values: pd.Series) -> pd.Series:
    """Population z-score (ddof=0); zero-variance returns zeros."""
    arr = values.astype(float)
    sd = float(arr.std(ddof=0))
    if not np.isfinite(sd) or sd == 0.0:
        return pd.Series(np.zeros(len(arr)), index=values.index)
    return (arr - float(arr.mean())) / sd


# --------------------------------------------------------------------- inputs
def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame,
                           pd.DataFrame, pd.DataFrame]:
    """Load game turns, player match, game player metrics, reliability, C4."""
    for path, what in (
        (GAME_TURNS, "game turns parquet"),
        (COMBINE_TURNS, "Combine turns parquet"),
        (PLAYER_MATCH, "player match table"),
        (GAME_METRICS, "game player metrics table"),
        (COMBINE_TOP_SPEED, "Combine top-speed table"),
        (RELIABILITY, "results/reliability.csv"),
    ):
        require_file(path, what)

    game = pd.read_parquet(GAME_TURNS)
    require_columns(
        game,
        ("valid", "nfl_id", "game_id", "abs_turn_angle", "entry_speed",
         "apex_retention"),
        "game turns parquet",
    )
    game = game[game["valid"].astype(bool)].copy()

    combine = pd.read_parquet(COMBINE_TURNS)
    require_columns(
        combine,
        ("nfl_id", "drill_name", "entry_speed", "abs_turn_angle",
         "apex_retention"),
        "Combine turns parquet",
    )
    match = pd.read_csv(PLAYER_MATCH)
    require_columns(match, ("nfl_id", "in_game", "position_player"),
                    "player match table")
    gm = pd.read_csv(GAME_METRICS)
    require_columns(gm, ("nfl_id", "band", "g2", "n_turns", "meets_10", "pos"),
                    "game player metrics table")
    rel = pd.read_csv(RELIABILITY)
    require_columns(rel, ("scope", "metric", "reliability"),
                    "results/reliability.csv")
    top = pd.read_csv(COMBINE_TOP_SPEED)
    require_columns(top, ("nfl_id", "top_speed"), "Combine top-speed table")

    say("Inputs:")
    say(f"  game turns (valid): {len(game):,} rows / {game['nfl_id'].nunique()} "
        f"players / {game['game_id'].nunique()} game ids")
    say(f"  Combine turns: {len(combine):,} rows / "
        f"{combine['nfl_id'].nunique()} players")
    say(f"  player match: {len(match)} rows; in_game True "
        f"{int(match['in_game'].astype(bool).sum())}")
    say(f"  game player metrics: {len(gm)} rows; bands "
        f"{sorted(gm['band'].unique())}")
    say(f"  Combine top speed: {len(top)} players")
    return game, combine, match, gm, rel, top


# -------------------------------------------------------- Combine metric values
def combine_metric_values(
    combine: pd.DataFrame, match: pd.DataFrame, top: pd.DataFrame
) -> dict[str, dict[str, Any]]:
    """Build C1/C3 residuals and C4 top speed; z-score over matched players."""
    y = np.log(combine["apex_retention"].astype(float).to_numpy())
    X = np.column_stack([
        np.ones(len(combine)),
        combine["entry_speed"].astype(float).to_numpy(),
        combine["abs_turn_angle"].astype(float).to_numpy(),
    ])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    combine = combine.copy()
    combine["_resid"] = resid
    say("Pooled OLS on all Combine turns: log(apex_retention) ~ 1 + "
        "entry_speed + abs_turn_angle")
    say(f"  n = {len(combine):,}; coefficients = {np.round(beta, 6).tolist()}")

    matched_ids = set(
        match.loc[match["in_game"].astype(bool), "nfl_id"].astype(int)
    )

    out: dict[str, dict[str, Any]] = {}
    drills = {
        "C1": "THREE_CONE_DRILL",
        "C3": "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION",
    }
    for metric, drill in drills.items():
        sub = combine[combine["drill_name"] == drill]
        raw = (sub.groupby("nfl_id", sort=True)["_resid"]
               .mean().rename("raw").reset_index())
        usable = raw[raw["nfl_id"].astype(int).isin(matched_ids)].copy()
        z = zscore(usable["raw"])
        usable["z"] = z
        out[metric] = {
            "raw": dict(zip(usable["nfl_id"].astype(int), usable["raw"])),
            "z": dict(zip(usable["nfl_id"].astype(int), usable["z"])),
            "n_combine_turns": int(len(sub)),
            "n_combine_players": int(sub["nfl_id"].nunique()),
            "n_matched": int(len(usable)),
            "z_mean": float(usable["raw"].mean()),
            "z_sd": float(usable["raw"].std(ddof=0)),
        }
        say(f"  {metric}: {len(sub)} Combine turns / "
            f"{sub['nfl_id'].nunique()} players; matched (in_game, non-missing) "
            f"N={len(usable)}; raw mean {usable['raw'].mean():.6f}, "
            f"sd(ddof=0) {usable['raw'].std(ddof=0):.6f}")

    ts = top[["nfl_id", "top_speed"]].copy()
    ts = ts[ts["nfl_id"].astype(int).isin(matched_ids)]
    z = zscore(ts["top_speed"])
    out["C4_top_speed"] = {
        "raw": dict(zip(ts["nfl_id"].astype(int), ts["top_speed"])),
        "z": dict(zip(ts["nfl_id"].astype(int), z)),
        "n_combine_turns": 0,
        "n_combine_players": int(len(ts)),
        "n_matched": int(len(ts)),
        "z_mean": float(ts["top_speed"].mean()),
        "z_sd": float(ts["top_speed"].std(ddof=0)),
    }
    say(f"  C4_top_speed: {len(ts)} matched players; raw mean "
        f"{ts['top_speed'].mean():.6f}, sd(ddof=0) "
        f"{ts['top_speed'].std(ddof=0):.6f}")
    return out


def reliability_lookup(rel: pd.DataFrame) -> dict[str, float]:
    """Combine-side reliability for the metrics that Step 4 fits."""
    rows = rel[(rel["scope"] == "combine")
               & (rel["metric"].isin(list(TURN_METRICS)))]
    return {str(r["metric"]): float(r["reliability"])
            for _, r in rows.iterrows() if finite(r["reliability"])}


# ------------------------------------------------------------- game data prep
def band_from_angle(angle: pd.Series) -> pd.Series:
    """Unsigned angle -> A/B/C/D or '>180'."""
    a = angle.astype(float).to_numpy()
    out = np.full(len(a), "", dtype=object)
    out[(a >= 30) & (a < 60)] = "A"
    out[(a >= 60) & (a < 90)] = "B"
    out[(a >= 90) & (a < 120)] = "C"
    out[(a >= 120) & (a < 180)] = "D"
    out[a >= 180] = ">180"
    return pd.Series(out, index=angle.index)


def prepare_game(game: pd.DataFrame, match: pd.DataFrame) -> pd.DataFrame:
    """Attach pos and band; drop rows whose roster position is not CB/S."""
    pos_map = dict(zip(match["nfl_id"].astype(int),
                       match["position_player"].astype(str)))
    g = game.copy()
    g["player_id"] = g["nfl_id"].astype(int)
    g["pos_raw"] = g["player_id"].map(pos_map)
    g["pos"] = g["pos_raw"].where(g["pos_raw"].isin(["CB", "S"]), np.nan)
    g["band"] = band_from_angle(g["abs_turn_angle"])
    g["log_apex_ret"] = np.log(g["apex_retention"].astype(float))

    drop_mask = g["pos"].isna()
    n_drop_rows = int(drop_mask.sum())
    n_drop_players = int(g.loc[drop_mask, "player_id"].nunique())
    say(f"pos: CB/S from player_match.position_player; "
        f"{n_drop_rows} of {len(g):,} valid turn rows "
        f"({n_drop_players} DB-ambiguous players) set missing and dropped")
    bad_band = (g["band"] == "").sum()
    say(f"band: A [30,60) {int((g['band']=='A').sum()):,}; "
        f"B [60,90) {int((g['band']=='B').sum()):,}; "
        f"C [90,120) {int((g['band']=='C').sum()):,}; "
        f"D [120,180) {int((g['band']=='D').sum()):,}; "
        f">180 {int((g['band']=='>180').sum()):,}; outside {int(bad_band)}")
    return g


# ------------------------------------------------------------------ fit engine
_FIT_PAYLOAD: dict[str, Any] | None = None


def _classify(res: Any, warns: list[str]) -> dict[str, Any]:
    """Extract compact fit output and classify covariance degeneracy."""
    fe_names = [str(n) for n in res.model.exog_names]
    k = len(fe_names)
    cov_full = np.asarray(res.cov_params(), dtype=float)
    cov_fe = cov_full[:k, :k]
    params = np.asarray(res.fe_params, dtype=float)
    bse = np.sqrt(np.diag(cov_fe))
    finite_se = bool(np.all(np.isfinite(bse)) and np.all(bse > 0))

    try:
        cov_re = np.asarray(res.cov_re, dtype=float)
        ev = np.linalg.eigvalsh(cov_re)
        max_ev = float(np.max(np.abs(ev))) if ev.size else 0.0
        singular_cov = bool(
            not np.all(np.isfinite(ev))
            or (ev.size > 0 and float(np.min(ev)) <= max(1e-12, 1e-8 * max_ev))
        )
    except Exception:
        singular_cov = True

    boundary_var = False
    vcomp = np.asarray(getattr(res, "vcomp", np.array([])), dtype=float)
    if vcomp.size:
        boundary_var = bool(np.any(~np.isfinite(vcomp))
                           or np.any(vcomp <= 1e-12))

    fatal_cov_warn = any(
        ("covariance is singular" in w.lower())
        or ("covariance matrix is singular" in w.lower())
        for w in warns
    )
    return {
        "fe_names": fe_names,
        "fe_params": params.tolist(),
        "cov_fe": cov_fe.tolist(),
        "converged": bool(res.converged),
        "singular_cov": singular_cov,
        "boundary_var": boundary_var,
        "fatal_cov_warn": bool(fatal_cov_warn),
        "finite_se": finite_se,
        "warnings": warns,
        "n_obs": int(res.nobs),
        "n_groups": int(len(res.model.group_labels)),
        "elapsed": None,
        "error": None,
    }


def _fit_child(conn: Any) -> None:
    """Child process: fit one MixedLM and send a compact dict back."""
    payload = _FIT_PAYLOAD
    t0 = time.time()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            model = smf.mixedlm(
                payload["formula"],
                payload["data"],
                groups=payload["data"][payload["group_col"]],
                re_formula=payload["re_formula"],
                vc_formula=payload["vc_formula"],
            )
            method = payload.get("method")  # None -> statsmodels default
            res = model.fit(reml=True, method=method)
        res_out = _classify(res, [f"{type(w.message).__name__}: {w.message}"
                                  for w in caught])
        res_out["elapsed"] = time.time() - t0
        conn.send(res_out)
    except Exception as exc:  # never let a child die silently
        conn.send({
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed": time.time() - t0,
            "warnings": [],
        })
    finally:
        try:
            conn.close()
        except Exception:
            pass


def start_fit(payload: dict[str, Any]) -> dict[str, Any]:
    """Fork a capped fit process. The payload is inherited, not pickled."""
    global _FIT_PAYLOAD
    _FIT_PAYLOAD = payload
    ctx = mp.get_context("fork")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_fit_child, args=(child_conn,), daemon=True)
    proc.start()
    child_conn.close()
    return {"proc": proc, "conn": parent_conn, "start": time.time()}


def wait_fit(handle: dict[str, Any], cap: float = CAP_SECONDS) -> dict[str, Any]:
    """Wait for a fit with a hard wall cap; terminate and report a timeout."""
    proc, conn = handle["proc"], handle["conn"]
    remaining = max(0.0, cap - (time.time() - handle["start"]))
    proc.join(remaining)
    if proc.is_alive():
        proc.terminate()
        proc.join(10)
        if proc.is_alive():
            proc.kill()
            proc.join(5)
        try:
            conn.close()
        except Exception:
            pass
        return {"status": "timeout",
                "elapsed": time.time() - handle["start"], "error": "timeout"}
    out: dict[str, Any] | None = None
    if conn.poll(15):
        try:
            out = conn.recv()
        except EOFError:
            out = None
    conn.close()
    if out is None:
        return {"status": "error",
                "elapsed": time.time() - handle["start"],
                "error": "child exited without a result"}
    out["status"] = "error" if out.get("error") else "ok"
    return out


def failure_reason(res: dict[str, Any]) -> str | None:
    """Return None when the fit meets the acceptance criteria, else the reason."""
    if res.get("status") == "timeout":
        return f"timeout at {CAP_SECONDS:.0f}s"
    if res.get("status") != "ok":
        return f"fit error: {res.get('error')}"
    if not res.get("converged"):
        return "not converged"
    if res.get("fatal_cov_warn"):
        return "random-effects covariance singular warning"
    if res.get("singular_cov"):
        return "random-effects covariance numerically singular"
    if res.get("boundary_var"):
        return "variance component at boundary (<=1e-12)"
    if not res.get("finite_se"):
        return "non-finite fixed-effect SEs"
    return None


def note_warnings(res: dict[str, Any]) -> str:
    """Compact warning note for the CSV / log."""
    ws = res.get("warnings") or []
    if not ws:
        return "warnings: none"
    short = sorted({w.split(": ", 1)[-1][:70] for w in ws})
    return "warnings: " + " | ".join(short)


def run_attempts(
    data: pd.DataFrame,
    formula: str,
    group_col: str,
    label: str,
) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
    """Try the three random-effects structures in the mandated order."""
    attempts: list[dict[str, Any]] = []
    for name, cfg in STRUCTURES:
        payload = {
            "formula": formula,
            "data": data,
            "group_col": group_col,
            "re_formula": cfg["re_formula"],
            "vc_formula": cfg["vc_formula"],
        }
        res = wait_fit(start_fit(payload))
        reason = failure_reason(res)
        ok = reason is None
        attempts.append({
            "structure": name,
            "elapsed_s": float(res.get("elapsed", float("nan"))),
            "status": res.get("status"),
            "converged": bool(res.get("converged", False)),
            "ok": ok,
            "reason": "" if ok else str(reason),
            "warnings": res.get("warnings", []),
        })
        say(f"  {label} attempt {name}: elapsed "
            f"{res.get('elapsed', float('nan')):.1f}s, status="
            f"{res.get('status')}, converged={res.get('converged')}, "
            f"outcome={'OK (used)' if ok else reason}")
        if ok:
            return res, name, attempts
    return None, None, attempts


def attempts_note(attempts: list[dict[str, Any]], used: str | None) -> str:
    """One-line simplification path for the notes column."""
    parts = []
    for a in attempts:
        state = "used" if a["structure"] == used else (
            "OK-but-not-needed" if a["ok"] else a["reason"])
        parts.append(f"{a['structure']} {a['elapsed_s']:.1f}s {state}")
    return "structure attempts: " + "; ".join(parts)


def extract_slopes(
    res: dict[str, Any], game_metric: str, bands: list[str]
) -> dict[str, tuple[float, float, float, float]]:
    """Fixed-effect band slopes (est, lo, hi, se) from the FE covariance."""
    names = res["fe_names"]
    idx = {n: i for i, n in enumerate(names)}
    params = np.asarray(res["fe_params"], dtype=float)
    cov = np.asarray(res["cov_fe"], dtype=float)
    if "cmb_metric_z" not in idx:
        raise KeyError(
            f"fixed-effect parameter 'cmb_metric_z' not found; have {names}"
        )
    i0 = idx["cmb_metric_z"]
    if game_metric == "G5":
        se = float(np.sqrt(cov[i0, i0]))
        est = float(params[i0])
        return {"all": (est, est - 1.96 * se, est + 1.96 * se, se)}

    ref = "A" if "A" in bands else bands[0]
    out: dict[str, tuple[float, float, float, float]] = {}
    for b in bands:
        if b == ref:
            est = float(params[i0])
            var = float(cov[i0, i0])
        else:
            nm = f"cmb_metric_z:C(band)[T.{b}]"
            if nm not in idx:
                raise KeyError(
                    f"interaction parameter '{nm}' not found; have {names}"
                )
            ib = idx[nm]
            est = float(params[i0] + params[ib])
            var = float(cov[i0, i0] + cov[ib, ib] + 2.0 * cov[i0, ib])
        if var < 0 or not np.isfinite(var):
            raise ValueError(f"non-finite variance for band {b}: {var}")
        se = float(np.sqrt(var))
        out[b] = (est, est - 1.96 * se, est + 1.96 * se, se)
    return out


# ------------------------------------------------------------------- bootstrap
def build_bootstrap_sample(
    sample: pd.DataFrame,
    draw: np.ndarray,
    idx_by_player: dict[int, np.ndarray],
) -> pd.DataFrame:
    """Resample players; each duplicated draw gets a fresh cluster id."""
    parts, new_ids = [], []
    for j, pid in enumerate(draw):
        ii = idx_by_player[int(pid)]
        parts.append(ii)
        new_ids.append(np.full(len(ii), j, dtype=int))
    boot = sample.iloc[np.concatenate(parts)].copy()
    boot["boot_id"] = np.concatenate(new_ids)
    # statsmodels' vc_formula machinery concatenates design blocks positionally;
    # duplicate row indices from the resample break it. Reset to a clean index.
    return boot.reset_index(drop=True)


def run_bootstrap(
    sample: pd.DataFrame,
    formula: str,
    structure_cfg: dict[str, Any],
    structure_name: str,
    game_metric: str,
    bands: list[str],
    label: str,
) -> tuple[dict[str, list[float]], int, int, str]:
    """Player-cluster bootstrap with per-refit and total caps."""
    global _FIT_PAYLOAD
    ids = np.sort(sample["player_id"].unique())
    rng = np.random.default_rng(SEED)
    draws = [rng.choice(ids, size=len(ids), replace=True)
             for _ in range(BOOT_MODELS)]
    idx_by_player = {
        int(pid): np.flatnonzero(sample["player_id"].to_numpy() == pid)
        for pid in ids
    }

    ctx = mp.get_context("fork")
    pending = deque(range(BOOT_MODELS))
    active: dict[Any, dict[str, Any]] = {}
    out: dict[int, dict[str, Any]] = {}
    t0 = time.time()
    launched = 0

    while pending or active:
        while pending and len(active) < N_WORKERS:
            if time.time() - t0 >= BOOT_BUDGET_SECONDS:
                break
            k = pending.popleft()
            boot = build_bootstrap_sample(sample, draws[k], idx_by_player)
            payload = {
                "formula": formula,
                "data": boot,
                "group_col": "boot_id",
                "re_formula": structure_cfg["re_formula"],
                "vc_formula": structure_cfg["vc_formula"],
                # The bootstrap refits use Powell's optimizer: it converges
                # reliably on resampled data where the default optimizer
                # repeatedly fails and burns the 900 s budget. The random-
                # effects structure and the fixed z-scores are unchanged.
                "method": "powell",
            }
            _FIT_PAYLOAD = payload
            parent_conn, child_conn = ctx.Pipe(duplex=False)
            proc = ctx.Process(target=_fit_child, args=(child_conn,), daemon=True)
            proc.start()
            child_conn.close()
            active[proc] = {"idx": k, "conn": parent_conn,
                            "start": time.time()}
            launched += 1
        if not active:
            break
        progressed = False
        for proc in list(active):
            h = active[proc]
            if not proc.is_alive():
                res: dict[str, Any] | None = None
                if h["conn"].poll(5):
                    try:
                        res = h["conn"].recv()
                    except EOFError:
                        res = None
                h["conn"].close()
                out[h["idx"]] = res if res is not None else {
                    "error": "no result", "converged": False}
                del active[proc]
                progressed = True
            elif time.time() - h["start"] > CAP_SECONDS:
                proc.terminate()
                proc.join(10)
                if proc.is_alive():
                    proc.kill()
                    proc.join(5)
                try:
                    h["conn"].close()
                except Exception:
                    pass
                out[h["idx"]] = {"error": "timeout", "converged": False}
                del active[proc]
                progressed = True
        if not progressed:
            time.sleep(0.2)

    skipped_budget = len(pending)
    slopes: dict[str, list[float]] = {b: [] for b in bands}
    n_estimable = 0
    fail_tally: dict[str, int] = {}
    for k in sorted(out):
        res = out[k]
        if res.get("error") or not res.get("converged"):
            why = ("error: " + str(res.get("error")).split(":", 1)[0]
                   if res.get("error") else "not converged")
            fail_tally[why] = fail_tally.get(why, 0) + 1
            continue
        try:
            s = extract_slopes(res, game_metric, bands)
        except Exception as exc:
            why = "extract: " + type(exc).__name__
            fail_tally[why] = fail_tally.get(why, 0) + 1
            continue
        vals = [s[b][0] for b in bands]
        if not all(np.isfinite(vals)):
            fail_tally["non-finite slope"] = (
                fail_tally.get("non-finite slope", 0) + 1)
            continue
        for b in bands:
            slopes[b].append(float(s[b][0]))
        n_estimable += 1

    elapsed = time.time() - t0
    say(f"  {label} bootstrap: launched {launched}/{BOOT_MODELS}, "
        f"estimable {n_estimable}, budget-skipped {skipped_budget}, "
        f"elapsed {elapsed:.1f}s; failures {fail_tally or 'none'}")
    if n_estimable < BOOT_MODELS:
        say(f"  {label} bootstrap SHORTFALL: {n_estimable}/{BOOT_MODELS} "
            f"estimable (structure={structure_name}; budget "
            f"{BOOT_BUDGET_SECONDS:.0f}s, per-refit cap {CAP_SECONDS:.0f}s)")
    note = (f"bootstrap: {n_estimable}/{BOOT_MODELS} estimable, "
            f"{skipped_budget} not launched (900 s budget); "
            f"refit optimizer=powell")
    return slopes, n_estimable, skipped_budget, note


# -------------------------------------------------------------- turn-level fit
def turn_formula(game_metric: str) -> str:
    """Fixed-effect formula exactly as specified."""
    if game_metric == "G1":
        return ("log_apex_ret ~ entry_speed_z + angle_z + C(pos) + "
                "cmb_metric_z * C(band)")
    return "log_apex_ret ~ entry_speed_z + angle_z + C(pos) + cmb_metric_z"


def make_turn_sample(
    game: pd.DataFrame,
    metric: str,
    z_values: dict[int, float],
    game_metric: str,
) -> tuple[pd.DataFrame, list[str], dict[str, Any]]:
    """Build the model sample and the per-band >=10 eligibility record."""
    base = game[game["pos"].notna() & game["player_id"].isin(z_values)].copy()
    info: dict[str, Any] = {"drops": {}, "eligible": {}, "bands": []}
    if game_metric == "G5":
        sample = base.copy()
        info["bands"] = [b for b in ("A", "B", "C", "D", ">180")
                         if (sample["band"] == b).any()]
        info["drops"] = {b: "no >=10 rule (G5)" for b in BANDS}
        info["eligible"] = {b: int(sample.loc[sample["band"] == b,
                                              "player_id"].nunique())
                            for b in info["bands"]}
    else:
        counts = (base[base["band"].isin(BANDS)]
                  .groupby(["player_id", "band"]).size()
                  .rename("n").reset_index())
        eligible = counts[counts["n"] >= 10]
        all_players = sorted(z_values)
        for b in BANDS:
            have = set(eligible.loc[eligible["band"] == b, "player_id"].astype(int))
            n_elig = len(have)
            n_drop = len(all_players) - n_elig
            info["eligible"][b] = n_elig
            info["drops"][b] = (f"{n_drop}/{len(all_players)} matched players "
                                f"excluded (fewer than 10 valid turns)")
        keep = eligible[["player_id", "band"]]
        sample = base.merge(keep, on=["player_id", "band"], how="inner")
        info["bands"] = [b for b in BANDS if (sample["band"] == b).any()]
        missing = [b for b in BANDS if b not in info["bands"]]
        if missing:
            say(f"  NOTE: band(s) {missing} have no eligible player for this "
                f"metric; their cells will be NA")

    sample = sample[sample["band"].isin(info["bands"])].copy()
    sample["entry_speed_z"] = zscore(sample["entry_speed"])
    sample["angle_z"] = zscore(sample["abs_turn_angle"])
    sample["cmb_metric_z"] = sample["player_id"].map(z_values).astype(float)
    return sample, info["bands"], info


def fit_turn_cells(
    game: pd.DataFrame,
    metric: str,
    game_metric: str,
    metric_info: dict[str, Any],
    rel: dict[str, float],
    pos_note: str,
    combine_turns: int,
) -> list[dict[str, Any]]:
    """Fit one turn-level model and return its primary + secondary rows."""
    z_values = metric_info["z"]
    sample, bands, info = make_turn_sample(game, metric, z_values, game_metric)
    label = f"{metric} {game_metric}"
    say(f"\n--- {label}: {len(sample):,} turn rows / "
        f"{sample['player_id'].nunique()} players / bands {bands}")
    for b in BANDS:
        say(f"    band {b}: eligible players {info['eligible'].get(b, 0)}; "
            f"{info['drops'].get(b)}")
    if sample.empty:
        return [na_cell(metric, game_metric, b, rel.get(metric), pos_note,
                        "no eligible player-band rows") for b in
                (BANDS if game_metric == "G1" else ["all"])]

    formula = turn_formula(game_metric)
    res, structure, attempts = run_attempts(
        sample, formula, "player_id", label)
    path = attempts_note(attempts, structure)

    if res is None:
        reason = ("all random-effects structures failed: "
                  + "; ".join(f"{a['structure']}={a['reason']}"
                              for a in attempts))
        cells = []
        for b in (BANDS if game_metric == "G1" else ["all"]):
            cells.append(na_cell(metric, game_metric, b, rel.get(metric),
                                 pos_note, reason, path=path))
        return cells

    slopes = extract_slopes(res, game_metric, bands)
    warn_note = note_warnings(res)
    boot_bands = ["all"] if game_metric == "G5" else bands
    boot_slopes, n_boot, _, boot_note = run_bootstrap(
        sample, formula,
        dict(STRUCTURES)[structure], structure, game_metric, boot_bands, label)

    cells = []
    for b in (BANDS if game_metric == "G1" else ["all"]):
        if b not in slopes:
            cells.append(na_cell(
                metric, game_metric, b, rel.get(metric), pos_note,
                f"band {b} absent from the model sample (no player with >=10 "
                f"turns)", path=path))
            continue
        est, lo, hi, se = slopes[b]
        n_players = int(sample.loc[sample["band"] == b, "player_id"].nunique()
                        if game_metric == "G1"
                        else sample["player_id"].nunique())
        n_turns = int((sample["band"] == b).sum() if game_metric == "G1"
                      else len(sample))
        arr = np.asarray(boot_slopes.get(b, []), dtype=float)
        boot_lo = float(np.percentile(arr, 2.5)) if arr.size >= 2 else np.nan
        boot_hi = float(np.percentile(arr, 97.5)) if arr.size >= 2 else np.nan
        notes = (
            f"{path}; pos-missing rows dropped: {pos_note}; >=10 drops: "
            + "; ".join(f"{x} {info['drops'][x]}" for x in BANDS)
            + f"; {warn_note}; {boot_note}"
        )
        row = base_row(metric, game_metric, b, est, lo, hi, n_players,
                       n_turns, "turn", True, notes, structure,
                       float(res.get("elapsed", np.nan)), boot_lo, boot_hi,
                       n_boot, rel.get(metric), secondary=False)
        cells.append(row)
        cells.append(disattenuated_row(row))
    return cells


def na_cell(
    metric: str,
    game_metric: str,
    band: str,
    rel: float | None,
    pos_note: str,
    reason: str,
    path: str = "",
) -> dict[str, Any]:
    """An NA cell with its reason."""
    notes = f"{reason}; pos-missing rows dropped: {pos_note}"
    if path:
        notes = f"{path}; " + notes
    return base_row(metric, game_metric, band, np.nan, np.nan, np.nan, np.nan,
                    np.nan, "turn" if game_metric in ("G1", "G5") else "player",
                    False, notes, "", np.nan, np.nan, np.nan, 0, rel,
                    secondary=False)


# ------------------------------------------------------------ player-level G2
def fit_g2_cell(
    metric: str,
    band: str,
    z_values: dict[int, float],
    gm: pd.DataFrame,
    rel: dict[str, float],
    pos_note: str,
) -> list[dict[str, Any]]:
    """OLS g2 ~ cmb_metric_z + C(pos) with a 2,000-rep player bootstrap CI."""
    sub = gm[(gm["band"] == band) & (gm["meets_10"].astype(bool))
             & gm["g2"].notna() & gm["pos"].isin(["CB", "S"])].copy()
    sub = sub[sub["nfl_id"].astype(int).isin(z_values)].copy()
    n_players = int(len(sub))
    n_turns = int(sub["n_turns"].sum()) if n_players else 0
    label = f"{metric} G2 {band}"
    if n_players < 3:
        return [na_cell(metric, "G2", band, rel.get(metric), pos_note,
                        f"player-level sample N={n_players}; not estimable")]
    sub["cmb_metric_z"] = zscore(
        sub["nfl_id"].astype(int).map(z_values).astype(float))
    sub["is_s"] = (sub["pos"] == "S").astype(float)
    X = np.column_stack([np.ones(n_players),
                         sub["cmb_metric_z"].to_numpy(float),
                         sub["is_s"].to_numpy(float)])
    y = sub["g2"].to_numpy(float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    rank = int(np.linalg.matrix_rank(X))
    converged = rank == 3
    say(f"  {label}: N={n_players}, turns={n_turns}, rank={rank}, "
        f"coef={beta[1] if converged else float('nan'):.6f}")

    if not converged:
        return [na_cell(metric, "G2", band, rel.get(metric), pos_note,
                        f"design rank {rank} < 3 (position constant in sample)")]

    rng = np.random.default_rng(SEED + BANDS.index(band))
    draws = []
    for _ in range(N_BOOT_PLAYER):
        ii = rng.integers(0, n_players, size=n_players)
        b, *_ = np.linalg.lstsq(X[ii], y[ii], rcond=None)
        if np.isfinite(b[1]):
            draws.append(float(b[1]))
    arr = np.asarray(draws, dtype=float)
    n_boot = int(arr.size)
    lo = float(np.percentile(arr, 2.5)) if n_boot >= 2 else np.nan
    hi = float(np.percentile(arr, 97.5)) if n_boot >= 2 else np.nan
    notes = (
        "player-level OLS g2 ~ cmb_metric_z + C(pos); cmb z within band "
        f"sample; player bootstrap {n_boot}/{N_BOOT_PLAYER}; pos-missing rows "
        f"dropped: {pos_note}; G2 uses meets_10==True rows only"
    )
    row = base_row(metric, "G2", band, float(beta[1]), lo, hi, n_players,
                   n_turns, "player", True, notes, "player_ols", 0.0, lo, hi,
                   n_boot, rel.get(metric), secondary=False)
    return [row, disattenuated_row(row)]


# ------------------------------------------------------------------- row utils
def base_row(
    metric: str,
    game_metric: str,
    band: str,
    estimate: float,
    ci_low: float,
    ci_high: float,
    n_players: float,
    n_turns: float,
    level: str,
    converged: bool,
    notes: str,
    model_structure: str,
    elapsed_s: float,
    boot_ci_low: float,
    boot_ci_high: float,
    n_boot_estimable: float,
    reliability: float | None,
    secondary: bool,
) -> dict[str, Any]:
    """Assemble one CSV row in the exact required column order."""
    return {
        "combine_metric": metric,
        "game_metric": game_metric,
        "band": band,
        "estimate": estimate,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "n_players": n_players,
        "n_turns": n_turns,
        "level": level,
        "converged": converged,
        "notes": notes,
        "model_structure": model_structure,
        "elapsed_s": elapsed_s,
        "boot_ci_low": boot_ci_low,
        "boot_ci_high": boot_ci_high,
        "n_boot_estimable": n_boot_estimable,
        "reliability_combine": np.nan if reliability is None else reliability,
        "estimate_disattenuated": np.nan,
        "ci_low_disattenuated": np.nan,
        "ci_high_disattenuated": np.nan,
        "secondary": secondary,
    }


def disattenuated_row(row: dict[str, Any]) -> dict[str, Any]:
    """Second row per cell: estimate / sqrt(rel_C), marked secondary."""
    out = dict(row)
    out["secondary"] = True
    rel = row.get("reliability_combine")
    if rel is None or not finite(rel) or float(rel) <= 0:
        reason = ("reliability_combine NA" if rel is None or not finite(rel)
                  else f"reliability_combine={float(rel):.6f} <= 0")
        out["estimate_disattenuated"] = np.nan
        out["ci_low_disattenuated"] = np.nan
        out["ci_high_disattenuated"] = np.nan
        out["notes"] = (
            f"secondary (disattenuated by sqrt(rel_C)): not computed, {reason}"
        )
        return out
    s = float(np.sqrt(rel))
    out["estimate_disattenuated"] = float(row["estimate"]) / s
    out["ci_low_disattenuated"] = float(row["ci_low"]) / s
    out["ci_high_disattenuated"] = float(row["ci_high"]) / s
    out["notes"] = (
        f"secondary (disattenuated by sqrt(rel_C)): sqrt({float(rel):.6f})="
        f"{s:.6f}; estimate, ci_low, ci_high divided by sqrt(rel_C); "
        + str(row["notes"])
    )
    return out


# --------------------------------------------------------------------- outputs
def write_csv(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Write results/mixed_models.csv deterministically."""
    df = pd.DataFrame(rows)
    c_rank = {m: i for i, m in enumerate(("C1", "C2", "C3", "C4_top_speed"))}
    g_rank = {"G1": 0, "G5": 1, "G2": 2}
    b_rank = {"A": 0, "B": 1, "C": 2, "D": 3, "all": 4, "G5": 5}
    df["_c"] = df["combine_metric"].map(c_rank).fillna(9)
    df["_g"] = df["game_metric"].map(g_rank).fillna(9)
    df["_b"] = df["band"].map(b_rank).fillna(9)
    df["_s"] = df["secondary"].map({False: 0, True: 1})
    df = df.sort_values(["_c", "_g", "_b", "_s"]).drop(
        columns=["_c", "_g", "_b", "_s"]).reset_index(drop=True)
    df = df[COLS]
    for col in ("n_players", "n_turns", "n_boot_estimable"):
        df[col] = df[col].astype("Float64").round(0).astype("Int64")
    df.to_csv(OUT_CSV, index=False, na_rep="", float_format="%.6f")
    say(f"\nWrote {OUT_CSV} ({len(df)} rows)")
    return df


def fmt(x: Any, digits: int = 3) -> str:
    """Format a number or NA."""
    return "NA" if not finite(x) else f"{float(x):.{digits}f}"


def write_readout(df: pd.DataFrame, rel: dict[str, float]) -> None:
    """Write results/step4_readout.md from the CSV only."""
    lines = [
        "# Step 4 — mixed models (SPEC_STEP4.md Part B)",
        "",
        "Numbers below are read back from `results/mixed_models.csv` only.",
        "`estimate` is the per-SD Combine-metric slope on the reported scale "
        "(log-apex-retention for G1/G5; g2 units for G2). CIs are 95%.",
        "",
        "## Band slopes (primary rows)",
        "",
        "| combine_metric | game_metric | band | estimate | 95% CI | "
        "n_players | n_turns | structure | converged |",
        "|---|---|---|---:|---|---:|---:|---|---|",
    ]
    prim = df[~df["secondary"].astype(bool)]
    for _, r in prim.iterrows():
        ci = f"[{fmt(r['ci_low'])}, {fmt(r['ci_high'])}]"
        lines.append(
            f"| {r['combine_metric']} | {r['game_metric']} | {r['band']} | "
            f"{fmt(r['estimate'])} | {ci} | {fmt(r['n_players'],0)} | "
            f"{fmt(r['n_turns'],0)} | {r['model_structure'] or 'NA'} | "
            f"{bool(r['converged'])} |"
        )

    lines += ["", "## Convergence / simplification record", ""]
    for _, r in prim.iterrows():
        if r["game_metric"] == "G2":
            continue
        lines.append(
            f"- {r['combine_metric']} {r['game_metric']} {r['band']}: "
            f"structure `{r['model_structure'] or 'NA'}`, "
            f"elapsed {fmt(r['elapsed_s'],1)} s; "
            f"bootstrap {fmt(r['n_boot_estimable'],0)} estimable."
        )

    lines += ["", "## Player-level (G2) cells", ""]
    for _, r in prim[prim["game_metric"] == "G2"].iterrows():
        lines.append(
            f"- {r['combine_metric']} band {r['band']}: estimate "
            f"{fmt(r['estimate'])} [{fmt(r['ci_low'])}, {fmt(r['ci_high'])}]; "
            f"N={fmt(r['n_players'],0)} players, {fmt(r['n_turns'],0)} turns."
        )

    lines += [
        "",
        "## What is and is not detectable",
        "",
        "Every cell above reports its interval and its N; the models were run "
        "without a significance filter and a null is reported as a null. "
        "Detection is limited by the number of matched players carrying each "
        "Combine metric (the `n_players` column, which is far smaller than "
        "`n_turns`), not by the number of turns. Band A (30-60 degrees) game "
        "retention is the noisiest outcome. Where a cell is NA, the reason is "
        "in the `notes` column of `results/mixed_models.csv`.",
        "",
        "C2 is degenerate (its nine cells are NA with the reason recorded) and "
        "no model was fit for it.",
        "",
        "Disattenuated rows are secondary and divide the slope and CI by "
        "sqrt(rel_C); where rel_C <= 0 or NA, the disattenuated fields are NA "
        "with the reason in `notes`.",
        "",
    ]
    OUT_READOUT.write_text("\n".join(lines), encoding="utf-8")
    say(f"Wrote {OUT_READOUT}")


# ------------------------------------------------------------------------ main
def main() -> None:
    """Run Part B end to end."""
    t_start = time.time()
    say("Step 4 mixed models — SPEC_STEP4.md Part B")
    say(f"seed {SEED}; per-fit cap {CAP_SECONDS:.0f}s; bootstrap "
        f"{BOOT_MODELS} player resamples; per-model bootstrap budget "
        f"{BOOT_BUDGET_SECONDS:.0f}s; {N_WORKERS} concurrent fits; bootstrap "
        f"refits use method=powell (structure and z-scores unchanged)")
    say(f"generated {time.strftime('%Y-%m-%d %H:%M:%S')} (Europe/Dublin)")

    game, combine, match, gm, rel_df, top = load_inputs()
    metrics = combine_metric_values(combine, match, top)
    rel = reliability_lookup(rel_df)
    say("Combine reliability used: "
        + ", ".join(f"{k}={v:.6f}" for k, v in sorted(rel.items())))

    g = prepare_game(game, match)
    pos_note = (f"{int((g['pos'].isna()).sum())} of {len(g):,} valid turn rows "
                f"from {int(g.loc[g['pos'].isna(), 'player_id'].nunique())} "
                f"DB-ambiguous players")

    rows: list[dict[str, Any]] = []

    # C2: nine NA cells, no fit.
    for gmtr, bands in (("G1", list(BANDS)), ("G5", ["all"]),
                        ("G2", list(BANDS))):
        for b in bands:
            rows.append(base_row(
                "C2", gmtr, b, np.nan, np.nan, np.nan, np.nan, np.nan,
                "turn" if gmtr in ("G1", "G5") else "player", False,
                C2_NOTE + f"; pos-missing rows dropped: {pos_note}",
                "", np.nan, np.nan, np.nan, 0, np.nan, secondary=False))

    for metric in TURN_METRICS:
        info = metrics[metric]
        say(f"\n=== {metric}: matched N={info['n_matched']} "
            f"(Combine {info['n_combine_players']} players, "
            f"{info['n_combine_turns']} turns)")
        rows += fit_turn_cells(g, metric, "G1", info, rel, pos_note,
                               info["n_combine_turns"])
        rows += fit_turn_cells(g, metric, "G5", info, rel, pos_note,
                               info["n_combine_turns"])
        for b in BANDS:
            rows += fit_g2_cell(metric, b, info["z"], gm, rel, pos_note)

    df = write_csv(rows)
    write_readout(df, rel)

    n_na = int(df["estimate"].isna().sum())
    say(f"\nRows: {len(df)} total; {n_na} with NA estimate; "
        f"{int(df['secondary'].astype(bool).sum())} secondary rows")
    say(f"Runtime: {time.time() - t_start:.1f}s")
    say("DONE")
    _LOG_FH.close()


if __name__ == "__main__":
    main()
