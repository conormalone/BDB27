# 00 — Audit and player match (BDB27 link, Step 0)

**Date:** 2026-12-02
**Definition:** Conor's ruling of 2026-12-02 21:46 ("Ok go with 3") — **both
settings use a 2.0 yd/s entry/exit speed floor**. The game table is unchanged;
the Combine turns were re-detected at 2.0 with every other parameter held at its
committed value. The headline band table below is stated on the **2.0 Combine
set**; the 2.5 Combine numbers are retained as before/after audit evidence.

**Inputs (read-only):**
- Combine: `BDB27/outputs/turns/turns.parquet`, `setting=="combine"` and
  `position=="DB"` (canonical 2.5: 1,179 turns / 122 players).
- Game: `bdb27_full_db_turns.parquet`, `valid==True` (58,664 turns / 115 players
  / 2,234 player-games).
- Roster and measurements: `players.csv` and `combine_results.csv` (510 rows each).

---

## 1. Rebuild and reproduction (the only changed parameter)

The Combine detector was re-run through the same code path
(`src/bdb27/turns.py` / `kinematics.py`, primary smoother `savgol_g9_p3`,
30° minimum angle, 0.5 s window, `speed_maxima` segmentation) from a
project-local config copy with **exactly one line changed**:

```diff
-    speed_floor_combine: 2.5
+    speed_floor_combine: 2.0
```

`diff -u` shows one changed line; both config SHA-256 values are in
`results/floor2_rebuild_checks.md`. The BDB27 tree and its `config.yaml` were
not modified.

**Control pass (2.5 yd/s)** reproduced the canonical table exactly:

| band | expected | got |
|---|---:|---:|
| 30–60 | 26 | 26 |
| 60–90 | 237 | 237 |
| 90–120 | 159 | 159 |
| 120–150 | 499 | 499 |
| 150–180 | 128 | 128 |
| >180 | 130 | 130 |
| total | 1,179 | 1,179 |
| players | 122 | 122 |

**Test pass (2.0 yd/s)** reproduced D190's committed checksum exactly, including
a one-to-one turn-key match (1,463 / 1,463 keys). The 2.5 control is also
value-identical to the canonical table on all 1,179 keyed rows: 1,179/1,179 keys
join, 0 either-only, and the maximum absolute difference on every shared numeric
column is 0.0.

| band | D190 | got | share of 1,463 |
|---|---:|---:|---:|
| 30–60 | 32 | 32 | 2.19% |
| 60–90 | 281 | 281 | 19.21% |
| 90–120 | 188 | 188 | 12.85% |
| 120–150 | 684 | 684 | 46.75% |
| 150–180 | 140 | 140 | 9.57% |
| >180 | 138 | 138 | 9.43% |
| total | 1,463 | 1,463 | 100% |
| players | 122 | 122 | |

The full 64-column table is `derived/combine_turns_floor2.0.parquet`; the 2.5
control is `derived/combine_turns_floor2.5_control.parquet`. Column names and
order match the canonical combine table (64/64). Evidence:
`results/floor2_rebuild_checks.md`.

The Combine manifest in the BDB27 tree carries the sample-mode stamp
(`PLACEHOLDER_SAMPLE`). That stamp is about the game-side sample, not the
Combine file: the Combine tracking file is the full 2023–2025 file, and the
control pass reproduces its 1,179 turns / 122 players exactly. No Combine
player or drill is being inferred from the game sample.

**Pipeline provenance.** The Combine artefact was built at git revision
`3e708f1` and the game artefact at `aeb483c`. `git diff --stat 3e708f1 aeb483c`
over `src/bdb27/turns.py` and `src/bdb27/kinematics.py` is empty: the detector
code is unchanged between the two runs. The control pass above is the empirical
proof that the detector parameters also reproduce the canonical counts. The
game `valid` rule is `not gap_above_limit and not speed_above_cap`; one of
58,665 game rows is invalid (speed cap). All 1,463 Combine turns at 2.0 are
valid. Bands are left-closed/right-open; a turn at exactly 30.0° is included and
`>180` means `[180, inf)`.

