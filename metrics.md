# metrics.md — Step 1 definitions and hypotheses

**Status:** written **before any Combine–game association** was computed. The
only inputs used here are the Step 0 audit tables. Conor's 2.0 ruling is applied:
the Combine table is `derived/combine_turns_floor2.0.parquet` (1,463 turns / 122
players); the game table is the unchanged 58,664 valid turns / 115 players /
2,234 player-games.

**Unit of inference:** the player. Every player-level value below is one number
per `nfl_id`; every interval in later steps is player-clustered or
player-bootstrapped.

---

## 1. Combine metrics (C1–C4)

### Common residualisation for retention metrics

For C1 and C3, fit one pooled OLS on **all 1,463 Combine DB turns**:

```
log(apex_retention) ~ 1 + entry_speed + abs_turn_angle
```

The residual is the turn's retention after removing the linear entry-speed and
angle effects. A player's metric is the **mean residual over that player's turns
in the named drill**. The model is fit once on the Combine side only; no game
data enters it. `apex_retention` is strictly positive in the table (min 0.0059),
so no turn is dropped for the log.

This is the task's default ("per-player mean of the residual … across all
Combine turns"). No quadratic terms, drill fixed effects, or position terms are
added. If Step 2 diagnostics show material curvature, that would be a disclosed
change made before any association, not after seeing a result.

### C1 — 3-cone turn retention

- Turns: `drill_name == "THREE_CONE_DRILL"`.
- Player value: mean residual (above) over that player's 3-cone turns; higher =
  better retention.
- Coverage: **112 turns / 24 players; 22 matched to game data.** Median 4 turns
  per player (range 3–10). Only 13 of the 112 turns are 30–60° (11 players).
- Adaptation: none to the definition. The coverage is the limitation: C1 is a
  multi-turn retention metric dominated by 60–90° and >180° turns, not a 30–60°
  drill metric.

### C2 — short-shuttle plant regain time

- Turns: `drill_name == "SHORT_SHUTTLE"`.
- Player value: median `regain_entry_speed_s` over that player's short-shuttle
  turns. Regain is a time, so **negate it** before orienting/z-scoring: higher =
  faster regain.
- Missingness: 9 / 70 turns (12.9%) have `regain_exhausted == True` and a null
  regain. The median is over observed turns; no value is imputed. Report how
  many players have fewer than half their turns observed.
- Coverage: **70 turns / 28 players; 26 matched.** Median 2 turns per player
  (range 1–5). Only 1 turn is 30–60°.
- Adaptation: none. Like C1, C2 is a plant drill (35 turns at 150–180°, 33 at
  >180°), not a shallow-arc drill.

### C3 — backpedal-45 break retention

- Turns: `drill_name == "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION"`.
- Player value: mean residual (above) over that player's backpedal-45 turns;
  higher = better retention.
- Coverage: **133 turns / 71 players; 67 matched.** Median 2 turns per player
  (range 1–3). The turns are 90–150°: 86 at 90–120° and 38 at 120–150°; only 1
  is 30–60°.
- Adaptation: none. This is the best-covered movement metric (67 matched), but
  it measures the plant/backpedal family, not the shallow arc.

### C4 — baseline speed, height and weight

- **Top speed:** for every Combine attempt, apply the same Savitzky–Golay
  smoother as the turn pipeline (`savgol_g9_p3`) to `x` and `y`, compute
  `speed = sqrt(dx/dt² + dy/dt²)`, and take the maximum over frames. A player's
  value is the maximum across all of that player's attempts. This is derived
  from tracking, not the vendor `s` column (which the turn pipeline does not
  use).
- **Height / weight:** `combine_height` (inches) and `combine_weight` (lb) from
  `combine_results.csv`; complete for all 122.
- Coverage: **122 players; 115 matched.** No residualisation; this is the
  baseline.
- C4 is three variables (top speed, height, weight), not one. "C4 predicts
  everything" means this baseline set.

