# SPEC — Player-level Combine → game link (BDB27, DB 30–60° turn)

**Status:** Step 0 only. Binding contract is Conor's task text in §1. Everything
below it is PM interpretation of that text, and any interpretation that conflicts
with the text loses.

**Project dir:** `/home/conormalone/bdb27-link` (this repo; the only writable tree).
**Inputs are read-only:** `/mnt/project_data/conor_downloads/bdb27` and
`/home/conormalone/.openclaw/workspace/BDB27` are never modified.

---

## 1. Conor's task, verbatim (binding)

[Verbatim start]
Task: Player-level Combine → game link for a Big Data Bowl 2027 entry (DB 30–60° turn)

Goal
You are helping a Big Data Bowl 2027 entrant find out whether what defensive backs do in Combine drills predicts how the same players turn in NFL games, so the entry can back its central claim with evidence rather than assertion. The claim: the Combine under-supplies 30–60° turns (2.2% of Combine DB turns vs 13.3% of game DB turns). The entry currently compares distributions only. It has no player-level link, and that link is what the competition is about.

Answer two questions:
Transfer. Which Combine movement metrics predict the same players' game turn metrics, and in which angle bands?
Gap. Do existing drills already capture shallow-arc (30–60°) ability, or is it a separate skill the Combine misses?

An honest, well-characterised null is a good result. With about 115 players, the entry will be judged on rigour rather than on finding an effect, so report intervals and say what the data could and couldn't detect. Don't go looking for significance.

Background you can rely on
122 Combine DBs (2023–2025), 1,179 valid Combine turns. About 115 of them have game tracking: 2,234 player-games and 58,664 valid game turns (7,777 in 30–60°).

