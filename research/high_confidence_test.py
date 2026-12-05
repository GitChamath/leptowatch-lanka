"""High-confidence Warning tier, as fixed in research/PREREG_high_confidence.md.

    python research/high_confidence_test.py            # choose on development years, then score once on 2018+
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lw import config, weekly  # noqa: E402
from weekly_v3 import collect_decisions  # noqa: E402  (same decision records as round 3)

RATIOS = (1.4, 2.0, 2.5, 3.0)
MIN_EXCESSES = (0, 2, 3, 5)
MIN_SHARE, MIN_ALERTS = 0.25, 100


def is_warning(r):
    c, n = r["cases"], r["normal"]
    return r["rd"] > r["rain_qs"][0.50] and c is not None and n is not None and c > n and c > weekly.WARNING_CASE_RATIO * n


def in_tier(r, ratio, min_excess):
    return is_warning(r) and r["cases"] >= ratio * r["normal"] and r["cases"] - r["normal"] >= min_excess


def score(recs, pick, outcome="outcome"):
    judged = [r for r in recs if r[outcome] is not None]
    pos = sum(r[outcome] for r in judged)
    alerts = [r for r in judged if pick(r)]
    right = sum(r[outcome] for r in alerts)
    base = pos / len(judged) if judged else None
    prec = right / len(alerts) if alerts else None
    return {"decisions": len(judged), "base_rate": round(base, 4) if base else None, "alerts": len(alerts),
            "correct": right, "precision": round(prec, 4) if prec is not None else None,
            "recall": round(right / pos, 4) if pos else None,
            "lift": round(prec / base, 2) if prec and base else None}


def split(recs, lead, heldout):
    return [r for r in recs if r["lag"] == lead and (r["target"] >= config.HELDOUT_FROM) == heldout]


def main():
    cons = weekly.open_all()
    own = collect_decisions(cons, delay=0)

    dev = {}
    for ratio in RATIOS:
        for m in MIN_EXCESSES:
            dev[(ratio, m)] = {str(l): score(split(own, l, False), lambda r, a=ratio, b=m: in_tier(r, a, b))
                               for l in weekly.LEADS}
    cur = dev[(1.4, 0)]
    print("DEVELOPMENT (< 2018), officer counts")
    ok = []
    for (ratio, m), res in dev.items():
        share = {l: res[l]["alerts"] / cur[l]["alerts"] for l in res}
        good = (ratio, m) != (1.4, 0) and all(share[l] >= MIN_SHARE and res[l]["alerts"] >= MIN_ALERTS for l in res)
        if good:
            ok.append((ratio, m))
        print(f"  ratio {ratio} excess {m}: " + " | ".join(
            f"L{l} {res[l]['precision']:.1%} n={res[l]['alerts']} share={share[l]:.0%}" for l in res)
            + ("  (qualifies)" if good else ""))
    if not ok:
        print("No candidate qualifies; stopping as pre-registered.")
        return
    best = max(ok, key=lambda k: (sum(dev[k][l]["precision"] for l in ("1", "2")) / 2,
                                  sum(dev[k][l]["alerts"] for l in ("1", "2"))))
    print(f"\nChosen on development years: ratio {best[0]}, excess {best[1]}")

    pub = collect_decisions(cons, delay=weekly.PUBLIC_DELAY)
    for c in cons:
        c.close()
    tier = lambda r: in_tier(r, *best)                                     # noqa: E731
    held = {}
    for name, recs in (("officer", own), ("public", pub)):
        for label, pick in (("warning", is_warning), ("high_confidence", tier)):
            for outcome in ("outcome", "surge_outcome"):
                key = f"{name}/{label}" + ("/surge_1_5x" if outcome == "surge_outcome" else "")
                held[key] = {str(l): score(split(recs, l, True), pick, outcome) for l in weekly.LEADS}
    for l in ("1", "2"):
        for name in ("officer", "public"):
            held[f"{name}/high_confidence"][l]["share_of_warnings"] = round(
                held[f"{name}/high_confidence"][l]["alerts"] / held[f"{name}/warning"][l]["alerts"], 3)
    shown = all(held["officer/high_confidence"][l]["precision"] > held["officer/warning"][l]["precision"]
                for l in ("1", "2"))
    out = {"prereg": "research/PREREG_high_confidence.md", "chosen": {"ratio": best[0], "min_excess": best[1]},
           "development": {f"{k[0]}/{k[1]}": v for k, v in dev.items()}, "heldout": held,
           "may_be_shown": shown}
    (config.DATA / "high_confidence.json").write_text(json.dumps(out, indent=1), encoding="utf-8")

    print("\nHELD-OUT (2018+), run once")
    for key, res in held.items():
        print(f"  {key:36} " + " | ".join(
            f"L{l} {res[l]['precision']:.1%} ({res[l]['correct']}/{res[l]['alerts']}) rec {res[l]['recall']:.1%} "
            f"lift {res[l]['lift']} base {res[l]['base_rate']:.1%}" for l in ("1", "2")))
    print(f"\nMay be shown on the dashboard (beats the Warning at both leads, officer counts): {shown}")


if __name__ == "__main__":
    main()