### Coverage summary

| metric | turns | players | matched | 30–60 turns (players) | role |
|---|---:|---:|---:|---:|---|
| C1 3-cone retention | 112 | 24 | 22 | 13 (11) | H1 (underpowered) |
| C2 shuttle regain | 70 | 28 | 26 | 1 (1) | H2 (underpowered) |
| C3 backpedal-45 retention | 133 | 71 | 67 | 1 (1) | H3 (best movement N) |
| C4 top speed + height + weight | — | 122 | 115 | — | baseline |

---

## 2. Game metrics (G1–G5)

### Band groups

| group | definition | turns | players | players with ≥10 turns | dropped |
|---|---|---:|---:|---:|---:|
| A | 30 ≤ angle < 60 | 7,777 | 113 | 95 | 18 |
| B | 60 ≤ angle < 90 | 13,077 | 115 | 104 | 11 |
| C | 90 ≤ angle < 120 | 13,016 | 115 | 105 | 10 |
| D | 120 ≤ angle < 180 | 19,581 | 115 | 108 | 7 |
| — | angle ≥ 180 (excluded from matrix) | 5,213 | 112 | 90 | 22 |

The ≥10-turn rule is the task's inclusion rule for a band group; players below
it are dropped from that group only, with the count above. It is not an
additional outcome-based gate. D combines 120–150 (11,444 turns) and 150–180
(8,137 turns). The >180 band is used only in G5.

### G1 — log apex retention, adjusted for entry speed and angle

- Turn-level outcome: `log_apex_ret = log(apex_retention)`.
- For player-level summaries (reliability, transfer matrix), use the mean
  residual from a pooled model **within the band group**:
  `log_apex_ret ~ 1 + entry_speed + abs_turn_angle`.
- For Step 4, the turn-level mixed model carries `entry_speed_z` and `angle_z`
  as fixed covariates and a band interaction for the Combine metric; G1 is not
  pre-residualised there.
- Higher = better retention.

### G2 — 90th percentile of peak lateral acceleration

- Turns with `entry_speed >= 3.0` yd/s only.
- Player/band value: 90th percentile of `peak_lateral_accel_yd_s2` over those
  turns, computed separately in each band group.
- Eligible-turn shares: A 5,220 / 7,777 (67.1%), B 8,873 / 13,077 (67.9%),
  C 9,882 / 13,016 (75.9%), D 14,479 / 19,581 (73.9%).
- Report the number of eligible turns behind each player's percentile; no
  additional drop for a small eligible count.
- Higher = more lateral acceleration.

### G3 — 90th percentile of peak deceleration magnitude (dropped)

**Dropped, not estimated.** The turn table stores `tangential_accel_entry` and
`tangential_accel_exit`, not the peak deceleration inside the turn. Recovering
that peak requires the full game tracking frames, which are not on this host
(the archived paths are stubs). Per the task's own rule ("compute it from the
smoothed tracks with the same filter, or drop the metric and say so"), G3 is
dropped. No proxy is substituted, and G3 does not enter Step 3's reliability
ranking.

### G4 — median regain time

- Player/band value: median `regain_entry_speed_s` over turns that are **not**
  `regain_exhausted`; **negate** so higher = faster regain.
- `regain_exhausted == True` means no return to entry speed within the
  configured horizon; those turns have a null regain and are not imputed.
- Exhausted shares: A 2,927 / 7,777 (37.6%), B 3,742 / 13,077 (28.6%),
  C 4,609 / 13,016 (35.4%), D 7,037 / 19,581 (35.9%).
- Report the observed-turn count behind each median and the number of players
  with fewer than half their turns observed. G4 is a censored metric and is
  labelled as such in every table.

### G5 — pooled turning ability

- One value per player: mean residual from a pooled model on **all valid game
  turns, all bands** (including >180):
  `log_apex_ret ~ 1 + entry_speed + abs_turn_angle`.
