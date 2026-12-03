# SPEC_STEP2 — Step 2: reliability, ceilings, power, positive control

**Status:** binding PM spec for Step 2 of the BDB27 link sub-project. It is
downstream of, and subordinate to, Conor's verbatim task text in `SPEC.md` §1.
Where this document and that text disagree, that text wins. `metrics.md` fixes
the Step 1 definitions; this document does **not** change any of them.

**Scope:** Step 2 only. Steps 3–6 are **out of scope** for this cycle.

**Repo:** `/home/conormalone/bdb27-link`, base HEAD `0c70978`. Only this tree is
writable. The BDB27 tree
(`/home/conormalone/.openclaw/workspace/BDB27`) is imported **read-only**; no
install, no write, no edit.

---

## 0. Conor's rulings (verbatim, 2026-12-03 07:52 GMT)

He answered the four decisions at the end of `metrics.md` §7 with:

> "1, CB/S, keep, yes"

Recorded as:

1. **Positive control = option 1.** Run it on the machine with the full game
   tracking (Conor's laptop). Not the 2023 sample, not a turn-table proxy, not
   dropped.
2. **Position term = CB/S primary**, with the five roster-position `DB` players
   set missing for `pos`; the 3-level CB/S/DB model is **exploratory only**.
3. **C1/C2 = keep** the task's definitions despite N = 22 / 26; H1 and H2 are
   reported as descriptive, not as tests.
4. **G4 = yes**: median over observed regain, no imputation, exhaustion share
   reported. G3 stays dropped (peak deceleration needs frames).

These are appended to `metrics.md` as a resolution block by this step. No other
Step 1 definition changes.

---

## 1. Inputs and the counts that must reconcile

| input | path | expected |
|---|---|---|
| Combine turns (2.0 floor) | `derived/combine_turns_floor2.0.parquet` | 1,463 turns / 122 players |
| Combine tracking (raw CSV, read-only) | `/mnt/project_data/conor_downloads/bdb27/combine_tracking.csv` | 463,189 data rows |
| Game turns | `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/bdb27_full_db_turns.parquet` | 58,664 `valid==True` turns / 115 players / 2,234 player-games |
| Player match | `derived/player_match_floor2.0.csv` | 122 rows, 115 `in_game` |
| Position / height / weight | same match table | `position_player` ∈ {CB, S, DB-ambiguous} |

The script must print these counts, each with its denominator. **Ruling
(Conor, 2026-12-03): "Remove any arbitrary limits that stops it from
running."** A mismatch is printed and the run continues; it is reported, never
a stop-and-report condition and never a silent adjustment.

Python: `/home/conormalone/.openclaw/workspace/BDB27/.venv/bin/python`.

---

## 2. Definitions carried forward unchanged

Exactly as `metrics.md` §1–§3:

- **C1** 3-cone mean residual of `log(apex_retention)` on `entry_speed` +
  `abs_turn_angle` (pooled OLS over **all 1,463** Combine turns), over the
  player's `THREE_CONE_DRILL` turns. Higher = better.
- **C2** median `regain_entry_speed_s` over `SHORT_SHUTTLE` turns, observed
  (non-exhausted, non-null) only, **negated**. No imputation.
- **C3** as C1 over `BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION` turns.
- **C4** Combine top speed from tracking: per attempt, `savgol_g9_p3` on `x`
  and `y` (the committed smoother, `window=9`, `polyorder=3`, `mode="interp"`,
  truncated exactly as `bdb27.kinematics._savgol` does), `speed =
  sqrt(grad(x)^2 + grad(y)^2)`, max over frames; player value = max over all
  attempts. Plus `combine_height`, `combine_weight`. Height and weight are
  static covariates and are never given a reliability estimate.
- **G1** per band group: pooled OLS residual of `log(apex_retention)` on
  `entry_speed` + `abs_turn_angle` **within the band** over all valid band
  turns; player value = mean residual.
- **G2** per band group: 90th percentile of `peak_lateral_accel_yd_s2` over
  turns with `entry_speed >= 3.0`.
- **G4** per band group: median `regain_entry_speed_s` over observed
  (non-exhausted, non-null) turns, **negated**.
- **G5** one value per player: mean residual from the pooled all-band model
  (`log(apex_retention)` on `entry_speed` + `abs_turn_angle`, all valid turns
  including >180°).
- **Bands:** A `[30,60)`, B `[60,90)`, C `[90,120)`, D `[120,180)`, all in
  degrees of `abs_turn_angle`; >180 only in G5.
- **Band inclusion rule (task, unchanged):** a player needs ≥10 turns in a band
  group to enter that band's player-level analysis. Count the drops; never gate
  a cell. G5 has no band rule (all 115 players).
- **Orientation:** higher = better everywhere; C2 and G4 negated. Z-scoring is
  not needed in Step 2 and is not done here.

G3 is dropped. No proxy is used.

---

## 3. Estimators

### 3.1 Game-side split-half reliability (player-level metrics)

For each metric × band (G1/G2/G4 in A–D; G5 pooled):

- **Analysis sample:** the band's ≥10-turn players (G5: all 115). Report the
  total and how many are dropped by the rule.
- **Split unit: the player-game** (`game_id`), not the turn. Within each
  player, randomly shuffle that player's distinct `game_id`s and put
  `ceil(k/2)` in half A and the rest in half B. This avoids pretending turns
  inside one game are independent.
- **Repeats:** 200. Repeat `r` uses
  `numpy.random.default_rng(20261203 + r)`. Seed scheme is printed and fixed.
- **Half metric:** recompute the player-level metric from that half's turns,
  exactly as defined in §2.
  - G1/G5: the residualisation model is fit **once** on the full analysis
    sample (before splitting); each half's value is the mean residual of that
    half's turns. No model is refit inside a repeat (the task allows the
    unshrunken pooled-residual route).
  - G2: 90th percentile within the half among eligible turns.
  - G4: median within the half among observed turns, negated.