Turn definition (already implemented by the entrant — reuse their code and tables, and don't re-derive it without asking): Savitzky–Golay-smoothed positions; a turn is a heading change ≥ 30° over 0.5 s with speed > 2.5 yd/s at entry and at exit, segmented from the approach-speed maximum to the exit-speed maximum. Each turn has entry, apex and exit speed, angle, duration, path radius, peak lateral acceleration, apex retention (apex speed ÷ entry speed) and regain time. A turn is a plant if apex retention < 0.80, otherwise an arc.

Angle bands (unsigned): 30–60, 60–90, 90–120, 120–150, 150–180, > 180.

Game retention in the 30–60° band is very noisy: ICC(1) = 0.0034 raw, about 0.014 after adjusting for entry speed and angle. Low reliability caps every correlation you can observe, which is why Step 2 comes before any Combine-vs-game association.

EPA and separation outcomes were tried and aren't usable at this sample size. Use outcomes computed from each player's own track.

Inputs
Locate these first. If any is missing, stop and ask me.

Competition data: DATA_DIR = <fill in>
The entrant's turn-detection code and derived turn tables: TURN_CODE = <fill in>
A player table that joins the Combine and game files (position, height and weight too, if present)
Optional, read-only context: the entrant's draft write-up at <fill in>

Boundaries
Keep the data on this machine. Don't upload it or send it to any external service, and don't paste raw rows into chat. Aggregates and figures are fine. (Competition data usually comes with sharing restrictions.)

Never modify raw data. Write only under PROJECT_DIR = ~/bdb27-link/ with subfolders code/, derived/, results/, figures/. Run git init there and commit after each step.

The unit of inference is the player (~115), not the turn. Cluster or bootstrap by player everywhere; 58k turns are not 58k independent observations.

Keep to the metrics and models defined in Step 1. If you add a metric or model after seeing results, label it exploratory in every table and in the report, so the reader can tell it apart from the planned analyses.

Never fill a gap with an assumed value. If a number can't be computed, say so in the report.

Use R (lme4, emmeans, ggplot2) if it's installed, otherwise Python (pandas, statsmodels, scikit-learn, matplotlib). Install packages into a project-local environment and ask before installing anything system-wide.

Set random seeds. Every number in the report must come from a script in code/. Run long jobs (bootstraps, repeated splits) in the background with logs in results/logs/.

Reporting progress
After each step, send me at most five lines: what ran, the key numbers, anything surprising, what's next. Pause for me only at the points marked STOP.

Steps
Step 0 — Audit and match
Load the Combine and game turn tables and match players across them.
Report counts: Combine DBs, with game data, without (and why, if knowable).
Confirm both sets went through the same turn pipeline and parameters.
Build a table of Combine turns by drill × angle band. It shows which drills supply the 30–60° turns and the 90–150° turns.
Flag position (CB vs S) per player if available.
Write results/00_audit.md.
STOP if you can't match about 110 of the ~115 players who should have game data, or if the two sets used different turn pipelines.

Step 1 — Define the metrics and hypotheses
Write metrics.md before computing any Combine-vs-game association. It must contain:
Combine metrics (defaults; adapt to what is actually in the data and say what you changed). Unless noted, each is the per-player mean of the residual from regressing log apex retention on entry speed and angle across all Combine turns.
C1: 3-cone turn retention (all 3-cone turns)
C2: short-shuttle plant regain time (median regain time over short-shuttle turns)
C3: backpedal-45 break retention (turns in the backpedal-45 drill)
C4: baseline speed — top speed in Combine tracking, plus height and weight if available
Game metric candidates, per player, for band groups A = 30–60°, B = 60–90°, C = 90–120°, D = 120–180° (leave > 180° out of the matrix). A player needs at least 10 turns in a band group to be included for it; report how many are dropped.
G1: log apex retention, adjusted for entry speed and angle (turn level)
G2: 90th percentile of peak lateral acceleration, turns with entry speed ≥ 3 yd/s
G3: 90th percentile of peak deceleration magnitude within the turn
G4: median regain time
G5: pooled turning ability — adjusted log apex retention across all turns, all bands
Positive-control metric: game top speed (95th and 99th percentile of speed over in-play frames)
If G2–G4 need a quantity that isn't in the turn table, compute it from the smoothed tracks with the same filter, or drop the metric and say so.
Orientation and scaling: orient every metric so higher = better (negate regain time), then z-score within the matched sample.

Hypotheses
H1: C1 predicts game retention (G1) in A and B (positive).
H2: C2 predicts game plant metrics in D more than in A (slope difference).
H3: C3 predicts game metrics in C and D.
H4: C4 predicts everything (the baseline); the question is whether C1–C3 add anything to it.

Send me metrics.md. STOP and wait for my OK before Step 2, since I may adjust the definitions. If I haven't replied after 24 hours, proceed with the defaults and say so in the report.

Step 2 — Calibrate: reliability, ceilings, power, positive control
Game-side reliability for each candidate: split each player's games into random halves (200 repeats; use ~20 for anything that needs a fitted model, or use unshrunken per-player mean residuals from a pooled model), compute the metric in each half, correlate across players, and apply Spearman–Brown. Also report the mixed-model ICC for turn-level metrics.
Combine-side reliability for C1–C4: split by reps, left vs right, or drill halves where the data allow. If a metric has a single measurement per player, say so and mark it unestimated.
Ceilings: for each Combine × game pair, cap = sqrt(rel_C × rel_G). Observed correlations can't be expected to exceed it.
Minimum detectable effect: with N matched players, the smallest observed |r| detectable at 80% power, two-sided α = 0.05 is tanh(2.8016 / sqrt(N − 3)). Report it, and report the smallest true correlation detectable, which is that value divided by cap.
Positive control: correlate C4 top speed with game top speed (95th and 99th percentile). Report r with a 95% player-bootstrap CI (2,000 resamples). Why: if a link that must exist doesn't show up, the join or the units are wrong, and every later result would be suspect.
Outputs: results/reliability.csv, results/power.csv, results/positive_control.md, figures/reliability_ceiling.png.
STOP if the positive control is weak (r below about 0.3) or negative.
Report what you checked.

Step 3 — Choose the primary game metrics (by reliability only)
Primary game metrics are G1 (H1 is about retention) plus the two most reliable of G2–G5, judged by mean split-half reliability across band groups (G5 has a single value). Everything else is labelled exploratory in every table. Don't use the relationship with Combine metrics to choose; that would bake the answer into the selection.

Step 4 — Mixed models
For turn-level outcomes (G1, G5), fit:
rlmer(log_apex_ret ~ entry_speed_z + angle_z + pos +
 cmb_metric_z * band + (1 + entry_speed_z | player_id) + (1 | game_id),
 data = game_turns)
For G5 (pooled), drop band and use cmb_metric_z alone.
One model per Combine metric. Extract the band-specific slope for the Combine metric (emmeans::emtrends, or equivalent) with a 95% CI. Add a player-level cluster-bootstrap CI as a robustness check.
If pos isn't available, drop it and say so.
If the model won't converge, simplify the random effects in this order: drop the random slope, then the game intercept. Don't change the fixed effects, and say in the report what you simplified.
Where a Combine metric's reliability is known, also report the disattenuated slope (slope per SD ÷ sqrt(rel_C)), labelled secondary.
For percentile or median outcomes (G2–G4), regress the player-level value on the Combine metric (plus position) with bootstrap CIs, and label those cells player rather than turn.
Output results/mixed_models.csv with columns: combine_metric, game_metric, band, estimate, ci_low, ci_high, n_players, n_turns, level, converged, notes.

Step 5 — Transfer matrix, incremental value, band specificity
Transfer matrix: rows C1–C4, columns band groups A–D, one panel per primary game metric. Each cell is the standardised effect with a 95% CI and N players. Save results/transfer_matrix.csv and figures/transfer_matrix.png. Mark which cells come from turn-level models and which from player-level regressions.
Incremental value over the baseline (C4 plus height and weight): for each of C1–C3 and each primary game metric, report ΔR² at the player level with a bootstrap CI, and out-of-sample performance by Combine class (train on two classes, test on the third; report R² and RMSE against the baseline-only model). No variable selection, and at most two predictors beyond the baseline at a time. Save results/incremental_cv.csv.
Band specificity (game data only): for each player, compute adjusted retention per band group separately in two random halves of their games (200 repeats). Report cross-band split-half correlations next to same-band ones, and the disattenuated cross-band correlation, cross ÷ sqrt(rel_A × rel_B). Similar values mean the bands behave as one skill; much lower values mean distinct skills. Save results/band_specificity.csv and figures/band_specificity.png.

Step 6 — Numbers for a pilot of the proposed 45° drill
The entry can't validate a drill that isn't in the data, so specify what a pilot has to show.
Required single-rep ICC for a k-rep average to reach reliability R: rho = R / (k − (k − 1) × R). Table for k ∈ {3, 6, 9} and R ∈ {0.7, 0.8}. Compare with the game ICCs and any Combine within-player consistency you could estimate.
Players needed to detect a true correlation r at 80% power: n = ((1.96 + 0.8416) / atanh(r × cap))² + 3. Table for r ∈ {0.2, 0.3, 0.4} and cap values drawn from the Step 2 reliabilities, plus cap = 1 as the noiseless best case.
Save results/pilot_design.csv.

Done when
Every file named above exists, and every number in REPORT.md traces to a file in results/.
I have the report and the draft paragraph.

If time is short
Protect in order: Step 2, then the transfer matrix (Steps 4–5), then band specificity, then the out-of-sample check, then Step 6. Tell me what you're cutting rather than cutting it silently.

Optional extras (only if I ask after the report)
Sensitivity of the 30–60° share ratio (game ÷ Combine) to the angle floor (25/30/35°), minimum speed (2.0/2.5/3.0 yd/s) and smoothing window, with player-cluster bootstrap CIs.
Game band shares restricted to post-snap frames, if the gamefiles mark them.
[Verbatim end]

---

## 2. Resolved inputs (PM, verified 2026-12-02)

| Placeholder | Resolved value |
|---|---|
| `DATA_DIR` | `/mnt/project_data/conor_downloads/bdb27` (read-only) |
| `TURN_CODE` | `/home/conormalone/.openclaw/workspace/BDB27` (read-only) |
| Player table | `DATA_DIR/players.csv` (nfl_id, display_name, draft_year, nfl_position, draft slot) joined to `DATA_DIR/combine_results.csv` (combine_height, combine_weight, 3-cone, short shuttle, etc., 510 rows each) |
| Draft write-up | `TURN_CODE/TASK.md`, `TURN_CODE/notes/report-draft.md` (read-only context) |

**Canonical turn tables (do not re-derive):**

- Combine: `TURN_CODE/outputs/turns/turns.parquet`, filter
  `setting == "combine" and position == "DB"` → **1,179 rows / 122 players**
  (the unfiltered file also holds other positions and 7,143 sample game rows).
- Game: `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/bdb27_full_db_turns.parquet`,
  filter `valid == True` → **58,664 rows / 115 players / 2,234 player-games**
  (the one invalid row fails `speed_above_cap`).
- Full game tracking CSVs are **not on this host** (the archived paths are stubs).
  The 58,664-row parquet is the authoritative game-side artefact. If a later step
  needs a quantity absent from it, the answer is "drop the metric and say so",
  not "re-derive tracking".

Python: `/home/conormalone/.openclaw/workspace/BDB27/.venv/bin/python`
(pandas 3.0.3, numpy 2.5.1, scipy 1.18.0, statsmodels 0.14.6, sklearn 1.9.0,
matplotlib 3.11.1, pyarrow 25.0.0, duckdb 2.0.0). Use read-only or create a
project-local venv. R is not installed.

---

## 3. Step 0 scope (this run)

**0a — audit on the canonical tables (done first, retained as before/after evidence).**

1. Load both tables, compare schemas, match on `nfl_id` (+ `draft_year` sanity).
2. Count Combine DBs, matched, unmatched — and the reason for each unmatched one.
3. Confirm pipeline and parameters from code/config/manifests:
   - same code path (`src/bdb27/turns.py` / `kinematics.py`),
   - primary smoother, segmentation rule, `valid` definition, angle-edge rule,
   - speed floors per setting (this is the open issue, §4).
4. Combine drill × angle-band table (unsigned bands: `[30,60)`, `[60,90)`,
   `[90,120)`, `[120,150)`, `[150,180)`, `[180,∞)` labelled `>180`), with turns
   and distinct players per drill and per band.
5. Position flag per player: `players.nfl_position` (CB / SS / FS / DB-ambiguous)
   plus the modal game `position`; report disagreements.
6. Write `results/00_audit.md` and `derived/player_match.csv`
   (nfl_id, names, draft_year, in_combine, in_game, position_player,
   position_game_modal, height, weight, n_combine_turns, n_combine_30_60,
   n_game_turns, n_game_30_60).

No Combine–game association is computed. `metrics.md` is not written until the §4
question is answered (or the 24-hour default applies at Step 1).

**0b — Conor's ruling applied (2026-12-02 21:46: "Ok go with 3").**

- Both settings use a **2.0 yd/s** floor. The game table is unchanged.
- The Combine turns are re-detected at 2.0 with every other parameter at its
  committed value (`savgol_g9_p3`, 30°, 0.5 s, `speed_maxima` segmentation, same
  bands), using a project-local config copy in which **only**
  `detector.speed_floor_combine` changes 2.5 → 2.0. The BDB27 tree and its
  `config.yaml` are never edited.
- Full 64-column turn table → `derived/combine_turns_floor2.0.parquet`; the 2.5
  control pass is retained as `derived/combine_turns_floor2.5_control.parquet`.
- Verification: the 2.5 control must reproduce the canonical 1,179 / 26 / 237 /
  159 / 499 / 128 / 130 exactly; the 2.0 pass must reproduce D190's 1,463 / 32
  (2.19%) / 684 (46.75%) / 122 players. Any miss → stop, report the discrepancy,
  adjust nothing.
- The revised `results/00_audit.md` states the ruling, the before/after
  (1,179 → 1,463 turns; 26 → 32 in 30–60; 2.21% → 2.19% of own turns), and puts
  the headline band table on the 2.0 Combine set. The 2.5 numbers stay as an
  audit before/after row.
- Then Step 1: `metrics.md` on the 2.0 table, including the C1 (3-cone, ~24 DBs)
  and C2 (shuttle, ~28 DBs) coverage limits and the resulting N. STOP before
  Step 2.

### Step 0 acceptance checks

- [ ] Counts reported: 122 Combine DBs / 1,179 turns; 115 with game data /
      58,664 valid turns / 2,234 player-games; 7 unmatched named, each with a
      reason from data (position change, no game rows, etc.).
- [ ] Overlap is exactly 115 and the audit states it; no player is silently lost.
- [ ] Schema comparison states shared columns, type differences, and any column
      present on only one side.
- [ ] Provenance table covers: git revision and config SHA for each artefact,
      primary smoother, segmentation, speed floor(s), `valid` rule, angle floor.
      The two revisions are reported; `git diff --stat` between them for
      `src/bdb27/turns.py` and `src/bdb27/kinematics.py` is recorded.
- [ ] Speed-floor audit: number and % of game turns with `entry_speed < 2.5` or
      `exit_speed < 2.5`, overall, per band, and the effect on the 30–60 share;
      same check for Combine (expected zero below 2.5).
- [ ] Drill × band table sums to 1,179 turns; player counts per drill sum
      consistently (players appear in more than one drill, so state that).
- [ ] Every matched player has a CB/S flag or is explicitly labelled
      `DB (ambiguous)`.
- [ ] `results/00_audit.md` and `derived/player_match.csv` exist; the script runs
      clean from `code/` with the venv Python and logs to `results/logs/00_audit.log`.
- [ ] Aggregates only in the audit; no raw rows pasted.
- [ ] Output is deterministic (sorted, fixed formatting, no timestamps that vary
      between runs beyond a run stamp).
- [ ] 0b control reproduced the canonical 2.5 counts exactly, and the 2.0 pass
      reproduced D190's counts exactly; both stated reproduced/not-reproduced.
- [ ] `derived/combine_turns_floor2.0.parquet` has the full canonical 64-column
      schema (set equality asserted), one row per detected DB turn.
- [ ] `metrics.md` exists before any Step 2 association, defines every metric and
      model, and states the coverage N for C1/C2/C3/C4.

### Step 0 STOP conditions

- Match rate below ~110 of the ~115 expected → stop and report.
- The two sets used different **turn pipelines** (different code path or turn
  logic) → stop and report. A differing *parameter* is reported under §4 and also
  stops the run before Step 1, per Main's instruction: do not pick a floor
  silently and do not re-derive turns.

---

## 4. Step 0 question — resolved by Conor (2026-12-02 21:46)

**Ruling (verbatim: "Ok go with 3"):** both settings at **2.0 yd/s**. Game side
unchanged; Combine side re-detected at 2.0. This is explicit authorisation to
re-derive the Combine turns, so the "don't re-derive without asking" clause is
satisfied. The implementation is §3 0b.

The evidence that forced the question is retained below and in
`results/00_audit.md` (before/after table).

Conor's stated definition says **speed > 2.5 yd/s at entry and at exit**. The
entrant's implementation is setting-specific, by design (decision D127,
`notes/decisions.md`):

