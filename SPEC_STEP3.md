# SPEC_STEP3 — Step 3: choose the primary game metrics (reliability only)

**Status:** binding PM spec for Step 3 of the BDB27 link sub-project. It is
downstream of, and subordinate to, Conor's verbatim task text in `SPEC.md` §1.
Where this document and that text disagree, that text wins. `metrics.md` fixes
the Step 1 definitions and `results/reliability.csv` (Step 2) fixes the
reliabilities; this step changes neither.

**Scope:** Step 3 only. No mixed models (Step 4), no transfer matrix or
incremental value (Step 5), no pilot design (Step 6), no Combine–game
association of any kind. This cycle chooses and documents the metric set.

**Repo:** `/home/conormalone/.openclaw/workspace/BDB27`, base HEAD `c7c0496`.
`notebooks/02_positive_control_laptop.ipynb` is **not touched** (Conor is about
to run it). `derived/*.parquet` and `data/` stay ignored and out of the repo.

---

## 0. Conor's Step 3 rule, verbatim (from `SPEC.md` §1, binding)

> Step 3 — Choose the primary game metrics (by reliability only)
> Primary game metrics are G1 (H1 is about retention) plus the two most reliable
> of G2–G5, judged by mean split-half reliability across band groups (G5 has a
> single value). Everything else is labelled exploratory in every table. Don't
> use the relationship with Combine metrics to choose; that would bake the
> answer into the selection.

Carried forward, still binding (Conor, 2026-12-03 12:21): **"Remove any
arbitrary limits that stops it from running."** No minimum reliability, no
minimum N, no "too noisy to select" branch. Every count is printed with its
denominator; a degenerate or unestimable candidate is **reported** and excluded
on a stated reason, never silently dropped and never allowed to halt the run.

---

## 1. Inputs

| input | path | expected |
|---|---|---|
| Game/Combine reliabilities | `results/reliability.csv` | 35 rows; game `split_half_sb` rows carry the Step 3 criterion |
| Per-player game values (validation only) | `derived/game_player_metrics.csv` | one row per player × band; used to confirm G4 degeneracy and G2 spread, never to re-estimate reliability |
| Step 1 definitions | `metrics.md` | G1–G5, orientation rules, G3 dropped for missing input |

No new data, no re-derivation, and **no reliability is recomputed** in this
step. If anything is recomputed, the note must say so and show it reproduces
the committed value.

---

## 2. Selection method (mechanical, fixed before looking at numbers)

1. **Criterion.** For each candidate, take the game-side
   `split,estimator = player_game_random,split_half_sb` rows of
   `results/reliability.csv`. The criterion is the **unweighted mean of the
   per-band reliability estimates** over the band groups where it is estimable
   (A 30–60°, B 60–90°, C 90–120°, D 120–180°); G5 is a pooled all-band
   metric and has exactly one value (`band = G5`).
2. **n_bands_used** is the number of band groups that entered the mean. An
   unestimable value (`NA`, with the reason in the Step 2 note) is **not**
   treated as zero and is **not** imputed.
3. **G1 is primary by fiat** — H1 is about retention — and is not ranked.
4. **Ranking set.** G2, G3, G4, G5. Rank by the mean from (1); select the top
   two. If fewer than two candidates have an estimable mean, select every
   estimable candidate and state on the record that the pair is forced by
   estimability, not by evidence of reliability.
5. **Exclusions with stated status, not silent drops:**
   - `G3` — **dropped** in Step 1: peak deceleration inside the turn is not in
     the turn table and the full game-tracking frames are not on this host.
     No proxy is substituted; G3 has no reliability to rank.
   - `G4` — **degenerate**: the per-player median regain is 0.0 s for 100% of
     analysis players in every band group (zero between-player variance), so
     the split-half reliability is not estimable and the metric cannot rank
     players. Its turn-level ICC rows in `results/reliability.csv` are
     descriptive only and are **not** substituted for the Step 3 criterion.
6. **Prohibited:** any use of a Combine–game relationship (correlation, slope,
   ceiling, MDE) in the choice. None is computed in this step.
7. **Labelling:** every table produced in Steps 4–6 must mark the selected
   metrics primary and every other candidate exploratory (G3/G4 also carry
   dropped/degenerate).

---

## 3. Deliverables

1. `results/step3_primary_metrics.md` — the decision note: per-band
   reliabilities and CIs, N players and denominators behind each mean,
   n_bands_used, the selected pair, the exploratory/dropped/degenerate labels,
   and the explicit G3/G4 treatment. Includes the estimability caveat if the
   pair is forced.
2. `results/step3_primary_metrics.csv` — one row per candidate (G1–G5) with
   `metric`, per-band reliabilities (`rel_A`…`rel_D`, `rel_pooled`),
   `mean_reliability`, `n_bands_used`, `status` ∈
   {primary, exploratory, dropped, degenerate}, `rationale`.
3. `SPEC_STEP3.md` (this file) as the dated decision-trail entry quoting the
   rule; the note records the selection in the same commit.

A small script in `code/` reads `results/reliability.csv` and writes (2) plus a
log, so every number in (1) traces to a file in `code/` and `results/`.

---

## 4. Acceptance checks

- [ ] `results/step3_primary_metrics.csv` has one row per candidate G1–G5, and
      every per-band value equals the committed `results/reliability.csv` value
      to 1e-6 (asserted in the script).
- [ ] The mean equals the unweighted mean of the values listed in that row;
      `n_bands_used` matches the non-null count.
- [ ] G1 is `primary`; the selected pair is `primary`; the rest carry
      `exploratory`/`dropped`/`degenerate` with a written reason.
- [ ] No Combine–game association, model fit or Step 4/5 artefact exists in the
      diff.
- [ ] `notebooks/02_positive_control_laptop.ipynb` is byte-identical to
      `c7c0496`.
- [ ] No gate: the script exits 0 whether a candidate is estimable or not;
      its only raises are a missing/unreadable required file.
- [ ] Output deterministic; `git status` shows no change under `derived/`,
      `data/` or the BDB27 entrant tree.
- [ ] Fast-forward commit and push to `origin/main`.
