#!/usr/bin/env python
"""04_positive_control_diagnostic.py — the 40-yard-time diagnostic.

Reproduces, as a file, the diagnostic that until now existed only as chat
numbers: how strongly Combine tracking top speed and game in-play top speed
each relate to the externally measured 40-yard time, on the players present in
the 2023 game-tracking sample.

Binding spec: ``notes/step2-writeup-spec.md`` §3 (and ``SPEC_STEP2.md`` §3.6 for
the in-play definition). This script does not model anything and does not gate
on any value: every number is printed with its denominator.

Inputs
------
- game tracking (located by :func:`locate_game_tracking`; on this host only the
  partial 2023 sample exists)
- ``derived/player_match_floor2.0.csv``  (``in_game`` flag)
- ``derived/combine_top_speed.csv``      (Combine top speed, yd/s)
- ``/mnt/project_data/conor_downloads/bdb27/combine_results.csv`` (forty,
  draft_year)

Outputs
-------
- ``results/positive_control_diagnostic.csv``
- ``results/logs/04_positive_control_diagnostic.log`` (a copy of stdout)

Deterministic: no randomness, no timestamps in any data row.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]

# Terminal events that close the in-play window (SPEC_STEP2.md §3.6).
TERMINAL_EVENTS: tuple[str, ...] = (
    "tackle", "out_of_bounds", "touchdown", "qb_sack", "qb_kneel", "qb_slide",
    "qb_spike", "safety", "fumble", "field_goal_attempt", "touchback",
    "pass_outcome_incomplete", "pass_outcome_interception",
    "pass_outcome_touchdown",
)

TRACKING_COLUMNS: tuple[str, ...] = ("game_id", "play_id", "nfl_id", "time",
                                     "s", "event")

COMBINE_RESULTS = Path("/mnt/project_data/conor_downloads/bdb27/combine_results.csv")

OUT_CSV = REPO_ROOT / "results" / "positive_control_diagnostic.csv"
OUT_LOG = REPO_ROOT / "results" / "logs" / "04_positive_control_diagnostic.log"

SEASONS: tuple[str, ...] = ("2023", "2024", "2025")

#: Explicit candidate list. The partial 2023 sample is named first because on
#: this host it is the only tracked file that exists; full-season files, if
#: present, are preferred over it (the sample is a subset of 2023 and would
#: otherwise double-count that season).
CANDIDATE_PATHS: tuple[Path, ...] = (
    Path("/mnt/project_data/conor_downloads/bdb27/game_tracking_2023_sample.csv"),
    *tuple(REPO_ROOT / "data" / f"game_tracking_{s}.csv" for s in SEASONS),
    *tuple(REPO_ROOT / "data" / "raw" / f"game_tracking_{s}.csv" for s in SEASONS),
    *tuple(Path.home() / "Downloads" / f"game_tracking_{s}.csv" for s in SEASONS),
    *tuple(Path("/mnt/project_data/conor_downloads/bdb27")
           / f"game_tracking_{s}.csv" for s in SEASONS),
    *tuple(Path("/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111")
           / f"game_tracking_{s}.csv" for s in SEASONS),
)


class Tee:
    """Duplicate stdout writes into the run log (no buffering surprises)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("w", encoding="utf-8")

    def write(self, text: str) -> int:
        sys.__stdout__.write(text)
        self._fh.write(text)
        return len(text)

    def flush(self) -> None:
        sys.__stdout__.flush()
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def locate_game_tracking(candidates: Sequence[Path]) -> list[Path]:
    """Return the tracking files to use, printing every path tried.

    Full-season files win over the partial ``*_sample.csv`` when both exist.
    A file smaller than the header alone is treated as unreadable and reported;
    a genuinely unreadable file raises only when pandas fails to parse it.
    """
    print("Game-tracking paths tried (in order):")
    found: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        key = str(p.expanduser().resolve())
        is_file = p.is_file()
        print(f"  - {p}  [FOUND]" if is_file else f"  - {p}  [absent]")
        if is_file and key not in seen:
            seen.add(key)
            found.append(p)

    if not found:
        print("\nNo game-tracking file found.")
        print("Set the path by placing game_tracking_2023.csv / _2024 / _2025 in")
        print("one of these directories:")
        for d in dict.fromkeys(str(p.parent) for p in candidates):
            print(f"  - {d}")
        print("or edit CANDIDATE_PATHS at the top of this script.")
        raise FileNotFoundError(
            "no game-tracking file found; every path tried is listed above"
        )

    full = [p for p in found if "_sample" not in p.name]
    chosen = full if full else found
    if full and len(chosen) != len(found):
        print("\nFull-season file(s) present; the partial 2023 sample is ignored.")
    print("\nUsing:")
    for p in chosen:
        print(f"  - {p}  ({p.stat().st_size:,} bytes)")
    return chosen


