#!/usr/bin/env python
"""Turn-direction balance diagnostic for the Combine retention metrics (C1-C3).

Recomputes the pooled residuals defined in ``metrics.md`` —

    log(apex_retention) ~ 1 + entry_speed + abs_turn_angle

on all 1,463 Combine turns — signs each turn by ``turn_angle`` (>0 positive,
else negative), and reports, per metric drill, how the turns and the residuals
are split across turn directions and across players. This is the evidence
behind the "random halves are not parallel forms for C1" statement in
``results/step2_combine_reliability.md``.

Run from the repo root:

    ./.venv/bin/python code/05b_turn_balance.py

Writes ``results/combine_turn_balance.csv``. No gates: every count is printed
with its denominator. The only raises are a required input that is missing
(every path tried is named), an unreadable file, or a required column that is
absent (columns found are printed first).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "derived"
RESULTS = ROOT / "results"
RESULTS.mkdir(parents=True, exist_ok=True)

COMBINE_TURNS = DERIVED / "combine_turns_floor2.0.parquet"
OUT_BALANCE = RESULTS / "combine_turn_balance.csv"

DRILLS = {
    "C1": "THREE_CONE_DRILL",
    "C2": "SHORT_SHUTTLE",
    "C3": "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION",
}

REQUIRED_COLS = (
    "nfl_id", "drill_name", "turn_angle", "entry_speed", "abs_turn_angle",
    "apex_retention", "regain_exhausted",
)

COLUMNS = [
    "metric", "drill", "n_turns", "n_players", "n_pos_turns", "n_neg_turns",
    "n_players_both_signs", "n_players_one_each", "n_players_single_sign",
    "mean_resid_pos", "mean_resid_neg", "diff_pos_minus_neg", "notes",
]


def require_file(path: Path, what: str) -> None:
    """Raise naming every path tried when a required input is absent."""
    if not path.is_file():
        raise FileNotFoundError(f"{what} not found. Paths tried: {path}")


def require_columns(df: pd.DataFrame, cols, what: str) -> None:
    """Raise when a required column is absent, printing the columns found."""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise KeyError(
            f"{what} missing required column(s) {missing}; found {list(df.columns)}"
        )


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
    print("Pooled OLS on all Combine turns: log(apex_retention) ~ 1 + "
          "entry_speed + abs_turn_angle")
    print(f"  n = {len(combine):,}; coefficients = {np.round(beta, 6).tolist()}")
    print(f"  residual mean {resid.mean():.3e}; sd (ddof=1) "
          f"{resid.std(ddof=1):.6f}")
    return resid


def modal_mix(counts: pd.DataFrame) -> tuple[int, int, int]:
    """Most common (n_neg, n_pos) player composition and how many players share it."""
    mix = counts.groupby(["n_neg", "n_pos"], sort=True).size()
    if mix.empty:
        return 0, 0, 0
    top = mix.max()
    # deterministic tie-break: smallest (n_neg, n_pos)
    candidates = sorted(idx for idx, c in mix.items() if c == top)
    n_neg, n_pos = candidates[0]
    return int(n_neg), int(n_pos), int(top)


def balance_row(metric: str, drill: str, sub: pd.DataFrame) -> dict:
    """One metric's direction-balance row."""
    sub = sub.copy()
    sub["_pos"] = sub["turn_angle"].to_numpy(float) > 0.0
    sub["_neg"] = ~sub["_pos"]

    n_turns = int(len(sub))
    n_pos = int(sub["_pos"].sum())
    n_neg = int(sub["_neg"].sum())

    counts = (sub.groupby("nfl_id", sort=True)
              .agg(n_pos=("_pos", "sum"), n_neg=("_neg", "sum"))
              .reset_index())
    # means of residuals by direction within player (NaN when a direction is absent)
    grouped = sub.groupby(["nfl_id", "_pos"], sort=True)["_resid"].mean().unstack()
    grouped = grouped.reindex(columns=[True, False])
    per = counts.merge(
        grouped.rename(columns={True: "resid_pos", False: "resid_neg"}),
        on="nfl_id", how="left", sort=True,
    )

    both = (per["n_pos"] > 0) & (per["n_neg"] > 0)
    one_each = (per["n_pos"] == 1) & (per["n_neg"] == 1)
    single = ~both

    resid_pos = sub.loc[sub["_pos"], "_resid"].to_numpy(float)
    resid_neg = sub.loc[sub["_neg"], "_resid"].to_numpy(float)
    mean_pos = float(np.mean(resid_pos)) if resid_pos.size else math.nan
    mean_neg = float(np.mean(resid_neg)) if resid_neg.size else math.nan
    diff = (mean_pos - mean_neg
            if math.isfinite(mean_pos) and math.isfinite(mean_neg) else math.nan)

    n_neg_modal, n_pos_modal, n_modal = modal_mix(per[["n_neg", "n_pos"]])
    n_players = int(per["nfl_id"].nunique())

    if metric == "C1":
        notes = (
            f"typical player mix {n_neg_modal} neg + {n_pos_modal} pos "
            f"({n_modal}/{n_players} players); {int(one_each.sum())}/{n_players} "
            f"players have exactly one turn per direction"
        )
    elif metric == "C2":
        n_null = int(sub["regain_exhausted"].fillna(False).astype(bool).sum())
        notes = (
            f"{n_null}/{n_turns} turns have a null regain (regain_exhausted) and "
            f"are dropped from the C2 player value; C2 is degenerate (see "
            f"results/reliability_combine_random_halves.csv); "
            f"{int(one_each.sum())}/{n_players} players have exactly one turn "
            f"per direction"
        )
    else:
        notes = (
            f"{int(one_each.sum())}/{n_players} players have exactly one turn "
            f"per direction, so a random half-split is effectively the "
            f"direction split"
        )

    return {
        "metric": metric,
        "drill": drill,
        "n_turns": n_turns,
        "n_players": n_players,
        "n_pos_turns": n_pos,
        "n_neg_turns": n_neg,
        "n_players_both_signs": int(both.sum()),
        "n_players_one_each": int(one_each.sum()),
        "n_players_single_sign": int(single.sum()),
        "mean_resid_pos": mean_pos,
        "mean_resid_neg": mean_neg,
        "diff_pos_minus_neg": diff,
        "notes": notes,
    }


def main() -> None:
    """Build the direction-balance table."""
    print("=" * 78)
    print("Turn-direction balance diagnostic (C1-C3)")
    print("=" * 78)
    print("No gates: every count is printed with its denominator.")

    require_file(COMBINE_TURNS, "Combine turns parquet")
    combine = pd.read_parquet(COMBINE_TURNS)
    require_columns(combine, REQUIRED_COLS, "Combine turns parquet")
    combine = combine.copy()
    combine["nfl_id"] = combine["nfl_id"].astype(int)
    print(f"Combine turns {COMBINE_TURNS.name}: {len(combine):,} rows / "
          f"{combine['nfl_id'].nunique()} players")
    print()

    combine["_resid"] = pooled_residuals(combine)
    print()

    rows = []
    for metric, drill in DRILLS.items():
        sub = combine[combine["drill_name"] == drill]
        row = balance_row(metric, drill, sub)
        rows.append(row)

    df = pd.DataFrame(rows)[COLUMNS]
    df.to_csv(OUT_BALANCE, index=False, float_format="%.6f", na_rep="NA")

    with pd.option_context("display.width", 200, "display.max_columns", None):
        print(df.to_string(index=False, na_rep="NA"))
    print()
    print(f"Wrote {OUT_BALANCE.relative_to(ROOT)} ({len(df)} rows)")


if __name__ == "__main__":
    main()
