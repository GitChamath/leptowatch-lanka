# High-confidence Warning tier: written before any run

Date: 2026-12-05. Written before `research/high_confidence_test.py` is first run. The tier is chosen on
development decisions only (`target < 2018-01`), then scored once on held-out decisions (`2018-01` onwards). The
result is reported whatever it is.

## Why

The weekly Warning is right 71.5% (weeks 1–4) and 64.9% (weeks 5–8) of the time on held-out years with officer
counts. The team asked whether a Warning that is right about 78–80% of the time is possible. A stricter Warning would
fire less and miss more bad periods, and Jaffna 2024 shows that the early, small rise is what makes the warning useful.
So this does **not** replace the Warning. It tests a second label inside it, "High confidence", for the Warnings with
the clearest case rise. 78% is the team's hope, **not** a selection criterion.

## What is already known (declared)

- `data/weekly_v3.json` (round 3) already showed development-year precision for a minimum case excess of 0, 2, 3, 4
  on top of the current rule. Those numbers were seen before this file was written.
- Held-out years 2018+ have been used for the round 2 rule, the public-delay check, round 3, the zero-baseline rule
  and the separate weeks 5–8 rule. This is another look at them, so the held-out figure is less clean than a first one.
- An existing tier, **High priority** (top 10% of 2011–2017 risk from the logistic model), scores 71.9% held-out
  (weeks 1–4). It is reported beside the new tier for comparison and is unchanged by this test.

## Candidate tiers (grid fixed here)

A decision is **High confidence** when it is a Warning under the current rule (rain over 8 weeks above the median of
past years, and cases above 1.4 × usual) **and** both of these hold:

- cases at least `ratio` × usual, `ratio` in {1.4, 2.0, 2.5, 3.0}
- cases at least `min_excess` above usual, `min_excess` in {0, 2, 3, 5}

16 combinations. (1.4, 0) is the current Warning itself and is the comparison, not a candidate.
Same data as `lw/weekly.py`: rain and cases known on the decision Saturday, officer-count back-test for selection.

## Selection (development years only)

Among the 15 candidates, keep those that, at **both** leads on development years:

1. contain at least **25%** of the current rule's development Warnings (so the label is not a rare curiosity), and
2. have at least **100** development alerts.

Pick the one with the highest average development precision over leads 1 and 2. Ties: more alerts.
If none qualifies, the test stops and nothing is added.

## Held-out run (once) and what follows

Score the chosen tier on 2018+ with officer counts and with public reports (`PUBLIC_DELAY`, `PUBLIC_MAX_AGE`), at both
leads, with precision, recall, lift and the share of Warnings it covers. Also report the 1.5 × surge diagnostic.

The tier may be shown on the dashboard **only if** its held-out precision with officer counts is higher than the
full Warning's at both leads. Whatever the outcome, the numbers go in `data/high_confidence.json` and the README.
The live Warning rule in `lw/weekly.py` is not changed by this test.