---

## 2. Schema comparison

| item | Combine (DB) | Game (valid) |
|---|---|---|
| rows | 1,463 | 58,664 |
| columns | 64 | 65 |
| game-only column | — | `season` |
| shared columns | 64 | 64 |

Type differences on shared columns: `game_id` and `play_id` are `float64` in the
Combine table and `int64` in the game table (Combine rows are null there);
`orientation_flag` is `object` in the Combine table (all null) and `bool` in the
game table. No shared data column is missing on either side.

---

## 3. Player match

| count | n |
|---|---:|
| Combine DBs (2023–2025) | 122 |
| Combine DBs with game turns | **115** |
| Combine DBs without game turns | 7 |
| Game players not in the Combine DB set | 0 |
| Valid game turns | 58,664 |
| Valid game player-games | 2,234 |

All 122 Combine DBs are present in `players.csv` and `combine_results.csv`; the
match is on `nfl_id` and `draft_year` agrees for all 115 matched players.

### The seven without game data

| nfl_id | name | draft year | roster position | player_play games | why no DB turns |
|---:|---|---:|---|---:|---|
| 57253 | Sione Vaki | 2024 | RB | 13 | changed position; no DB turns |
| 57272 | Jaylon Carlies | 2024 | MLB | 13 | changed position; no DB turns |
| 57362 | James Williams | 2024 | ILB | 14 | changed position; no DB turns |
| 58293 | Caleb Ransaw | 2025 | FS | 0 | no player_play rows; no game tracking |
| 58374 | Zah Frazier | 2025 | CB | 0 | no player_play rows; no game tracking |
| 58417 | Robert Longerbeam | 2025 | CB | 0 | no player_play rows; no game tracking |
| 59000 | Malik Verdon | 2025 | ILB | 0 | undrafted; changed position; no games |

The `player_play` check is auxiliary and only establishes participation; it does
not explain why a player who participated produced no valid turn. The three
rookie DBs have no `player_play` rows at all, so the absence is at the game-file
level, not a detector threshold. Source: `derived/unmatched_players.csv`.

---

## 4. Position (CB vs S)

Player-level flag from `players.nfl_position`; SS/FS are grouped as S. Game
modal position is from the matched turn rows.

| matched players | n | game modal |
|---|---:|---|
| CB | 58 | CB 58 |
| S (SS 28 + FS 24) | 52 | SS 28, FS 24 |
| DB (ambiguous) | 5 | DB 5 |
| **total** | **115** | |

