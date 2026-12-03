#!/usr/bin/env python3
"""Step 3: choose the primary game metrics from split-half reliability only.

Reads the committed ``results/reliability.csv`` (Step 2), takes the game-side
criterion rows (``scope == "game"``, ``split == "player_game_random"``,
``estimator`` in {``split_half_sb``, ``degenerate``}), and writes one row per
candidate metric G1..G5 with per-band reliabilities, the unweighted mean over
estimable bands, the sample sizes behind each band, a selection status and a
stated reason.

Implements ``SPEC_STEP3.md`` section 2 (mechanical selection) and the column
list in the Step 3 coder brief. No reliability is recomputed, no Combine-game
association is computed, and no threshold gates the run: an unestimable or
degenerate candidate is reported and excluded on a stated reason, and every
count is printed with its denominator.

Outputs
-------
results/step3_primary_metrics.csv
results/logs/03_step3_primary_metrics.log
"""

from __future__ import annotations

import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Paths / configuration
# --------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[1]
RELIABILITY_CSV = REPO_ROOT / "results" / "reliability.csv"
OUTPUT_CSV = REPO_ROOT / "results" / "step3_primary_metrics.csv"
LOG_PATH = REPO_ROOT / "results" / "logs" / "03_step3_primary_metrics.log"

CRITERION_SCOPE = "game"
CRITERION_SPLIT = "player_game_random"
# G1/G2/G5 carry a split-half estimate; G4's rows exist but are labelled
# `degenerate` with reliability NA. Both are the Step 3 criterion rows.
CRITERION_ESTIMATORS: tuple[str, ...] = ("split_half_sb", "degenerate")

BANDS: tuple[str, ...] = ("A", "B", "C", "D")
POOLED_BAND = "G5"
METRICS: tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5")
CANDIDATES: tuple[str, ...] = ("G2", "G3", "G4", "G5")
RANK_SLOTS = 2

ALLOWED_STATUS = {"primary", "exploratory", "dropped", "degenerate"}

REQUIRED_COLUMNS = (
    "scope",
    "metric",
    "band",
    "split",
    "estimator",
    "reliability",
    "n_players",
    "n_players_total",
    "n_turns",
    "notes",
)

OUTPUT_COLUMNS = (
    "metric",
    "band_A_reliability",
    "band_B_reliability",
    "band_C_reliability",
    "band_D_reliability",
    "pooled_reliability",
    "mean_reliability",
    "n_bands_used",
    "n_players_A",
    "n_players_B",
    "n_players_C",
    "n_players_D",
    "n_players_total",
    "n_turns_A",
    "n_turns_B",
    "n_turns_C",
    "n_turns_D",
    "status",
    "rationale",
)

NA = "NA"
FLOAT_DP = 6
REL_TOL = 1e-6
MEAN_TOL = 1e-12
HALF_ULP = 0.5 * 10.0 ** (-FLOAT_DP)

_DEGENERACY_RE = re.compile(
    r"(\d+/\d+ analysis players \([\d.]+%\) have G4 == 0\.0 s)"
)


class InputError(RuntimeError):
    """A required file is missing/unreadable or a required column is absent."""


@dataclass
class MetricRecord:
    """Everything the Step 3 criterion says about one candidate metric."""

    metric: str
    band_rel: dict[str, float | None]
    band_players: dict[str, int | None]
    band_turns: dict[str, int | None]
    band_total: dict[str, int | None]
    band_present: dict[str, bool]
    band_notes: dict[str, str]
    pooled_rel: float | None
    pooled_total: int | None
    mean_rel: float | None
    n_bands_used: int


# --------------------------------------------------------------------------
# I/O helpers
# --------------------------------------------------------------------------
def load_reliability(path: Path) -> list[dict[str, str]]:
    """Load ``results/reliability.csv`` as raw string rows.

    The file uses the literal token ``NA`` for missing values, so everything is
    kept as text and converted only where a number is actually needed.
    """
    if not path.exists():
        raise InputError(
            f"required input not found: {path} (repo root {REPO_ROOT}); "
            f"set RELIABILITY_CSV"
        )
    if not path.is_file():
        raise InputError(f"required input is not a regular file: {path}")
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
            if missing:
                raise InputError(
                    f"{path}: missing required column(s) {missing}; "
                    f"found columns {fieldnames}"
                )
            rows = list(reader)
    except OSError as exc:  # unreadable
        raise InputError(f"cannot read required input {path}: {exc}") from exc
    if not rows:
        raise InputError(f"{path}: no data rows found")
    return rows


