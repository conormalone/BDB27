# Step 3 — Primary game metrics, chosen by reliability only

**Date:** 2026-12-03 · **Base commit:** `c7c0496` · **Spec:** `SPEC_STEP3.md`
**Inputs:** `results/reliability.csv` (Step 2, 35 rows), `metrics.md` (Step 1).
**Nothing recomputed:** every reliability below is read verbatim from
`results/reliability.csv` and re-written by `code/03_step3_primary_metrics.py`,
which asserts equality to 1e-6 against the committed values.

## The rule (Conor, `SPEC.md` §1, verbatim)

> Primary game metrics are G1 (H1 is about retention) plus the two most reliable
> of G2–G5, judged by mean split-half reliability across band groups (G5 has a
> single value). Everything else is labelled exploratory in every table. Don't
> use the relationship with Combine metrics to choose; that would bake the
> answer into the selection.

No Combine–game correlation, ceiling or model was computed in this step. The
choice uses reliability alone.

Also carried from Conor (2026-12-03 12:21): **"Remove any arbitrary limits that
stops it from running."** No minimum reliability or minimum N exists anywhere in
this step; an unestimable candidate is reported with its reason and does not
halt the run.

## Method

Criterion rows are the game-side player-level split-half estimates
(`split = player_game_random`, `estimator = split_half_sb`): 200 random game
splits per player, Spearman–Brown corrected, mean across repeats. The score is
the **unweighted mean of the per-band values** across band groups A = 30–60°,
B = 60–90°, C = 90–120°, D = 120–180°; G5 is pooled over all bands and has one
value. An `NA` is not zero and is not imputed — it reduces `n_bands_used`.

## Per-band reliabilities behind the means

| metric | A 30–60° | B 60–90° | C 90–120° | D 120–180° | pooled | mean | bands used |
|---|---|---|---|---|---|---|---|
| G1 log apex retention | −0.109 [−0.471, 0.213] | −0.048 [−0.356, 0.199] | 0.457 [0.313, 0.593] | 0.349 [0.198, 0.497] | — | **0.162** | 4 |
| G2 p90 lateral accel | −0.323 [−0.514, −0.074] | −0.235 [−0.483, −0.052] | 0.309 [0.091, 0.503] | 0.398 [0.213, 0.558] | — | **0.037** | 4 |
| G3 p90 deceleration | — | — | — | — | — | NA | 0 |
| G4 median regain | NA | NA | NA | NA | — | NA | 0 |
| G5 pooled retention | — | — | — | — | 0.512 [0.407, 0.619] | **0.512** | 1 |

Brackets are the 95% player-bootstrap CIs from `results/reliability.csv`.

### Ns and denominators behind each value

| metric | band | N players (of 115) | turns | note |
|---|---|---|---|---|
| G1 | A | 95 | 7,685 | ≥10-turn rule drops 18 of the 113 in-band players |
| G1 | B | 104 | 13,019 | drops 11 of 115 |
| G1 | C | 105 | 12,961 | drops 10 of 115 |
| G1 | D | 108 | 19,541 | drops 7 of 115 |
| G2 | A | 95 | 5,157 | eligible turns only (`entry_speed ≥ 3`), 67.1% of band |
| G2 | B | 104 | 8,831 | 67.9% of band |
| G2 | C | 105 | 9,839 | 75.9% of band |
| G2 | D | 108 | 14,448 | 73.9% of band |
| G4 | A/B/C/D | 95 / 104 / 105 / 108 | 4,800 / 9,294 / 8,373 / 12,516 | all `NA`: zero between-player variance |
| G5 | all bands | 113 used per repeat (115 eligible) | 58,664 | no ≥10 rule; 2 players not splittable in every repeat |

G3 has no rows and no N: it was dropped in Step 1 because peak deceleration
inside the turn is not in the turn table and the game-tracking frames are not on
this host (see `metrics.md` §G3).

## Selection

**Primary: G1, G5, G2.** G1 is primary by fiat — H1 is about retention. Among
G2–G5 the ranked means are G5 0.512 (1 band) > G2 0.037 (4 bands); G3 and G4
have no estimable mean, so G5 and G2 are the two selected.

**The pair is forced by estimability, not by evidence.** Only two of the four
candidates in the ranking set have an estimable mean at all. G2 is selected
because it is the only estimable alternative, not because 0.037 is a reliable
score.

**Labels for Steps 4–6:**

- **primary:** G1, G5, G2.
- **dropped:** G3 (missing input; no proxy).
- **degenerate:** G4 (median regain 0.0 s for 100% of analysis players in every
  band group, distinct values 1, so it cannot rank players).
- **plain exploratory:** none of G1–G5 lands here, because the only
  non-selected candidates are dropped or degenerate. The label still applies to
  any metric added later, per the task's rule.

## G4 — degenerate, not a ranking

Per-band player-level values in `derived/game_player_metrics.csv`:
95/95, 104/104, 105/105 and 108/108 analysis players have G4 = 0.0 s — 100% in
every band, one distinct value. Zero between-player variance makes split-half
reliability undefined (`NA`, not 0), so G4 cannot be ranked and cannot rank
players. The turn-level ICC rows that do exist for G4 (0.0131, 0.0000, 0.0016,
0.0045 in A–D) are descriptive only and were **not** substituted for the Step 3
criterion. The exhaustion share that makes the observed-regain median
degenerate is reported in `metrics.md` §G4 (37.6% / 28.6% / 35.4% / 35.9%).

## G3 — dropped, missing input

Dropped in Step 1 and unchanged here. The turn table stores entry/exit
tangential acceleration, not the within-turn peak deceleration; recovering it
needs frames the host does not have. The task's own rule is "compute it from the
smoothed tracks with the same filter, or drop the metric and say so": G3 is
dropped, no proxy, and it does not enter the reliability ranking.

## Flags Conor should see

1. **The selection is thin by construction.** G5 is the only candidate with
   clearly positive split-half reliability. G2's mean (0.037) is
   indistinguishable from zero, and its A and B point estimates are negative
   with CIs excluding zero — in the 30–60° and 60–90° bands the two game halves
   of G2 are effectively unrelated. Any G2 result in A/B is noise-limited by
   that, and Steps 4–5 must say so rather than lean on G2 in shallow bands.
2. **G1 is primary but not reliable in A/B either** (−0.109, −0.048). That is
   the task's own warning about 30–60° retention, now quantified at the
   player-game split level: the H1 band is the least measurable one.
3. **G4 is unusable as defined**; a different regain definition would need
   frames or a different censoring rule, which is Conor's call, not this step's.

## Reproducibility

`/home/conormalone/.openclaw/workspace/BDB27/.venv/bin/python code/03_step3_primary_metrics.py`
reads `results/reliability.csv` and writes `results/step3_primary_metrics.csv`
plus `results/logs/03_step3_primary_metrics.log`. Assertions inside the script
check every value against the committed CSV to 1e-6 and the means against the
values printed in each row.