- A player enters repeat `r` only if the metric is computable in **both**
  halves (e.g. ≥1 eligible turn and ≥1 observed regain in each). Count them.
- `r_rep` = Pearson correlation of half-A vs half-B values across those
  players; `SB_rep = 2 r_rep / (1 + r_rep)`.
- **Reported reliability** = mean of `SB_rep` over estimable repeats. Also
  report: mean `r_rep`, the 2.5th/97.5th percentiles of `SB_rep`, the number of
  estimable repeats out of 200, and the median/min/max players used per repeat.
- No minimum-N gate. A band that yields 2 players and an undefined r yields
  `NA` with the counts printed and the row retained.

### 3.2 ICC(1) for turn-level metrics

One-way random-effects ICC(1) with player as group, ANOVA moments, unbalanced
design. Use the committed estimator
`bdb27.fallback_validation.icc1` (import; do not reimplement) and its
`icc1_bootstrap` for a 2,000-replicate player-bootstrap 95% interval, seed
recorded. Report:

- G1 band residuals (A–D), G5 all-band residuals — turn-level outcomes.
- Raw `peak_lateral_accel_yd_s2` over G2-eligible turns (A–D), descriptive.
- Raw observed `regain_entry_speed_s` (A–D), descriptive.

Report `icc`, CI, `n_obs`, `n_groups`, clamped flag, and the k distribution.
The clamp is a display convention; the bootstrap ratio is unclamped. These rows
are labelled `estimator=icc1` and are **not** the values used as `rel_G` in the
ceiling (the split-half player-level value is).

### 3.3 Combine-side split-half reliability (C1–C4)

Natural split, deterministic (no random repeats needed):

- **C1, C3:** split each player's turns by turn direction, `sign(turn_angle)`
  (`turn_angle > 0` vs `< 0`; the signed column exists in the table). Both
  halves must be non-empty; players missing a side are unestimable and counted.
  Each half's value = mean pooled-model residual over that half's turns. The
  residual model is the single all-1,463-turn model from `metrics.md`.
- **C2:** split by turn direction as above; each half's value = negated median
  observed regain. Players with all turns in one direction are unestimable.
