# Positive control — laptop run (game top speed vs C4 top speed)

Status: computed on the full game tracking in this notebook.

## Files used

- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\game_tracking_2023.csv`
- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\game_tracking_2024.csv`
- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\game_tracking_2025.csv`
- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\raw\game_tracking_2023.csv`
- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\raw\game_tracking_2024.csv`
- `c:\Users\conny\OneDrive\Documents\NFL\nfl-big-data-bowl-2027\BDB27\BDB27\data\raw\game_tracking_2025.csv`

## Diagnostics

- plays scanned: 114,565
- players found: 115 / 115
- median frames per player: 52946
- plays without ball_snap: 293 (first frame used)
- plays without terminal event: 204 (last frame used)
- seed: 20261203; bootstrap reps: 2000

## Result (primary: provided s, in-play frames)

| percentile | r | 95% CI | N players | estimable reps |
|---|---:|---|---:|---:|
| p95 | 0.016195 | [-0.161478, 0.203846] | 115 | 2000/2000 |
| p99 | 0.134498 | [-0.060184, 0.312168] | 115 | 2000/2000 |

## Interpretation (descriptive)

- p95: r = 0.016195, 95% CI [-0.161478, 0.203846], N = 115, pre-specified bar 0.3, r - 0.3 = -0.283805
- p99: r = 0.134498, 95% CI [-0.060184, 0.312168], N = 115, pre-specified bar 0.3, r - 0.3 = -0.165502

Reported, not gated: these values do not stop the project (Conor ruling 2026-12-03: "Remove any arbitrary limits that stops it from running.").

Thin-sample advisory (p95): N < 30 would be descriptive only; N here = 115.
Thin-sample advisory (p99): N < 30 would be descriptive only; N here = 115.