There is no CB/S disagreement between the roster flag and the modal game label
among the 115 matched players. The five `DB` players (Josh Proctor, Zy Alexander,
O'Donnell Fortune, Mello Dotson, Jermari Harris) are labelled `DB` by both the
roster and the game file; they are **not** assigned to CB or S. They contribute
101 game turns in total. The unmatched seven are 2 CB, 1 S and 4 non-DB.

**Label convention in `player_match_floor2.0.csv`.** The `position_player`
column has three values: `CB`, `S`, and `DB-ambiguous`. `DB-ambiguous` is the
"not rostered as CB or S" bucket: it contains the five true `DB` players plus the
four players who changed position (Vaki RB, Carlies MLB, Williams ILB, Verdon
ILB). The audit separates those four by roster position; the same roster position
is carried in `derived/unmatched_players.csv`. No CB/S value is assigned to any
of the nine.

---

## 5. Combine turns by drill × angle band (2.0 set)

Cells are turn counts; the last column is distinct players in that drill.
Players appear in several drills, so the player column does not sum to 122.

| drill | 30–60 | 60–90 | 90–120 | 120–150 | 150–180 | >180 | total | players |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BOX_DRILL | 2 | 1 | 9 | 301 | 49 | 7 | 369 | 122 |
| W_DRILL | 7 | 9 | 23 | 224 | 9 | 0 | 272 | 113 |
| TERYL_AUSTIN_DRILL_2 | 2 | 93 | 11 | 15 | 37 | 60 | 218 | 111 |
| BACK_PEDAL_AND_90_DEGREE_BREAK_TO_BALL | 4 | 81 | 52 | 0 | 0 | 0 | 137 | 119 |
| BACK_PEDAL_AND_TRANSITION_45_DEGREE_REACTION | 1 | 8 | 86 | 38 | 0 | 0 | 133 | 71 |
| THREE_CONE_DRILL | 13 | 47 | 0 | 6 | 8 | 38 | 112 | 24 |
| TERYL_AUSTIN_DRILL_1 | 1 | 4 | 1 | 100 | 2 | 0 | 108 | 101 |
| SHORT_SHUTTLE | 1 | 1 | 0 | 0 | 35 | 33 | 70 | 28 |
| GAUNTLET_DRILL | 0 | 36 | 5 | 0 | 0 | 0 | 41 | 41 |
| FORTY_YARD_DASH | 1 | 1 | 1 | 0 | 0 | 0 | 3 | 3 |
| **all drills** | **32** | **281** | **188** | **684** | **140** | **138** | **1,463** | **122** |

Distinct players with at least one turn in each band: 30–60 **22**, 60–90 117,
90–120 97, 120–150 122, 150–180 83, >180 78.

**Which drills supply the two bands of interest:**

- **30–60:** 32 turns from 22 players across 9 drills. The largest sources are
  THREE_CONE (13 turns, 11 players) and W_DRILL (7 turns, 6 players). No drill
  supplies a shallow-arc sample of any size.
- **90–150:** 872 turns. BOX_DRILL 310, W_DRILL 247,
  BACK_PEDAL_AND_TRANSITION_45 124, TERYL_AUSTIN_1 101,
  BACK_PEDAL_AND_90 52, TERYL_AUSTIN_2 26, THREE_CONE 6, GAUNTLET 5,
  FORTY_YARD 1.
- **120–150 alone:** 684 turns from all 122 players, dominated by BOX (301),
  W_DRILL (224) and TERYL_AUSTIN_1 (100).

The practical point for Steps 1–6: the battery's plant supply is deep at
120–150°, and its arc supply is at 60–90°; the 30–60° band is thin everywhere.
The 3-cone is the only drill with more than a handful of 30–60° turns, and it
covers only 24 players in total.

---

## 6. Before/after and the game comparison

| set | turns | 30–60 | 30–60 share | 90–150 | 120–150 | 120–150 share |
|---|---:|---:|---:|---:|---:|---:|
| Combine 2.5 (before) | 1,179 | 26 | 2.21% | 658 | 499 | 42.32% |
| **Combine 2.0 (ruling)** | **1,463** | **32** | **2.19%** | **872** | **684** | **46.75%** |
| Game (unchanged) | 58,664 | 7,777 | 13.26% | 24,460 | 11,444 | 19.51% |

- The 2.0 floor adds **284** Combine turns, of which **6** are in 30–60°. The
  30–60 share is essentially unchanged (2.21% → 2.19%) because the extra turns
  are concentrated at 120–150° (+185).
- The number of players with any 30–60° turn rises from 16 to 22; the number of
  30–60° turns rises from 26 to 32.
- Game ÷ Combine share at 30–60 is **6.06×** (13.26% / 2.19%); at 120–150 it is
  **0.42×** (19.51% / 46.75%).

**Floor asymmetry that remains in the data.** Both settings now use 2.0, but
the game table still contains 13,667 / 58,664 valid turns (23.3%) with entry or
exit below 2.5, and 2,265 / 7,777 (29.1%) of the game's 30–60° turns are in that
set. Source: `derived/game_speed_floor_counts.csv`. The ruling deliberately
keeps them: the game side is unchanged. Any later sensitivity that filters the
game side to ≥ 2.5 must be labelled, and it yields a 30–60 game share of 12.25%
(5,512 / 44,997), not 13.26%.

---

## 7. Coverage limits that Step 1 must carry

| Combine metric | drill | turns | players | with game | 30–60 turns (players) |
|---|---|---:|---:|---:|---:|
| C1 3-cone retention | THREE_CONE | 112 | 24 | 22 | 13 (11) |
| C2 shuttle regain | SHORT_SHUTTLE | 70 | 28 | 26 | 1 (1) |
| C3 backpedal-45 retention | BACK_PEDAL_AND_TRANSITION_45 | 133 | 71 | 67 | 1 (1) |
| C4 top speed | all Combine tracking | — | 122 | 115 | — |

- C1 has **22 matched players**; its own 30–60 subset is 11 players. It is not a
  30–60 drill metric: most 3-cone turns are 60–90° or >180°.
- C2 has **26 matched players** and one 30–60 turn. It is a plant-regain metric,
  not a shallow-arc metric.
- C3 has **67 matched players**, but its turns are 90–150°: it is the existing
  plant/backpedal drill, not a 30–60 drill.
- C4 is the only fully covered baseline (115 matched players).

These counts are the honest denominator for H1 (C1 → G1 in A/B) and H2
(C2 → plant metrics). They do not block the analysis; they set its power.

---

## 8. Checks passed

- [x] 122 Combine DBs; 1,179 canonical / 1,463 at 2.0 turns; 115 with game data;
      58,664 valid game turns; 2,234 player-games; overlap exactly 115.
- [x] Seven unmatched players named, with the reason knowable from the data.
- [x] Same detector code across the two build revisions (`turns.py`,
      `kinematics.py` diff empty); the only changed parameter is the Combine
      floor, proven by a one-line config diff and an exact 2.5 control.
- [x] 2.0 rebuild reproduces D190 exactly, including a 1,463/1,463 turn-key
      match.
- [x] Full 64-column table; column names/order identical to the canonical
      Combine table.
- [x] Drill × band table sums to 1,463 turns; player counts stated separately.
- [x] Position flag for every matched player; the five `DB` players are marked
      ambiguous, not assigned.
- [x] No Combine–game association computed; no raw rows in this audit.
- [x] All numbers above trace to `results/floor2_rebuild_checks.md`,
      `derived/combine_floor_bands.csv`,
      `derived/combine_drill_band_floor2.0.csv`,
      `derived/combine_metric_coverage.csv`,
      `derived/player_match_floor2.0.csv`,
      `derived/unmatched_players.csv`, `derived/position_crosstab.csv`, or
      `derived/game_speed_floor_counts.csv`.

---

## 9. Files

| file | contents |
|---|---|
| `derived/combine_turns_floor2.0.parquet` | full 64-column Combine DB turn table, 2.0 floor (1,463 rows) |
| `derived/combine_turns_floor2.5_control.parquet` | full 64-column control table, 2.5 floor (1,179 rows) |
| `derived/combine_floor_bands.csv` | band counts/shares for 2.5, 2.0 and game, with game÷combine ratios |
| `derived/combine_drill_band_floor2.0.csv` | long drill × band counts and distinct players |
| `derived/combine_metric_coverage.csv` | per-drill turns, players, game overlap, 30–60 and 120–150 coverage |
| `derived/player_match_floor2.0.csv` | 122-row player match table (three-label position flag, height, weight, turn counts) |
| `derived/unmatched_players.csv` | the seven unmatched players, roster position and the knowable reason |
| `derived/position_crosstab.csv` | matched players: roster position × modal game position |
| `derived/game_speed_floor_counts.csv` | game turns below 2.5 at entry/exit, overall and by band |
| `results/floor2_rebuild_checks.md` | control/test reproduction, schema equality, config diff |
| `code/01_floor2_rebuild.py` | rebuild script (coder-written; run by the PM) |
| `config/config_floor2.0.yaml` | project-local config copy; one line changed |