def read_tracking(paths: Sequence[Path]) -> pd.DataFrame:
    """Read the required tracking columns, checking the header first."""
    frames = []
    for path in paths:
        header = pd.read_csv(path, nrows=0)
        cols = list(header.columns)
        missing = [c for c in TRACKING_COLUMNS if c not in cols]
        if missing:
            print(f"\n{path}: columns found: {cols}")
            raise KeyError(
                f"{path} is missing required column(s) {missing}"
            )
        frames.append(pd.read_csv(path, usecols=list(TRACKING_COLUMNS)))
    df = pd.concat(frames, ignore_index=True)
    df["_t"] = pd.to_datetime(df["time"])
    return df


def in_play_mask(df: pd.DataFrame) -> dict:
    """Per-play snap/end windows over every row in the file (SPEC §3.6).

    The window is a property of the play, so markers are taken across all
    tracked players before any player restriction. Counters record every play
    that fell back to its first or last frame.
    """
    keys = ["game_id", "play_id"]
    g = df.groupby(keys, sort=True)
    first = g["_t"].min()
    last = g["_t"].max()

    snap = df.loc[df["event"].eq("ball_snap")].groupby(keys, sort=True)["_t"].min()
    end = df.loc[df["event"].isin(TERMINAL_EVENTS)].groupby(keys, sort=True)["_t"].min()

    plays = first.index
    snap_t = snap.reindex(plays)
    end_t = end.reindex(plays)
    no_snap = int(snap_t.isna().sum())
    no_terminal = int(end_t.isna().sum())
    snap_t = snap_t.fillna(first)
    end_t = end_t.fillna(last)

    idx = pd.MultiIndex.from_frame(df[keys])
    snap_arr = snap_t.reindex(idx).to_numpy()
    end_arr = end_t.reindex(idx).to_numpy()
    mask = (df["_t"].to_numpy() >= snap_arr) & (df["_t"].to_numpy() <= end_arr)

    return {
        "mask": mask,
        "plays": int(len(plays)),
        "no_snap_marker": no_snap,
        "no_terminal_marker": no_terminal,
    }


def per_player_speeds(df: pd.DataFrame, mask: np.ndarray,
                      ids: Iterable[int]) -> pd.DataFrame:
    """max / p95 / p99 in-play ``s`` per player, plus all-frame max."""
    ids = set(int(i) for i in ids)
    in_play = df.loc[mask & df["nfl_id"].isin(ids).to_numpy()]
    rows = []
    for pid, vals in in_play.groupby("nfl_id", sort=True)["s"]:
        a = vals.to_numpy(float)
        a = a[np.isfinite(a)]
        if a.size == 0:
            continue
        rows.append({
            "nfl_id": int(pid),
            "game_max": float(np.max(a)),
            "game_p95": float(np.percentile(a, 95)),   # numpy linear
            "game_p99": float(np.percentile(a, 99)),
            "in_play_frames": int(a.size),
        })
    speeds = pd.DataFrame(rows)

    allframes = df.loc[df["nfl_id"].isin(ids).to_numpy()]
    mx = allframes.groupby("nfl_id", sort=True)["s"].max()
    speeds = speeds.merge(
        mx.rename("game_max_all_frames"), left_on="nfl_id", right_index=True,
        how="left",
    )
    return speeds


