# SPEC — Per-player EPA on pass plays (band effect with a player baseline)

**Status:** binding PM spec for this cycle. Subordinate to `SPEC.md` §1 (Conor's
verbatim task text) **except for the explicit override recorded in D228**
(`notes/decisions.md`): Conor's instruction of 2026-12-10 overrides the sentence
"EPA and separation outcomes were tried and aren't usable at this sample size."
for this cycle. That sentence is not deleted or rewritten; D228 records that the
instruction supersedes it and why.

**Trigger.** Conor, 2026-12-10 12:33: *"Could we model the epa on a per player
basis?"* and 13:25: *"Yes do that please"*. Approved scope: scope and build the
per-player version of the existing pooled EPA analysis. Nothing else.

**Repo.** `/home/conormalone/.openclaw/workspace/BDB27`, branch `main`, base
`4a22839`, tree clean except untracked `bdb27_run/`. Python `./.venv/bin/python`
(numpy 2.5.1, pandas 3.0.3, scipy 1.18.0, statsmodels 0.14.6). No installs, no R.
**Do not reopen or re-run the Step 2/4 cycle** (committed `4a22839`); it is closed.

---

## 1. Question

The existing pooled table (`epa_bands.py`) reports the mean EPA of a DB's
player-play for each band of his sharpest turn on that play, against a no-turn
baseline, pooling all DBs.

This cycle asks the per-player question:

1. **Does the band effect hold once each player has his own baseline?** i.e. is
   the within-player difference between turn-band plays and no-turn plays the
   same as the pooled difference, and how precise is it?
2. **How much player-to-player variance is there** in EPA and in the band
   contrast — and is any of it measurable at this n?
3. **What cannot be estimated per player**, stated with the counts that make it
   unestimable.

## 2. What this is not

- Not causal. A turn exists because a route broke; turning is endogenous to the
  play. No wording anywhere may say what a turn *costs*, *is worth*, or *gives
  up*. Use "associated with", "difference", "contrast".
- Not a player ranking. No per-player table may be presented as a finding; the
  per-player table is a shrunk diagnostic, labelled as such, and is not sorted
  into a "best/worst" list.
- Not a Combine link. Combine side unused.

## 3. Data and provenance (the trap)

| input | path | notes |
|---|---|---|
| full game turns | `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/bdb27_full_db_turns.parquet` | **58,665 rows, 58,664 `valid == True`, 115 players**, game only. Read-only. |
| player plays | `data/raw/player_play.csv` (`data/raw` → `/mnt/project_data/conor_downloads/bdb27`) | `expected_points_added`, `play_nullified_by_penalty` present. |

- **`outputs/turns/turns.parquet` in this tree is `PLACEHOLDER_SAMPLE`**
  (`outputs/turns/manifest.json`: `mode=sample`, 12,679 rows, generated
  2026-11-08, `git_rev 3e708f1`). It must never supply a number that reaches a
  CSV, the note, or Conor. `figures/turns.parquet` does not exist, so
  `turns.load_turns()` cannot be used as-is.
- The new module takes the turn table from `--turns` (default: env
  `BDB27_TURNS`, else the full path above, else the first existing of
  `figures/turns.parquet`, `outputs/turns/turns.parquet`). Resolve in that order.
- **Provenance is computed, not asserted**: `FULL` iff the resolved file has
  ≥ 50,000 rows and ≥ 50,000 valid game turns; otherwise `SAMPLE`. Print the
  resolved path, row count, valid count, player count, file sha256 and the
  provenance label before anything else. `manifest.json` and the readout carry
  it. A `SAMPLE` run still runs to completion and labels every artefact
  `SAMPLE — not for publication`; it does not stop.
- `player_play.csv` is read with only the required columns
  (`game_id, play_id, nfl_id, team_abbr, pass_result,
  expected_points_added, play_nullified_by_penalty`). If a required column is
  absent, raise and name the file and the missing columns. That is the only
  raise besides an unreadable/missing turn table (name every path tried).

## 4. Panel (identical to `epa_bands.build_panel`, then extended)

Reuse the existing logic; do not re-derive the turn definition.

- `game = valid_turns(turns, "game")`; cohort = its `nfl_id`s; games = its
  `game_id`s.
