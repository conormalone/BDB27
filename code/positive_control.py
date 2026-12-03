"""Positive-control library for BDB27 Step 2 — game top speed vs Combine top speed.

No top-level side effects: importing this module reads nothing and computes
nothing. ``SPEC_STEP2.md`` §3.6 fixes every definition used here.

Required quantity
-----------------
Per player, the 95th and 99th percentile of speed over **in-play** frames, where
in-play for a ``(game_id, play_id)`` is ``snap_time <= time <= end_time``:

* ``snap_time`` = earliest ``time`` with ``event == "ball_snap"``; if a play has
  no such row the play's first frame is used and a counter is incremented.
* ``end_time`` = earliest ``time`` whose ``event`` is in :data:`TERMINAL_EVENTS`;
  if absent the play's last frame is used and a counter is incremented.

The primary speed is the provided ``s`` column (yd/s). A smoothed x/y
sensitivity is available (toggle) and is reported separately, never replacing
the primary.

House rules honoured here (the same ones the rest of the project uses): no
function branches on a computed number to skip, stop or raise. The only raises
are a missing/unreadable file or a missing required column, and both print every
path tried and the columns found first.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

#: Terminal events that close the in-play window (SPEC_STEP2.md §3.6).
TERMINAL_EVENTS: tuple[str, ...] = (
    "tackle", "out_of_bounds", "touchdown", "qb_sack", "qb_kneel", "qb_slide",
    "qb_spike", "safety", "fumble", "field_goal_attempt", "touchback",
    "pass_outcome_incomplete", "pass_outcome_interception",
    "pass_outcome_touchdown",
)

#: Documented game-tracking file names (SPEC_STEP2.md §3.6, §5).
GAME_TRACKING_FILES: tuple[str, ...] = (
    "game_tracking_2023.csv", "game_tracking_2024.csv", "game_tracking_2025.csv",
)

#: The full-data folder Conor's laptop is known to use, if present.
LAPTOP_FULL_DATA_DIR = "~/bdb27/data"

#: Percentiles reported for every player.
PERCENTILES: tuple[int, ...] = (95, 99)

KEEP_COLUMNS = ("game_id", "play_id", "nfl_id", "time", "event", "s")


# --------------------------------------------------------------------- locating
def locate_game_tracking(
    dirs: Sequence[str | Path],
    filenames: Sequence[str] = GAME_TRACKING_FILES,
    glob_pattern: str | None = None,
) -> dict:
    """Find candidate game-tracking files, recording every path tried.

    Exact names are tried in every directory first. Only if none is found is the
    optional ``glob_pattern`` fallback applied (used by the laptop notebook); it
    is never used by the host script, so a partial ``*_sample.csv`` cannot be
    mistaken for the full tracking.
    """
    dirs = [Path(d).expanduser() for d in dirs]
    tried: list[str] = []
    found: list[str] = []

    for d in dirs:
        for name in filenames:
            p = d / name
            tried.append(str(p))
            if p.is_file():
                found.append(str(p))

    if not found and glob_pattern:
        for d in dirs:
            if d.is_dir():
                for p in sorted(d.glob(glob_pattern)):
                    if p.is_file():
                        tried.append(str(p))
                        found.append(str(p))

    return {
        "found": sorted(dict.fromkeys(found)),
        "tried": tried,
        "dirs": [str(d) for d in dirs],
        "filenames": list(filenames),
        "glob_pattern": glob_pattern,
    }


def _check_columns(path: str | Path, required: Sequence[str]) -> None:
    """Raise only for a missing required column, after printing what was found."""
    header = pd.read_csv(path, nrows=0)
    cols = list(header.columns)
    missing = [c for c in required if c not in cols]
    if missing:
        raise KeyError(
            f"game tracking file {path} is missing required column(s) {missing}; "
            f"columns found: {cols}"
        )


# ------------------------------------------------------------------- in-play use
def _iter_chunks(paths: Sequence[str | Path], columns: Sequence[str],
                 chunksize: int):
    for path in paths:
        _check_columns(path, columns)
        for chunk in pd.read_csv(path, usecols=list(columns), chunksize=chunksize):
            yield str(path), chunk


def _play_markers(paths: Sequence[str | Path], chunksize: int) -> dict:
    """Pass 1: per-play first/last frame and snap/end times, chunked."""
    markers: dict[tuple[int, int], dict[str, Any]] = {}
    for _, chunk in _iter_chunks(paths, KEEP_COLUMNS, chunksize):
        t = pd.to_datetime(chunk["time"])
        chunk = chunk.assign(_t=t)
        event = chunk["event"].astype(str)
        for (gid, pid), sub in chunk.groupby(["game_id", "play_id"], sort=False):
            key = (int(gid), int(pid))
            rec = markers.setdefault(
                key, {"first": None, "last": None, "snap": None, "end": None}
            )
            tmin, tmax = sub["_t"].min(), sub["_t"].max()
            rec["first"] = tmin if rec["first"] is None else min(rec["first"], tmin)
            rec["last"] = tmax if rec["last"] is None else max(rec["last"], tmax)
            snap = sub.loc[event.loc[sub.index] == "ball_snap", "_t"]
            if len(snap):
                s = snap.min()
                rec["snap"] = s if rec["snap"] is None else min(rec["snap"], s)
            term = sub.loc[event.loc[sub.index].isin(TERMINAL_EVENTS), "_t"]
            if len(term):
                e = term.min()
                rec["end"] = e if rec["end"] is None else min(rec["end"], e)
    return markers


def _markers_frame(markers: Mapping[tuple[int, int], dict]) -> pd.DataFrame:
    rows = []
    for (gid, pid), rec in markers.items():
        snap = rec["snap"] if rec["snap"] is not None else rec["first"]
        end = rec["end"] if rec["end"] is not None else rec["last"]
        rows.append((gid, pid, snap, end))
    return pd.DataFrame(rows, columns=["game_id", "play_id", "_snap", "_end"])


def _savgol(v: np.ndarray, window: int = 9, polyorder: int = 3) -> np.ndarray:
    """Same truncation rule as ``bdb27.kinematics._savgol`` (window 9, poly 3)."""
    from scipy.signal import savgol_filter

    n = len(v)
    w = min(int(window), n if n % 2 == 1 else n - 1)
    if w < 3:
        return np.asarray(v, float).copy()
    p = min(int(polyorder), w - 1)
    return savgol_filter(np.asarray(v, float), w, p, mode="interp")


def game_top_speed(
    paths: Sequence[str | Path],
    player_ids: Iterable[int],
    *,
    chunksize: int = 200_000,
    smoothed: bool = False,
) -> dict:
    """Per-player in-play 95th/99th percentile speed over the given files.

    ``player_ids`` restricts the rows to the matched players before any
    percentile is taken. Returns a dict with ``p95``/``p99`` maps, per-player
    frame counts, the plays scanned, and the two marker-missing counters.
    """
    player_ids = {int(p) for p in player_ids}
    if not player_ids:
        # An empty input list is not a statistic: report an empty, well-formed
        # result rather than raising or scanning anything.
        return {
            "p95": {}, "p99": {},
            "smoothed_p95": {}, "smoothed_p99": {},
            "frames": {},
            "players_found": 0,
            "players_requested": 0,
            "plays": 0,
            "no_snap_marker": 0,
            "no_terminal_marker": 0,
            "median_frames_per_player": 0.0,
            "smoothed": bool(smoothed),
        }

    markers = _play_markers(paths, chunksize)
    play_times = _markers_frame(markers)
    n_plays = int(len(play_times))
    no_snap = int(sum(1 for r in markers.values() if r["snap"] is None))
    no_terminal = int(sum(1 for r in markers.values() if r["end"] is None))

    acc: dict[int, list[np.ndarray]] = {}
    smoothed_acc: dict[int, list[np.ndarray]] = {}
    cut = play_times.set_index(["game_id", "play_id"])[["_snap", "_end"]]

    if not smoothed:
        for _, chunk in _iter_chunks(paths, KEEP_COLUMNS, chunksize):
            t = pd.to_datetime(chunk["time"])
            keys = pd.MultiIndex.from_frame(chunk[["game_id", "play_id"]])
            snap = cut["_snap"].reindex(keys).to_numpy()
            end = cut["_end"].reindex(keys).to_numpy()
            in_play = (t.to_numpy() >= snap) & (t.to_numpy() <= end)
            mask = chunk["nfl_id"].isin(player_ids).to_numpy() & in_play
            if not mask.any():
                continue
            for pid, vals in chunk.loc[mask].groupby("nfl_id")["s"]:
                acc.setdefault(int(pid), []).append(vals.to_numpy(float))
    else:
        # Smoothed sensitivity: buffer one play at a time (tracking is ordered by
        # game, play, frame). Compute speed from smoothed x/y, then mask in-play.
        cols = KEEP_COLUMNS + ("x", "y")
        current_key: tuple[int, int] | None = None
        buf: list[pd.DataFrame] = []

        def _flush(key, rows):
            df = pd.concat(rows, ignore_index=True).sort_values("_t")
            xs = _savgol(df["x"].to_numpy(float))
            ys = _savgol(df["y"].to_numpy(float))
            # Sensitivity only: the sample files contain occasional duplicate
            # timestamps, which make a time-based gradient divide by zero. Use
            # the nominal 10 Hz tracking grid for this diagnostic speed.
            sp = np.hypot(np.gradient(xs), np.gradient(ys)) * 10.0
            rec = markers.get(key)
            snap = rec["snap"] if rec and rec["snap"] is not None else (
                rec["first"] if rec else df["_t"].iloc[0])
            end = rec["end"] if rec and rec["end"] is not None else (
                rec["last"] if rec else df["_t"].iloc[-1])
            in_play = (df["_t"] >= snap).to_numpy() & (df["_t"] <= end).to_numpy()
            ids = df["nfl_id"].to_numpy()
            for pid in player_ids:
                sel = in_play & (ids == pid)
                if sel.any():
                    smoothed_acc.setdefault(pid, []).append(sp[sel])
                    acc.setdefault(pid, []).append(df.loc[sel, "s"].to_numpy(float))

        for _, chunk in _iter_chunks(paths, cols, chunksize):
            chunk = chunk.assign(_t=pd.to_datetime(chunk["time"]))
            for key, sub in chunk.groupby(["game_id", "play_id"], sort=False):
                k = (int(key[0]), int(key[1]))
                if current_key is None:
                    current_key = k
                if k != current_key:
                    _flush(current_key, buf)
                    buf = []
                    current_key = k
                buf.append(sub)
        if current_key is not None and buf:
            _flush(current_key, buf)

    frames = {pid: int(sum(len(a) for a in parts)) for pid, parts in acc.items()}
    p95, p99 = {}, {}
    for pid, parts in acc.items():
        if not parts:
            continue
        vals = np.concatenate(parts)
        if vals.size:
            p95[pid] = float(np.percentile(vals, 95))
            p99[pid] = float(np.percentile(vals, 99))

    sp95, sp99 = {}, {}
    for pid, parts in smoothed_acc.items():
        vals = np.concatenate(parts) if parts else np.array([], float)
        if vals.size:
            sp95[pid] = float(np.percentile(vals, 95))
            sp99[pid] = float(np.percentile(vals, 99))

    return {
        "p95": p95, "p99": p99,
        "smoothed_p95": sp95, "smoothed_p99": sp99,
        "frames": frames,
        "players_found": int(len(p95)),
        "players_requested": int(len(player_ids)),
        "plays": n_plays,
        "no_snap_marker": no_snap,
        "no_terminal_marker": no_terminal,
        "median_frames_per_player": float(np.median(list(frames.values())))
        if frames else 0.0,
        "smoothed": bool(smoothed),
    }


# -------------------------------------------------------------- the correlation
def pearson_r(a: Sequence[float], b: Sequence[float]) -> float:
    """Pearson r, NaN where undefined (never an exception)."""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    if a.size < 3:
        return math.nan
    if float(a.std(ddof=1)) == 0.0 or float(b.std(ddof=1)) == 0.0:
        return math.nan
    return float(np.corrcoef(a, b)[0, 1])


def _bootstrap_r_ci(a: np.ndarray, b: np.ndarray, *, reps: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    n = len(a)
    draws = np.full(int(reps), np.nan)
    if n >= 3:
        for i in range(int(reps)):
            idx = rng.integers(0, n, size=n)
            draws[i] = pearson_r(a[idx], b[idx])
    good = draws[np.isfinite(draws)]
    if good.size == 0:
        return {"lo": None, "hi": None, "reps": int(reps), "estimable": 0}
    lo, hi = np.quantile(good, [0.025, 0.975])
    return {"lo": float(lo), "hi": float(hi), "reps": int(reps),
            "estimable": int(good.size)}


def positive_control(
    combine_top_speed: Mapping[int, float] | pd.Series,
    game_speed: Mapping[str, Any] | pd.DataFrame,
    *,
    reps: int = 2000,
    seed: int = 20261203,
) -> dict:
    """Correlate C4 top speed with game p95/p99 speed, player-bootstrap CI.

    ``game_speed`` may be the dict returned by :func:`game_top_speed` (with
    ``p95``/``p99`` maps) or a DataFrame indexed by ``nfl_id`` with those
    columns. Returns one result per percentile plus the seed. Every value is
    reported, not gated: the pre-specified 0.3 bar is printed alongside ``r``
    and ``r - 0.3`` for context only (Conor ruling 2026-12-03).
    """
    if isinstance(combine_top_speed, pd.Series):
        combine = {int(k): float(v) for k, v in combine_top_speed.items()}
    else:
        combine = {int(k): float(v) for k, v in combine_top_speed.items()}

    if isinstance(game_speed, pd.DataFrame):
        g95 = {int(k): float(v) for k, v in game_speed["p95"].items()}
        g99 = {int(k): float(v) for k, v in game_speed["p99"].items()}
    else:
        g95 = {int(k): float(v) for k, v in game_speed["p95"].items()}
        g99 = {int(k): float(v) for k, v in game_speed["p99"].items()}

    results = {}
    for label, gmap, offset in (("p95", g95, 0), ("p99", g99, 1)):
        ids = sorted(set(combine) & set(gmap))
        a = np.array([combine[i] for i in ids], float)
        b = np.array([gmap[i] for i in ids], float)
        r = pearson_r(a, b)
        ci = _bootstrap_r_ci(a, b, reps=reps, seed=seed + offset)
        results[label] = {
            "r": r, "ci_low": ci["lo"], "ci_high": ci["hi"],
            "n_players": int(len(ids)),
            "reps": int(reps), "seed": seed + offset,
            "n_estimable_reps": ci["estimable"],
            "reference_bar": 0.3,
            "r_minus_bar": (float(r) - 0.3) if np.isfinite(r) else None,
            "label": "reported, not gated; pre-specified 0.3 bar shown for context",
        }

    results["reference_bar"] = 0.3
    results["note"] = "Positive control is reported, not gated (Conor ruling 2026-12-03)."
    results["seed"] = seed
    return results