- Higher = better retention. G5 is not band-specific; Step 4 uses
  `cmb_metric_z` alone, with no band term.

### Positive-control metric — game top speed (not currently computable)

- Definition in the task: 95th and 99th percentile of speed over **in-play
  frames**, per player.
- Status: **cannot be computed from the turn table.** It has entry/apex/exit
  speeds for turns, not per-frame speed, and the full game tracking files are
  not on this host. The 2023 sample tracking (333 games, 154 players) is present
  but is a partial season sample.
- This is a Step 2 gate, and no Step 2 association will be reported until Conor
  chooses one of:
  1. **Run Step 2 on the machine with the full game tracking** (recommended);
     this preserves the specified 95th/99th percentile over all in-play frames.
  2. **Partial control on the 2023 sample** (333 games): real frame-level speed,
     but only the players/games in that sample; report N and label partial.
  3. **Turn-table proxy:** 95th/99th percentile of turn entry speed (or the max
     of entry/apex/exit) per player. Full N, but a lower bound on top speed and
     not the specified quantity; label proxy.
  4. **Drop the positive control** and say so; the join is still checked by the
     exact 115-player match and the Combine 1,179/1,463 controls.

No option is chosen in code.

---

## 3. Orientation and scaling

- Orient every metric so **higher = better**:
  - negate C2 and G4 (times);
  - C1, C3, C4 top speed, G1, G2, G5 already point the right way;
  - height and weight are covariates, not oriented outcomes.
- Z-score each metric within the **analysis sample** used for that comparison
  (pairwise complete players for each C × G pair). Record N, mean and SD in the
  results table. For Step 4, `cmb_metric_z` is z-scored once per Combine metric
  in its matched sample; `entry_speed_z` and `angle_z` are turn-level z-scores
  within the game model sample. No standardisation uses the outcome.
- `pos`: primary term is **CB vs S** from `players.nfl_position` (SS/FS → S).
  The five players whose roster position is `DB` (101 game turns) are set to
  missing for `pos`; the Step 4 model drops those rows and reports the count. A
  secondary 3-level CB/S/DB model is **exploratory** and will be labelled so.
  No CB/S assignment is invented for the five.

---

## 4. Hypotheses and planned contrasts

| id | statement | C metric (matched N) | G metric | bands | direction |
|---|---|---|---:|---|---|
| H1 | C1 predicts game retention in A and B | C1 (22) | G1 | A, B | positive |
| H2 | C2 predicts game plant metrics in D more than A | C2 (26) | G2, G4 | D vs A (slope difference) | positive for D > A |
| H3 | C3 predicts game metrics in C and D | C3 (67) | G1, G2, G4 in C/D; G5 pooled | C, D | positive |
| H4 | C4 predicts everything; do C1–C3 add anything? | C4 (115) | all | all | baseline |

"Plant metrics" in H2 means G2 (lateral acceleration) and G4 (regain); G1 is a
retention outcome that mixes arcs and plants. H2 is a **difference of slopes**
(D minus A), not a test of either slope alone.

### Power reality (stated now, before results)

With N matched players, the smallest observable |r| at 80% power, two-sided
α = 0.05 is `tanh(2.8016 / sqrt(N − 3))`:

| analysis | N | smallest observable |r| |
|---|---:|---:|
| H1 (C1) | 22 | 0.57 |
| H2 (C2) | 26 | 0.53 |
| H3 (C3) | 67 | 0.34 |
| H4 (C4) | 115 | 0.26 |
| Band A, all 95 eligible players (context) | 95 | 0.28 |

