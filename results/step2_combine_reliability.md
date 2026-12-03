# Step 2 — corrected Combine-side reliability (C1, C2, C3)

Random-halves split-half reliability (200 repeats, seed 20261203+r) with a 2,000-rep player bootstrap (seed 20261203+100000+b). This replaces the direction and turn-order splits, which were not parallel forms.

## Reliability

| metric | estimator | players (estimable/total) | turns | reliability | 95% CI | mean r | k median (range) |
|---|---|---:|---:|---:|---|---:|---|
| C1 | split_half_sb | 24/24 | 112 | -1.366 | [-3.301, -0.993] | -0.393 | 4 (3–10) |
| C2 | degenerate | 23/28 | 61 | NA (degenerate) | NA | NA | 2 (1–4) |
| C3 | split_half_sb | 59/71 | 133 | -0.114 | [-0.490, 0.334] | -0.054 | 2 (1–3) |

C2 is flagged degenerate: 27/28 players at 0.0 s (96.4%), distinct values 2 (all but at most one player share one value); raw SB mean -0.095238 from 110/200 finite splits; raw bootstrap 95% CI [-0.330, -0.095]; null regains dropped 9 (70 turns -> 61); tau2_between truncated at 0.000 from raw -0.013160: no between-player variance detectable at 2-5 turns per player. Its reliability is reported as NA; the raw split-half value is printed in the log and is not used downstream.

## k distribution (players per turn count)

- C1: k min/median/mean/max = 3/4.0/4.67/10; players with k=1: 0 of 24.
- C2: k min/median/mean/max = 1/2.0/2.18/4; players with k=1: 5 of 28.
- C3: k min/median/mean/max = 1/2.0/1.87/3; players with k=1: 12 of 71.

## Shrinkage constants (empirical Bayes / James–Stein)

| metric | sigma2_within | tau2_raw | tau2 | mu | lambda median | k median | truncated |
|---|---:|---:|---:|---:|---:|---:|---|
| C1 | 0.420647 | -0.059149 | 0.000000 | -0.149521 | 0.000 | 4 | True |
| C2 | 0.024596 | -0.013160 | 0.000000 | -0.001786 | 0.000 | 2 | True |
| C3 | 0.292483 | -0.022582 | 0.000000 | 0.230331 | 0.000 | 2 | True |

The shrunken estimates are a reported diagnostic only; Step 4 continues to use the raw metric defined in `metrics.md`.

## Why the C1 number is negative

C1's split-half value is -1.366 (mean r -0.393, N=24). A reliability cannot be negative. It is a diagnostic that the two random halves are not parallel forms, not a reliability, and must not be quoted as one.

The cause is turn-direction composition. 23 of 24 C1 players turn in both directions and none has exactly one turn per direction (the typical mix is 2 negative + 1 positive, 11/24 players). Positive-direction residuals average -0.389 against -0.102 for negative-direction turns, a difference of -0.287, so a random split gives the halves different direction mixes. The empirical-Bayes decomposition agrees: tau2_between truncates at 0.000 (raw -0.059149).

| metric | n_pos_turns | n_neg_turns | players both signs | players one each | mean resid pos | mean resid neg | diff pos-minus-neg |
|---|---:|---:|---:|---:|---:|---:|---:|
| C1 | 33 | 79 | 23 | 0 | -0.389 | -0.102 | -0.287 |
| C2 | 35 | 35 | 18 | 12 | -0.887 | -0.790 | -0.097 |
| C3 | 63 | 70 | 59 | 56 | 0.244 | 0.229 | 0.015 |

## What the C1 and C3 numbers mean

C3 is different: 56 of 71 players have exactly one turn per direction, so the random split is effectively the direction split. The two direction means are nearly equal (0.229 negative vs 0.244 positive), so it is a legitimate two-turn correlation, and it is about zero: -0.114 (N=59, 95% CI [-0.490, 0.334]).

At 2–5 turns per player the between-player variance of C1/C3 is not detectable: tau2_between truncates at 0.000 for C1, C2 and C3. This is a design limit of the available turns, not evidence that the drills fail to measure turning.

C2 is degenerate (27/28 at 0.0 s, 96.4%, 2 distinct values); its reliability is NA. C4 remains the only Combine metric with estimable reliability.

## Files

- `results/reliability_combine_random_halves.csv`
- `results/reliability.csv` (game and C4 rows unchanged)
- `results/power.csv` (recomputed from the corrected rel_C)
- `results/combine_shrinkage_players.csv`, `results/combine_shrinkage_summary.csv`
- `results/combine_turn_balance.csv`
- `results/logs/05_combine_reliability.log`