def parse_float(text: str) -> float | None:
    """Return a float, or ``None`` for the literal NA / empty token."""
    token = (text or "").strip()
    if token == "" or token.upper() == NA:
        return None
    return float(token)


def parse_int(text: str) -> int | None:
    """Return an int, or ``None`` for the literal NA / empty token."""
    token = (text or "").strip()
    if token == "" or token.upper() == NA:
        return None
    return int(float(token))


def fmt_float(value: float | None) -> str:
    """Format a float at the fixed 6 dp, or the literal NA when None."""
    if value is None:
        return NA
    return f"{value:.{FLOAT_DP}f}"


def fmt_count(value: int | None) -> str:
    """Format a count, or the literal NA when None."""
    if value is None:
        return NA
    return str(value)


# --------------------------------------------------------------------------
# Row extraction
# --------------------------------------------------------------------------
def criterion_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return only the Step 3 criterion rows of the reliability table."""
    return [
        row
        for row in rows
        if row["scope"] == CRITERION_SCOPE
        and row["split"] == CRITERION_SPLIT
        and row["estimator"] in CRITERION_ESTIMATORS
    ]


def index_by_metric_band(
    rows: list[dict[str, str]],
) -> dict[tuple[str, str], dict[str, str]]:
    """Map ``(metric, band)`` to its single criterion row."""
    indexed: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row["metric"], row["band"])
        if key in indexed:
            raise InputError(
                f"duplicate criterion row for metric={key[0]} band={key[1]}"
            )
        indexed[key] = row
    return indexed


def build_metric_record(
    metric: str, indexed: dict[tuple[str, str], dict[str, str]]
) -> MetricRecord:
    """Collect the per-band and pooled values plus denominators for one metric."""
    band_rel: dict[str, float | None] = {}
    band_players: dict[str, int | None] = {}
    band_turns: dict[str, int | None] = {}
    band_total: dict[str, int | None] = {}
    band_present: dict[str, bool] = {}
    band_notes: dict[str, str] = {}

    for band in BANDS:
        row = indexed.get((metric, band))
        band_present[band] = row is not None
        if row is None:
            band_rel[band] = None
            band_players[band] = None
            band_turns[band] = None
            band_total[band] = None
            band_notes[band] = ""
        else:
            band_rel[band] = parse_float(row["reliability"])
            band_players[band] = parse_int(row["n_players"])
            band_turns[band] = parse_int(row["n_turns"])
            band_total[band] = parse_int(row["n_players_total"])
            band_notes[band] = row.get("notes", "")

    pooled_row = indexed.get((metric, POOLED_BAND))
    pooled_rel = parse_float(pooled_row["reliability"]) if pooled_row else None
    pooled_total = parse_int(pooled_row["n_players_total"]) if pooled_row else None

    if metric == POOLED_BAND:
        # G5 is pooled across all bands: exactly one value, no band structure.
        estimable = [pooled_rel] if pooled_rel is not None else []
    else:
        estimable = [band_rel[b] for b in BANDS if band_rel[b] is not None]

    mean_rel = sum(estimable) / len(estimable) if estimable else None

    return MetricRecord(
        metric=metric,
        band_rel=band_rel,
        band_players=band_players,
        band_turns=band_turns,
        band_total=band_total,
        band_present=band_present,
        band_notes=band_notes,
        pooled_rel=pooled_rel,
        pooled_total=pooled_total,
        mean_rel=mean_rel,
        n_bands_used=len(estimable),
    )


# --------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------
def rank_estimable(
    records: dict[str, MetricRecord],
) -> list[MetricRecord]:
    """Rank the G2-G5 candidates that have an estimable mean, best first.

    Deterministic: sort by mean descending, then metric name ascending. No
    threshold and no minimum reliability - every estimable candidate is ranked,
    however low or negative its mean.
    """
    estimable = [
        rec
        for name, rec in records.items()
        if name in CANDIDATES and rec.mean_rel is not None
    ]
    keyed: list[tuple[float, str, MetricRecord]] = []
    for rec in estimable:
        mean = rec.mean_rel
        if mean is None:  # unreachable after the filter above; keeps types honest
            continue
        keyed.append((-float(mean), rec.metric, rec))
    keyed.sort()
    return [rec for _, _, rec in keyed]


def g4_rationale(record: MetricRecord) -> str:
    """Build the G4 reason, copying the source degeneracy counts verbatim."""
    parts: list[str] = []
    for band in BANDS:
        if not record.band_present[band]:
            continue
        match = _DEGENERACY_RE.search(record.band_notes[band])
        if match:
            parts.append(f"band {band}: {match.group(1)}")
    detail = (
        "; ".join(parts) if parts else "source note carries no degeneracy line"
    )
    return (
        f"degenerate: {detail}; zero between-player variance, so split-half "
        "reliability is not estimable and the metric cannot rank players; "
        "turn-level ICC rows are descriptive only and are not substituted"
    )


def assign_status_and_rationale(
    records: dict[str, MetricRecord], ranked: list[MetricRecord]
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Return (selected metrics, status map, rationale map)."""
    selected = [rec.metric for rec in ranked[:RANK_SLOTS]]
    n_ranked = len(ranked)

    status: dict[str, str] = {}
    rationale: dict[str, str] = {}

    for metric in METRICS:
        rec = records[metric]
        n_used = rec.n_bands_used

        if metric == "G1":
            status[metric] = "primary"
            rationale[metric] = (
                "primary by fiat (H1 is about retention); not ranked; "
                f"mean of {n_used} band split-half reliabilities"
            )
        elif metric == "G3":
            status[metric] = "dropped"
            rationale[metric] = (
                "dropped in Step 1: peak deceleration inside the turn needs the "
                "full game-tracking frames, which are not on this host; no proxy "
                "substituted, so there is no reliability to rank"
            )
        elif metric == "G4":
            status[metric] = "degenerate"
            rationale[metric] = g4_rationale(rec)
        elif rec.mean_rel is None:
            status[metric] = "exploratory"
            rationale[metric] = (
                "not estimable on the Step 3 criterion; retained as exploratory"
            )
        elif metric in selected:
            status[metric] = "primary"
            if metric == POOLED_BAND:
                rationale[metric] = (
                    "selected; highest-mean estimable candidate among G2-G5 "
                    "(single pooled all-band split-half value)"
                )
            elif n_ranked < RANK_SLOTS:
                rationale[metric] = (
                    "selected as the only estimable candidate in this slot - "
                    "pair forced by estimability, not by reliability evidence; "
                    f"mean of {n_used} band split-half reliabilities"
                )
            elif n_ranked < len(CANDIDATES):
                rationale[metric] = (
                    f"selected as one of only {n_ranked} estimable candidates "
                    "in G2-G5 - rank forced by estimability, not by a full "
                    f"field; mean of {n_used} band split-half reliabilities"
                )
            else:
                rationale[metric] = (
                    "selected; top-two mean split-half reliability among G2-G5; "
                    f"mean of {n_used} band split-half reliabilities"
                )
        else:
            status[metric] = "exploratory"
            rationale[metric] = (
                "estimable but outside the top two means among G2-G5; "
                f"mean of {n_used} band split-half reliabilities"
            )

    return selected, status, rationale


