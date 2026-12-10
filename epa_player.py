"""Per-player EPA on pass plays: a band effect with a player baseline.

The pooled table in ``epa_bands.py`` prices a defensive back's sharpest turn on
a play against a no-turn baseline, pooling every back. This module asks the same
question with each player allowed his own baseline:

* A. player fixed effects with two-way (play and player) cluster-robust
  inference, plus a player-cluster bootstrap;
* B. a two-stage per-player contrast followed by a DerSimonian-Laird
  random-effects meta-analysis;
* C. a variance partition, split-half reliabilities and empirical-Bayes
  shrinkage of the per-player means.

No causal claim is made anywhere. A turn exists because a route broke, so
turning is endogenous to the play; the estimator reports an association. EPA is
a play-level outcome, identical on every defensive back's row for the play, so
the play cluster and the play variance component carry that dependence.

The turn table is resolved from ``--turns``, else ``BDB27_TURNS``, else the full
game run, else the committed fallbacks. Provenance is computed, never asserted:
a table with fewer than 50,000 rows or valid game turns is ``SAMPLE`` and every
artefact is labelled ``SAMPLE - not for publication``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from turns import (BAND_LABELS, MissingInput, band_of, load_table, valid_turns)

NO_TURN = "none"
BANDS = (NO_TURN, *BAND_LABELS)
PROJECT_BANDS = (NO_TURN, "30-60", "60-90", "90-120", "120-150", "150-180", ">180")
PROJECT_MAP = {"none": "none", "30-45": "30-60", "45-60": "30-60",
               "60-90": "60-90", "90-120": "90-120", "120-150": "120-150",
               "150-180": "150-180", ">180": ">180"}
PASS_RESULTS = ("C", "I", "IN", "S")
REQUIRED_PLAYER_COLS = ("game_id", "play_id", "nfl_id", "team_abbr",
                        "pass_result", "expected_points_added",
                        "play_nullified_by_penalty")
SEED = 20261210
FULL_TURNS = Path("/mnt/project_data/conor_downloads/bdb27_interim/"
                  "full_run_20261111/bdb27_full_db_turns.parquet")
TURN_FALLBACKS = (Path("figures/turns.parquet"),
                  Path("outputs/turns/turns.parquet"))
SAMPLE_LABEL = "SAMPLE - not for publication"


class ProvenanceError(RuntimeError):
    """A required file is missing or unreadable."""


# --------------------------------------------------------------- turn table
def resolve_turns_path(explicit: str | None = None) -> Path:
    """Resolve the turn table: --turns, BDB27_TURNS, full run, fallbacks."""
    chosen = explicit if explicit is not None else os.environ.get("BDB27_TURNS")
    if chosen:
        path = Path(chosen)
        if path.exists():
            return path
        raise ProvenanceError(
            "turn table not found: tried\n    " + str(path)
            + "\n  pass an existing file to --turns or set BDB27_TURNS")
    tried = []
    for path in (FULL_TURNS, *TURN_FALLBACKS):
        tried.append(path)
        if path.exists():
            return path
    raise ProvenanceError(
        "cannot find a turn table: tried\n    "
        + "\n    ".join(str(p) for p in tried)
        + "\n  pass --turns, set BDB27_TURNS, or build figures/turns.parquet")


def read_turns(path: Path) -> pd.DataFrame:
    """Read the resolved turn table; name the path if it cannot be read."""
    try:
        return pd.read_parquet(path)
    except Exception as exc:  # unreadable or wrong format
        raise ProvenanceError(f"cannot read turn table {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def provenance_of(turns: pd.DataFrame) -> str:
    """FULL only when the table is large enough to be the full game run."""
    valid = len(valid_turns(turns, "game"))
    return "FULL" if len(turns) >= 50000 and valid >= 50000 else "SAMPLE"


def provenance_banner(path: Path, turns: pd.DataFrame) -> dict:
    """Print the provenance line before anything else and return its fields."""
    game = valid_turns(turns, "game")
    info = {
        "turns_path": str(path),
        "sha256": sha256_file(path),
        "rows": int(len(turns)),
        "valid_rows": int(len(game)),
        "players": int(game["nfl_id"].nunique()) if len(game) else 0,
        "provenance": provenance_of(turns),
    }
    print(f"turn table: {info['turns_path']}")
    print(f"  rows {info['rows']:,}  valid game turns {info['valid_rows']:,}  "
          f"players {info['players']:,}  sha256 {info['sha256']}")
    print(f"  provenance: {info['provenance']}")
    if info["provenance"] == "SAMPLE":
        print(f"  {SAMPLE_LABEL}")
    return info


# ------------------------------------------------------------- player plays
def _columns_of(path: Path) -> list[str]:
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq
        return [field.name for field in pq.read_schema(path)]
    return list(pd.read_csv(path, nrows=0).columns)


def load_player_play(data_dir: Path | str, cohort) -> pd.DataFrame:
    """Read player_play with only the required columns, filtered to the cohort.

    Raises ``MissingInput`` naming the file and the missing columns when a
    required column is absent, and every path tried when no file exists.
    """
    data_dir = Path(data_dir)
    tried = [data_dir / "player_play.parquet", data_dir / "player_play.csv"]
    for path in tried:
        if not path.exists():
            continue
        have = _columns_of(path)
        missing = [col for col in REQUIRED_PLAYER_COLS if col not in have]
        if missing:
            raise MissingInput(
                f"{path} is missing required column(s) {missing}; "
                f"found {sorted(have)}")
        return load_table("player_play", data_dir,
                          columns=list(REQUIRED_PLAYER_COLS),
                          keep=("nfl_id", set(cohort)))
    raise MissingInput(
        "cannot find player_play: tried\n    "
        + "\n    ".join(str(p) for p in tried)
        + f"\n  put player_play.parquet (or .csv) in {data_dir}/ "
        "or set BDB27_DATA to the folder that holds it")


# --------------------------------------------------------------------- panel
def build_panel(turns: pd.DataFrame, play: pd.DataFrame) -> pd.DataFrame:
    """Assemble the pass-play panel, extending ``epa_bands.build_panel``.

    Cohort and games come from valid game turns. The sharpest turn per
    (game, play, player) is left-joined onto the player's rows; a missing turn
    is ``none``. Only pass plays survive, and plays nullified by a penalty are
    dropped. The panel key must be unique by construction.
    """
    game = valid_turns(turns, "game")
    cohort = set(game["nfl_id"].unique())
    games = set(game["game_id"].unique())

    sharpest = (game.groupby(["game_id", "play_id", "nfl_id"])["abs_turn_angle"]
                .max().rename("max_abs_turn_angle").reset_index())
    pp = play[play["nfl_id"].isin(cohort) & play["game_id"].isin(games)].copy()
    panel = pp.merge(sharpest, on=["game_id", "play_id", "nfl_id"], how="left")

    band = band_of(panel["max_abs_turn_angle"])
    panel["band"] = band.fillna(NO_TURN)
    panel["band_project"] = panel["band"].map(PROJECT_MAP)
    panel["epa"] = pd.to_numeric(panel["expected_points_added"],
                                 errors="coerce")

    pr = panel["pass_result"].astype("object")
    pen = panel["play_nullified_by_penalty"].astype(str).str.upper().eq("Y")
    panel = panel[pr.isin(PASS_RESULTS) & ~pen].copy()

    dup = int(panel.duplicated(["game_id", "play_id", "nfl_id"]).sum())
    if dup:
        raise AssertionError(
            f"panel key (game_id, play_id, nfl_id) is not unique: "
            f"{dup} duplicated row(s) out of {len(panel):,}")
    return panel.reset_index(drop=True)


def band_column(spec: str) -> tuple[str, tuple[str, ...]]:
    """Column name and non-reference band labels for a specification."""
    if spec == "7band":
        return "band", tuple(BAND_LABELS)
    if spec == "project":
        return "band_project", tuple(PROJECT_BANDS[1:])
    raise ValueError(f"unknown band specification: {spec!r}")


def _design(df: pd.DataFrame, spec: str, player_fe: bool,
            player_col: str = "nfl_id"):
    """Intercept, band dummies (reference ``none``), optional player dummies."""
    col, bands = band_column(spec)
    columns = [np.ones(len(df))]
    names = ["intercept"]
    values = df[col].to_numpy()
    for band in bands:
        columns.append((values == band).astype(float))
        names.append(band)
    if player_fe:
        dummies = pd.get_dummies(df[player_col], prefix="player",
                                 drop_first=True, dtype=float)
        columns.extend(dummies.to_numpy().T)
        names.extend(dummies.columns)
    X = np.column_stack(columns)
    return X, names, list(bands)


def _cluster_cov(X: np.ndarray, resid: np.ndarray, codes: np.ndarray,
                 n_params: int) -> np.ndarray:
    """One-way cluster covariance with the finite-sample factor."""
    n_rows = X.shape[0]
    groups = int(codes.max()) + 1 if len(codes) else 0
    if groups < 2 or n_rows <= n_params:
        return np.full((n_params, n_params), np.nan)
    scored = X * resid[:, None]
    sums = np.empty((groups, X.shape[1]))
    for j in range(X.shape[1]):
        sums[:, j] = np.bincount(codes, weights=scored[:, j], minlength=groups)
    meat = sums.T @ sums
    bread = np.linalg.pinv(X.T @ X)
    factor = (groups / (groups - 1.0)) * ((n_rows - 1.0) / (n_rows - n_params))
    return factor * (bread @ meat @ bread)


def project_psd(V: np.ndarray):
    """Clip negative eigenvalues at zero; deterministic and idempotent."""
    vals, vecs = np.linalg.eigh(V)
    before = float(vals.min()) if len(vals) else float("nan")
    scale = float(np.abs(vals).max()) if len(vals) else 0.0
    clipped = int((vals < -1e-12 * max(scale, 1e-300)).sum())
    vals = np.clip(vals, 0.0, None)
    out = (vecs * vals) @ vecs.T
    out = 0.5 * (out + out.T)
    after = float(np.linalg.eigvalsh(out).min()) if len(vals) else float("nan")
    return out, before, after, clipped


def fit_band_model(df: pd.DataFrame, spec: str = "7band",
                   player_fe: bool = True, player_col: str = "nfl_id",
                   compute_se: bool = True) -> dict:
    """OLS with band dummies (reference ``none``) and optional player FE.

    Returns point estimates and, when ``compute_se``, naive, play-cluster,
    player-cluster and two-way cluster standard errors. The two-way covariance
    is play + player - intersection, each with its own finite-sample factor.
    """
    data = df[df["epa"].notna()]
    X, names, bands = _design(data, spec, player_fe, player_col)
    y = data["epa"].to_numpy(float)
    n_rows, n_params = X.shape
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    out = {"spec": spec, "player_fe": player_fe, "names": names,
           "bands": bands, "beta": dict(zip(names, beta)),
           "n_obs": int(n_rows), "n_params": int(n_params)}
    if not compute_se:
        out["resid"] = resid
        return out

    play_key = (data["game_id"].astype(str) + "_"
                + data["play_id"].astype(str))
    play_codes = pd.factorize(play_key)[0]
    player_codes = pd.factorize(data[player_col])[0]
    dof = n_rows - n_params
    naive_cov = (float(resid @ resid) / dof) * np.linalg.pinv(X.T @ X)
    v_play = _cluster_cov(X, resid, play_codes, n_params)
    v_player = _cluster_cov(X, resid, player_codes, n_params)
    v_inter = _cluster_cov(X, resid, np.arange(n_rows), n_params)
    v_two, before, after, clipped = project_psd(v_play + v_player - v_inter)

    idx = [names.index(band) for band in bands]
    se = lambda cov: np.sqrt(np.clip(np.diag(cov)[idx], 0.0, None))
    se_naive, se_play = se(naive_cov), se(v_play)
    se_player, se_two = se(v_player), se(v_two)
    note = []
    if clipped:
        note.append(f"two-way covariance clipped {clipped} negative "
                    f"eigenvalue(s); min eigenvalue {before:.3e} -> {after:.3e}")
        moved = np.abs(se_two - np.sqrt(np.clip(np.diag(v_play)[idx], 0, None)))
        if len(moved) and np.any(moved > 1e-9) and (moved / np.where(se_play > 1e-9, se_play, 1.0)).max() > 0.05:
            note.append("clipping moved an SE by more than 5%; "
                        "se_play_only and se_player_only are reported as fallbacks")
    out.update({
        "se_naive": dict(zip(bands, se_naive)),
        "se_cluster_play": dict(zip(bands, se_play)),
        "se_cluster_player": dict(zip(bands, se_player)),
        "se_two_way": dict(zip(bands, se_two)),
        "vcov_note": "; ".join(note) if note else "no clipping needed",
        "min_eig_before": before, "min_eig_after": after,
        "n_clipped": clipped, "resid": resid,
    })
    return out


def bootstrap_band_coefs(df: pd.DataFrame, spec: str = "7band",
                         reps: int = 2000, seed: int = SEED,
                         max_seconds: float = 900.0) -> dict:
    """Player-cluster bootstrap of the player-FE band coefficients.

    Each resample draws players with replacement and gives every draw a fresh
    id so duplicated players stay distinct clusters. Failed refits are skipped.
    """
    data = df[df["epa"].notna()].reset_index(drop=True)
    col, bands = band_column(spec)
    players = np.sort(data["nfl_id"].unique())
    positions = [np.flatnonzero(data["nfl_id"].to_numpy() == p) for p in players]
    draws = {band: [] for band in bands}
    finite = 0
    started = time.monotonic()
    done = 0
    for rep in range(reps):
        if time.monotonic() - started > max_seconds:
            break
        rng = np.random.default_rng(seed + rep)
        pick = rng.integers(0, len(players), len(players))
        pos = np.concatenate([positions[i] for i in pick])
        sample = data.iloc[pos].copy()
        sample["_boot_player"] = np.repeat(np.arange(len(pick)),
                                           [len(positions[i]) for i in pick])
        try:
            fit = fit_band_model(sample, spec, player_fe=True,
                                 player_col="_boot_player", compute_se=False)
        except Exception:
            continue
        finite += 1
        done = rep + 1
        for band in bands:
            draws[band].append(fit["beta"][band])
    out = {"reps_requested": int(reps), "reps_done": int(done),
           "n_boot_finite": int(finite), "by_band": {}}
    for band in bands:
        vals = np.asarray(draws[band], float)
        vals = vals[np.isfinite(vals)]
        if len(vals):
            out["by_band"][band] = {
                "boot_ci_low": float(np.percentile(vals, 2.5)),
                "boot_ci_high": float(np.percentile(vals, 97.5)),
                "n": int(len(vals))}
        else:
            out["by_band"][band] = {"boot_ci_low": np.nan,
                                    "boot_ci_high": np.nan, "n": 0}
    return out


# ------------------------------------------------------- B: per-player stage
def _cell_variance(player, cell, counts, variances, pooled, cohort_median):
    """Within-player variance for one cell, choosing the spec's source.

    Use the cell's own ``s_c**2`` when it has at least two rows
    (``var_source='cell'``); otherwise the player's pooled within-player
    variance over his cells with at least two rows (``var_source=
    'player_pooled'``); otherwise the cohort median (``var_source='cohort'``).
    Returns ``(s2, var_source, n)``.
    """
    n = int(counts.get((player, cell), 0))
    if n >= 2:
        return float(variances.get((player, cell), np.nan)), "cell", n
    if player in pooled.index and np.isfinite(pooled.loc[player]):
        return float(pooled.loc[player]), "player_pooled", n
    return cohort_median, "cohort", n


def player_contrasts(df: pd.DataFrame, spec: str = "7band") -> pd.DataFrame:
    """Per player x band counts, cell means, contrast and within-player variance.

    Each cell picks its own variance source (spec section 5.B): the cell's own
    variance when it has >= 2 rows (``cell``), else the player's pooled
    within-player variance over his cells with >= 2 rows (``player_pooled``),
    else the cohort median (``cohort``). The flag is recorded per cell. The
    contrast SE is ``sqrt(s_band**2/n_band + s_none**2/n_none)``. Players
    missing either cell are excluded from that band and counted.
    """
    col, bands = band_column(spec)
    data = df[df["epa"].notna()]
    cells = (data.groupby(["nfl_id", col])["epa"]
             .agg(count="count", mean="mean", var="var"))
    counts = cells["count"].to_dict()
    variances = cells["var"].to_dict()
    means = cells["mean"].to_dict()
    cells["dfree"] = cells["count"] - 1
    cells["ss"] = cells["dfree"] * cells["var"]
    qualifying = cells[cells["count"] >= 2]
    by_player = qualifying.groupby(level=0).agg(ss=("ss", "sum"),
                                                dfree=("dfree", "sum"))
    pooled = by_player["ss"] / by_player["dfree"]
    cohort_median = float(pooled.median()) if len(pooled) else float("nan")

    all_players = np.sort(data["nfl_id"].unique())
    rows = []
    for band in bands:
        for player in all_players:
            s2_b, source_b, n_b = _cell_variance(
                player, band, counts, variances, pooled, cohort_median)
            s2_0, source_0, n_0 = _cell_variance(
                player, NO_TURN, counts, variances, pooled, cohort_median)
            mean_b = float(means.get((player, band), np.nan))
            mean_0 = float(means.get((player, NO_TURN), np.nan))
            include = n_b > 0 and n_0 > 0
            d = mean_b - mean_0 if include else np.nan
            ok_var = (np.isfinite(s2_b) and np.isfinite(s2_0)
                      and s2_b >= 0 and s2_0 >= 0)
            se = (np.sqrt(s2_b / n_b + s2_0 / n_0)
                  if include and ok_var else np.nan)
            rows.append({
                "spec": spec, "band": band, "nfl_id": player,
                "n_band": n_b, "n_none": n_0,
                "mean_band": mean_b, "mean_none": mean_0,
                "d": d,
                "s2_band": s2_b, "var_source_band": source_b,
                "s2_none": s2_0, "var_source_none": source_0,
                "s2": s2_b, "var_source": source_b, "se": se,
                "weight": (1.0 / se ** 2 if np.isfinite(se) and se > 0
                           else np.nan),
                "included": bool(include and np.isfinite(se) and se > 0),
            })
    return pd.DataFrame(rows)


def dl_meta(d, se) -> dict:
    """DerSimonian-Laird random-effects and fixed-effect pooling.

    ``k < 2`` yields no pooled estimate and no tau-squared; the counts are
    returned so the caller can print a reason. Nothing raises.
    """
    from scipy.stats import chi2
    d = np.asarray(d, float)
    se = np.asarray(se, float)
    ok = np.isfinite(d) & np.isfinite(se) & (se > 0)
    d, se = d[ok], se[ok]
    k = int(len(d))
    out = {"k": k, "estimate": np.nan, "se": np.nan, "ci_low": np.nan,
           "ci_high": np.nan, "tau2": np.nan, "tau2_raw": np.nan,
           "tau2_truncated": False, "tau": np.nan, "I2": np.nan,
           "Q": np.nan, "df": max(k - 1, 0), "p_Q": np.nan, "notes": ""}
    if k == 0:
        out["notes"] = "k=0: no player has both a band cell and a none cell"
        return out
    w = 1.0 / se ** 2
    d_fe = float(np.sum(w * d) / np.sum(w))
    q = float(np.sum(w * (d - d_fe) ** 2))
    out["Q"] = q
    out["df"] = k - 1
    out["p_Q"] = float(chi2.sf(q, k - 1)) if k >= 2 else np.nan
    if k < 2:
        out["notes"] = "k=1: a single player; no pooled estimate or tau2"
        return out
    denom = float(np.sum(w) - np.sum(w ** 2) / np.sum(w))
    raw = (q - (k - 1)) / denom if denom > 0 else 0.0
    tau2 = max(0.0, raw)
    tau2_truncated = bool(raw < 0)
    pooled = float(np.sum(d / (se ** 2 + tau2)) / np.sum(1.0 / (se ** 2 + tau2)))
    pooled_se = float(np.sqrt(1.0 / np.sum(1.0 / (se ** 2 + tau2))))
    out.update({
        "estimate": pooled, "se": pooled_se,
        "ci_low": pooled - 1.96 * pooled_se,
        "ci_high": pooled + 1.96 * pooled_se,
        "tau2": tau2, "tau2_raw": raw, "tau2_truncated": tau2_truncated,
        "tau": float(np.sqrt(tau2)),
        "I2": max(0.0, (q - (k - 1)) / q) if q > 0 else 0.0,
        "fixed_estimate": d_fe,
        "fixed_se": float(np.sqrt(1.0 / np.sum(w))),
    })
    return out


def meta_analysis(df: pd.DataFrame, spec: str = "7band") -> pd.DataFrame:
    """DL random-effects and fixed-effect rows for every band of a spec."""
    contrasts = player_contrasts(df, spec)
    all_players = contrasts["nfl_id"].nunique()
    rows = []
    for band in band_column(spec)[1]:
        part = contrasts[contrasts["band"] == band]
        included = part[part["included"]]
        no_baseline = int(((part["n_band"] > 0)
                           & (part["n_none"] == 0)).sum())
        no_band = int((part["n_band"] == 0).sum())
        n_band_rows = int(part["n_band"].sum())
        res = dl_meta(included["d"], included["se"])
        base = {"spec": spec, "band": band,
                "k_players": res["k"],
                "n_player_plays": n_band_rows,
                "n_cohort_players": int(all_players),
                "n_excluded_no_baseline": no_baseline,
                "n_excluded_no_band": no_band,
                "notes": res["notes"]}
        rows.append({
            **base, "method": "DL_random",
            "estimate": res["estimate"], "se": res["se"],
            "ci_low": res["ci_low"], "ci_high": res["ci_high"],
            "tau2": res["tau2"], "tau2_raw": res["tau2_raw"],
            "tau2_truncated": res["tau2_truncated"], "tau": res["tau"],
            "I2": res["I2"], "Q": res["Q"], "df": res["df"],
            "p_Q": res["p_Q"],
        })
        fe = (res.get("fixed_estimate", np.nan),
              res.get("fixed_se", np.nan))
        rows.append({
            **base, "method": "fixed_effect",
            "estimate": fe[0], "se": fe[1],
            "ci_low": (fe[0] - 1.96 * fe[1]
                       if np.isfinite(fe[0]) and np.isfinite(fe[1])
                       else np.nan),
            "ci_high": (fe[0] + 1.96 * fe[1]
                        if np.isfinite(fe[0]) and np.isfinite(fe[1])
                        else np.nan),
            "tau2": np.nan, "tau2_raw": np.nan,
            "tau2_truncated": False, "tau": np.nan, "I2": np.nan,
            "Q": res["Q"], "df": res["df"], "p_Q": res["p_Q"],
        })
    return pd.DataFrame(rows)


# ------------------------------------------------- C: variance and reliability
def variance_partition(frame: pd.DataFrame, value_col: str = "epa") -> dict:
    """Total, between-player, within-player and play variance of a value."""
    data = frame[np.isfinite(frame[value_col])]
    if data.empty:
        return {key: np.nan for key in (
            "total_sd", "between_player_sd", "within_player_sd_median",
            "within_player_sd_pooled", "sigma2_play",
            "sigma2_player_play", "play_share", "other_share")}
    values = data[value_col].to_numpy(float)
    players = data.groupby("nfl_id")[value_col]
    player_means = players.mean()
    player_sd = players.std(ddof=1)
    player_n = players.count()
    within = player_sd.notna()
    pooled_num = float((player_n[within] - 1.0) @ player_sd[within] ** 2)
    pooled_den = float((player_n[within] - 1.0).sum())

    plays = data.groupby(["game_id", "play_id"])[value_col]
    play_means, play_n, play_var = plays.mean(), plays.count(), plays.std(ddof=1)
    grand = float(values.mean())
    groups = len(play_n)
    n_rows = len(data)
    sigma2_play = sigma2_row = np.nan
    if groups >= 2 and n_rows > groups:
        msb = float((play_n * (play_means - grand) ** 2).sum() / (groups - 1))
        msw = float(((play_n - 1.0) * play_var.fillna(0.0)).sum()
                    / (n_rows - groups))
        harmonic = float(groups / (1.0 / play_n).sum())
        sigma2_play = max(0.0, (msb - msw) / harmonic)
        sigma2_row = msw
    denom = sigma2_play + sigma2_row
    share = sigma2_play / denom if np.isfinite(denom) and denom > 0 else np.nan
    return {
        "total_sd": float(values.std(ddof=1)),
        "between_player_sd": float(player_means.std(ddof=1)),
        "within_player_sd_median": float(player_sd.median()),
        "within_player_sd_pooled": (float(np.sqrt(pooled_num / pooled_den))
                                    if pooled_den > 0 else np.nan),
        "sigma2_play": sigma2_play,
        "sigma2_player_play": sigma2_row,
        "play_share": share,
        "other_share": (1.0 - share if np.isfinite(share) else np.nan),
    }


def _half_sizes(n: int, rng) -> tuple[int, int]:
    """Split n rows in half, giving an odd extra row to a random half."""
    first = n // 2
    if n % 2 == 1 and rng.random() < 0.5:
        first += 1
    return first, n - first


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return np.nan
    x, y = x[ok], y[ok]
    if x.std() == 0 or y.std() == 0:
        return np.nan
    return float(np.corrcoef(x, y)[0, 1])


def split_half_epa(frame: pd.DataFrame, min_plays: int = 6,
                   repeats: int = 200, seed: int = SEED) -> dict:
    """Split-half reliability of the per-player mean EPA (players >= min)."""
    data = frame[np.isfinite(frame["epa"])]
    counts = data.groupby("nfl_id").size()
    players = np.sort(counts[counts >= min_plays].index.to_numpy())
    positions = [np.flatnonzero(data["nfl_id"].to_numpy() == p) for p in players]
    full_means = np.array([data["epa"].to_numpy()[pos].mean() for pos in positions])
    sd_obs = float(full_means.std(ddof=1)) if len(full_means) > 1 else np.nan
    rs, sbs = [], []
    for rep in range(repeats):
        rng = np.random.default_rng(seed + rep)
        first, second = [], []
        for pos in positions:
            order = rng.permutation(pos)
            n1, _ = _half_sizes(len(order), rng)
            first.append(data["epa"].to_numpy()[order[:n1]].mean())
            second.append(data["epa"].to_numpy()[order[n1:]].mean())
        r = _pearson(np.asarray(first), np.asarray(second))
        rs.append(r)
        sbs.append(2.0 * r / (1.0 + r) if np.isfinite(r) and r > -1 else np.nan)
    rs, sbs = np.asarray(rs, float), np.asarray(sbs, float)
    finite = np.isfinite(rs)
    mean_sb = float(np.nanmean(sbs)) if finite.any() else np.nan
    return {
        "metric": "mean_epa", "r_half_mean": float(np.nanmean(rs)),
        "sb_mean": mean_sb,
        "r_half_sd": float(np.nanstd(rs, ddof=1)),
        "sb_sd": float(np.nanstd(sbs, ddof=1)),
        "r_min": float(np.nanmin(rs)), "r_max": float(np.nanmax(rs)),
        "n_players": int(len(players)), "n_repeats": int(repeats),
        "n_finite": int(finite.sum()),
        "implied_true_sd": (sd_obs * np.sqrt(mean_sb)
                            if np.isfinite(mean_sb) and mean_sb >= 0 else np.nan),
        "implied_error_sd": (sd_obs * np.sqrt(1.0 - mean_sb)
                             if np.isfinite(mean_sb) and 0 <= mean_sb <= 1
                             else np.nan),
        "notes": f"seed={seed}; players with >= {min_plays} player-plays",
    }


def contrast_split_half(frame: pd.DataFrame, band: str, band_col: str = "band",
                        repeats: int = 200, seed: int = SEED) -> dict:
    """Split-half reliability of one per-player band contrast.

    Band rows and none rows are split independently; a player enters only when
    both halves of both cells carry at least two rows. Too few such players is
    a reported result, not a failure.
    """
    data = frame[np.isfinite(frame["epa"])]
    value = data["epa"].to_numpy(float)
    band_pos = data[data[band_col] == band].groupby("nfl_id").indices
    none_pos = data[data[band_col] == NO_TURN].groupby("nfl_id").indices
    common = sorted(set(band_pos) & set(none_pos))
    eligible = [p for p in common
                if len(band_pos[p]) >= 4 and len(none_pos[p]) >= 4]
    metric = "contrast_" + band.replace(">", "").replace("-", "_").strip("_")
    rs, sbs = [], []
    for rep in range(repeats):
        rng = np.random.default_rng(seed + rep)
        d1, d2 = [], []
        for p in eligible:
            bp, np_ = rng.permutation(band_pos[p]), rng.permutation(none_pos[p])
            b1, b2 = _half_sizes(len(bp), rng)
            n1, n2 = _half_sizes(len(np_), rng)
            d1.append(value[bp[:b1]].mean() - value[np_[:n1]].mean())
            d2.append(value[bp[b1:]].mean() - value[np_[n1:]].mean())
        r = _pearson(np.asarray(d1), np.asarray(d2))
        rs.append(r)
        sbs.append(2.0 * r / (1.0 + r) if np.isfinite(r) and r > -1 else np.nan)
    rs, sbs = np.asarray(rs, float), np.asarray(sbs, float)
    finite = np.isfinite(rs)
    return {
        "metric": metric, "r_half_mean": float(np.nanmean(rs)),
        "sb_mean": float(np.nanmean(sbs)),
        "r_half_sd": float(np.nanstd(rs, ddof=1)),
        "sb_sd": float(np.nanstd(sbs, ddof=1)),
        "r_min": float(np.nanmin(rs)), "r_max": float(np.nanmax(rs)),
        "n_players": int(len(eligible)), "n_repeats": int(repeats),
        "n_finite": int(finite.sum()),
        "implied_true_sd": np.nan, "implied_error_sd": np.nan,
        "notes": f"seed={seed}; players with >=2 rows in both cells in both halves",
    }


def reliability_table(frame: pd.DataFrame, repeats: int = 200,
                      seed: int = SEED) -> pd.DataFrame:
    """Mean-EPA reliability plus every band contrast (7-band and 30-60)."""
    rows = [split_half_epa(frame, repeats=repeats, seed=seed)]
    for band in BAND_LABELS:
        rows.append(contrast_split_half(frame, band, "band", repeats, seed))
    rows.append(contrast_split_half(frame, "30-60", "band_project",
                                    repeats, seed))
    return pd.DataFrame(rows)


def tau2_lookup(meta: pd.DataFrame) -> dict:
    """(spec, band) -> tau-squared from the DL random-effects rows."""
    part = meta[meta["method"] == "DL_random"]
    return {(row.spec, row.band): row.tau2 for row in part.itertuples()}


def shrinkage_table(frame: pd.DataFrame, meta: pd.DataFrame,
                    spec: str) -> pd.DataFrame:
    """Empirical-Bayes shrinkage of per-player band means and contrasts."""
    contrasts = player_contrasts(frame, spec)
    taus = tau2_lookup(meta)
    rows = []
    for band in band_column(spec)[1]:
        part = contrasts[contrasts["band"] == band]
        tau2 = taus.get((spec, band), np.nan)
        has_band = part["n_band"] > 0
        cohort_mean = float(part.loc[has_band, "mean_band"].mean())
        cohort_d = float(part.loc[part["included"], "d"].mean())
        for row in part.itertuples():
            lam = lam_d = shr = shr_d = se_mean = se_shr_d = np.nan
            note = ""
            if row.n_band > 0 and np.isfinite(row.s2):
                se_mean = float(np.sqrt(row.s2 / row.n_band))
                denom = tau2 + se_mean ** 2
                if np.isfinite(denom) and denom > 0:
                    lam = float(tau2 / denom)
                elif np.isfinite(tau2):
                    lam = 1.0
                    note = "lambda denominator 0; set to 1"
                if np.isfinite(lam):
                    shr = cohort_mean + lam * (row.mean_band - cohort_mean)
            if row.included and np.isfinite(row.se) and row.se > 0:
                denom = tau2 + row.se ** 2
                if np.isfinite(denom) and denom > 0:
                    lam_d = float(tau2 / denom)
                elif np.isfinite(tau2):
                    lam_d = 1.0
                if np.isfinite(lam_d):
                    shr_d = cohort_d + lam_d * (row.d - cohort_d)
                    se_shr_d = float(np.sqrt(lam_d) * row.se)
            rows.append({
                "spec": spec, "band": band, "nfl_id": row.nfl_id,
                "n": row.n_band, "n_none": row.n_none,
                "mean_band": row.mean_band, "mean_none": row.mean_none,
                "raw_mean": row.mean_band, "se": se_mean,
                "d": row.d, "s2": row.s2, "var_source": row.var_source,
                "s2_band": row.s2_band,
                "var_source_band": row.var_source_band,
                "s2_none": row.s2_none,
                "var_source_none": row.var_source_none,
                "weight": row.weight, "tau2": tau2,
                "lambda": lam, "shrunken": shr,
                "cohort_mean": cohort_mean,
                "d_se": row.se, "lambda_d": lam_d, "shrunken_d": shr_d,
                "se_shrunken_d": se_shr_d, "cohort_mean_d": cohort_d,
                "note": note,
            })
    return pd.DataFrame(rows).sort_values(
        ["spec", "band", "nfl_id"], kind="stable").reset_index(drop=True)


def variance_components_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Raw and player-FE-residual variance partitions, one row per component."""
    components = ("total_sd", "between_player_sd",
                  "within_player_sd_median", "within_player_sd_pooled",
                  "sigma2_play", "sigma2_player_play", "play_share",
                  "other_share")
    raw = variance_partition(frame, "epa")
    data = frame[np.isfinite(frame["epa"])].copy()
    fit = fit_band_model(data, "7band", player_fe=True, compute_se=False)
    data["player_fe_resid"] = fit["resid"]
    resid = variance_partition(data, "player_fe_resid")
    rows = [{"scope": "raw", "component": key, "value": raw[key]}
            for key in components]
    rows += [{"scope": "player_fe_resid", "component": key, "value": resid[key]}
             for key in components]
    return pd.DataFrame(rows)


