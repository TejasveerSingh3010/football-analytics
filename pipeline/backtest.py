"""How good are the predictions? Every match since July 2025 is predicted from earlier matches only, with ratings refreshed each week.
The settings were chosen earlier, mostly on seasons before that."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import build, predict          # noqa: E402


def half(R, r, rows, at):
    """Was the result right once the half-time score is known? None when it was not recorded."""
    if r["ht_h"] is None:
        return None
    past = [x for x in rows if x["t"] < at and x["ht_h"] is not None]
    second = 1 - sum(x["ht_h"] + x["ht_a"] for x in past) / sum(x["hg"] + x["ag"] for x in past)
    p = predict.what_if(*predict.rates(R, r["home_id"], r["away_id"]), R["rho"], second, (int(r["ht_h"]), int(r["ht_a"])), 45)
    return p.index(max(p)) == build.outcome(r)


def run(start):
    by = defaultdict(list)
    for r in build.load():
        if r["done"]:
            by[r["league"]].append(r)
    for rows in by.values():
        week = R = None
        for r in (r for r in rows if r["date_utc"] >= start):
            if r["t"].isocalendar()[:2] != week:
                week, at = r["t"].isocalendar()[:2], r["t"].replace(hour=0, minute=0)
                C = predict.count_ratings(rows, at)
                R, usual = predict.ratings(rows, at), Counter((x["hg"], x["ag"]) for x in rows if x["t"] < at).most_common(1)
            if R:
                g = predict.scoreline(R, r["home_id"], r["away_id"])
                hits = [(c[0], predict.happened(c, r)) for c, _ in predict.sure(predict.calls(g, C, r["home_id"], r["away_id"]))]
                yield predict.summary(g), (r["hg"], r["ag"]), build.outcome(r), usual[0][0], [h for h in hits if h[1] is not None], half(R, r, rows, at)


if __name__ == "__main__":
    out = list(run("2025-07"))
    n = len(out)
    share = lambda f: round(sum(map(f, out)) / n, 4)          # noqa: E731
    best = lambda x: x[0]["res"].index(max(x[0]["res"]))      # noqa: E731
    lean = lambda x: 0 if x[0]['res'][0] >= x[0]['res'][2] else 2      # noqa: E731
    res = {"matches": n, "from": "2025-07", "result": share(lambda x: best(x) == x[2]), "home": share(lambda x: x[2] == 0),
           "safe": share(lambda x: lean(x) != 2 - x[2] if x[2] != 1 else True), "score": share(lambda x: x[0]["score"] == x[1]), "usual": share(lambda x: x[3] == x[1]), "top3": share(lambda x: x[1] in [t[:2] for t in x[0]["top"]])}
    hits = [h for x in out for h in x[4]]
    res.update(calls=len(hits), calls_right=round(sum(h for _, h in hits) / len(hits), 4), sure=predict.SURE,
               kinds={k: [len(v), round(sum(v) / len(v), 4)] for k in ("goals", "corners", "target", "cards", "nolose") if (v := [h for x, h in hits if x == k])})
    known = [x[5] for x in out if x[5] is not None]
    res["half"] = [len(known), round(sum(known) / len(known), 4)]
    bands = defaultdict(list)
    for x in out:
        bands[int(max(x[0]["res"]) * 10)].append((max(x[0]["res"]), best(x) == x[2]))
    for k, v in sorted(bands.items()):
        print(f"said {sum(a for a, _ in v) / len(v):.0%}, happened {sum(b for _, b in v) / len(v):.0%} ({len(v)} matches)")
    print(res, "log loss", round(-sum(math.log(x[0]["res"][x[2]]) for x in out) / n, 4))
    (build.ROOT / "data/backtest.json").write_text(json.dumps(res) + "\n")
