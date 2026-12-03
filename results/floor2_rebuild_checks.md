# Step 0b — Combine 2.0 floor rebuild: machine checks

Aggregates only. No raw rows. Seed `20270106` (not used by detection; recorded).

## Inputs

| input | rows | expected |
|---|---:|---:|
| combine_tracking | 463,189 | 463,189 |
| combine_results | 510 | 510 |
| players | 510 | 510 |
| canonical combine DB turns | 1,179 | 1,179 |
| game DB turns (valid) | 58,664 | 58,664 |

## Control pass — 2.5 yd/s vs the canonical Combine table

Scored on VALID turns, denominator 1,179.

| band | expected | got | match |
|---|---:|---:|:---:|
| 30-60 | 26 | 26 | YES |
| 60-90 | 237 | 237 | YES |
| 90-120 | 159 | 159 | YES |
| 120-150 | 499 | 499 | YES |
| 150-180 | 128 | 128 | YES |
| >180 | 130 | 130 | YES |
| total | 1179 | 1179 | YES |
| players | 122 | 122 | YES |

Control reproduced: **YES**.

## Test pass — 2.0 yd/s vs D190

Scored on VALID turns, denominator 1,463. D190 file has 1,463 rows
(1,463 valid).

| metric | D190 | got | match |
|---|---:|---:|:---:|
| total | 1463 | 1463 | YES |
| 30-60 | 32 | 32 | YES |
| 60-90 | 281 | 281 | YES |
| 90-120 | 188 | 188 | YES |
| 120-150 | 684 | 684 | YES |
| 150-180 | 140 | 140 | YES |
| >180 | 138 | 138 | YES |
| players | 122 | 122 | YES |

Turn-key set (nfl_id, drill_name, event_id, attempt, frame_centre):
1,463 of 1,463 D190 keys matched; 0 ours-only,
0 D190-only (1,463 ours, 1,463 D190).

2.0 reproduced: **YES**.

## Full-table counts

| pass | rows (incl. invalid) | valid | players | invalid |
|---|---:|---:|---:|---:|
| combine 2.5 control | 1,179 | 1,179 | 122 | 0 |
| combine 2.0 | 1,463 | 1,463 | 122 | 0 |

## Full-table column set vs canonical

Canonical combine table has 64 columns. Rebuilt table has
64 columns. Same names in the same order: **YES**.
No differences.

## Band shares

| set | total | 30-60 | 30-60 share | 120-150 | 120-150 share |
|---|---:|---:|---:|---:|---:|
| combine_2.5 | 1,179 | 26 | 2.21% | 499 | 42.32% |
| combine_2.0 | 1,463 | 32 | 2.19% | 684 | 46.75% |
| game | 58,664 | 7,777 | 13.26% | 11,444 | 19.51% |

Game 30-60 share **13.26%** (7,777 / 58,664);
game-to-combine 2.0 share ratio **6.06x**
(13.2569% / 2.1873%).

## Config diff proof

- `/home/conormalone/.openclaw/workspace/BDB27/config.yaml` sha256 `edaf16d6d250d363386036c77c148fc6c6599cc3c9dfc2bad733aad92148f733`
- `/home/conormalone/bdb27-link/config/config_floor2.0.yaml` sha256 `f877f87fe9ee095a276295a893c1616cf3f262bec8c975c593d96fceba6fc649`
- exactly one line changed:

```diff
--- /home/conormalone/.openclaw/workspace/BDB27/config.yaml	2026-11-23 16:49:12.562205292 +0000
+++ /home/conormalone/bdb27-link/config/config_floor2.0.yaml	2026-12-02 23:13:10.657282291 +0000
@@ -125,7 +125,7 @@
   detector:
     window_s: 0.5                    # heading change measured across 5 frames
     min_turn_angle_deg: 30.0         # minimum turn, design choice
-    speed_floor_combine: 2.5         # yd/s; below this heading is unreliable
+    speed_floor_combine: 2.0         # yd/s; below this heading is unreliable
     speed_floor_game: 2.0
     nms_min_separation_s: 0.3
     # A turn is measured from its start to its end: from the peak angular rate,
```

## Outputs written

| file | rows |
|---|---:|
| derived/combine_turns_floor2.5_control.parquet | 1,179 |
| derived/combine_turns_floor2.0.parquet | 1,463 |
| derived/combine_floor_bands.csv | 21 |
| derived/combine_drill_band_floor2.0.csv | 60 |
| derived/combine_metric_coverage.csv | 10 |
| derived/player_match_floor2.0.csv | 122 |