def count_stats(frame: pd.DataFrame, mask: pd.Series) -> dict:
    """Player-plays, plays, players and player-play quantiles for a subset."""
    part = frame[mask]
    per_player = part.groupby("nfl_id").size()
    return {
        "player_plays": int(len(part)),
        "plays": int(part[["game_id", "play_id"]].drop_duplicates().shape[0]),
        "players": int(part["nfl_id"].nunique()),
        "per_player_median": float(per_player.median()) if len(per_player) else np.nan,
        "per_player_p10": float(per_player.quantile(0.10)) if len(per_player) else np.nan,
        "per_player_p90": float(per_player.quantile(0.90)) if len(per_player) else np.nan,
        "per_player_min": int(per_player.min()) if len(per_player) else 0,
        "per_player_max": int(per_player.max()) if len(per_player) else 0,
        "players_ge_10": int((per_player >= 10).sum()),
        "players_ge_20": int((per_player >= 20).sum()),
        "players_ge_75": int((per_player >= 75).sum()),
    }


def panel_summary_table(frame: pd.DataFrame, provenance: dict,
                        seed: int = SEED) -> pd.DataFrame:
    """Every panel metric and count that the note quotes."""
    rows = []

    def add(metric, value):
        rows.append({"metric": metric, "value": value})

    add("rows", int(len(frame)))
    add("plays", int(frame[["game_id", "play_id"]].drop_duplicates().shape[0]))
    add("players", int(frame["nfl_id"].nunique()))
    add("epa_missing", int(frame["epa"].isna().sum()))
    for band in BANDS:
        stats = count_stats(frame, frame["band"] == band)
        add(f"band_{band}_player_plays", stats["player_plays"])
        add(f"band_{band}_plays", stats["plays"])
        add(f"band_{band}_players", stats["players"])

    per_player = frame.groupby("nfl_id").size()
    add("plays_per_player_median", float(per_player.median()))
    add("plays_per_player_p10", float(per_player.quantile(0.10)))
    add("plays_per_player_p90", float(per_player.quantile(0.90)))
    add("plays_per_player_min", int(per_player.min()))
    add("plays_per_player_max", int(per_player.max()))
    add("players_ge_20_plays", int((per_player >= 20).sum()))
    add("players_ge_75_plays", int((per_player >= 75).sum()))

    per_play = frame.groupby(["game_id", "play_id"]).size()
    for size, count in per_play.value_counts().sort_index().items():
        add(f"rows_per_play_{int(size)}_share", float(count / len(per_play)))
    multi = per_play[per_play > 1].index
    if len(multi):
        epa_n = frame.groupby(["game_id", "play_id"])["epa"].nunique().loc[multi]
        add("multi_row_plays", int(len(multi)))
        add("multi_row_epa_constant_share", float((epa_n <= 1).mean()))
    else:
        add("multi_row_plays", 0)
        add("multi_row_epa_constant_share", np.nan)

    turned = frame[frame["band"] != NO_TURN]
    zero_turn = set(frame["nfl_id"]) - set(turned["nfl_id"])
    add("players_zero_turns", int(len(zero_turn)))
    add("rows_zero_turn_players", int(frame["nfl_id"].isin(zero_turn).sum()))
    add("provenance", provenance["provenance"])
    add("seed", int(seed))
    return pd.DataFrame(rows)