- **C4 top speed:** split each player's attempt blocks. An attempt block is a
  distinct `(event_id, attempt)` pair; order blocks by first frame time; odd
  blocks → half A, even → half B. Per-half value = max smoothed speed over that
  half's attempts. Players with fewer than two blocks are unestimable and
  counted. `combine_height` / `combine_weight`: `single measurement per player`,
  reliability `NA`.
- **Sensitivity (reported, not used in ceilings):** an odd/even turn-order
  split for C1–C3 (turns ordered by `event_id`, `attempt`, `frame_start`,
  `t_start`; index parity). This shows whether the left/right split is doing
  the work.
- `SB = 2r/(1+r)` across players; 95% CI from a 2,000-resample **player
  bootstrap** of the SB coefficient (resample players, recompute r), seed
  recorded. Report n players used, n unestimable, n turns/attempts per half
  (median).

### 3.4 Ceilings

For every Combine × game pair in the Step 4/5 design:

`cap = sqrt(rel_C × rel_G)`

with `rel_C` the primary split-half reliability of C1, C2, C3 or C4-top-speed,
and `rel_G` the split-half reliability of G1/G2/G4 in that band (G5 pooled).
If either side is `NA` or ≤ 0, `cap = NA` and the reason is recorded. Height and
weight never enter a ceiling. The cap is a property of the pair; the same
`rel_C` applies across bands, the same `rel_G` across Combine metrics.

### 3.5 Minimum detectable effect

With `N` = number of players with **both** the Combine metric and the game
metric computable in that band's analysis sample (pairwise complete, printed):

- smallest observable `|r|` at 80% power, two-sided α = 0.05:
  `mde_observed = tanh(2.8016 / sqrt(N - 3))`;
- smallest detectable **true** correlation: `mde_true = mde_observed / cap`.

`N <= 4` or `cap` NA → the corresponding value is `NA` with the reason. No
p-value is computed or thresholded. H1 (C1, N=22) and H2 (C2, N=26) remain
descriptive per ruling 3, whatever the numbers.

### 3.6 Positive control

Required quantity: **game top speed** = per-player 95th and 99th percentile of
speed over in-play frames; correlate with **C4 top speed**; Pearson r with a
95% player-bootstrap CI (2,000 resamples).

**Ruling (Conor, 2026-12-03): "Remove any arbitrary limits that stops it from
running."** The original `r < ~0.3 or negative → STOP` rule is **withdrawn**.
The positive control is always computed and reported with `r`, its bootstrap
CI and `N` players; the 0.3 bar is printed as a descriptive reference (with
`r - 0.3`), never used as a control-flow branch. No value of `r` halts any
cell, script or the project.

The compute path must exist in code and run end-to-end on the full tracking.
On this host the three tracked files are stubs/absent, so the main script must:

1. call `locate_game_tracking()` with an explicit list of candidate directories
   and filenames (`game_tracking_2023.csv`, `game_tracking_2024.csv`,
   `game_tracking_2025.csv`);
2. print `NOT COMPUTABLE ON THIS HOST` plus every path tried and what to set;
3. still write `results/positive_control.md` recording that status and the C4
   side that *was* computed here (n=115, distribution summary).

`code/positive_control.py` is a library with no side effects:
`locate_game_tracking(dirs)`, `game_top_speed(paths, player_ids, ...)`,
`positive_control(combine_top_speed, game_speed, ...)`. The notebook imports it
by path. The in-play definition, fixed here:

- For each `(game_id, play_id)`: `snap_time` = earliest `time` with
  `event == "ball_snap"`. If absent, use the play's first frame and increment a
  "no snap marker" counter.
- `end_time` = earliest `time` with `event` in
  `{tackle, out_of_bounds, touchdown, qb_sack, qb_kneel, qb_slide, qb_spike,
  safety, fumble, field_goal_attempt, touchback, pass_outcome_incomplete,
  pass_outcome_interception, pass_outcome_touchdown}`. If absent, use the
  play's last frame and increment a "no terminal marker" counter.
