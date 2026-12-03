# SPEC — Corrected Combine reliability + Step 4 mixed models

**Status:** binding PM spec for this cycle. Subordinate to `SPEC.md` §1 (Conor's
verbatim task text, binding) and to `metrics.md` (Step 1 definitions).
Conor's ruling of 2026-12-03 stands: **"Remove any arbitrary limits that stops it
from running."**

**Trigger:** Conor, 2026-12-03 14:48: *"Could you hand the spec to the pm to do,
If you won't read it maybe they will"* — re-do the Combine-side reliability on a
defensible split, then continue to Step 4.

**Repo:** `/home/conormalone/.openclaw/workspace/BDB27`, branch `main`, base
`94a5928`. Python `./.venv/bin/python`. No installs. R is not installed.

**Inputs (read-only):**

- Combine turns: `derived/combine_turns_floor2.0.parquet` (1,463 turns / 122 players,
  64 columns; copied into the tree from the verified rebuild, gitignored).
- Game turns: `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/bdb27_full_db_turns.parquet`,
  `valid == True` (58,664 turns / 115 players / 2,234 player-games / 858 game ids).
- Player match: `derived/player_match_floor2.0.csv`.
- Game player-band metrics: `derived/game_player_metrics.csv` (columns
  `nfl_id, band, g1, g2, g4, n_turns, n_eligible, n_observed, meets_10, g5, pos`).
- Existing evidence: `results/reliability.csv`, `results/power.csv`,
  `results/step3_primary_metrics.csv`.

**Do not touch** `notebooks/02_positive_control_laptop.ipynb`, `data/`, or any
`derived/*.parquet` beyond reading. `derived/*.parquet` is gitignored and stays out.

---

## Part A — Corrected Combine-side reliability (C1, C2, C3)

### A.1 Why (do not restate this as a finding)

`results/reliability.csv` estimated C1/C3 from `split=direction` and
`split=turn_order_odd_even`. The direction split is not parallel forms: its own
notes record C1 halves averaging 86.5° vs 132.3° of turn angle, i.e. the halves
are different measurements. The brief and Conor reject any conclusion drawn from
it. The task's own wording is: *"split by reps, left vs right, or drill halves
where the data allow."* This part replaces those two splits with random halves.

### A.2 Metric values (unchanged from `metrics.md` §1)

- Pooled OLS on **all 1,463 Combine DB turns**:
  `log(apex_retention) ~ 1 + entry_speed + abs_turn_angle`; `_resid` = residual.
- **C1** — `drill_name == "THREE_CONE_DRILL"`; player value = mean `_resid`.
  112 turns / 24 players.
- **C2** — `drill_name == "SHORT_SHUTTLE"`; player value = median of observed
  `regain_entry_speed_s`, **negated** (higher = faster). Drop the 9 null regains
  (no imputation). 70 turns / 28 players before the null drop.
- **C3** — `drill_name == "BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION"`; player
  value = mean `_resid`. 133 turns / 71 players.

`abs_turn_angle` exists in the parquet; if it does not, raise and name the column
(it does).

### A.3 Random-halves reliability (the honest split)

For repeat `r = 0 … 199`, seed `20261203 + r` (`numpy.random.default_rng`):

1. For each player with `k >= 2` observed turns in the drill: randomly permute the
   `k` values. Split into two halves; for odd `k` the extra turn goes to a half
   chosen at random per player per repeat. Half sizes are `floor(k/2)` /
   `ceil(k/2)`.
2. Compute the metric's statistic (mean for C1/C3, median for C2) in each half.
3. Across players with both halves present and non-degenerate, compute Pearson
   `r`; require `r > -1` and finite. Spearman–Brown: `SB = 2r / (1 + r)`.
4. Store `r` and `SB`; count repeats with a finite estimate.

Point estimate = **mean of the 200 finite SB values**. Also report `mean_r`.
Players with `k < 2` are unestimable for every repeat (not zero, not imputed);
count them.