def band_effects_table(frame: pd.DataFrame, boot_reps: int = 2000,
                       boot_max_seconds: float = 900.0,
                       seed: int = SEED) -> pd.DataFrame:
    """All four models x bands with naive, clustered, two-way and bootstrap CIs."""
    models = (("pooled_7band", "7band", False),
              ("player_fe_7band", "7band", True),
              ("pooled_project", "project", False),
              ("player_fe_project", "project", True))
    data = frame[np.isfinite(frame["epa"])]
    rows = []
    for model, spec, player_fe in models:
        fit = fit_band_model(frame, spec, player_fe)
        col, bands = band_column(spec)
        boot = None
        if boot_reps and player_fe:
            boot = bootstrap_band_coefs(frame, spec, reps=boot_reps,
                                        seed=seed, max_seconds=boot_max_seconds)
            boot_note = (f"player-cluster bootstrap {boot['reps_done']} of "
                         f"{boot['reps_requested']} reps")
            if boot["reps_done"] < boot["reps_requested"]:
                boot_note += " (stopped at the 900 s limit)"
        elif player_fe:
            boot_note = "bootstrap disabled for this run"
        else:
            boot_note = "bootstrap run for player-fe models only"
        for band in (NO_TURN, *bands):
            stats = count_stats(data, data[col] == band)
            if band == NO_TURN:
                estimate = 0.0
                se_naive = se_play = se_player = se_two = 0.0
            else:
                estimate = float(fit["beta"][band])
                se_naive = float(fit["se_naive"][band])
                se_play = float(fit["se_cluster_play"][band])
                se_player = float(fit["se_cluster_player"][band])
                se_two = float(fit["se_two_way"][band])
            boot_low = boot_high = np.nan
            n_boot = 0
            if boot is not None and band in boot["by_band"]:
                boot_low = boot["by_band"][band]["boot_ci_low"]
                boot_high = boot["by_band"][band]["boot_ci_high"]
                n_boot = boot["by_band"][band]["n"]
            rows.append({
                "model": model, "band": band, "reference": NO_TURN,
                "estimate": estimate, "se_naive": se_naive,
                "se_cluster_play": se_play,
                "se_cluster_player": se_player, "se_two_way": se_two,
                "ci_low": (estimate - 1.96 * se_two
                           if np.isfinite(se_two) else np.nan),
                "ci_high": (estimate + 1.96 * se_two
                            if np.isfinite(se_two) else np.nan),
                "boot_ci_low": boot_low, "boot_ci_high": boot_high,
                "n_boot_finite": int(n_boot),
                "n_player_plays": stats["player_plays"],
                "n_plays": stats["plays"], "n_players": stats["players"],
                "vcov_note": ("reference cell" if band == NO_TURN
                              else f"{fit['vcov_note']}; {boot_note}"),
            })
    return pd.DataFrame(rows)