- In-play frames = `snap_time <= time <= end_time`.
- Restrict rows to the 115 matched `nfl_id`s. Per player, 95th and 99th
  percentile of the provided `s` column (yd/s) over those frames. Report frames
  per player (median), players found / 115, plays, and both marker counters.
- Compute the same percentiles on the **smoothed** x/y speed as a printed
  sensitivity only (toggle in the notebook, default on if runtime allows);
  the primary correlation uses the provided `s`.

No player file, no tracking file, or a missing required column raises only
after printing every path tried and the columns found.

---

## 4. Deliverables

| file | contents |
|---|---|
| `code/02_step2_reliability.py` | computes game/combine reliability, ICCs, ceilings, MDE, C4 top speed, host positive-control status, figure; run from project root with the venv Python; logs to `results/logs/02_step2_reliability.log` |
| `code/positive_control.py` | library: locate tracking, in-play filter, top-speed percentiles, correlation + bootstrap; no top-level side effects |
| `notebooks/02_positive_control_laptop.ipynb` | self-contained Run All for Conor's laptop; 0 baked outputs; writes `results/positive_control_laptop.md`, `figures/positive_control.png` |
| `results/reliability.csv` | one row per metric × band × split × estimator (schema below) |
| `results/power.csv` | one row per Combine × game pair (schema below) |
| `results/positive_control.md` | host status, paths tried, C4 coverage, laptop instructions and the descriptive (ungated) control ruling |
| `figures/reliability_ceiling.png` | reliability by metric×band with N, and ceiling grid |
| `derived/combine_top_speed.csv` | nfl_id, top_speed, n_attempts, height, weight |
| `derived/combine_attempt_top_speed.csv` | nfl_id, event_id, attempt, drill_name, top_speed, n_frames, t_first |
| `derived/game_player_metrics.csv` | per player × band: G1/G2/G4 values, n_turns, n_eligible, n_observed; G5 value; pos |

`reliability.csv` columns: `scope, metric, band, split, estimator,
reliability, ci_low, ci_high, mean_r, n_players, n_players_total, n_turns,
n_repeats_estimable, n_repeats, notes`.

`power.csv` columns: `combine_metric, game_metric, band, n_players, rel_combine,
rel_game, ceiling, mde_observed_r, mde_true_r, notes`.

All aggregates only. No raw rows in results or chat.

---

## 5. Notebook requirements (Conor does not use a terminal)

- Single **Run All** produces the positive control end-to-end on his laptop.
- Top config cell: `GAME_TRACKING_DIRS` (a list of candidate folders; every
  path tried is printed), `GAME_TRACKING_FILES` (the three documented names),
  and an optional `GAME_TRACKING_GLOB` fallback (`game_tracking_*.csv`).
  Defaults include the current working directory, `./data`, `../data`,
  `~/Downloads`, `~/bdb27`, and the documented full-data folder on his machine
  if it is known — the list is explicit and printed in full.
- Reads `derived/combine_top_speed.csv` and `derived/player_match_floor2.0.csv`
  from the repo (do not recompute C4 on the laptop). Project root is resolved
  from the notebook's own path, with a clear printed line.
- If no tracking file is found: print every directory/file tried, what to set,
  and raise `FileNotFoundError`. That is the only intended failure; any other
  absent input is treated the same way (print then raise).
- No count/coverage/reliability gate. Thin results print with a
  "descriptive only" label.
- Cells ordered so Run All works; no variable used before definition; no
  reliance on a previous run's state; deterministic seeds (20261203).
- The notebook writes `results/positive_control_laptop.md` (r per percentile,
  CI, N players, frames, descriptive label) and `figures/positive_control.png`
  (scatter C4 vs game p95 and p99), then prints `r`/CI/`N` for p95 and p99
  with the 0.3 reference bar and `r - 0.3` as a descriptive comparison. It
  never prints a STOP verdict and never raises on a low `r`.
- Chunked reading (`pandas.read_csv(..., chunksize=...)` or column-selected
  DuckDB) so 22.6M frames do not exhaust a laptop's RAM. Never load all three
  seasons at once if memory is tight.