- `sharpest` = `max(abs_turn_angle)` per `(game_id, play_id, nfl_id)`.
- panel = `player_play` rows for cohort players in those games, left-joined to
  `sharpest`; `band = band_of(max_abs_turn_angle)`, NaN → `"none"`.
- Keep pass plays only: `pass_result ∈ {C, I, IN, S}`; drop
  `play_nullified_by_penalty == 'Y'` (case-insensitive).
- `epa = to_numeric(expected_points_added, errors="coerce")`; rows with missing
  EPA are excluded from model fits, counted and printed (no imputation).
- Add `band_project` ∈ `{"none", "30-60", "60-90", "90-120", "120-150",
  "150-180", ">180"}`; `30-45` and `45-60` both map to `"30-60"`, everything
  else unchanged.
- Assert one row per `(game_id, play_id, nfl_id)`; if violated, raise naming the
  duplicate count (this is a structural requirement, not a data-quality gate —
  the key must be unique by construction).

**Reproduce these (Main's observations, full table). Do not trust them — measure,
print, and state match/mismatch:**

- panel: 46,954 player-plays, 34,392 distinct plays, 115 players;
- plays/player: median 280, p10 40, p90 1,091, min 6, max 1,505; 109 players
  ≥ 20 plays, 92 ≥ 75;
- band player-plays: none 18,314 (18,314 pp), 30–45 472, 45–60 1,372, 60–90
  5,346, 90–120 7,071, 120–150 6,716, 150–180 4,630, >180 3,033; 30–60
  combined 1,844; players: 30–45 85, 45–60 105, 30–60 106;
- EPA SD 1.653; median within-player SD 1.639; between-player SD of player
  means 0.207;
- split-half r of per-player mean EPA (random halves, players ≥ 6 plays,
  n = 115) = 0.234;
- pooled band means: none −0.138, 30–45 +0.034, 45–60 −0.035, 60–90 +0.034,
  90–120 +0.072, 120–150 −0.052, 150–180 −0.147, >180 −0.004.

**Match rule.** Counts and pooled means must match exactly as printed (3 dp for
means). The split-half is stochastic: match iff the mean of 200 repeats is
within ±0.02 of 0.234; report mean, SD, min, max over repeats. If anything
mismatches, print the measured value, the denominator, and a one-line
explanation; do not adjust the pipeline to force a match.

**Also measure, because Main's structural claim needs checking:** the exact
distribution of DB rows per play in the panel (share with 1, 2, 3, …). Main
reported "~92% carry exactly one DB row", which is arithmetically inconsistent
with 46,954/34,392 = 1.365 rows per play unless some plays carry several. Print
the true distribution and say whether 92% reproduces; if not, report the
measured share. Also verify that `expected_points_added` is constant across the
DB rows of a play (share of multi-row plays with >1 distinct EPA value). Both
facts justify the play clustering below.

## 5. Models — all three, side by side

### A. Player fixed effects with two-way cluster-robust inference (primary)

For a band specification with dummy set B (reference `none`):

`epa ~ 1 + Σ_{b∈B} 1[band=b] + player dummies`

- Fit by OLS (`statsmodels.api.OLS`, `cov_type="cluster"` handled manually, see
  below). Player dummies are full `C(nfl_id)`; the intercept is kept so `none`
  is the reference cell.
- **Two-way cluster covariance (Cameron–Gelbach–Miller):**
  `V = V_play + V_player − V_intersection`, each with its own finite-sample
  factor `G/(G−1) · (N−1)/(N−K)`, `V_intersection` with `G = N` (one row per
  player-play). If `V` has a negative eigenvalue, project to the nearest PSD by
  clipping eigenvalues at 0; print the minimum eigenvalue before and after and
  the number of clipped dimensions. If clipping moved any SE by more than 5%,
  report `se_play_only` and `se_player_only` as the fallbacks and say so in
  `notes`.
- **Player-cluster bootstrap (robustness):** 2,000 resamples of players with
  replacement, each duplicated draw given a fresh `player_id` so duplicates stay
  distinct clusters; refit the same model; percentile 2.5/97.5. Seed
  `20261210 + rep`. Report `n_boot_finite`. Skip failed refits (no imputation).
  If the wall clock exceeds 900 s, stop bootstrapping, report the reps done and
  say so — do not abort the run.
- Two specifications, each fitted pooled (no player dummies, play-clustered SE)
  **and** with player FE:
  - `7band`: B = {30-45, 45-60, 60-90, 90-120, 120-150, 150-180, >180}
  - `project`: B = {30-60, 60-90, 90-120, 120-150, 150-180, >180}
    (30–60 combined; fitted separately because `30-60 = 30-45 + 45-60` would be
    collinear in one design).
- The pooled rows are the bridge to `epa_bands.py`: the pooled 7-band
  coefficients and the reference mean must reproduce the pooled band means in
  §4 (within 1e-9 for the reference cell, and coefficient = band mean − none
  mean).

**Estimand, stated in the readout:** β_b is the player-and-play-weighted
within-player difference in EPA between a player's plays whose sharpest turn is
band b and his own no-turn plays. Not the equal-player average — that is B.

**Players with no turns:** they have only `none` rows, so with player FE they
contribute to the intercept and to nothing else. Print how many such players and
rows exist. (With 115 players each having turns except possibly a few, measure
it; do not assume.)

### B. Two-stage per-player contrast + random-effects meta-analysis

For every band b (7-band and project specs):

- per player i: `n_ib`, `n_i0` (counts), cell means, `d_i = mean_b − mean_0`.
- within-player cell variance, per cell: if that cell has ≥ 2 rows use its own
  `s_c²` (`var_source="cell"`); otherwise use the player's pooled within-player
  variance over his cells with ≥ 2 rows (ANOVA form,
  `Σ(n_c−1)s_c² / Σ(n_c−1)`, `var_source="player_pooled"`); if the player has
  no cell with ≥ 2 rows, use the cohort median of that pooled variance
  (`var_source="cohort"`). Record the flag per cell; no cell is dropped for
  being thin.
- `se_i² = s²/n_ib + s²/n_i0`; players with `n_ib = 0` or `n_i0 = 0` are
  excluded from that band and counted.
- DerSimonian–Laird random-effects pooled `d`: `τ²_DL = max(0, (Q − (k−1)) /
  (Σw − Σw²/Σw))` with `w_i = 1/se_i²`; pooled `= Σ(d_i/(se_i²+τ²)) /
  Σ(1/(se_i²+τ²))`; `se = sqrt(1/Σ(1/(se_i²+τ²)))`; CI ±1.96·se. Also report
  the fixed-effect (inverse-variance) pooled value, `Q`, `df = k−1`, `p_Q`,
  `I² = max(0, (Q−df)/Q)`, `τ`, `τ²_raw` and whether truncated.
- `k = 0` or `k = 1`: no pooled estimate / no τ²; print counts, leave estimates
  `NA` with reason. Never abort.
- This is the equal-player-weighted answer to question 1 and the source of the
  between-player variance τ² used in C.

### C. Variance components, reliability, and shrinkage

1. **Raw variance partition**, all pass player-plays in the panel:
   total SD; between-player SD of player means; median and pooled within-player
   SD; and a one-way ANOVA on plays (`MSB`, `MSW`, `n̄` harmonic) giving
   `σ²_play = max(0, (MSB−MSW)/n̄)` and `σ²_player_play = MSW`. Report the
   decomposition **twice**: on raw EPA, and on residuals after the `player_fe`
   7-band model (which removes player means and band means). Print the share of
   variance attributable to play in each.
2. **Split-half reliability** of the per-player mean EPA: for players with ≥ 6
   player-plays, 200 random half-splits (seed `20261210 + r`; odd counts assign
   the extra row to a random half per player per repeat), Pearson r across
   players with both halves, Spearman–Brown `2r/(1+r)`; report mean r, mean SB,
   their SDs, min/max, n players, and the implied true-score and error SD of the
   full-sample player mean (`SD_obs·√SB`, `SD_obs·√(1−SB)`).
3. **Split-half reliability of the band contrast** (this is the honest
   per-player test): for each band and the project 30–60 band, split each
   player's band rows and `none` rows independently into halves, compute
   `d_half`, correlate across players with ≥ 2 rows in both cells in both
   halves; SB as above. Report n such players. This number says whether a
   per-player band effect is measurable at all; a `NA` due to too few players is
   a reported result, not a failure.
4. **Empirical-Bayes shrinkage** of the per-player band means, using model B's
   `τ²`: `λ_i = τ²/(τ² + s²/n_ib)` (denominator 0 → λ = 1, note it), shrunken
   `= cohort_mean_b + λ_i(raw_i − cohort_mean_b)`. Output the per-player table
   **sorted by `nfl_id`**, with `band, nfl_id, n, raw_mean, se, tau2, lambda,
   shrunken, var_source`, and a summary of the λ distribution. Label it
   "diagnostic, descriptive only, not a ranking" in the CSV note column, the
   readout and the figure.

## 6. What is not estimable (must be stated with these counts)

- **Per-player band coefficients / random slopes by band are not estimated.**
  30–45°: 472 player-plays over 85 players, median 4 per player, max 19, 17
  players ≥ 10; 45–60°: median 8, max 44; 30–60°: median 11, max 59. A
  per-player slope would rest on single-digit plays against an EPA SD of ~1.65.
  The only between-player summary is τ² from B and the contrast reliability in
  C.3. Do not fit random slopes; do not fit per-player regressions and call the
  coefficients estimates.
- **A player's no-turn baseline is not a clean counterfactual.** `none` means
  the detector found no ≥ 30° turn on that play, not that the player ran
  straight; it is the same limitation as the pooled table and must be repeated
  where the baseline is discussed.
- **EPA is a play-level outcome.** The DB's own `player_play` row carries the
  same play EPA as every other DB row on that play; it is not attributable to
  the individual. Hence play clustering in A and the play variance component in
  C.1 — and the readout must say the point estimate is a property of the play
  type/route, not of the player's turning skill.

## 7. Outputs (every number in the note comes from these files)

`outputs/epa_player/` (create; `mkdir parents`):

- `panel_summary.csv` — one row per metric/count: rows, plays, players, band
  counts (player-plays / plays / players), plays/player quantiles, rows-per-play
  distribution (1,2,3,…), multi-row EPA-constant share, EPA-missing count,
  players with zero turns, provenance, seed.
- `band_effects.csv` — `model` ∈ {pooled_7band, player_fe_7band, pooled_project,
  player_fe_project}, `band, reference, estimate, se_naive, se_cluster_play,
  se_cluster_player, se_two_way, ci_low, ci_high, boot_ci_low, boot_ci_high,
  n_boot_finite, n_player_plays, n_plays, n_players, vcov_note`. Naive OLS SE
  included so the clustering effect is visible.
- `meta_analysis.csv` — `spec, band, method, estimate, se, ci_low, ci_high,
  tau2, tau2_raw, tau2_truncated, tau, I2, Q, df, p_Q, k_players,
  n_player_plays, n_excluded_no_baseline, n_excluded_no_band, notes`.
  `method` ∈ {DL_random, fixed_effect}.
- `player_band_contrasts.csv` — per player × band × spec: counts, means, `d`,
  `s2`, `var_source`, `se`, `weight`, `tau2`, `lambda`, `shrunken`.
- `variance_components.csv` — `scope (raw|player_fe_resid), component (total_sd,
  between_player_sd, within_player_sd_median, within_player_sd_pooled,
  sigma2_play, sigma2_player_play, play_share, other_share), value`.
- `reliability_epa_player.csv` — `metric (mean_epa|contrast_30_45|contrast_45_60|
  contrast_30_60|…), r_half_mean, sb_mean, r_half_sd, sb_sd, r_min, r_max,
  n_players, n_repeats, n_finite, implied_true_sd, implied_error_sd, notes`
  (`notes` carries the seed and, for `mean_epa`, the n≥6 rule).
- `fig_epa_player.png` (+ `fig_epa_player.csv`): caterpillar of the shrunken
  per-player 30–60 contrast with 95% intervals, players ordered by `nfl_id`
  (explicitly "ordered by id, not by value"), baseline at 0, caption carrying
  provenance and "descriptive, shrunken".
- `manifest.json` — provenance, resolved turn path + sha256 + rows + valid rows +
  players, player_play path, git rev, `git status --short` clean-or-not, seeds
  (`split_half=20261210`, `bootstrap=20261210`), model specs, software versions,
  and a `note` if provenance is SAMPLE.
- `results/epa_player_readout.md` — 400–700 words, plain prose, short sentences
  (phone style): what was run; the panel; the within-player 30–60 estimate with
  CI and the pooled value beside it; τ² and the contrast reliability; what is
  not estimable and why, with the counts; one paragraph on what the table
  cannot say (endogenous turn, play-level outcome, association only). Every
  number traced to the CSVs above.

**Notebook.** `notebooks/03_epa_player.ipynb`: self-contained, no baked outputs,
runs top to bottom with `./.venv/bin/python`/Jupyter. It resolves paths exactly
as §3 (env vars `BDB27_TURNS`, `BDB27_DATA`, then the documented defaults, then
the sample fallback), prints the provenance banner, runs the panel and models
and displays the readout tables. It must run on a machine that has only the
sample turn table: it then prints `SAMPLE — not for publication` and still
completes. Markdown cells explain each step; no CLI-only step.

**Tests.** `tests/test_epa_player.py`, pytest, fast (no full-data fit):
- synthetic panel with a known player FE and a known band shift → both band
  coefficients recovered within 1e-6 (pooled and player FE);
- two-way cluster SE > naive SE when a play-level shock is injected, and the PSD
  projection is deterministic and idempotent;
- DL meta: τ²=0 case equals the inverse-variance weighted mean; a known
  heterogeneous case matches a hand-computed τ²;
- `band_project` mapping and the combined 30–60 contrast;
- unique `(game_id, play_id, nfl_id)` assertion fires on a duplicated key;
- provenance classifier: 58,665-row frame → FULL, 12,679-row frame → SAMPLE;
- zero-turn player contributes nothing to a band coefficient but is counted;
- band with a single contributing player → estimate printed, τ² `NA`, no raise;
- determinism: two runs on the synthetic panel produce byte-identical CSVs.
- full-data reproduction is a **validator** step, not a unit test.

## 8. Acceptance checklist

- [ ] Provenance banner printed first; manifest says FULL and carries the turn
      file sha256, 58,665 rows / 58,664 valid / 115 players.
- [ ] Panel reproduces §4 counts exactly (or the mismatch is printed with an
      explanation and the measured value).
- [ ] Rows-per-play distribution measured and compared with Main's 92%; multi-row
      plays' EPA-constant share reported.
- [ ] `band_effects.csv` has all four model rows × 8 bands (7 + none) plus the
      project spec's 6 bands; naive, play-cluster, player-cluster, two-way SEs
      and bootstrap CIs present; `vcov_note` explains any PSD clipping.
- [ ] `meta_analysis.csv` has DL and FE rows for every band and both specs;
      τ²_raw, truncation flag, I², Q, k, excluded counts present; `k<2` cells are
      `NA` with a reason, not dropped.
- [ ] `reliability_epa_player.csv` has mean-EPA and every contrast row; the
      mean-EPA split-half matches 0.234 within ±0.02 with repeats/SD printed.
- [ ] `variance_components.csv` has both scopes and the play share.
- [ ] Per-player table is id-sorted, `lambda` present, labelled descriptive; the
      figure caption says "not a ranking".
- [ ] Readout 400–700 words; no "cost/worth/allowed/gives up" wording; every
      number traces to an output file; the three "not estimable" items of §6 are
      stated with their counts.
- [ ] No gate anywhere: a thin band, a single-player band, a degenerate split, a
      missing τ² all print and continue. Only a missing/unreadable required file
      or missing required column raises, naming every path tried.
- [ ] Notebook exists, 0 baked outputs, runs end-to-end and degrades to SAMPLE.
- [ ] `tests/test_epa_player.py` passes; `./.venv/bin/python epa_player.py`
      exits 0 and is deterministic (two runs, byte-identical CSVs).
- [ ] Existing `epa_bands.py`/pooled numbers still reproduce (the pooled model
      rows are the check); no existing figure or `TASK.md` touched.
- [ ] New D entry D228 in `notes/decisions.md` recording the override; the
      sentence in `SPEC.md` §1 is left intact.
- [ ] Committed and pushed to `origin/main`, fast-forward, no force.

## 9. Forbidden

- Any artefact number taken from the sample turn table.
- Per-player rankings, per-player regressions presented as estimates, or random
  slopes by band.
- Causal wording ("what a turn costs/worth/gives up").
- Any minimum-N / minimum-coverage / minimum-reliability branch.
- Imputing a player's missing band row, or dropping a player because his cells
  are thin.
- Touching `TASK.md`, `notes/report-draft.md`, existing figures, or the closed
  Step 2/4 outputs.
