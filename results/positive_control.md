# Positive control — game top speed vs Combine top speed (C4)

**Status: NOT COMPUTABLE ON THIS HOST.** The full game-tracking files are not present here (only a partial 2023 sample, which ruling 1 excludes). The compute path is implemented in `code/positive_control.py` and exercised end-to-end by the laptop notebook.

## Paths tried (exact names, no glob on this host)

- `/mnt/project_data/conor_downloads/bdb27/game_tracking_2023.csv`
- `/mnt/project_data/conor_downloads/bdb27/game_tracking_2024.csv`
- `/mnt/project_data/conor_downloads/bdb27/game_tracking_2025.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/game_tracking_2023.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/game_tracking_2024.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/game_tracking_2025.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/game_tracking_2023.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/game_tracking_2024.csv`
- `/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/game_tracking_2025.csv`
- `/home/conormalone/bdb27-link/data/game_tracking_2023.csv`
- `/home/conormalone/bdb27-link/data/game_tracking_2024.csv`
- `/home/conormalone/bdb27-link/data/game_tracking_2025.csv`
- `/home/conormalone/bdb27-link/data/raw/game_tracking_2023.csv`
- `/home/conormalone/bdb27-link/data/raw/game_tracking_2024.csv`
- `/home/conormalone/bdb27-link/data/raw/game_tracking_2025.csv`
- `/home/conormalone/Downloads/game_tracking_2023.csv`
- `/home/conormalone/Downloads/game_tracking_2024.csv`
- `/home/conormalone/Downloads/game_tracking_2025.csv`
- `/home/conormalone/bdb27/game_tracking_2023.csv`
- `/home/conormalone/bdb27/game_tracking_2024.csv`
- `/home/conormalone/bdb27/game_tracking_2025.csv`
- `/home/conormalone/bdb27/data/game_tracking_2023.csv`
- `/home/conormalone/bdb27/data/game_tracking_2024.csv`
- `/home/conormalone/bdb27/data/game_tracking_2025.csv`

## What to set

Place `game_tracking_2023.csv`, `game_tracking_2024.csv` and `game_tracking_2025.csv` in one of the directories above (or edit `GAME_TRACKING_DIRS` in the notebook's config cell). The host script itself never globs, so a `*_sample.csv` cannot be mistaken for the full data.

## C4 side computed here

- matched players: 115 (of the 122 Combine DBs) — n=115 as required
- attempt blocks: 1,432; frames: 108,650 of 463,189 tracking rows
- top speed (yd/s): min 9.073592, q25 10.749805, median 10.990288, q75 11.177467, max 11.858614 (max < 13: True)

## Laptop instructions

Open `notebooks/02_positive_control_laptop.ipynb` and Run All. It reads `derived/combine_top_speed.csv` and `derived/player_match_floor2.0.csv`, locates the full tracking with the printed candidate list, computes per-player in-play p95/p99 speed, correlates with C4 top speed, writes `results/positive_control_laptop.md` and `figures/positive_control.png`, and prints r/CI/N as descriptive output (reported, not gated).

## Interpretation (ruling 2026-12-03)

Conor ruling 2026-12-03: "Remove any arbitrary limits that stops it from running."

The positive control is reported, not gated: `r`, its bootstrap CI and `N` are printed with the 0.3 bar as a descriptive reference (and `r - 0.3`), but no value of `r` halts any cell, script or the project.
