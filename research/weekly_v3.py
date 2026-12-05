"""Weekly round 3: pre-registered test of rain quantile (Watch fatigue) and low-case excess floor.

    python research/weekly_v3.py select     # development years (< 2018-01) only
    python research/weekly_v3.py heldout    # once: scores current + selected candidates on 2018+
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lw import config, engine, weekly  # noqa: E402

RAIN_QS = (0.50, 0.67, 0.75)
MIN_EXCESSES = (0, 2, 3, 4)


def quantile(vals, q):
    """Linear-interpolated quantile matching standard empirical percentiles."""
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def collect_decisions(cons, delay=0):
    """Build per-Saturday records carrying the full historical rain distribution for quantile checks."""
    pts, (rain, _) = weekly.case_points(cons), weekly.rain_days(cons)
    last_rain = max(max(r) for r in rain.values() if r)
    out = []
    max_age = weekly.PUBLIC_MAX_AGE - delay if delay else 7
    for name in config.DISTRICTS:
        d = weekly.District(weekly.Cases(pts.get(name, {})), rain.get(name, {}))
        for w in weekly.decision_days(weekly.FIRST_DECISION, last_rain):
            rd = d.rainy(w)
            if rd is None:
                continue
            hist = [x for k in range(1, 20) if (x := d.rainy(weekly.years_back(w, k))) is not None]
            if len(hist) < config.HISTORY_MIN:
                continue
            rain_qs = {q: quantile(hist, q) for q in RAIN_QS}
            seen = w - dt.timedelta(delay)
            cw = d.cases.last_on_or_before(seen)
            if cw is None or (seen - cw).days > max_age:
                cw = None
                lv = c = si_now = None
            else:
                lv, c, si_now = d.level(cw), d.window(cw), d.seasonal(cw, cw)
            normal = lv * si_now if lv and si_now else None
            for lead in weekly.LEADS:
                t_end = w + dt.timedelta(weekly.WINDOW * lead)
                si_t = d.seasonal(t_end, cw or w)
                expected = lv * si_t if lv and si_t else None
                actual = d.cases.between(t_end - dt.timedelta(weekly.WINDOW), t_end)
                outcome = None if actual is None or expected is None else actual > expected
                surge_outcome = None if actual is None or expected is None else actual > 1.5 * expected
                out.append({
                    "district": name,
                    "decided": w.isoformat(),
                    "target": t_end.isoformat()[:7],
                    "lag": lead,
                    "rd": rd,
                    "rain_qs": rain_qs,
                    "cases": c,
                    "normal": normal,
                    "outcome": outcome,
                    "surge_outcome": surge_outcome,
                })
    return out


def apply_rule(rec, rain_q, min_excess):
    rain_sig = rec["rd"] > rec["rain_qs"][rain_q]
    c, normal = rec["cases"], rec["normal"]
    case_up = c is not None and normal is not None and c > normal
    strong = case_up and c > weekly.WARNING_CASE_RATIO * normal and (c - normal) >= min_excess
    level = "warning" if (rain_sig and strong) else "watch" if (rain_sig or case_up) else "normal"
    return {
        "level": level,
        "rain_signal": rain_sig,
        "case_signal": None if c is None or normal is None else case_up,
        "outcome": rec["outcome"],
        "surge_outcome": rec["surge_outcome"],
    }


def score_rule(recs, rain_q, min_excess, outcome_key="outcome"):
    tagged = []
    for r in recs:
        x = apply_rule(r, rain_q, min_excess)
        x["outcome"] = x[outcome_key]
        tagged.append(x)
    s = engine.score(tagged)
    if s and s["months"]:
        s["alert_rate"] = round(s["any_alert"]["alerts"] / s["months"], 4)
        s["warning_rate"] = round(s["warning"]["alerts"] / s["months"], 4)
    return s


def select(recs):
    cur = {str(l): score_rule([r for r in recs if r["lag"] == l and r["target"] < config.HELDOUT_FROM], 0.50, 0)
           for l in weekly.LEADS}
    grid = []
    for q in RAIN_QS:
        for m in MIN_EXCESSES:
            res = {str(l): score_rule([r for r in recs if r["lag"] == l and r["target"] < config.HELDOUT_FROM], q, m)
                   for l in weekly.LEADS}
            grid.append({"rain_q": q, "min_excess": m, "leads": res})

    # 1. Best Warning precision keeping >= 85% of current Warning recall at both leads
    w_cands = [
        g for g in grid
        if all((g["leads"][str(l)]["warning"]["recall"] or 0) >= 0.85 * (cur[str(l)]["warning"]["recall"] or 0)
               for l in weekly.LEADS)
    ]
    best_warning = max(
        w_cands,
        key=lambda g: sum(g["leads"][str(l)]["warning"]["precision"] or 0 for l in weekly.LEADS) / 2,
    )

    # 2. Best Watch-fatigue reduction: alert_rate down >= 0.10 at both leads, Warning recall >= 70% of current
    a_cands = [
        g for g in grid
        if all(g["leads"][str(l)]["alert_rate"] <= cur[str(l)]["alert_rate"] - 0.10 for l in weekly.LEADS)
        and all((g["leads"][str(l)]["warning"]["recall"] or 0) >= 0.70 * (cur[str(l)]["warning"]["recall"] or 0)
                for l in weekly.LEADS)
    ]
    best_watch = max(
        a_cands,
        key=lambda g: (
            sum(g["leads"][str(l)]["any_alert"]["precision"] or 0 for l in weekly.LEADS) / 2,
            sum(g["leads"][str(l)]["warning"]["precision"] or 0 for l in weekly.LEADS) / 2,
        ),
    ) if a_cands else None
    return cur, grid, best_warning, best_watch


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "select"
    cons = weekly.open_all()
    recs_own = collect_decisions(cons, delay=0)
    cur, grid, best_warning, best_watch = select(recs_own)
    print("DEV (<2018-01) grid (officer counts):")
    for g in grid:
        l1, l2 = g["leads"]["1"], g["leads"]["2"]
        print(f"  q={g['rain_q']:.2f} min_ex={g['min_excess']}: "
              f"L1 Warn {l1['warning']['precision']:.1%} (rec {l1['warning']['recall']:.1%}, n={l1['warning']['alerts']}), "
              f"Any {l1['any_alert']['precision']:.1%} (rate {l1['alert_rate']:.1%}) | "
              f"L2 Warn {l2['warning']['precision']:.1%} (rec {l2['warning']['recall']:.1%}), "
              f"Any {l2['any_alert']['precision']:.1%}")
    print("\nSelected best_warning:", best_warning["rain_q"], best_warning["min_excess"])
    print("Selected best_watch:  ", (best_watch["rain_q"], best_watch["min_excess"]) if best_watch else None)

    if mode != "heldout":
        for c in cons:
            c.close()
        return

    recs_pub = collect_decisions(cons, delay=weekly.PUBLIC_DELAY)
    for c in cons:
        c.close()

    candidates = [("current", 0.50, 0)]
    if (best_warning["rain_q"], best_warning["min_excess"]) != (0.50, 0):
        candidates.append(("best_warning", best_warning["rain_q"], best_warning["min_excess"]))
    if best_watch and (best_watch["rain_q"], best_watch["min_excess"]) not in [(c[1], c[2]) for c in candidates]:
        candidates.append(("best_watch", best_watch["rain_q"], best_watch["min_excess"]))

    held = {"officer": {}, "public": {}, "surge_1_5x_officer": {}}
    for name, q, m in candidates:
        held["officer"][name] = {
            str(l): score_rule([r for r in recs_own if r["lag"] == l and r["target"] >= config.HELDOUT_FROM], q, m)
            for l in weekly.LEADS
        }
        held["public"][name] = {
            str(l): score_rule([r for r in recs_pub if r["lag"] == l and r["target"] >= config.HELDOUT_FROM], q, m)
            for l in weekly.LEADS
        }
        held["surge_1_5x_officer"][name] = {
            str(l): score_rule([r for r in recs_own if r["lag"] == l and r["target"] >= config.HELDOUT_FROM], q, m,
                               outcome_key="surge_outcome")
            for l in weekly.LEADS
        }

    out = {
        "prereg": "research/PREREG_weekly_v3.md",
        "dev_grid": grid,
        "selected": {
            "best_warning": {"rain_q": best_warning["rain_q"], "min_excess": best_warning["min_excess"]},
            "best_watch": {"rain_q": best_watch["rain_q"], "min_excess": best_watch["min_excess"]} if best_watch else None,
        },
        "heldout": held,
    }
    (config.DATA / "weekly_v3.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("\nHELD-OUT (2018+) results:")
    for split in ("officer", "public", "surge_1_5x_officer"):
        print(f"--- {split} ---")
        for name in held[split]:
            for l in ("1", "2"):
                r = held[split][name][l]
                print(f"  {name:12} L{l}: Warn {r['warning']['precision']:.1%} ({r['warning']['correct']}/{r['warning']['alerts']}, "
                      f"rec {r['warning']['recall']:.1%}, lift {r['warning']['lift']}x), "
                      f"Any {r['any_alert']['precision']:.1%} (rate {r['alert_rate']:.1%}), base {r['base_rate']:.1%}")


if __name__ == "__main__":
    main()