---

## 6. Determinism and provenance

- Seeds: game split-half `20261203 + repeat`; bootstraps `20261203` (or the
  BDB27 committed seed where its helper is used, recorded per row). Every seed
  is printed and stored in the output notes.
- Outputs sorted by fixed keys; floats formatted to 6 dp in CSV; no timestamps
  inside data rows.
- The script records input SHA-256 for the two turn parquet files, the
  Combine tracking CSV and the match table in the log.
- Long/répétitive work is bounded (200 × 9 metrics; 2,000-rep bootstraps) and
  runs in the foreground in minutes; if a run exceeds ~15 min, move it to the
  background with the log under `results/logs/`.

---

## 7. Acceptance checks (PM will verify)

- [ ] `git status` clean after commit; spec committed **before** code.
- [ ] `code/02_step2_reliability.py` runs clean from the project root with the
      venv Python; exit 0; log written.
- [ ] Re-running the script leaves `results/reliability.csv`,
      `results/power.csv`, `results/positive_control.md` and
      `derived/combine_top_speed.csv` byte-identical (deterministic).
- [ ] Counts print and reconcile: 1,463 Combine turns / 122 players; 58,664
      valid game turns / 115 players / 2,234 player-games; 115 matched.
- [ ] `results/reliability.csv` has G1/G2/G4 rows for all four bands, G5, and
      C1–C4 rows (C4 height/weight marked unestimated), with N and CI columns.
- [ ] `results/power.csv` has every C1–C4 × G1/G2/G4 × A–D cell plus G5 cells,
      each with realized N, cap (or NA + reason), observed MDE and true MDE.
- [ ] ICC rows present for G1 (A–D), G5, and descriptive G2/G4, with n_obs and
      n_groups; bootstrap CI recorded.
- [ ] C4 top speed: 115 values, range plausible (max < 13 yd/s), built from
      `savgol_g9_p3` on x/y; height/weight merged; attempt table reconciles to
      a subset of the 463,189 tracking rows.
- [ ] `results/positive_control.md` says `NOT COMPUTABLE ON THIS HOST`, lists
      every path tried, states what to set, and the laptop instructions name
      `notebooks/02_positive_control_laptop.ipynb`.
- [ ] Notebook: valid JSON, 0 outputs, 0 execution_count, no baked numbers;
      all helper functions defined before use; a static check confirms no
      output cells and that every analysis cell is reachable in order.
- [ ] Figure exists, non-trivial, aggregate-only, and matches the CSV values.
- [ ] No file in the BDB27 tree or `/mnt/project_data` modified (`git -C BDB27
      status` clean; raw file mtimes unchanged except read).
- [ ] `metrics.md` resolution block records Conor's four rulings verbatim; no
      Step 1 definition changed.
- [ ] No Step 3+ output exists.

---

## 8. STOP conditions

**Ruling (Conor, 2026-12-03): "Remove any arbitrary limits that stops it from
running."** There are no statistical stop conditions. Counts, coverage, `N`,
reliability and the positive-control `r` are printed with their denominators
and the run carries on. A low value yields a descriptive label and a wide
interval, not a halt.

The only legitimate failures are:

- a required input file cannot be found → name every path tried and what to
  set, then raise;
- a required input file is unreadable → print the path, then raise;
- a required column is missing → print the columns found, then raise.

- C4 top speed cannot be built from `combine_tracking.csv` (missing required
  columns or unreadable) is one of the legitimate failures above.
- Counts that differ from 1,463 / 58,664 / 115 are printed with both numbers
  and the run continues; they are never adjusted silently.
- Any temptation to substitute a proxy for the full-tracking positive control
  → do not. Ruling 1 is explicit.

## 9. Out of scope

Step 3 (primary metric choice), Step 4 (mixed models), Step 5 (transfer matrix,
incremental value, band specificity), Step 6 (pilot design), the report and the
draft paragraph. Do not compute Combine–game associations beyond the positive
control, and do not choose primary game metrics here.