**95% bootstrap interval (player-level):** for `b = 0 … 1999`, seed
`20261203 + 100000 + b`, resample the estimable players with replacement
(size = number estimable), and for each of the 200 splits compute `r` on the
resampled half-value matrices and `SB`; the bootstrap estimate is the mean SB
over the 200 splits. CI = 2.5th / 97.5th percentiles of the 2,000 bootstrap
estimates. Report how many bootstrap reps were finite.

**Degeneracy (C2).** Use the pre-existing `variance_flags` rule: if the
full-sample per-player values have fewer than two distinct values, or all but at
most one player share one value, label the metric **degenerate** and report
reliability as `NA` with the reason (`x/y players at 0.0 s, z distinct values`).
This is a structural "cannot estimate", not a threshold gate. Attempt the
computation anyway; print the raw SB if finite, but the reported `reliability`
is `NA` for a degenerate metric. C2 is expected to trip this (27/28 at 0.0 s in
the committed evidence); C1/C3 are not.

### A.4 Empirical-Bayes / James–Stein shrinkage (reported alongside the raw mean)

One-way random-effects decomposition of each metric's observed turn values
(`x_ij`, `j = 1..k_i`), over the same players used above:

- `mu` = unweighted mean of the per-player raw values `x̄_i` (players with
  `k_i >= 1`).
- `sigma2_within` = `Σ_i Σ_j (x_ij - x̄_i)^2 / Σ_i (k_i - 1)` over players with
  `k_i >= 2` (0/0 → `NA` with reason).
- `var_between_obs` = sample variance (`ddof=1`) of `x̄_i` across players.
- `mean_inv_k` = mean of `1/k_i` across players.
- `tau2_between_raw` = `var_between_obs - sigma2_within * mean_inv_k`;
  `tau2_between = max(0, tau2_between_raw)` and record whether it truncated.
- Shrinkage factor `lambda_i = tau2_between / (tau2_between + sigma2_within/k_i)`
  (denominator 0 → `lambda_i = 1`, note it).
- Shrunken estimate `theta_i = mu + lambda_i * (x̄_i - mu)`.

Report the per-player table and a summary with `sigma2_within`,
`tau2_between_raw`, `tau2_between`, `mu`, the `k_i` distribution
(min / median / mean / max, count of `k_i = 1`), and the `lambda_i` distribution
(min / median / max / mean). For C2, report the same but flag degenerate.
The shrunken estimate is a **reported diagnostic only**; Step 4 continues to use
the raw metric defined in `metrics.md`. Say this in the summary file.

### A.5 Outputs (Part A)

- `results/reliability_combine_random_halves.csv` — one row per metric (C1, C2,
  C3), columns: `metric, split, estimator, reliability, ci_low, ci_high, mean_r,
  n_players, n_players_total, n_turns, n_repeats, n_repeats_estimable, n_boot,
  n_boot_estimable, k_min, k_median, k_max, k_mean, n_k1, degenerate, notes`.
  `split = "random_halves"`, `estimator = "split_half_sb"` (or `degenerate` for
  C2), `n_players_total` = drill players, `n_players` = estimable (`k>=2`).
  `notes` must carry the seed, the median turns/half, and the degeneracy reason.
- `results/combine_shrinkage_players.csv` — `metric, nfl_id, k, raw, mu,
  sigma2_within, tau2_between, lambda, shrunken, matched`.
- `results/combine_shrinkage_summary.csv` — one row per metric with the fields in
  A.4 plus `n_distinct_raw` and `notes`.
- `results/reliability.csv` — **regenerated**: all `scope == "game"` rows copied
  byte-for-byte from the committed file (assert equality), plus the new C1/C2/C3
  rows, plus the unchanged C4 rows (`C4_top_speed` attempt-block parity,
  `C4_height` / `C4_weight` single measurement). Keep the old CSV's column order.
  Old Combine `direction` / `turn_order_odd_even` rows are removed.