EXPECTED = {
    "rows": 46954, "plays": 34392, "players": 115,
    "per_player": {"median": 280, "p10": 40, "p90": 1091,
                   "min": 6, "max": 1505},
    "players_ge_20": 109, "players_ge_75": 92,
    "band_player_plays": {"none": 18314, "30-45": 472, "45-60": 1372,
                          "60-90": 5346, "90-120": 7071, "120-150": 6716,
                          "150-180": 4630, ">180": 3033},
    "band_players": {"30-45": 85, "45-60": 105, "30-60": 106},
    "raw_sd": 1.653, "within_sd_median": 1.639, "between_sd": 0.207,
    "split_half_r": 0.234, "split_half_tol": 0.02,
    "band_mean": {"none": -0.138, "30-45": 0.034, "45-60": -0.035,
                  "60-90": 0.034, "90-120": 0.072, "120-150": -0.052,
                  "150-180": -0.147, ">180": -0.004},
}


def reproduction_report(frame: pd.DataFrame, summary: pd.DataFrame,
                        reliability: pd.DataFrame,
                        raw_variance: dict) -> list[str]:
    """Compare measured panel facts with Main's observations; never raises."""
    metric = dict(zip(summary["metric"], summary["value"]))
    lines = []

    def compare(label, measured, expected, tol=1e-9):
        ok = (abs(float(measured) - float(expected)) <= tol)
        lines.append(f"{'match' if ok else 'MISMATCH'}: {label} "
                     f"measured {measured!r} expected {expected!r}")

    compare("panel rows", metric["rows"], EXPECTED["rows"])
    compare("panel plays", metric["plays"], EXPECTED["plays"])
    compare("panel players", metric["players"], EXPECTED["players"])
    compare("plays/player median", metric["plays_per_player_median"],
            EXPECTED["per_player"]["median"])
    compare("plays/player p10", metric["plays_per_player_p10"],
            EXPECTED["per_player"]["p10"])
    compare("plays/player p90", metric["plays_per_player_p90"],
            EXPECTED["per_player"]["p90"])
    compare("plays/player min", metric["plays_per_player_min"],
            EXPECTED["per_player"]["min"])
    compare("plays/player max", metric["plays_per_player_max"],
            EXPECTED["per_player"]["max"])
    compare("players >=20 plays", metric["players_ge_20_plays"],
            EXPECTED["players_ge_20"])
    compare("players >=75 plays", metric["players_ge_75_plays"],
            EXPECTED["players_ge_75"])
    for band, expected in EXPECTED["band_player_plays"].items():
        compare(f"band {band} player-plays",
                metric[f"band_{band}_player_plays"], expected)

    for band, expected in EXPECTED["band_players"].items():
        col = "band_project" if band == "30-60" else "band"
        measured = int(frame.loc[frame[col] == band, "nfl_id"].nunique())
        compare(f"band {band} players", measured, expected)

    for band, expected in EXPECTED["band_mean"].items():
        part = frame.loc[frame["band"] == band, "epa"]
        measured = float(part.mean()) if part.notna().any() else np.nan
        compare(f"pooled mean {band}", round(measured, 3), expected, tol=1e-9)

    compare("EPA SD", round(raw_variance["total_sd"], 3), EXPECTED["raw_sd"])
    compare("median within-player SD",
            round(raw_variance["within_player_sd_median"], 3),
            EXPECTED["within_sd_median"])
    compare("between-player SD",
            round(raw_variance["between_player_sd"], 3), EXPECTED["between_sd"])

    row = reliability.loc[reliability["metric"] == "mean_epa"].iloc[0]
    gap = abs(float(row["r_half_mean"]) - EXPECTED["split_half_r"])
    lines.append(
        f"{'match' if gap <= EXPECTED['split_half_tol'] else 'MISMATCH'}: "
        f"split-half mean EPA r measured {row['r_half_mean']:.3f} "
        f"(sd {row['r_half_sd']:.3f}, min {row['r_min']:.3f}, "
        f"max {row['r_max']:.3f}, {int(row['n_repeats'])} repeats, "
        f"n {int(row['n_players'])}) expected {EXPECTED['split_half_r']} "
        f"+/- {EXPECTED['split_half_tol']}")
    share_one = metric.get("rows_per_play_1_share", np.nan)
    lines.append(f"measured rows-per-play: share with 1 DB row "
                 f"{share_one:.4f}; multi-row plays "
                 f"{int(metric.get('multi_row_plays', 0)):,}; "
                 f"multi-row EPA-constant share "
                 f"{metric.get('multi_row_epa_constant_share', np.nan):.4f}")
    return lines


