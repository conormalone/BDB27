# Step 2 write-up: the speed positive control

## What was tested and why

The positive control pairs two ways of measuring the same physical quantity: top speed. On the Combine side, C4 is peak smoothed x/y speed, taken as the maximum over each player's attempt blocks. On the game side, top speed is the 95th and 99th percentile of the provided speed column over every in-play frame: all phases of play, from standing to sprinting. No turn is identified, no angle band is applied, and none can be read from the result. The control asks one thing: whether the two sources measure straight-line speed consistently. If the join is sound and the two are calibrated the same way, a strong correlation is what you should see. That is what makes it a control: a test whose answer is known in advance, run to check the machinery rather than to discover something.

The run happened on Conor's laptop, because the full game tracking is not on this host. `positive_control.md` lists the host paths that were tried and found empty. `positive_control_laptop.md` holds the result. The join matched 115 of the 122 Combine defensive backs from 2023 to 2025, covering 2,234 player-games.

## The result

**The positive control is at zero: game top speed against Combine top speed is r = 0.016 (p95) and r = 0.134 (p99) across 115 players, and both intervals span zero. The join is not the problem. Both speed measures correlate only about −0.38 and −0.37 with the externally measured 40-yard time, so under a single shared factor they can share at most about 0.14, which is what they do.**

From `positive_control_laptop.md`:

| measure | r | 95% CI | N |
|---|---:|---|---:|
| game p95 vs C4 | 0.016195 | [−0.161478, 0.203846] | 115 |
| game p99 vs C4 | 0.134498 | [−0.060184, 0.312168] | 115 |

Both bootstrap intervals come from 2,000 of 2,000 estimable reps. The same run scanned 114,565 plays, found all 115 players, and hit two small gaps: 293 plays with no snap marker (the first frame was used instead) and 204 with no terminal marker (the last frame was used). Seed 20261203.

Both intervals cross zero. Both point estimates sit far below the 0.3 reference bar printed in that file as a descriptive marker, not a pass/fail line.

## Why it fails: the ceiling arithmetic

First, the join is fine. Three things say so. 115 of 122 players matched, draft years agree on both sides, and the game speeds are plausible — `positive_control.md` reports a C4 distribution with n = 115 and a maximum of 11.86 yd/s, under the 13 yd/s cap. A mis-join would not simultaneously produce believable speeds and a near-zero correlation. And the same laptop pass found every one of the 115 players while reading 114,565 plays.

Second, each measure is only moderately tied to the external yardstick. Against the 40-yard dash time, Combine tracking top speed correlates about −0.38, and game max speed about −0.37. Faster players show up as faster in both sets, but neither measure is close to a clean read on 40 time.

Third, the ceiling follows. If two measures share only a common 40-time factor and their own specifics are independent, the most they can correlate is the product of their validities: 0.38 × 0.37 ≈ 0.14. The observed p99 is 0.134. That is why a near-zero control is expected, not a surprise. The conclusion is about the speed measures only: these two sources do not share much straight-line top speed. Call this an expected ceiling under a one-factor model, not a hard bound.

The 40-time numbers come from `positive_control_diagnostic.csv`, produced by `code/04_positive_control_diagnostic.py`. They carry real caveats: 2023 sample only, 33 players matched in that sample, 32 of them with a 40 time (56119 has none), and 40 times bunched between 4.35 and 4.75 s. One partial season, a narrow range. Treat it as a diagnostic, not as the paper's main evidence.

Do not confuse this validity ceiling (0.14) with the reliability ceiling `sqrt(rel_C × rel_G)` in `power.csv`. They are different quantities. The reliability ceiling for C4 against G1 in the 90–120° band is 0.632; against G5 it is 0.669.

## What it rules out and what it does not

It rules out a broken join, or a unit or scale error between the two tracking sources. Plausible game speeds together with a near-zero correlation is not a picture a mis-join produces. It also rules out game top speed as a stand-in for Combine speed.

That is a claim about speed, not turning: the statistic never conditioned on a turn.

It does not rule out that other Combine metrics predict game turning; this control is a single pair.

Nor does it mean nothing in the transfer question is estimable. C4 is the one reliable Combine metric, at 0.873 in `reliability.csv`, and it does have estimable reliability ceilings against G1 in two bands (90–120° and 120–180°) and against G5, printed in `power.csv` as 0.632 (N=105), 0.552 (N=108) and 0.669 (N=115). No C4–G1 association was computed here. That work is Step 5 and out of scope for this write-up.

It also says nothing about players beyond these 115.

## What survives for the entry

The supply claim stands on its own. Combine defensive backs spend 2.19% of their turns in the 30–60° band (32 of 1,463), against 13.26% of game defensive-back turns (7,777 of 58,664). That is a 6.06× ratio. Sources: `00_audit.md` for the counts, and `floor2_rebuild_checks.md` for the rebuild cross-check, which reproduces the same split.

At 2–5 turns per player the between-player variance in C1 and C3 retention is not detectable: tau2 truncates at 0.000 for C1, C2 and C3 (`combine_shrinkage_summary.csv`). C1's split-half is −1.366 [−3.301, −0.993] (24 players, 112 turns): not a reliability, since a reliability cannot be negative, but a diagnostic that the halves are not parallel forms, because 23 of 24 players turn both ways and positive residuals average −0.389 against −0.102. C3 is −0.114 [−0.490, 0.334] (59 players, 133 turns). The limit is turns per player, not the drills, and this is not evidence they fail to measure turning. C2 is degenerate (27 of 28 at 0.0 s, 96.4%). C4 is the only reliable Combine metric.

Game-side reliability is thin in the bands that matter. G1 is reliable only in 90–120° (0.457) and 120–180° (0.349), and G5 sits at 0.512. G1 in 30–60° is −0.109 and in 60–90° is −0.048. Source: the per-band table in `step3_primary_metrics.md`.

## Limits

The sample is 115 players. At that size the whole design is descriptive.

The range is restricted: defensive backs only, with 40 times from 4.35 to 4.75 s.

The ceiling diagnostic uses a partial season — a 2023 sample of 33 matched players, 32 with a 40 time — not the full three-season tracking.

A weak control here cannot be read as evidence about turning. The statistic is a per-player percentile over every in-play frame, so it never conditioned on a turn, an angle or a band. A low r speaks only to straight-line speed agreement between the two sources.

An angle-specific control would be a different statistic with a new definition. It is not computed here. If it is ever wanted, it would have to be pre-specified before use; it is optional future work, not a rescue for this result.

The laptop artefact lists each tracking file twice: once in the data directory, once in `data/raw`. The same three files appear in both, so frames per player are doubled (median 52,946). That does not change r: a percentile over duplicated frames is the same value. Worth stating, not overstating.

No models were run. Nothing here is a mixed model, a transfer matrix, or an incremental-value estimate. This is a control, a diagnostic, and a supply count — nothing more.