def pearson_r(a: Sequence[float], b: Sequence[float]) -> tuple[float, int]:
    """Pairwise-complete Pearson r and the N used."""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    n = int(a.size)
    if n < 3 or float(a.std(ddof=1)) == 0.0 or float(b.std(ddof=1)) == 0.0:
        return float("nan"), n
    return float(np.corrcoef(a, b)[0, 1]), n


def main() -> int:
    print("=" * 72)
    print("Positive-control 40-yard-time diagnostic (Step 2)")
    print("=" * 72)

    tracking_paths = locate_game_tracking(CANDIDATE_PATHS)

    # --- player match: the 115 in-game players -----------------------------
    match = pd.read_csv(REPO_ROOT / "derived" / "player_match_floor2.0.csv")
    for col in ("nfl_id", "in_game"):
        if col not in match.columns:
            print("player_match columns found:", list(match.columns))
            raise KeyError(f"player_match_floor2.0.csv missing column {col!r}")
    in_game_ids = set(match.loc[match["in_game"].astype(bool), "nfl_id"].astype(int))
    print(f"\nplayer_match_floor2.0.csv: {len(match)} rows; "
          f"in_game = {len(in_game_ids)} players")

    df = read_tracking(tracking_paths)
    rows_scanned = int(len(df))
    print(f"tracking rows scanned: {rows_scanned:,}  "
          f"(across {df['game_id'].nunique():,} games)")

    # --- in-play windows ---------------------------------------------------
    win = in_play_mask(df)
    print(f"plays scanned: {win['plays']:,}")
    print(f"plays without ball_snap marker: {win['no_snap_marker']:,} "
          f"of {win['plays']:,} (first frame used)")
    print(f"plays without terminal marker:  {win['no_terminal_marker']:,} "
          f"of {win['plays']:,} (last frame used)")

    # --- restrict to matched players; per-player speed summaries ----------
    tracked_ids = set(df["nfl_id"].astype(int).unique())
    sample_ids = sorted(tracked_ids & in_game_ids)
    print(f"\nplayers in tracking sample: {len(tracked_ids)} tracked, "
          f"{len(sample_ids)} of the {len(in_game_ids)} in_game players matched")

    speeds = per_player_speeds(df, win["mask"], sample_ids)

    # --- Combine side ------------------------------------------------------
    c4 = pd.read_csv(REPO_ROOT / "derived" / "combine_top_speed.csv")
    for col in ("nfl_id", "top_speed"):
        if col not in c4.columns:
            print("combine_top_speed columns found:", list(c4.columns))
            raise KeyError(f"combine_top_speed.csv missing column {col!r}")
    if not COMBINE_RESULTS.is_file():
        print(f"required input not found: {COMBINE_RESULTS}")
        raise FileNotFoundError(f"required input not found: {COMBINE_RESULTS}")
    results = pd.read_csv(
        COMBINE_RESULTS, na_values=["NA", "na", "", " "],
        keep_default_na=True,
    )
    for col in ("nfl_id", "forty", "draft_year"):
        if col not in results.columns:
            print("combine_results columns found:", list(results.columns))
            raise KeyError(f"combine_results.csv missing column {col!r}")
    results["forty"] = pd.to_numeric(results["forty"], errors="coerce")

    players = (
        speeds.merge(c4[["nfl_id", "top_speed"]], on="nfl_id", how="left")
        .merge(results[["nfl_id", "forty", "draft_year"]], on="nfl_id", how="left")
    )
    n_sample = int(len(players))
    n_with_forty = int(players["forty"].notna().sum())
    draft_years = sorted(
        int(y) for y in players.loc[players["forty"].notna(), "draft_year"]
        .dropna().unique()
    )
    forty_min = float(players["forty"].min())
    forty_max = float(players["forty"].max())

    print(f"\nplayers in sample: {n_sample}")
    print(f"players with a 40 time: {n_with_forty} of {n_sample}")
    print(f"draft years: {', '.join(str(y) for y in draft_years)}")
    print(f"forty range: {forty_min:.2f}-{forty_max:.2f} s")
    print("caveats: one partial season (2023 sample); restricted range "
          "(DBs only, 40 times as above); this is a diagnostic, "
          "not the paper's main evidence")

    # --- correlations ------------------------------------------------------
    pairs = [
        ("combine_top_speed_vs_forty", "pearson_r", "top_speed",
         "Combine tracking top speed vs 40-yard time"),
        ("game_in_play_max_vs_forty", "pearson_r", "game_max",
         "Game in-play max speed vs 40-yard time"),
        ("game_in_play_p95_vs_forty", "pearson_r", "game_p95",
         "Game in-play p95 speed vs 40-yard time"),
        ("game_in_play_p99_vs_forty", "pearson_r", "game_p99",
         "Game in-play p99 speed vs 40-yard time"),
    ]

    print("\nCorrelations against the 40-yard time (pairwise complete):")
    out_rows = []
    r_values: dict[str, float] = {}
    for pair, metric, col, label in pairs:
        r, n = pearson_r(players[col], players["forty"])
        r_values[pair] = r
        print(f"  {label}: r = {r:.6f}  N = {n}  (n_sample = {n_sample}, "
              f"n_with_forty = {n_with_forty})")
        out_rows.append({
            "pair": pair, "metric": metric, "r": r, "n_players": n,
            "n_sample": n_sample, "n_with_forty": n_with_forty,
            "forty_min": forty_min, "forty_max": forty_max,
            "draft_years": ";".join(str(y) for y in draft_years),
            "note": (f"{label}; 2023 partial-season sample; 40 times "
                     f"{forty_min:.2f}-{forty_max:.2f} s (restricted range); "
                     f"descriptive diagnostic, not a test"),
        })

    # --- derived ceiling ---------------------------------------------------
    r_a = r_values["combine_top_speed_vs_forty"]
    r_b = r_values["game_in_play_max_vs_forty"]
    ceiling = float(r_a) * float(r_b) if np.isfinite(r_a) and np.isfinite(r_b) else float("nan")
    print("\nCeiling arithmetic (one-factor model):")
    print(f"  r(a) = {r_a:.6f}  (Combine top speed vs forty, N = "
          f"{n_with_forty})")
    print(f"  r(b) = {r_b:.6f}  (game in-play max speed vs forty, N = "
          f"{n_with_forty})")
    print(f"  r(a) * r(b) = {ceiling:.6f}  <- expected ceiling, a derived "
          f"quantity, not a correlation")
    out_rows.append({
        "pair": "expected_ceiling_r_a_times_r_b", "metric": "derived_ceiling",
        "r": ceiling, "n_players": n_with_forty, "n_sample": n_sample,
        "n_with_forty": n_with_forty, "forty_min": forty_min,
        "forty_max": forty_max,
        "draft_years": ";".join(str(y) for y in draft_years),
        "note": ("derived: one-factor expected ceiling = r(a) * r(b), where "
                 "r(a) is Combine top speed vs forty and r(b) is game in-play "
                 "max speed vs forty; not a correlation"),
    })

    # --- sensitivity: all-frame max (printed, not in the CSV) --------------
    r_all, n_all = pearson_r(players["game_max_all_frames"], players["forty"])
    r_max_vs_p99, n_cross = pearson_r(players["game_max"], players["game_p99"])
    print("\nSensitivity (printed only, not a row in the CSV):")
    print(f"  game all-frame max vs forty: r = {r_all:.6f}  N = {n_all}")
    print(f"  game in-play max vs in-play p99: r = {r_max_vs_p99:.6f}  "
          f"N = {n_cross}")

    # --- write the CSV -----------------------------------------------------
    out = pd.DataFrame(out_rows, columns=[
        "pair", "metric", "r", "n_players", "n_sample", "n_with_forty",
        "forty_min", "forty_max", "draft_years", "note",
    ])
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_CSV, index=False, float_format="%.6f")
    print(f"\nWrote {OUT_CSV}")
    print(f"Rows: {len(out)}")
    print("Columns:", ",".join(out.columns))
    return 0


def run() -> int:
    tee = Tee(OUT_LOG)
    original = sys.stdout
    sys.stdout = tee
    try:
        code = main()
        print(f"Log written to {OUT_LOG}")
        return code
    finally:
        tee.flush()
        tee.close()
        sys.stdout = original


if __name__ == "__main__":
    raise SystemExit(run())