# ---------------------------------------------------------------- artefacts
def draw_shrunken_figure(shrink: pd.DataFrame, provenance: str,
                         out_png: Path, out_csv: Path) -> pd.DataFrame:
    """Caterpillar of the shrunken 30-60 per-player contrast, id-ordered."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    part = shrink[(shrink["spec"] == "project") & (shrink["band"] == "30-60")
                  & (shrink["n"] > 0) & (shrink["n_none"] > 0)
                  & np.isfinite(shrink["shrunken_d"])].copy()
    part = part.sort_values("nfl_id", kind="stable")
    part["ci_low"] = part["shrunken_d"] - 1.96 * part["se_shrunken_d"]
    part["ci_high"] = part["shrunken_d"] + 1.96 * part["se_shrunken_d"]
    out = part[["band", "nfl_id", "n", "d", "shrunken_d",
                "ci_low", "ci_high"]].rename(columns={"d": "raw_contrast"})
    out["provenance"] = provenance

    fig, ax = plt.subplots(figsize=(9.0, max(3.2, 0.16 * len(part))), dpi=150)
    ax.axvline(0.0, color="#666666", linewidth=0.9)
    if len(part):
        y = np.arange(len(part))
        ax.errorbar(part["shrunken_d"], y,
                    xerr=1.96 * part["se_shrunken_d"], fmt="o",
                    color="#0072B2", ecolor="#999999", markersize=3.4,
                    elinewidth=0.8, capsize=0)
        ax.set_yticks([])
        ax.set_ylabel(f"players ordered by nfl_id (n={len(part)})", fontsize=8)
    else:
        ax.text(0.5, 0.5, "no estimable 30-60 per-player contrast",
                ha="center", va="center", transform=ax.transAxes)
    ax.set_xlabel("shrunken 30-60 contrast in EPA (95% interval)", fontsize=9)
    ax.set_title("Per-player 30-60 contrast, shrunken", fontsize=11, loc="left")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.text(0.01, 0.01,
             f"descriptive, shrunken; ordered by id, not by value; "
             f"provenance {provenance}", fontsize=7, color="#444444")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out_png, facecolor="white",
                metadata={"Software": "bdb27-minimal"})
    plt.close(fig)
    out.to_csv(out_csv, index=False)
    return out


def git_snapshot() -> tuple[str | None, str | None]:
    try:
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"],
                                      text=True).strip()
        status = subprocess.check_output(["git", "status", "--short"],
                                         text=True).strip()
        return rev, status
    except Exception:
        return None, None


def build_manifest(provenance: dict, data_dir: Path, seeds: dict) -> dict:
    import numpy
    import pandas
    import scipy
    import statsmodels
    rev, status = git_snapshot()
    play_path = next((data_dir / f"player_play{suffix}"
                      for suffix in (".parquet", ".csv")
                      if (data_dir / f"player_play{suffix}").exists()), None)
    manifest = {
        "provenance": provenance,
        "player_play_path": str(play_path) if play_path else None,
        "git_rev": rev, "git_status_short": status,
        "git_clean": (status == "") if status is not None else None,
        "seeds": seeds,
        "model_specs": ["7band", "project"],
        "software": {"python": sys.version.split()[0],
                     "numpy": numpy.__version__, "pandas": pandas.__version__,
                     "scipy": scipy.__version__,
                     "statsmodels": statsmodels.__version__},
    }
    if provenance.get("provenance") == "SAMPLE":
        manifest["note"] = SAMPLE_LABEL
    return manifest


def _fmt(value, digits: int = 3) -> str:
    return "NA" if value is None or not np.isfinite(value) else f"{value:.{digits}f}"


def _thin(frame: pd.DataFrame, band: str, col: str = "band") -> dict:
    per = frame.loc[frame[col] == band].groupby("nfl_id").size()
    return {"player_plays": int(per.sum()), "players": int(len(per)),
            "median": float(per.median()) if len(per) else np.nan,
            "max": int(per.max()) if len(per) else 0,
            "ge10": int((per >= 10).sum())}


def build_readout(frame: pd.DataFrame, band_effects: pd.DataFrame,
                  meta: pd.DataFrame, reliability: pd.DataFrame,
                  variance: pd.DataFrame, summary: pd.DataFrame,
                  provenance: str) -> str:
    """Plain-prose readout; every number comes from the tables passed in."""
    metric = dict(zip(summary["metric"], summary["value"]))
    pe = band_effects[(band_effects["model"] == "player_fe_project")
                      & (band_effects["band"] == "30-60")].iloc[0]
    pooled = band_effects[(band_effects["model"] == "pooled_project")
                          & (band_effects["band"] == "30-60")].iloc[0]
    dl = meta[(meta["spec"] == "project") & (meta["band"] == "30-60")
              & (meta["method"] == "DL_random")].iloc[0]
    rel = reliability[reliability["metric"] == "contrast_30_60"].iloc[0]
    var = variance.pivot(index="component", columns="scope", values="value")
    thin_3045 = _thin(frame, "30-45")
    thin_4560 = _thin(frame, "45-60")
    thin_3060 = _thin(frame, "30-60", "band_project")
    zero_players = int(metric.get("players_zero_turns", 0))
    zero_rows = int(metric.get("rows_zero_turn_players", 0))
    sample = (" This table is SAMPLE - not for publication."
              if provenance == "SAMPLE" else "")

    text = f"""# Per-player EPA on pass plays{sample}