# --------------------------------------------------------------------------
# Output assembly
# --------------------------------------------------------------------------
def build_output_rows(
    records: dict[str, MetricRecord],
    status: dict[str, str],
    rationale: dict[str, str],
) -> list[dict[str, str]]:
    """Assemble the 5 output rows in fixed order G1..G5."""
    out: list[dict[str, str]] = []
    for metric in METRICS:
        rec = records[metric]

        if metric == "G3":
            # No source rows at all: nothing was measured, so no count is
            # asserted as zero.
            counts_players = {b: None for b in BANDS}
            counts_turns = {b: None for b in BANDS}
            n_players_total: int | None = None
        else:
            counts_players = {
                b: (rec.band_players[b] if rec.band_present[b] else None)
                for b in BANDS
            }
            counts_turns = {
                b: (rec.band_turns[b] if rec.band_present[b] else None)
                for b in BANDS
            }
            totals = [
                rec.band_total[b]
                for b in BANDS
                if rec.band_total[b] is not None
            ]
            if rec.pooled_total is not None:
                totals.append(rec.pooled_total)
            n_players_total = max(totals) if totals else None

        out.append(
            {
                "metric": metric,
                "band_A_reliability": fmt_float(rec.band_rel["A"]),
                "band_B_reliability": fmt_float(rec.band_rel["B"]),
                "band_C_reliability": fmt_float(rec.band_rel["C"]),
                "band_D_reliability": fmt_float(rec.band_rel["D"]),
                "pooled_reliability": fmt_float(rec.pooled_rel),
                "mean_reliability": fmt_float(rec.mean_rel),
                "n_bands_used": str(rec.n_bands_used),
                "n_players_A": fmt_count(counts_players["A"]),
                "n_players_B": fmt_count(counts_players["B"]),
                "n_players_C": fmt_count(counts_players["C"]),
                "n_players_D": fmt_count(counts_players["D"]),
                "n_players_total": fmt_count(n_players_total),
                "n_turns_A": fmt_count(counts_turns["A"]),
                "n_turns_B": fmt_count(counts_turns["B"]),
                "n_turns_C": fmt_count(counts_turns["C"]),
                "n_turns_D": fmt_count(counts_turns["D"]),
                "status": status[metric],
                "rationale": rationale[metric],
            }
        )
    return out


