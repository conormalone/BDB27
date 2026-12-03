# Spec — Step 2 write-up (the positive-control finding)

**Status:** binding PM spec for `notes/step2-writeup.md`. Subordinate to
`SPEC.md` §1 (Conor's verbatim task text). No number may appear in the write-up
that is not in a file listed in the evidence map below. No new modelling.

**Trigger:** Conor, 2026-12-03 14:34: "Show me the write up." The document did
not exist; this cycle produces it.

**REVISION 2026-12-03 (PM, per `SPEC_STEP4.md` Part C).** The requirement in §2.5
and closing sentence 3 to state that "the player-level transfer link is not
identifiable here" is **withdrawn**. That claim rested on the invalid
direction-split Combine reliability, not on parallel forms. `notes/step2-writeup.md`
and this spec must report the corrected random-halves reliabilities (with N and
CIs), C2's degenerate status, and one plain sentence on whether C1/C3 carry a
stable player signal. No sentence asserting blanket non-identifiability may
survive. Everything else in this spec stands.

**Audience:** Conor, reading on a phone. Plain prose, short sentences, no
marketing, no em-dash-heavy journalese. 900–1,300 words.

---

## 1. What the document is

A short report of the Step 2 positive control and what it means for the entry.
It is not the final paper, not a Step 4/5 result, and it does not introduce a
claim that was not already committed in `results/`.

## 2. Section plan and the facts each section carries

### §1 What was tested and why (~180 words)

- C4 Combine top speed (smoothed x/y, max over attempt blocks) vs game top
  speed (p95 and p99 over in-play frames). Both are the same physical quantity
  measured two ways, so they ought to correlate strongly if the join and the
  tracking are sound. That is what makes it a positive control.
- It was run on Conor's laptop because the full game tracking is not on this
  host. Source: `results/positive_control.md` (host status, paths tried) and
  `results/positive_control_laptop.md` (the result).
- 115 of 122 Combine DBs matched, 2023–2025, 2,234 player-games.

### §2 The result (~200 words)

Table, verbatim from `results/positive_control_laptop.md`:

| measure | r | 95% CI | N | reps |
|---|---:|---|---:|---:|
| game p95 vs C4 | 0.016195 | [−0.161478, 0.203846] | 115 | 2,000/2,000 |
| game p99 vs C4 | 0.134498 | [−0.060184, 0.312168] | 115 | 2,000/2,000 |

- Context counts from the same file: 114,565 plays scanned, 115/115 players
  found, 293 plays without a snap marker, 204 without a terminal marker, seed
  20261203.
- Say plainly that both intervals span zero and the point estimates are far
  below the pre-specified 0.3 reference bar (printed there as descriptive).

### §3 Why it fails: the ceiling arithmetic (~250 words)

- The join is not broken. Evidence: 115/122 matched, draft years agree, game
  speeds plausible, 2,234 player-games; the *same* laptop run found all 115
  players and scanned 114,565 plays. Sources: `results/positive_control_laptop.md`
  (diagnostics block) and `results/positive_control.md` (C4 side distribution:
  n=115, max 11.86 yd/s < 13).
- Both measures are only moderately related to the externally measured 40-yard
  time: Combine tracking top speed r ≈ −0.38, game max speed r ≈ −0.37.
  **This is Main's diagnostic, reproduced by `code/04_positive_control_diagnostic.py`
  into `results/positive_control_diagnostic.csv`; the write-up quotes the CSV,
  not the chat.** The script prints N and the caveats.
- If two measures share only a common 40-time factor and their specifics are
  independent, the most they can correlate is the product of their validities:
  0.38 × 0.37 ≈ 0.14. Observed p99 = 0.134. Label this an *expected* ceiling
  under a one-factor model, not a hard bound.
- Caveat that must be stated with the diagnostic: 2023 sample only, N = 33
  players matched in the sample (32 with a 40 time, so the correlations are on
  32), 40 times 4.35–4.75 s (restricted range), one partial season. It is a
  diagnostic, not the paper's main evidence.
- Distinguish this validity ceiling (0.14) from the reliability ceiling
  `sqrt(rel_C × rel_G)` in `results/power.csv` (e.g. C4×G1 in 90–120° = 0.632).
  Two different ceilings; do not conflate.

### §4 What it rules out and what it does not (~200 words)

Rules out:

- A broken join or a unit/scale error between the two tracking sources. A
  mis-join would not produce plausible game speeds and a near-zero correlation
  at the same time.
- Treating "game top speed" as a valid proxy for Combine speed ability in this
  dataset.

Does not rule out:

- That other Combine metrics predict game turning. The positive control is one
  pair.
- That C4 (reliable at 0.873) has estimable transfer cells against G1 in the
  two reliable bands and against G5 (ceilings 0.632 and 0.669 in
  `results/power.csv`). No C4–G1 association was computed here; that is Step 5
  and out of scope. Say this in one sentence so "nothing is estimable" is not
  overclaimed.
- Any claim about a population beyond these 115 players.

### §5 What survives for the entry (~180 words)

- The supply claim stands on its own: Combine DBs spend 2.19% of their turns in
  30–60° (32 / 1,463) against 13.26% of game DB turns (7,777 / 58,664), a 6.06×
  ratio. Sources: `results/00_audit.md` §counts, `results/floor2_rebuild_checks.md`.
- The player-level transfer link is not identifiable here: Combine C1 = −0.191,
  C3 = −0.161 (≤ 0, so `cap = NA`), C2 and G4 degenerate; those cells are not
  estimable, which is not the same as a null result. Source:
  `results/reliability.csv`, `results/power.csv`, `results/step3_primary_metrics.md`.
- Game-side reliability is thin: G1 is reliable only in 90–120° (0.457) and
  120–180° (0.349), G5 0.512, and G1 in 30–60° is −0.109 and 60–90° −0.048.
  Source: `results/step3_primary_metrics.md` per-band table.

### §6 Limits (~200 words)

- n = 115 players; the whole design is descriptive at that size.
- Restricted range: DBs only, 40 times 4.35–4.75 s.
- The ceiling diagnostic is a partial season (2023 sample, N = 33/32), not the
  full three-season tracking.
- The laptop artefact reads each tracking file twice (the data dir and
  `data/raw` list the same three files), which doubles frames per player
  (median 52,946) but does not change r, because percentile and max over
  duplicated frames are unchanged. State it; do not overstate the harm.
- No models were run. Nothing here is a mixed model, a transfer matrix or an
  incremental-value estimate.

### Closing: three sentences that carry the argument

Written verbatim at the top of §2 as a bolded lead, and repeated in the verdict
to Main:

1. The positive control is at zero: game top speed against Combine top speed is
   r = 0.016 (p95) and r = 0.134 (p99) across 115 players, and both intervals
   span zero.
2. The join is not the problem. Both speed measures correlate only about −0.37
   with the externally measured 40-yard time, so under a single shared factor
   they can share at most about 0.14, which is what they do.
3. What survives is the supply claim (2.19% of Combine turns in 30–60° against
   13.26% of game turns, 6.06×); the player-level transfer link is not
   identifiable at this sample size with these measures.

## 3. Forbidden

- Any sentence asserting that a null result proves no effect.
- Any invented citation or external literature number.
- Any counterfactual ("we would have found X with more data").
- Promoting an exploratory result to primary.
- Numbers not traceable to a file in §2.
- Changing any existing result file, running any model, or touching
  `notebooks/02_positive_control_laptop.ipynb`.

## 4. Acceptance checks

- [ ] `notes/step2-writeup.md` exists, 900–1,300 words.
- [ ] Every numeric claim maps to a named file; I check each one.
- [ ] `code/04_positive_control_diagnostic.py` runs from the repo root with the
      venv Python, exit 0, deterministic, writes
      `results/positive_control_diagnostic.csv` and a log.
- [ ] The CSV carries r for Combine speed vs 40 time and game max speed vs 40
      time, each with N and the restricted-range note.
- [ ] The write-up's diagnostic numbers equal the CSV to 3 dp.
- [ ] No gates, no new modelling, no existing result file modified.
- [ ] Committed and pushed to `origin/main`, fast-forward.