The run uses the resolved game turn table ({provenance}). The panel has \
{int(metric['rows']):,} pass player-plays over {int(metric['plays']):,} plays \
and {int(metric['players'])} defensive backs. {int(metric['epa_missing']):,} \
player-plays have no EPA and are left out of every fit; nothing is imputed. \
{int(metric['players_ge_20_plays'])} players have at least 20 player-plays and \
{int(metric['players_ge_75_plays'])} have at least 75.

**Question 1.** The player fixed-effects 30-60 estimate is {_fmt(pe['estimate'])} \
EPA (95% CI {_fmt(pe['ci_low'])} to {_fmt(pe['ci_high'])}). Beside it, the \
pooled 30-60 difference is {_fmt(pooled['estimate'])} EPA with a play-clustered \
SE of {_fmt(pooled['se_cluster_play'])}. The player estimate is a player-and-play \
weighted within-player difference, not an equal-player average. Tau-squared for \
this contrast is {_fmt(dl['tau2'], 4)} with I-squared {_fmt(dl['I2'], 1)}% over \
{int(dl['k_players'])} players.

The honest per-player check is the contrast split-half. For 30-60 it is \
r = {_fmt(rel['r_half_mean'])} (Spearman-Brown {_fmt(rel['sb_mean'])}) over \
{int(rel['n_players'])} players with at least two rows in both cells in both \
halves. That number says how much of a per-player band difference is \
reproducible rather than noise, and it is weak at this n.