def verify(rows: list[dict[str, str]], records: dict[str, MetricRecord]) -> None:
    """Assert reconciliation, status domain and row/column shape."""
    assert len(rows) == 5, f"expected 5 output rows, got {len(rows)}"
    assert [r["metric"] for r in rows] == list(METRICS), "row order must be G1..G5"
    assert list(rows[0].keys()) == list(OUTPUT_COLUMNS), "column order mismatch"

    for row in rows:
        metric = row["metric"]
        rec = records[metric]

        # Per-band value equals the source reliability to 1e-6.
        for band in BANDS:
            source = rec.band_rel[band]
            written = row[f"band_{band}_reliability"]
            if source is None:
                assert written == NA, f"{metric}/{band}: expected NA, got {written}"
            else:
                assert abs(float(written) - source) <= REL_TOL, (
                    f"{metric}/{band}: written {written} != source {source}"
                )

        # Pooled value equals the source pooled reliability to 1e-6.
        if rec.pooled_rel is None:
            assert row["pooled_reliability"] == NA
        else:
            assert abs(float(row["pooled_reliability"]) - rec.pooled_rel) <= REL_TOL

        # Mean equals the unweighted mean of the values that entered it, and
        # n_bands_used is their count. The source values are already 6 dp, so
        # the printed band values are the exact inputs; the mean is then written
        # at 6 dp, so it is checked twice: exactly (1e-12) against the
        # unrounded mean, and within half a unit in the last place as printed.
        if metric == POOLED_BAND:
            listed = (
                [float(row["pooled_reliability"])]
                if row["pooled_reliability"] != NA
                else []
            )
        else:
            listed = [
                float(row[f"band_{b}_reliability"])
                for b in BANDS
                if row[f"band_{b}_reliability"] != NA
            ]
        assert int(row["n_bands_used"]) == len(listed), (
            f"{metric}: n_bands_used {row['n_bands_used']} != {len(listed)}"
        )
        if listed:
            recomputed = sum(listed) / len(listed)
            assert rec.mean_rel is not None
            assert abs(rec.mean_rel - recomputed) <= MEAN_TOL, (
                f"{metric}: stored mean {rec.mean_rel} != {recomputed}"
            )
            assert abs(float(row["mean_reliability"]) - recomputed) <= (
                HALF_ULP + MEAN_TOL
            ), (
                f"{metric}: printed mean {row['mean_reliability']} is not the "
                f"6 dp rounding of {recomputed}"
            )
        else:
            assert row["mean_reliability"] == NA, (
                f"{metric}: expected NA mean, got {row['mean_reliability']}"
            )

        assert row["status"] in ALLOWED_STATUS, (
            f"{metric}: status {row['status']} outside {sorted(ALLOWED_STATUS)}"
        )


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def render_table(rows: list[dict[str, str]]) -> list[str]:
    """Render a fixed-width text table for the log."""
    headers = ["metric", "A", "B", "C", "D", "pooled", "mean", "nb", "status"]
    lines = ["  ".join(f"{h:>9}" for h in headers)]
    for row in rows:
        cells = [
            f"{row['metric']:>9}",
            f"{row['band_A_reliability']:>9}",
            f"{row['band_B_reliability']:>9}",
            f"{row['band_C_reliability']:>9}",
            f"{row['band_D_reliability']:>9}",
            f"{row['pooled_reliability']:>9}",
            f"{row['mean_reliability']:>9}",
            f"{row['n_bands_used']:>9}",
            f"{row['status']:>9}",
        ]
        lines.append("  ".join(cells))
    return lines


