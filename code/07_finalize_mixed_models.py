#!/usr/bin/env python
"""Finalise the Step 4 mixed-model table — assembly only.

Reads the verbatim run output ``results/logs/mixed_models_raw_fits.csv`` and
writes:

- ``results/mixed_models.csv`` (one row per combine_metric x game_metric x band)
- ``results/step4_readout.md`` (built from the final CSV only)
- ``results/logs/07_finalize.log``

No model is refitted and no number is recomputed. C1/C2/C3 rows are marked
NOT INTERPRETABLE because ``tau2_between`` truncated at 0.000; their fitted
slopes stay in the raw-fits file and are not findings.

Run from the repo root:

    ./.venv/bin/python code/07_finalize_mixed_models.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
LOGS = RESULTS / "logs"
RAW = LOGS / "mixed_models_raw_fits.csv"
SHRINK = RESULTS / "combine_shrinkage_summary.csv"
OUT_CSV = RESULTS / "mixed_models.csv"
OUT_MD = RESULTS / "step4_readout.md"
OUT_LOG = LOGS / "07_finalize.log"

COLUMNS = [
    "combine_metric", "game_metric", "band", "estimate", "ci_low", "ci_high",
    "n_players", "n_turns", "level", "converged", "notes", "model_structure",
    "elapsed_s", "boot_ci_low", "boot_ci_high", "n_boot_estimable",
    "reliability_combine", "estimate_disattenuated", "ci_low_disattenuated",
    "ci_high_disattenuated", "secondary",
]

FLOAT_COLS = [
    "estimate", "ci_low", "ci_high", "elapsed_s", "boot_ci_low",
    "boot_ci_high", "reliability_combine", "estimate_disattenuated",
    "ci_low_disattenuated", "ci_high_disattenuated",
]
INT_COLS = ["n_players", "n_turns", "n_boot_estimable"]

COMBINE_ORDER = ["C1", "C2", "C3", "C4_top_speed"]
GAME_ORDER = ["G1", "G5", "G2"]
BAND_ORDER = ["A", "B", "C", "D", "all"]

DISATT = ["estimate_disattenuated", "ci_low_disattenuated",
          "ci_high_disattenuated"]
NOT_INTERPRETABLE = ["C1", "C2", "C3"]

LOG_LINES: list[str] = []


def say(msg: str = "") -> None:
    """Print and buffer one log line."""
    print(msg)
    LOG_LINES.append(str(msg))


def require(path: Path, what: str) -> None:
    """Raise with the path when a required input is missing."""
    if not path.is_file():
        raise FileNotFoundError(f"{what} not found: {path}")


def fmt_ci(lo: str, hi: str) -> str:
    """Format a 95% CI from string fields, or NA."""
    if lo == "" or hi == "":
        return "NA"
    return f"[{float(lo):.3f}, {float(hi):.3f}]"


def fmt_int(x) -> str:
    """Format a nullable count, NA when missing."""
    return "NA" if pd.isna(x) else str(int(x))


def main() -> None:
    say("=" * 78)
    say("Step 4 — finalise mixed-model table (assembly only)")
    say("=" * 78)
    require(RAW, "raw mixed-model fits")
    require(SHRINK, "Combine shrinkage summary")

    raw = pd.read_csv(RAW, dtype=str, keep_default_na=False)
    for c in COLUMNS:
        if c not in raw.columns:
            raise KeyError(f"raw fits missing column {c}; found {list(raw.columns)}")
    say(f"Raw fits: {len(raw)} rows ({raw['secondary'].eq('True').sum()} secondary)")

    shrink = pd.read_csv(SHRINK, dtype=str, keep_default_na=False)
    tau2 = {}
    tau2_raw = {}
    for _, s in shrink.iterrows():
        m = str(s["metric"])
        tau2[m] = float(s["tau2_between"])
        tau2_raw[m] = float(s["tau2_between_raw"])
    say("tau2_between (truncated / raw): " + "; ".join(
        f"{m} {tau2[m]:.3f} / {tau2_raw[m]:.6f}" for m in NOT_INTERPRETABLE))

    # C2 denominators (for the not-interpretable note): turns / players.
    rh = pd.read_csv(RESULTS / "reliability_combine_random_halves.csv",
                     dtype=str, keep_default_na=False)
    c2rh = rh[rh["metric"] == "C2"].iloc[0]
    c2_denoms = (f"{c2rh['n_turns']} turns / {c2rh['n_players_total']} players "
                 f"({c2rh['n_players']} estimable at k>=2)")

    bases = raw[raw["secondary"] == "False"].copy()
    secondaries = raw[raw["secondary"] == "True"].copy()

    # Collapse each cell: base row + the secondary row's disattenuated fields.
    out_rows: list[pd.Series] = []
    n_secondary_copied = 0
    for _, b in bases.iterrows():
        row = b.copy()
        match = secondaries[
            (secondaries["combine_metric"] == b["combine_metric"])
            & (secondaries["game_metric"] == b["game_metric"])
            & (secondaries["band"] == b["band"])
        ]
        if len(match) > 1:
            raise RuntimeError(
                f"more than one secondary row for {b['combine_metric']} "
                f"{b['game_metric']} {b['band']}")
        if len(match) == 1:
            s = match.iloc[0]
            for c in DISATT:
                row[c] = s[c]
            n_secondary_copied += 1
        row["secondary"] = "FALSE"
        out_rows.append(row)

    final = pd.DataFrame(out_rows).reset_index(drop=True)
    say(f"Base cells: {len(bases)}; secondary rows folded in: "
        f"{n_secondary_copied}; secondary rows dropped: {len(secondaries)}")

    # C4 identity check against the raw base row before any formatting.
    c4 = final[final["combine_metric"] == "C4_top_speed"]
    for _, f in c4.iterrows():
        r = bases[
            (bases["combine_metric"] == f["combine_metric"])
            & (bases["game_metric"] == f["game_metric"])
            & (bases["band"] == f["band"])
        ].iloc[0]
        for c in COLUMNS:
            if c in DISATT or c == "secondary":
                continue
            if f[c] != r[c]:
                raise AssertionError(
                    f"C4 numeric identity broken: {f['game_metric']} {f['band']} "
                    f"column {c}: {f[c]!r} != {r[c]!r}")
    say(f"C4_top_speed rows: {len(c4)}; every non-disattenuated field equals "
        "the raw base row")

    # C1/C2/C3: slopes are not interpretable (tau2_between truncated at 0).
    for i, row in final[final["combine_metric"].isin(NOT_INTERPRETABLE)].iterrows():
        m = row["combine_metric"]
        if m == "C2":
            prefix = (
                f"NOT INTERPRETABLE: tau2_between={tau2[m]:.3f} "
                f"(truncated from raw {tau2_raw[m]:.6f}) — no between-player "
                "variance detectable at 2-5 Combine turns per player; C2 is "
                "degenerate and no model was fitted "
                f"(denominators: {c2_denoms}, "
                "results/reliability_combine_random_halves.csv). "
            )
        else:
            prefix = (
                f"NOT INTERPRETABLE: tau2_between={tau2[m]:.3f} "
                f"(truncated from raw {tau2_raw[m]:.6f}) — no between-player "
                "variance detectable at 2-5 Combine turns per player; fitted "
                "slope kept in results/logs/mixed_models_raw_fits.csv, not a "
                "finding. "
            )
        for c in ["estimate", "ci_low", "ci_high", "boot_ci_low",
                  "boot_ci_high"] + DISATT:
            final.at[i, c] = ""
        final.at[i, "notes"] = prefix + str(row["notes"])
    say("C1/C2/C3 slopes replaced with NA and notes prefixed NOT INTERPRETABLE")

    # Sorting and dtypes.
    final["combine_metric"] = pd.Categorical(
        final["combine_metric"], COMBINE_ORDER, ordered=True)
    final["game_metric"] = pd.Categorical(final["game_metric"], GAME_ORDER,
                                          ordered=True)
    final["band"] = pd.Categorical(final["band"], BAND_ORDER, ordered=True)
    final = final.sort_values(
        ["combine_metric", "game_metric", "band"], kind="mergesort"
    ).reset_index(drop=True)
    final["combine_metric"] = final["combine_metric"].astype(str)
    final["game_metric"] = final["game_metric"].astype(str)
    final["band"] = final["band"].astype(str)

    for c in FLOAT_COLS:
        final[c] = pd.to_numeric(final[c], errors="coerce").astype(float)
    for c in INT_COLS:
        final[c] = pd.to_numeric(final[c], errors="coerce").astype("Int64")

    final = final[COLUMNS]
    final.to_csv(OUT_CSV, index=False, float_format="%.6f", na_rep="")
    say(f"Wrote {OUT_CSV.relative_to(ROOT)}: {len(final)} rows "
        f"(expected 36 from {len(bases)} base cells)")

    # ---------------------------------------------------------------- readout
    readout = final
    lines: list[str] = []
    lines.append("# Step 4 — Combine metric × game outcome mixed models")
    lines.append("")
    lines.append(
        f"Assembly of the Step 4 run: {len(raw)} raw fit rows collapsed to "
        f"{len(final)} cells (one row per Combine metric × game metric × band). "
        "Numbers are read from `results/mixed_models.csv`; nothing is refitted."
    )
    lines.append("")

    lines.append("## C4_top_speed — the only interpretable Combine metric")
    lines.append("")
    lines.append("| game | band | level | estimate | 95% CI | N players | "
                 "N turns | structure | converged |")
    lines.append("|---|---|---|---:|---|---:|---:|---|---|")
    c4o = readout[readout["combine_metric"] == "C4_top_speed"]
    for _, r in c4o.iterrows():
        lines.append(
            f"| {r['game_metric']} | {r['band']} | {r['level']} | "
            f"{r['estimate']:.3f} | {fmt_ci(r['ci_low'], r['ci_high'])} | "
            f"{fmt_int(r['n_players'])} | {fmt_int(r['n_turns'])} | "
            f"{r['model_structure']} | {r['converged']} |"
        )
    lines.append("")
    lines.append(
        f"C4_top_speed reliability is {c4o['reliability_combine'].iloc[0]:.3f}; "
        "the disattenuated slope (primary estimate ÷ √reliability) is carried "
        "in the CSV columns `estimate_disattenuated`, `ci_low_disattenuated`, "
        "`ci_high_disattenuated` and is labelled secondary in the raw fits."
    )
    lines.append("")

    lines.append("## Not interpretable (tau2_between = 0)")
    lines.append("")
    lines.append(
        "At 2–5 Combine turns per player the between-player variance truncates "
        "at 0.000 for C1, C2 and C3, so none of these slopes is a finding. "
        "They are retained in `results/mixed_models_raw_fits.csv` for "
        "completeness and blanked here."
    )
    lines.append("")
    lines.append("| metric | game | band | N players | N turns | structure | "
                 "converged |")
    lines.append("|---|---|---|---:|---:|---|---|")
    ni = readout[readout["combine_metric"].isin(NOT_INTERPRETABLE)]
    for _, r in ni.iterrows():
        lines.append(
            f"| {r['combine_metric']} | {r['game_metric']} | {r['band']} | "
            f"{fmt_int(r['n_players'])} | {fmt_int(r['n_turns'])} | "
            f"{r['model_structure'] or 'not fitted'} | {r['converged']} |"
        )
    lines.append("")
    c2 = readout[readout["combine_metric"] == "C2"].iloc[0]
    lines.append(
        "C2 is degenerate (27/28 players at 0.0 s, 96.4%, two distinct values), "
        "so it has no fitted model at all."
    )
    lines.append("")

    lines.append("## Convergence and simplification record")
    lines.append("")
    lines.append("| metric | game | structure | cells | converged | "
                 "max elapsed (s) |")
    lines.append("|---|---|---|---:|---:|---:|")
    rec = (readout.groupby(["combine_metric", "game_metric"], sort=False)
           .agg(structure=("model_structure", lambda s: "/".join(sorted(set(s)))),
                cells=("model_structure", "size"),
                converged=("converged", lambda s: int((s == "True").sum())),
                elapsed=("elapsed_s", "max"))
           .reset_index())
    for _, r in rec.iterrows():
        struct = r["structure"] or "not fitted"
        elapsed = "NA" if pd.isna(r["elapsed"]) else f"{r['elapsed']:.1f}"
        lines.append(
            f"| {r['combine_metric']} | {r['game_metric']} | {struct} | "
            f"{int(r['cells'])} | {int(r['converged'])}/{int(r['cells'])} | "
            f"{elapsed} |"
        )
    lines.append("")
    c4g1 = c4o[c4o["game_metric"] == "G1"].iloc[0]
    c1g5 = readout[(readout["combine_metric"] == "C1")
                   & (readout["game_metric"] == "G5")].iloc[0]
    full_try = re.search(r"full ([\d.]+)s not converged", str(c4g1["notes"]))
    full_txt = (f"{full_try.group(1)} s" if full_try else "the wall cap")
    c1g5_try = re.search(r"full ([\d.]+)s not converged", str(c1g5["notes"]))
    c1g5_txt = (f" (full failed after {c1g5_try.group(1)} s)"
                if c1g5_try else "")
    lines.append(
        "C4_top_speed G1 could not fit the full random-effects structure "
        f"(full not converged after {full_txt}; {c4g1['model_structure']} used, "
        "random slope dropped, game intercept kept). C1 G5 also used "
        f"no_random_slope{c1g5_txt}. All other fitted turn models (C1 G1, "
        "C3 G1, C3 G5 and C4 G5) used the full structure; the C1/C3 fits "
        "report boundary warnings and their estimates are not interpretable "
        "for the reason above. G2 cells use player-level OLS. No fixed effect "
        "was changed by any simplification."
    )
    lines.append("")

    lines.append("## Bootstrap shortfall")
    lines.append("")
    short_lines = 0
    for _, r in readout.iterrows():
        if r["notes"] == "" or pd.isna(r["n_boot_estimable"]):
            continue
        note = str(r["notes"])
        marker = "bootstrap: "
        if marker not in note:
            continue
        seg = note.split(marker, 1)[1]
        head = seg.split(" estimable", 1)[0]
        num = head.split("/")[0].strip()
        if int(num) < 200:
            lines.append(
                f"- {r['combine_metric']} {r['game_metric']} {r['band']}: "
                f"{num}/200 bootstrap resamples estimable "
                f"({200 - int(num)} short of 200)."
            )
            short_lines += 1
    if short_lines == 0:
        lines.append("- None: every turn-level cell reached 200/200.")
    c2_no_boot = int((readout["combine_metric"] == "C2").sum())
    lines.append(
        f"- C2: {c2_no_boot} cells carry n_boot_estimable = 0 because C2 is "
        "degenerate and no model was fitted (see the table above)."
    )
    lines.append("")

    lines.append("## What is and is not detectable")
    lines.append("")
    excl = []
    for _, r in c4o.iterrows():
        if r["ci_low"] > 0 or r["ci_high"] < 0:
            excl.append(f"{r['game_metric']} {r['band']}")
    excl_txt = (", ".join(excl) if excl else "none")
    lines.append(
        "C4_top_speed is the only Combine metric whose reliability is "
        "estimable, so it is the only one whose slope can be read as a "
        "possible effect. C4 intervals that exclude zero: " + excl_txt +
        "; every other C4 interval includes zero. That is descriptive only: "
        "nine C4 cells were examined with no multiplicity control, so a single "
        "interval excluding zero is not a finding. For C1, C2 and C3 the "
        "between-player variance truncates at 0.000, so their slopes are left "
        "blank here: that is a limit of the 2–5 turns available per player, "
        "not evidence that the drills fail to measure turning."
    )
    lines.append("")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    say(f"Wrote {OUT_MD.relative_to(ROOT)}")

    OUT_LOG.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
    say(f"Wrote {OUT_LOG.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