**Question 2.** Raw EPA has an SD of {_fmt(var.loc['total_sd', 'raw'])}. The \
SD of player means is {_fmt(var.loc['between_player_sd', 'raw'])}, while the \
median within-player SD is {_fmt(var.loc['within_player_sd_median', 'raw'])}. \
The one-way play partition puts {_fmt(100 * var.loc['play_share', 'raw'], 1)}% \
of the variance at the play level. After the player fixed-effects 7-band \
model, the play share is \
{_fmt(100 * var.loc['play_share', 'player_fe_resid'], 1)}%. Most of the \
variation is within a player's own plays, not between players, and a large part \
of it belongs to the play.

**Question 3, what is not estimable.** Per-player band coefficients and random \
slopes by band are not estimated. The 30-45 band has \
{thin_3045['player_plays']:,} player-plays over {thin_3045['players']} players, \
median {_fmt(thin_3045['median'], 1)} per player, maximum {thin_3045['max']}, \
and {thin_3045['ge10']} players with at least 10. The 45-60 band has \
{thin_4560['player_plays']:,} player-plays, median \
{_fmt(thin_4560['median'], 1)}, maximum {thin_4560['max']}. Combined 30-60 has \
{thin_3060['player_plays']:,} player-plays, median \
{_fmt(thin_3060['median'], 1)}, maximum {thin_3060['max']}. A per-player slope \
would rest on single-digit plays against an EPA SD near 1.65. \
{zero_players} players have no turn at all ({zero_rows:,} rows); with player \
fixed effects they enter the intercept and no band coefficient.