- `results/power.csv` — **regenerated** from the new `reliability.csv` with the
  existing formula (`cap = sqrt(rel_C * rel_G)`; MDE
  `tanh(2.8016/sqrt(N-3))`). Negative or `NA` `rel_C` → `cap = NA` with the
  existing note. Same coverage (C1–C4 × G1/G2/G4/G5 × bands).
- `figures/reliability_ceiling.png` — regenerate from the corrected values if the
  existing plotting path is reusable; otherwise state in the log that it is
  superseded. (Figure is not evidence; `results/` is.)
- `results/step2_combine_reliability.md` — short readout: the table with N and
  CIs, the k distribution, the shrinkage constants, and one plain sentence on
  whether C1/C3 carry a stable player signal.
- `results/logs/05_combine_reliability.log`.

---

## Part B — Step 4 mixed models (task text, §1)

> For turn-level outcomes (G1, G5), fit:
> `rlmer(log_apex_ret ~ entry_speed_z + angle_z + pos + cmb_metric_z * band +
> (1 + entry_speed_z | player_id) + (1 | game_id), data = game_turns)`
> For G5 (pooled), drop band and use `cmb_metric_z` alone.
> One model per Combine metric. Extract the band-specific slope for the Combine
> metric with a 95% CI. Add a player-level cluster-bootstrap CI as a robustness
> check. … If the model won't converge, simplify the random effects in this
> order: drop the random slope, then the game intercept. Don't change the fixed
> effects, and say in the report what you simplified. Where a Combine metric's
> reliability is known, also report the disattenuated slope (slope per SD ÷
> sqrt(rel_C)), labelled secondary.
> For percentile or median outcomes (G2–G4), regress the player-level value on
> the Combine metric (plus position) with bootstrap CIs, and label those cells
> player rather than turn.

### B.1 Scope — metrics that survive

Fit models for **C1, C3, C4_top_speed**. C2 is **degenerate** (A.3); report its
nine cells with `estimate = NA`, `converged = False`, and the reason in `notes`.
C4 is defined in `metrics.md` as top speed + height + weight; Step 4's single
`cmb_metric_z` slot uses **top speed**; height and weight enter the baseline in
Step 5, not here. Do not add any band-specific control the task does not
specify.

### B.2 Data construction

- **Matched players:** `in_game == True` in `derived/player_match_floor2.0.csv`
  and a non-missing metric value.
- **Bands:** `abs_turn_angle` in `[30,60) → A`, `[60,90) → B`, `[90,120) → C`,
  `[120,180) → D`. Exclude `>= 180` except in G5.
- **`>= 10` turn rule:** for the band-specific models, a player contributes turns
  in band `b` only if that player has `>= 10` valid turns in band `b` (the task's
  inclusion rule; it is not a reliability/N gate). State the dropped counts.
- **G5:** all valid turns for the matched players, every band including `> 180`;
  no `>= 10` rule (consistent with `derived/game_player_metrics.csv`).
- **`pos`:** CB vs S from `players.nfl_position` (`SS`/`FS` → `S`; `CB` → `CB`).
  The five matched roster-`DB` players (101 turns) are set to missing and their
  rows are dropped; report the count. No invented CB/S assignment.
- **`cmb_metric_z`:** z-scored once per Combine metric over its matched players
  (`metrics.md` §3), fixed for the turn rows.
- **`entry_speed_z`, `angle_z`:** z-scored within each turn-level model sample
  (stacked bands for G1, all turns for G5). `angle_z` uses `abs_turn_angle`.
- **Outcome:** `log_apex_ret = log(apex_retention)`; `apex_retention` is strictly
  positive (min 0.0059), so no row is lost.

### B.3 Turn-level models (G1, G5)

Fixed effects exactly:

- G1: `log_apex_ret ~ entry_speed_z + angle_z + C(pos) + cmb_metric_z * C(band)`
- G5: `log_apex_ret ~ entry_speed_z + angle_z + C(pos) + cmb_metric_z`

Random effects, in the order the task gives:

1. Full: player random intercept **and** random slope on `entry_speed_z`, plus a
   game random intercept. statsmodels:
   `groups=player_id, re_formula="~entry_speed_z",
   vc_formula={"game_id": "0+C(game_id)"}`, `fit(reml=True)`.
2. If (1) does not converge within a **120 s** wall cap, or the random-effects
   covariance is singular / boundary, or fixed-effect SEs are not finite:
   **drop the random slope** → `re_formula="~1"` with the game `vc_formula`
   (same cap and criteria).
3. If (2) still fails: **drop the game intercept** → `groups=player_id,
   re_formula="~1"`, no `vc_formula`.

Record per model: structure used (`full` / `no_random_slope` /
`player_intercept_only`), elapsed seconds, and the reason for each simplification
in `notes`. Do not change the fixed effects. If (3) also fails, report all cells
for that model as `NA`, `converged=False`, with the reason; do not abort the run.

**Band slope extraction:** from the fitted fixed-effect covariance. Reference
band is A. With `b0 = coef["cmb_metric_z"]` and `bX = coef["cmb_metric_z:C(band)[T.X]"]`:

- A: `b0`; B: `b0 + bB`; C: `b0 + bC`; D: `b0 + bD`.
- Variance via the fixed-effect covariance block (`cov_params()`): for a sum,
  `var = v_a + v_b + 2*cov(a,b)`.
- 95% CI = estimate ± 1.96·SE.

**Player cluster bootstrap (robustness):** 200 resamples of players with
replacement (seed `20261203`), each duplicated draw given a fresh `player_id`
so duplicates are distinct clusters. For each resample, refit the **same
reported structure** on the resampled turns (fixed z-scores), extract the four
band slopes, and store them. CI = 2.5th / 97.5th percentiles over finite
resamples; report `n_boot_estimable`. If a refit fails, skip it (do not impute).

### B.4 Player-level models (G2)

For each band A–D: `g2 ~ cmb_metric_z + C(pos)` by OLS, using
`derived/game_player_metrics.csv` rows with `meets_10 == True` and non-missing
`g2`/`pos`. `cmb_metric_z` is z-scored **within that band's analysis sample**
(`metrics.md` §3 pairwise-complete rule). `estimate` = the `cmb_metric_z`
coefficient; CI from 2,000 player bootstrap resamples (seed `20261203 + band
offset`), percentile 2.5/97.5. `level = "player"`, `n_turns` = the band's turn
count behind those players. Label these cells player, not turn.

### B.5 Outputs (Part B)

`results/mixed_models.csv`, columns **in this order**:

`combine_metric, game_metric, band, estimate, ci_low, ci_high, n_players,
n_turns, level, converged, notes`

then appended extras:

`model_structure, elapsed_s, boot_ci_low, boot_ci_high, n_boot_estimable,
reliability_combine, estimate_disattenuated, ci_low_disattenuated,
ci_high_disattenuated, secondary`

- `game_metric`: `G1`, `G5`, `G2`. `band`: `A`/`B`/`C`/`D`, or `all` for G5.
- `level`: `turn` for G1/G5, `player` for G2.
- `secondary`: `FALSE` for the primary slope, `TRUE` for the disattenuated row.
  Emit the disattenuated value in its own row (same cell, `secondary=TRUE`) **or**
  as the extra columns on the primary row — choose one and be consistent. If
  `rel_C <= 0` or `NA`, the disattenuated fields are `NA` with the reason.
- `notes` must contain: the simplification path, the number of `pos`-missing rows
  dropped, the `>= 10` drop count for each band, and every `NA` reason.
- Also `results/logs/06_step4_mixed_models.log`.
- `results/step4_readout.md` — the table of band slopes with CIs and Ns, the
  convergence/simplification record, and a plain statement of what can and cannot
  be detected. Numbers only from `results/mixed_models.csv`.

