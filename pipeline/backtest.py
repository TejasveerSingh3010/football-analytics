"""How good are the predictions? Every match since July 2024 is predicted from earlier matches only, with ratings refreshed each week.
The settings come from an older private version of this model, so the matches here are a fair test only from 2025-26 on: that is what is saved."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import build, predict          # noqa: E402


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
                R, usual = predict.ratings(rows, at), Counter((x["hg"], x["ag"]) for x in rows if x["t"] < at).most_common(1)
            if R:
                yield predict.summary(predict.scoreline(R, r["home_id"], r["away_id"])), (r["hg"], r["ag"]), build.outcome(r), usual[0][0]


if __name__ == "__main__":
    out = list(run("2025-07"))
    n = len(out)
    share = lambda f: round(sum(map(f, out)) / n, 4)          # noqa: E731
    best = lambda x: x[0]["res"].index(max(x[0]["res"]))      # noqa: E731
    res = {"matches": n, "from": "2025-07", "result": share(lambda x: best(x) == x[2]), "home": share(lambda x: x[2] == 0),
           "score": share(lambda x: x[0]["score"] == x[1]), "usual": share(lambda x: x[3] == x[1]), "top3": share(lambda x: x[1] in [t[:2] for t in x[0]["top"]])}
    bands = defaultdict(list)
    for x in out:
        bands[int(max(x[0]["res"]) * 10)].append((max(x[0]["res"]), best(x) == x[2]))
    for k, v in sorted(bands.items()):
        print(f"said {sum(a for a, _ in v) / len(v):.0%}, happened {sum(b for _, b in v) / len(v):.0%} ({len(v)} matches)")
    print(res, "log loss", round(-sum(math.log(x[0]["res"][x[2]]) for x in out) / n, 4))
    (build.ROOT / "data/backtest.json").write_text(json.dumps(res) + "\n")
