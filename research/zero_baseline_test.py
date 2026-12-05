"""Zero-baseline small-number rule test (research/PREREG_zero_baseline.md).

    python research/zero_baseline_test.py
"""
import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lw import config, weekly  # noqa: E402

KS = (2, 3, 4, 5)


def collect_zero_baseline(cons, delay=0):
    pts, (rain, _) = weekly.case_points(cons), weekly.rain_days(cons)
    last_rain = max(max(r) for r in rain.values() if r)
    max_age = weekly.PUBLIC_MAX_AGE - delay if delay else 7
    rows = []
    for name in config.DISTRICTS:
        d = weekly.District(weekly.Cases(pts.get(name, {})), rain.get(name, {}))
        for w in weekly.decision_days(weekly.FIRST_DECISION, last_rain):
            rd = d.rainy(w)
            if rd is None:
                continue
            hist = [x for k in range(1, 20) if (x := d.rainy(weekly.years_back(w, k))) is not None]
            if len(hist) < config.HISTORY_MIN:
                continue
            rain_sig = rd > st.median(hist)
            seen = w - dt.timedelta(delay)
            cw = d.cases.last_on_or_before(seen)
            if cw is None or (seen - cw).days > max_age:
                continue
            lv, c, si_now = d.level(cw), d.window(cw), d.seasonal(cw, cw)
            if lv is None or c is None or si_now is None:
                continue
            normal = lv * si_now
            if normal != 0:
                continue
            for lead in weekly.LEADS:
                t_end = w + dt.timedelta(weekly.WINDOW * lead)
                si_t = d.seasonal(t_end, cw)
                if si_t is None:
                    continue
                expected = lv * si_t
                actual = d.cases.between(t_end - dt.timedelta(weekly.WINDOW), t_end)
                if actual is None:
                    continue
                rows.append({
                    "district": name,
                    "decided": w.isoformat(),
                    "target": t_end.isoformat()[:7],
                    "lag": lead,
                    "rain_signal": rain_sig,
                    "cases": c,
                    "outcome": actual > expected,
                })
    return rows


def score_k(rows, k):
    flagged = [r for r in rows if r["rain_signal"] and r["cases"] >= k]
    tp = sum(r["outcome"] for r in flagged)
    base = sum(r["outcome"] for r in rows) / len(rows) if rows else None
    return {
        "total_zero_windows": len(rows),
        "base_rate": round(base, 3) if base is not None else None,
        "alerts": len(flagged),
        "correct": tp,
        "precision": round(tp / len(flagged), 3) if flagged else None,
    }


def main():
    cons = weekly.open_all()
    rows_own = collect_zero_baseline(cons, delay=0)
    rows_pub = collect_zero_baseline(cons, delay=weekly.PUBLIC_DELAY)
    for c in cons:
        c.close()

    dev = {str(l): {str(k): score_k([r for r in rows_own if r["lag"] == l and r["target"] < config.HELDOUT_FROM], k)
                    for k in KS} for l in weekly.LEADS}
    print("DEV zero-baseline windows (officer counts):")
    for l in ("1", "2"):
        for k in KS:
            r = dev[l][str(k)]
            print(f"  L{l} K>={k}: alerts={r['alerts']} correct={r['correct']} prec={r['precision']} base={r['base_rate']} (n={r['total_zero_windows']})")

    chosen_k = next((k for k in KS if dev["1"][str(k)]["alerts"] >= 10 and (dev["1"][str(k)]["precision"] or 0) >= 0.65), None)
    print("Selected K:", chosen_k)

    held = {}
    if chosen_k is not None:
        held = {
            "officer": {str(l): score_k([r for r in rows_own if r["lag"] == l and r["target"] >= config.HELDOUT_FROM], chosen_k)
                        for l in weekly.LEADS},
            "public": {str(l): score_k([r for r in rows_pub if r["lag"] == l and r["target"] >= config.HELDOUT_FROM], chosen_k)
                       for l in weekly.LEADS},
        }
        print("HELD-OUT for K>=", chosen_k, ":", held)

    out = {"prereg": "research/PREREG_zero_baseline.md", "dev": dev, "chosen_k": chosen_k, "heldout": held}
    (config.DATA / "zero_baseline.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