These are **observed** correlations. The smallest **true** correlation is that
value divided by `sqrt(rel_C × rel_G)`. The Ns above are upper bounds: the
model sample for a band is the intersection of the Combine metric's matched
players with that band's ≥10-turn inclusion, so the realized N is reported in
every cell and may be lower. Band A's game retention is already known
to be very noisy (ICC(1) 0.0034 raw, about 0.014 adjusted for entry speed and
angle; at ~30 turns per player the player-mean reliability is about 0.30). With
C1's own reliability unknown and likely modest, H1's true-effect MDE is far above
any plausible effect. H1 is therefore **descriptive**: report the interval and
say what it cannot detect. H2 is similarly constrained. H3 is the only movement
hypothesis with a usable N; H4 is the baseline that can actually be estimated.

No p-value threshold is used as a filter. Every planned cell is reported with
its CI and N; a null is a result.

---

## 5. What is exploratory

- Nothing has been added to the planned set at this point. C1–C4, G1–G5 and the
  positive control are the task's defaults, with G3 dropped for missing input.
- If a metric is added after seeing Step 2+ output, it is labelled
  **exploratory** in every table and in the report. Candidate examples that are
  **not** used now: the stopwatch 3-cone time (25 players) as a C1 proxy; a
  3-level position term; a turn-table top-speed proxy. None enters the primary
  analysis without Conor's approval and an exploratory label.
- The 2.5 Combine table is before/after audit evidence only. It is not an
  alternative primary sample.

---

## 6. Consequences for later steps (stated before results)

1. **H1 and H2 cannot be rescued by more turns.** Their limit is the number of
   players who did the drill (22 and 26), not the number of turns. Adding turns
   per player improves reliability only slightly; it does not add clusters.
2. **Band A reliability caps everything.** The game-side 30–60° retention is
   near-unreliable at this sample size. Step 2's split-half and ceiling work is
   therefore the first substantive result, not a preliminary.
3. **C3 is a plant drill.** If C3 predicts C/D but not A, that is evidence that
   existing plant drills transfer to plant turns, not that the Combine captures
   shallow-arc ability. The gap question is answered by the absence of a
   well-covered 30–60° drill, not by C3's correlation.
4. **No >180 in the matrix.** The transfer matrix has A–D only, per the task;
   G5 is the pooled outcome that uses every band.
5. **Incremental value is player-level.** With N = 22/26/67, the out-of-sample
   by-draft-class check will be unstable; report every fold and pooled R²/RMSE,
   and do not select variables.

---

## 7. Decisions requested at this STOP

1. **Positive control:** choose option 1 (full tracking on the laptop), 2
   (2023 sample partial), 3 (turn-table proxy), or 4 (drop). Recommendation: 1
   if Step 2 can run where the full tracking lives; otherwise 2 with the partial
   N stated.
2. **Position term:** confirm primary CB/S with the five `DB` players set
   missing (101 turns dropped), and the 3-level model exploratory. Alternative:
   keep all five as a third `DB` level in the primary model.
3. **C1/C2:** confirm keeping the task's definitions despite N = 22/26, with H1
   and H2 reported as descriptive. Alternative: replace one with a better-covered
   drill metric; that substitute would be exploratory and defined before Step 2.
4. **G4 censoring:** confirm median over observed regain, with exhaustion share
   reported, and no imputation. (G3 is dropped; no decision needed.)

---

## 8. Resolution block (Conor, 2026-12-03 07:52 GMT)

Conor answered the four decisions in §7 with, verbatim:

> "1, CB/S, keep, yes"

1. **Positive control** = option 1: run it on the machine that holds the full
   game tracking (Conor's laptop), with the specified 95th/99th percentile over
   in-play frames. No sample, proxy or drop.
2. **Position term** = CB/S primary, with the five roster-position `DB` players
   set missing for `pos`; the 3-level CB/S/DB model is exploratory only.
3. **C1/C2** = keep the task's definitions despite N = 22 / 26; H1 and H2 are
   reported as descriptive, not as tests.
4. **G4** = median over observed regain, no imputation, exhaustion share
   reported. G3 remains dropped.

No Step 1 definition above is changed by this block.