Every deterministic: sorted rows, fixed formatting, seeds recorded in the log.

---

## Part C — Correct the Step 2 write-up

`notes/step2-writeup.md` is uncommitted and contains the sentence **"The
player-level transfer link is not identifiable here."** That claim is withdrawn:
it rested on the invalid direction split. Rewrite the write-up so that:

1. The sentence is gone, and no paraphrase of it survives.
2. §5 (`What survives for the entry`) and the closing sentence 3 report the
   corrected C1/C3 random-halves reliabilities with N and CIs from
   `results/reliability_combine_random_halves.csv`, C2's degenerate status, and
   one plain sentence on whether C1/C3 carry a stable player signal.
3. Every other number stays traceable to `results/`; the positive-control content
   (`results/positive_control_laptop.md`) is unchanged.
4. 900–1,300 words; Conor's phone-reading style (plain prose, short sentences).
5. `notes/step2-writeup-spec.md` gets a short **revision block** at the top
   recording that §2.5 and closing sentence 3 are superseded by this part, so the
   committed spec no longer demands the rejected claim.

The write-up stays a Step 2 document. It may add one sentence pointing to
`results/mixed_models.csv` for the Step 4 estimates; it does not report Step 4
coefficients as prose.

---

## Part D — Acceptance checks

- [ ] `results/reliability_combine_random_halves.csv` has C1/C2/C3 rows with
      `split=random_halves`, 200 repeats, seed, est players, `n_turns`, k
      distribution, and a 2,000-rep bootstrap CI.
- [ ] C2 is labelled degenerate with its exact share and distinct-value count;
      C1/C3 are not labelled degenerate unless the data say so.
- [ ] `results/combine_shrinkage_summary.csv` reports `sigma2_within`,
      `tau2_between` (raw and truncated), `mu`, k distribution and lambda
      distribution for each metric.
- [ ] `results/reliability.csv`: all game rows equal the committed file to the
      character; C4 rows unchanged; old direction/order Combine rows removed.
- [ ] `results/power.csv` is recomputed from the corrected `rel_C`; every cell has
      a cap or an NA-with-reason; no gate.
- [ ] `results/mixed_models.csv` has the required first 11 columns; every
      C1/C3/C4_top_speed × G1/G5 × A–D and G5, and × G2 × A–D cell is present;
      C2 has nine rows with `NA` and a reason.
- [ ] Every turn-level row states `model_structure` and `elapsed_s`; every
      simplified model says why in `notes`; fixed effects are unchanged.
- [ ] Cluster-bootstrap CIs are by player, 200 resamples, with
      `n_boot_estimable` reported.
- [ ] Disattenuated rows use `sqrt(rel_C)` from the corrected CSV and are marked
      `secondary`.
- [ ] No minimum-N / minimum-coverage / minimum-reliability gate anywhere; every
      count is printed with its denominator.
- [ ] `notes/step2-writeup.md` no longer contains "not identifiable"; word count
      900–1,300; every number traces to `results/`.
- [ ] `notebooks/02_positive_control_laptop.ipynb` untouched; `derived/*.parquet`
      and `data/` not committed.
- [ ] Scripts run from the repo root with the venv Python, exit 0, deterministic.
- [ ] Committed and pushed to `origin/main`, fast-forward, no force.

## Part E — Forbidden

- Re-introducing the direction or odd/even split as a reliability estimate.
- Any sentence in any artefact asserting the transfer link is "not identifiable"
  or "unestimable" as a blanket conclusion — the corrected numbers decide that,
  and they are reported whatever they are.
- Adding a metric, a band-specific control, or a non-turn substitute control the
  task does not specify.
- Any gate that stops the run on a small N, low reliability, low coverage, or a
  missing cell.
- Raw rows in notes or chat; invented citations; touching raw data.