def per_candidate_lines(
    rows: list[dict[str, str]], records: dict[str, MetricRecord]
) -> list[str]:
    """One denominator line per candidate, printed in full."""
    lines: list[str] = []
    for metric in METRICS:
        rec = records[metric]
        out_row = next(r for r in rows if r["metric"] == metric)
        if metric == "G3":
            lines.append(
                f"  G3: no reliability rows - dropped in Step 1 (missing input); "
                f"n_players/n_turns not applicable"
            )
            continue
        parts = []
        for band in BANDS:
            if not rec.band_present[band]:
                continue
            parts.append(
                f"{band}: n_players {rec.band_players[band]}"
                f"/{rec.band_total[band]}, n_turns {rec.band_turns[band]}"
            )
        tail = (
            f"n_players_total {out_row['n_players_total']}"
            f" | n_bands_used {rec.n_bands_used}"
            f" | mean {out_row['mean_reliability']}"
        )
        if metric == POOLED_BAND:
            tail += " | pooled-only metric (no band rows)"
        body = "; ".join(parts) if parts else "no per-band rows"
        lines.append(f"  {metric}: {body} | {tail}")
    return lines


def build_log(
    rows: list[dict[str, str]],
    records: dict[str, MetricRecord],
    ranked: list[MetricRecord],
    selected: list[str],
) -> list[str]:
    """Compose the log: table, denominators, ranking, caveat, G4 notes."""
    lines: list[str] = [
        "Step 3 - primary game metric selection (reliability only)",
        f"input : {RELIABILITY_CSV}",
        f"criterion: scope={CRITERION_SCOPE} split={CRITERION_SPLIT} "
        f"estimator in {list(CRITERION_ESTIMATORS)}",
        "",
        "TABLE (reliability at 6 dp; NA = not estimable)",
    ]
    lines.extend(render_table(rows))
    lines.append("")
    lines.append("PER-CANDIDATE DENOMINATORS")
    lines.extend(per_candidate_lines(rows, records))
    lines.append("")
    lines.append("RANKED ESTIMABLE LIST (G2-G5, mean split-half reliability)")
    if ranked:
        for position, rec in enumerate(ranked, start=1):
            lines.append(
                f"  {position}. {rec.metric}: mean {fmt_float(rec.mean_rel)}"
                f" (n_bands_used {rec.n_bands_used})"
            )
    else:
        lines.append("  none - no candidate among G2-G5 has an estimable mean")
    lines.append("")
    lines.append(
        f"SELECTED PAIR: {', '.join(selected) if selected else 'none'}"
        f"  (n estimable G2-G5 = {len(ranked)} of {len(CANDIDATES)})"
    )
    lines.append("")
    if len(ranked) < len(CANDIDATES):
        lines.append(
            "CAVEAT: pair forced by estimability, not by reliability evidence "
            f"({len(ranked)} of {len(CANDIDATES)} candidates in G2-G5 had an "
            "estimable mean)."
        )
        lines.append("")
    lines.append("G4 DEGENERACY NOTES (verbatim from results/reliability.csv)")
    for band in BANDS:
        if records["G4"].band_present[band]:
            lines.append(f"  band {band}: {records['G4'].band_notes[band]}")
    lines.append("")
    lines.append(f"Rows written: {len(rows)} (G1-G5) -> {OUTPUT_CSV}")
    return lines


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    try:
        raw_rows = load_reliability(RELIABILITY_CSV)
        crit = criterion_rows(raw_rows)
        indexed = index_by_metric_band(crit)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"ERROR: malformed value in {RELIABILITY_CSV}: {exc}", file=sys.stderr)
        return 2

    records = {metric: build_metric_record(metric, indexed) for metric in METRICS}
    ranked = rank_estimable(records)
    selected, status, rationale = assign_status_and_rationale(records, ranked)
    rows = build_output_rows(records, status, rationale)
    verify(rows, records)

    log_text = "\n".join(build_log(rows, records, ranked, selected)) + "\n"

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(OUTPUT_COLUMNS), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)

    LOG_PATH.write_text(log_text, encoding="utf-8")
    sys.stdout.write(log_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
