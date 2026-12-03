# Step 4 — Combine metric × game outcome mixed models

Assembly of the Step 4 run: 63 raw fit rows collapsed to 36 cells (one row per Combine metric × game metric × band). Numbers are read from `results/mixed_models.csv`; nothing is refitted.

## C4_top_speed — the only interpretable Combine metric

| game | band | level | estimate | 95% CI | N players | N turns | structure | converged |
|---|---|---|---:|---|---:|---:|---|---|
| G1 | A | turn | 0.001 | [-0.015, 0.018] | 95 | 7685 | no_random_slope | True |
| G1 | B | turn | 0.008 | [-0.006, 0.022] | 103 | 13006 | no_random_slope | True |
| G1 | C | turn | 0.003 | [-0.011, 0.017] | 105 | 12961 | no_random_slope | True |
| G1 | D | turn | 0.004 | [-0.009, 0.017] | 107 | 19528 | no_random_slope | True |
| G5 | all | turn | 0.006 | [-0.005, 0.016] | 110 | 58563 | full | True |
| G2 | A | player | -0.333 | [-1.164, 0.259] | 95 | 7685 | player_ols | True |
| G2 | B | player | -0.622 | [-1.233, -0.143] | 103 | 13006 | player_ols | True |
| G2 | C | player | 0.020 | [-0.671, 0.699] | 105 | 12961 | player_ols | True |
| G2 | D | player | 0.490 | [-0.824, 1.894] | 107 | 19528 | player_ols | True |

C4_top_speed reliability is 0.873; the disattenuated slope (primary estimate ÷ √reliability) is carried in the CSV columns `estimate_disattenuated`, `ci_low_disattenuated`, `ci_high_disattenuated` and is labelled secondary in the raw fits.

## Not interpretable (tau2_between = 0)

At 2–5 Combine turns per player the between-player variance truncates at 0.000 for C1, C2 and C3, so none of these slopes is a finding. They are retained in `results/mixed_models_raw_fits.csv` for completeness and blanked here.

| metric | game | band | N players | N turns | structure | converged |
|---|---|---|---:|---:|---|---|
| C1 | G1 | A | 18 | 1781 | full | True |
| C1 | G1 | B | 21 | 3032 | full | True |
| C1 | G1 | C | 21 | 3014 | full | True |
| C1 | G1 | D | 22 | 4220 | full | True |
| C1 | G5 | all | 22 | 13178 | no_random_slope | True |
| C1 | G2 | A | 18 | 1781 | player_ols | True |
| C1 | G2 | B | 21 | 3032 | player_ols | True |
| C1 | G2 | C | 21 | 3014 | player_ols | True |
| C1 | G2 | D | 22 | 4220 | player_ols | True |
| C2 | G1 | A | NA | NA | not fitted | False |
| C2 | G1 | B | NA | NA | not fitted | False |
| C2 | G1 | C | NA | NA | not fitted | False |
| C2 | G1 | D | NA | NA | not fitted | False |
| C2 | G5 | all | NA | NA | not fitted | False |
| C2 | G2 | A | NA | NA | not fitted | False |
| C2 | G2 | B | NA | NA | not fitted | False |
| C2 | G2 | C | NA | NA | not fitted | False |
| C2 | G2 | D | NA | NA | not fitted | False |
| C3 | G1 | A | 53 | 4129 | full | True |
| C3 | G1 | B | 57 | 6972 | full | True |
| C3 | G1 | C | 59 | 7001 | full | True |
| C3 | G1 | D | 60 | 10376 | full | True |
| C3 | G5 | all | 63 | 31355 | full | True |
| C3 | G2 | A | 53 | 4129 | player_ols | True |
| C3 | G2 | B | 57 | 6972 | player_ols | True |
| C3 | G2 | C | 59 | 7001 | player_ols | True |
| C3 | G2 | D | 60 | 10376 | player_ols | True |

C2 is degenerate (27/28 players at 0.0 s, 96.4%, two distinct values), so it has no fitted model at all.

## Convergence and simplification record

| metric | game | structure | cells | converged | max elapsed (s) |
|---|---|---|---:|---:|---:|
| C1 | G1 | full | 4 | 4/4 | 7.5 |
| C1 | G5 | no_random_slope | 1 | 1/1 | 6.7 |
| C1 | G2 | player_ols | 4 | 4/4 | 0.0 |
| C2 | G1 | not fitted | 4 | 0/4 | NA |
| C2 | G5 | not fitted | 1 | 0/1 | NA |
| C2 | G2 | not fitted | 4 | 0/4 | NA |
| C3 | G1 | full | 4 | 4/4 | 25.7 |
| C3 | G5 | full | 1 | 1/1 | 8.6 |
| C3 | G2 | player_ols | 4 | 4/4 | 0.0 |
| C4_top_speed | G1 | no_random_slope | 4 | 4/4 | 14.4 |
| C4_top_speed | G5 | full | 1 | 1/1 | 14.6 |
| C4_top_speed | G2 | player_ols | 4 | 4/4 | 0.0 |

C4_top_speed G1 could not fit the full random-effects structure (full not converged after 64.6 s; no_random_slope used, random slope dropped, game intercept kept). C1 G5 also used no_random_slope (full failed after 12.0 s). All other fitted turn models (C1 G1, C3 G1, C3 G5 and C4 G5) used the full structure; the C1/C3 fits report boundary warnings and their estimates are not interpretable for the reason above. G2 cells use player-level OLS. No fixed effect was changed by any simplification.

## Bootstrap shortfall

- C1 G1 A: 198/200 bootstrap resamples estimable (2 short of 200).
- C1 G1 B: 198/200 bootstrap resamples estimable (2 short of 200).
- C1 G1 C: 198/200 bootstrap resamples estimable (2 short of 200).
- C1 G1 D: 198/200 bootstrap resamples estimable (2 short of 200).
- C3 G1 A: 91/200 bootstrap resamples estimable (109 short of 200).
- C3 G1 B: 91/200 bootstrap resamples estimable (109 short of 200).
- C3 G1 C: 91/200 bootstrap resamples estimable (109 short of 200).
- C3 G1 D: 91/200 bootstrap resamples estimable (109 short of 200).
- C3 G5 all: 95/200 bootstrap resamples estimable (105 short of 200).
- C4_top_speed G1 A: 121/200 bootstrap resamples estimable (79 short of 200).
- C4_top_speed G1 B: 121/200 bootstrap resamples estimable (79 short of 200).
- C4_top_speed G1 C: 121/200 bootstrap resamples estimable (79 short of 200).
- C4_top_speed G1 D: 121/200 bootstrap resamples estimable (79 short of 200).
- C4_top_speed G5 all: 54/200 bootstrap resamples estimable (146 short of 200).
- C2: 9 cells carry n_boot_estimable = 0 because C2 is degenerate and no model was fitted (see the table above).

## What is and is not detectable

C4_top_speed is the only Combine metric whose reliability is estimable, so it is the only one whose slope can be read as a possible effect. C4 intervals that exclude zero: G2 B; every other C4 interval includes zero. That is descriptive only: nine C4 cells were examined with no multiplicity control, so a single interval excluding zero is not a finding. For C1, C2 and C3 the between-player variance truncates at 0.000, so their slopes are left blank here: that is a limit of the 2–5 turns available per player, not evidence that the drills fail to measure turning.

