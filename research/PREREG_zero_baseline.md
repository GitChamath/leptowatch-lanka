# Zero-baseline small-number rule — written before any run

Date: 2026-12-05. Written before `research/zero_baseline_test.py` is run.

## Problem

In `lw/weekly.py`, when a district's seasonal normal (`normal = level * seasonal`) for the current 28-day window is `0` (for example, Mannar, Kilinochchi, or Mullaitivu in low-transmission months), `c > normal` and `c > 1.4 * normal` cannot be evaluated meaningfully as a ratio (`normal == 0`), so `Warning` never fires even during heavy rain and an emerging cluster of cases.

## Candidate rule (fixed before testing)

Only applies when `rain_signal` is True and `normal == 0` (with valid `level` and `seasonal` history, i.e., `normal` is known to be `0`, not missing due to missing reports):

- Trigger `Warning` if `cases >= K` for `K ∈ {2, 3, 4, 5}` (and `Watch` if `cases >= 1`, else `rain_signal` Watch as now).
- Outcome is judged the same way: `actual > expected` (if `expected == 0`, `actual > 0`).

## Selection & Promotion bar

1. Score on development years (`target < 2018-01`, officer counts) for each `K`.
2. Select the smallest `K` with at least **10** development zero-baseline Warnings whose development `Warning` precision is at least **65%** at lead 1 (weeks 1–4).
3. Run once on held-out (`2018-01` onwards) for both officer counts and public reports. Adopt into `lw/weekly.py` only if held-out lead-1 precision is at least **65%** (beating the overall ~54% base rate clearly). Otherwise keep `lw/weekly.py` unchanged and record `data/zero_baseline.json`.