A player's no-turn baseline is not a clean counterfactual. None means the \
detector found no turn of at least 30 degrees on that play, not that the player \
ran straight. That limitation is the same as in the pooled table.

**What the table cannot say.** A turn exists because a route broke, so turning \
is endogenous to the play. EPA is a play-level outcome: every defensive back on \
the play carries the same value, so the estimate is a property of the play type \
and route, not of the player's turning skill. The play cluster and the play \
variance component carry that dependence. Everything here is an association.
"""
    return text


# ---------------------------------------------------------------- artefacts
PLAYER_TABLE_LABEL = "diagnostic, descriptive only, not a ranking"


class Tee:
    """Write to stdout and a log file at the same time."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.handle = None
        self._stream = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, "w", encoding="utf-8")
        self._stream = sys.stdout
        sys.stdout = self
        return self

    def write(self, text):
        self._stream.write(text)
        self.handle.write(text)

    def flush(self):
        self._stream.flush()
        self.handle.flush()

    def __exit__(self, *exc):
        sys.stdout = self._stream
        self.handle.close()
        return False


def _with_provenance(frame: pd.DataFrame, provenance: str) -> pd.DataFrame:
    out = frame.copy()
    out["provenance"] = provenance
    return out


def write_artefacts(out_dir: Path | str, results: dict, provenance: dict) -> dict:
    """Write every file in spec section 7 under ``out_dir``.

    Each CSV carries a ``provenance`` column so a SAMPLE run is labelled on
    every artefact, not only in the manifest. The per-player table carries the
    ``diagnostic, descriptive only, not a ranking`` label in its note column.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    label = provenance["provenance"]
    written = {}

    def dump(name: str, frame: pd.DataFrame) -> Path:
        path = out / name
        _with_provenance(frame, label).to_csv(path, index=False)
        written[name] = path
        return path

    dump("panel_summary.csv", results["panel_summary"])
    dump("band_effects.csv", results["band_effects"])
    dump("meta_analysis.csv", results["meta"])
    dump("variance_components.csv", results["variance"])
    dump("reliability_epa_player.csv", results["reliability"])

    contrasts = results["contrasts"].copy()
    prior = contrasts["note"].fillna("").astype(str)
    contrasts["note"] = [
        f"{PLAYER_TABLE_LABEL}; {note}" if note else PLAYER_TABLE_LABEL
        for note in prior]
    dump("player_band_contrasts.csv", contrasts)

    draw_shrunken_figure(results["shrink"], label,
                         out / "fig_epa_player.png",
                         out / "fig_epa_player.csv")
    written["fig_epa_player.png"] = out / "fig_epa_player.png"
    written["fig_epa_player.csv"] = out / "fig_epa_player.csv"

    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(results["manifest"], indent=2) + "\n")
    written["manifest.json"] = manifest_path

    readout_path = Path(results["readout_path"])
    readout_path.parent.mkdir(parents=True, exist_ok=True)
    readout_path.write_text(results["readout"])
    written["epa_player_readout.md"] = readout_path
    return written


def _comparison_text(band_effects: pd.DataFrame) -> str:
    """Pooled play-clustered vs player-FE two-way estimates, side by side."""
    pooled = band_effects[band_effects["model"] == "pooled_7band"].set_index("band")
    fe = band_effects[band_effects["model"] == "player_fe_7band"].set_index("band")
    header = (f"{'band':>8}  {'pooled':>9} {'se_play':>9}  "
              f"{'player_fe':>9} {'se_two':>9} {'ci_low':>9} {'ci_high':>9}")
    lines = [header]
    for band in BANDS:
        if band not in pooled.index or band not in fe.index:
            continue
        p, f = pooled.loc[band], fe.loc[band]
        lines.append(
            f"{band:>8}  {_fmt(p['estimate']):>9} "
            f"{_fmt(p['se_cluster_play']):>9}  {_fmt(f['estimate']):>9} "
            f"{_fmt(f['se_two_way']):>9} {_fmt(f['ci_low']):>9} "
            f"{_fmt(f['ci_high']):>9}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run the full per-player EPA pipeline and write the section 7 outputs."""
    parser = argparse.ArgumentParser(
        description="Per-player EPA on pass plays with a player baseline.")
    parser.add_argument("--turns", default=None,
                        help="turn table; else BDB27_TURNS, the full run, "
                             "then the committed fallbacks")
    parser.add_argument("--data", default="data/raw",
                        help="folder holding player_play (default data/raw)")
    parser.add_argument("--out", default="outputs/epa_player")
    parser.add_argument("--boot-reps", type=int, default=2000)
    parser.add_argument("--boot-max-seconds", type=float, default=900.0)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--readout", default="results/epa_player_readout.md")
    parser.add_argument("--log", default="results/logs/08_epa_player.log")
    args = parser.parse_args(argv)

    with Tee(Path(args.log)):
        print("BDB27 per-player EPA - stage 1b")
        turns_path = resolve_turns_path(args.turns)
        turns = read_turns(turns_path)
        provenance = provenance_banner(turns_path, turns)

        cohort = set(valid_turns(turns, "game")["nfl_id"].unique())
        play = load_player_play(Path(args.data), cohort)
        panel = build_panel(turns, play)
        print(f"panel: {len(panel):,} pass player-plays, "
              f"{int(panel[['game_id', 'play_id']].drop_duplicates().shape[0]):,} "
              f"plays, {panel['nfl_id'].nunique()} players")

        summary = panel_summary_table(panel, provenance, args.seed)
        raw_variance = variance_partition(panel, "epa")
        print("fitting band models (A)...")
        band_effects = band_effects_table(
            panel, boot_reps=args.boot_reps,
            boot_max_seconds=args.boot_max_seconds, seed=args.seed)
        print("running per-player contrasts and meta-analysis (B)...")
        meta = pd.concat([meta_analysis(panel, spec)
                          for spec in ("7band", "project")], ignore_index=True)
        print("variance components, reliability and shrinkage (C)...")
        variance = variance_components_table(panel)
        reliability = reliability_table(panel, seed=args.seed)
        shrink = pd.concat([shrinkage_table(panel, meta, spec)
                            for spec in ("7band", "project")],
                           ignore_index=True)

        seeds = {"split_half": args.seed, "bootstrap": args.seed}
        manifest = build_manifest(provenance, Path(args.data), seeds)
        readout = build_readout(panel, band_effects, meta, reliability,
                                variance, summary, provenance["provenance"])
        results = {
            "panel_summary": summary, "band_effects": band_effects,
            "meta": meta, "variance": variance, "reliability": reliability,
            "contrasts": shrink, "shrink": shrink, "manifest": manifest,
            "readout": readout, "readout_path": args.readout,
        }
        written = write_artefacts(args.out, results, provenance)

        print("\npooled vs player-FE (7-band)")
        print(_comparison_text(band_effects))
        print("\nreproduction check (spec section 4)")
        for line in reproduction_report(panel, summary, reliability,
                                        raw_variance):
            print(line)
        print("\nartefacts written:")
        for name in written:
            print(f"  {written[name]}")
        print("\ndone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
