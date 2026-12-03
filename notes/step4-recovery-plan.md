# Recovery plan — Step 2/4 cycle (2026-12-03)

**Status:** binding for this recovery cycle. Subordinate to `SPEC.md` §1 (Conor's
verbatim task) and `SPEC_STEP4.md`. Where this plan and `SPEC_STEP4.md` differ,
this plan records the recovery brief's corrections and wins only on those points.

**Trigger:** the 16:46 PM run (`bdb27_link_turn_reliability_step4`) died with the
tree uncommitted; its coder child kept the Step 4 process alive. Nothing is
discarded. The job is verify → finish → commit, not redo.

**Base:** `main` @ `78c1be4` (spec commit, one ahead of `origin/main`).

## What is on disk and what it is

| artefact | origin | status |
|---|---|---|
| `code/05_combine_reliability.py` | dead cycle | run completed 16:37 |
| `code/05b_turn_balance.py` | dead cycle | run completed 17:05 |
| `code/06_step4_mixed_models.py` | dead cycle | **process still running** at plan time |
| `results/reliability.csv`, `results/power.csv` | 05 | regenerated, uncommitted |
| `results/reliability_combine_random_halves.csv` | 05 | new |
| `results/combine_shrinkage_{players,summary}.csv` | 05 | new |
| `results/combine_turn_balance.csv` | 05b | new |
| `results/step2_combine_reliability.md`, `results/logs/05_*.log` | 05 | new |
| `results/mixed_models.csv` | 06 | **absent** — 06 writes only at the end |
| `results/logs/06_*.log`, `06_stdout.log` | 06 | partial, appended live |
| `notes/step2-writeup.md` | 710a4a6 | committed; one paragraph must be corrected |

## Tasks and acceptance

1. **Verify Step 2 reproduces.** Re-run `05_combine_reliability.py`; every numeric
   column of every output CSV must be byte-identical to the 16:37 artefacts.
   Only permitted differences: the two `notes` fields edited in step 2 below.
   Record the diff (empty = reproduced) in `results/logs/07_recovery_verification.log`.

2. **Label, in the data.** C1's number is **not a reliability** (negative, outside
   [0, 1]; random halves differ in turn-direction mix — `combine_turn_balance.csv`).
   The empirical-Bayes decomposition truncates `tau2_between` at **0.000** for
   C1, C2 and C3 (`combine_shrinkage_summary.csv`): no between-player variance is
   detectable at 2–5 turns per player. Both facts go into the `notes` column of
   `reliability_combine_random_halves.csv` and `reliability.csv`, and are already
   stated in `step2_combine_reliability.md`. No numeric value changes.

3. **Correct `notes/step2-writeup.md`.** Delete the sentence "The player-level
   transfer link is not identifiable here" and its paragraph. Replace with the
   accurate statement: at 2–5 turns per player the between-player variance of
   C1/C3 retention is not detectable (τ² truncated at 0; C1's split-half is
   negative and out of range because the halves differ in turn-direction mix),
   which is a design limit of the available turns, not evidence the drills fail
   to measure turning. C4 remains the only Combine metric with estimable
   reliability; its ceilings against G1 (90–120°, 120–180°) and G5 stand. Every
   other number and sentence unchanged; 900–1,300 words.

4. **Finish Step 4.** `results/mixed_models.csv` with the `SPEC_STEP4.md` Part B.5
   columns, one row per cell. C4 cells carry the fitted slopes and CIs (turn
   level) and the player-level G2 cells. C1/C2/C3 cells are present and explicit
   **not-interpretable** rows: `estimate` NA, the τ²=0 reason in `notes`; C1/C3
   slopes are not presented as findings. Bootstrap shortfalls are reported where
   they occurred (C1 G1 198/200; C3 G1 91/200; C3 G5 95/200). No invented table:
   if the model code cannot complete, report the exact stopping point.

5. **Commit and push** fast-forward to `origin/main`, no force.

## Constraints (unchanged)

- Conor's ruling: remove arbitrary limits that stop it running. Every threshold
  is a printed number with its denominator, never a branch.
- Player is the unit of inference; cluster/bootstrap by player; seeds fixed.
- Every number traces to a file in `results/`. No raw rows in notes.
- Do not touch `notebooks/02_positive_control_laptop.ipynb`, `data/`,
  `derived/*.parquet`. No new metrics.

## Roles

PM (me): plan, self-review, validation, commit/push, verdict to Main.
Coder: verification runs, the two `notes`-only edits, the Step 4 finalisation.
Writer: the `notes/step2-writeup.md` paragraph. No one messages Conor.
