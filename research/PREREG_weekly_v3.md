# Weekly outlook, alert-fatigue & low-count floor — written before any run

Date: 2026-12-05. Written before `research/weekly_v3.py` is run. Everything is selected on development decisions only (`target < 2018-01`), then tested once on held-out (`2018-01` onwards). The result is reported whatever it is.

## Motivation

The current weekly rule (`lw/weekly.py`, round 2) triggers a `Watch` or `Warning` whenever 56-day rainy days exceed the historical median (50th percentile) or 28-day cases exceed `1.0 x normal`, and a `Warning` when rain is above median and cases exceed `1.4 x normal`. Three operational limits remain:

1. **Watch alert fatigue:** Using the 50th percentile of rainfall fires an alert (`Watch` or `Warning`) in most district-weeks, with `any_alert` precision only slightly above the ~54% base rate.
2. **Low-case ratio noise:** In low-incidence districts (e.g., Jaffna, Mannar, Kilinochchi, Mullaitivu), `cases > 1.4 x normal` can be crossed by a difference of 1–2 cases.
3. **Coin-flip outcome bar:** Evaluating solely against `actual > 1.0 x expected` (~54% base rate) does not show how well Warnings catch more pronounced surges (e.g., `actual > 1.5 x expected`).

## Candidate rules (grid fixed here)

All use only data available on the decision Saturday `w`, matching `lw/weekly.py` (officer-count back-test for selection):

- **Rain bar (`rain_q`):** 56-day rainy days strictly above the `rain_q` quantile of the same 56-day window in earlier years. Candidates: `0.50` (current median), `0.67` (upper third), `0.75` (upper quartile).
- **Warning minimum case excess (`min_excess`):** Warning requires `rain_signal AND cases > 1.4 * normal AND (cases - normal) >= min_excess`. Candidates: `0` (current), `2`, `3`, `4`.
- **Watch** = `rain_signal OR (cases > normal)` when not a Warning. **Normal** = neither.

12 combinations total (`3 x 4`); current rule is `(rain_q=0.50, min_excess=0)`.

## Selection rule (development years `< 2018-01` only)

Two questions are evaluated separately on development decisions:

1. **Best overall Warning rule (`best_warning`):** Highest average development `Warning` precision across leads 1 and 2, subject to keeping at least **85%** of the current rule's development `Warning` recall at both leads.
2. **Best Watch-fatigue reduction (`best_watch`):** Among candidates with `any_alert` rate lower than the current rule by at least **10 percentage points** and `Warning` recall at least **70%** of the current rule at both leads, highest average development `any_alert` precision across leads 1 and 2 (breaking ties by highest `Warning` precision).

## Held-out promotion bar (`2018-01` onwards, run once)

- A candidate replaces the live rule in `lw/weekly.py` **only if** it beats the current rule on held-out `Warning` precision at **both** leads (1 and 2) in **both** the officer-count and public-delay (`PUBLIC_DELAY = 56`) back-tests without dropping held-out `Warning` recall below 85% of current (or, for Watch reduction, if `rain_q` raises `any_alert` precision at both leads while preserving Warning precision >= current at both leads). Otherwise, the live rule stays unchanged and all results are recorded in `data/weekly_v3.json`.

## Diagnostic (not used for selection)

Report held-out precision, recall, and lift for the current rule and selected candidates against a **1.5x surge target** (`actual > 1.5 * expected`).