- `detector.speed_floor_combine: 2.5`
- `detector.speed_floor_game: 2.0`

and the same floor is applied in three places: the trigger, the entry/exit accept
gate, and the `plant` definition (`turns.py:229–230`, `turns.py:439–451`,
`kinematics.py:228–240`, `kinematics.py:280`).

PM-verified counts (2026-12-02):

- Game: 13,667 / 58,664 valid turns (23.3%) have entry or exit < 2.5;
  7,777 → 2,265 (29.1%) in the 30–60° band.
- Filtering the game side to ≥ 2.5 leaves 44,997 turns, 115 players, 2,217
  player-games; the 30–60° share becomes 12.25% (5,512 / 44,997), not 13.3%.
- Combine: minimum entry 2.506, minimum exit 2.503 — already at the 2.5 floor.
- The two artefacts were built at different git revisions (`3e708f1` combine,
  `aeb483c` game) but `turns.py` and `kinematics.py` are unchanged between them;
  only `config.yaml` differs, and the speed-floor values are unchanged.

The audit records this as a resolved definition change, not a defect. Headline
shares are now stated on the 2.0 Combine set (32 / 1,463 = 2.19%) against the
unchanged game set (7,777 / 58,664 = 13.26%), a 6.06× ratio. The 2.5 Combine
numbers (26 / 1,179 = 2.21%) remain in the before/after table as audit evidence.

---

## 5. Working rules for every role

- Player is the unit of inference; cluster or bootstrap by player.
- No arbitrary gates: print every count with its denominator; never abort a cell
  because n is small.
- Seeds fixed and recorded; long jobs in the background under `results/logs/`.
- Never modify raw data or the BDB27 tree.
- No external upload; no raw rows in chat or reports.
- Every number in the report must trace to `results/`.
- Code: PEP 8, type hints, docstrings, config/paths at top, deterministic output.
