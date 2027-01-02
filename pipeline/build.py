"""Turn the stored matches into site/data.json: everything the pages show. No odds, no betting."""
import csv, json, math, re, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import predict          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LEAGUES = {"eng.1": ("Premier League", "England"), "esp.1": ("La Liga", "Spain"), "ita.1": ("Serie A", "Italy"), "ger.1": ("Bundesliga", "Germany"),
           "fra.1": ("Ligue 1", "France"), "eng.2": ("Championship", "England"), "ned.1": ("Eredivisie", "Netherlands"), "por.1": ("Primeira Liga", "Portugal"),
           "bel.1": ("Pro League", "Belgium"), "sco.1": ("Premiership", "Scotland"), "ksa.1": ("Saudi Pro League", "Saudi Arabia")}
EARLY = {"eng.1": 75}                         # minutes before kick-off when line-ups usually appear; 60 elsewhere
DEDUCTIONS = {("eng.2", 2026, 376): 4}        # league, season, team: points taken off (Southampton)
DAYS, MIN_GAMES, GAMES = 8, 5, 8              # days ahead; league games before we predict; games behind the strongest XI
# Clubs with the biggest followings, for the featured matches. A judgement call: change the numbers freely (10 = biggest in the world).
FANS = {86: 10, 83: 10, 360: 10, 364: 9.5, 382: 9, 363: 9, 359: 9, 817: 9, 132: 8.5, 160: 8.5, 111: 8, 103: 8, 110: 8, 929: 7.5, 367: 7.5, 1068: 7, 124: 7,
        114: 6, 104: 6, 2276: 6, 362: 5.5, 361: 5.5, 8346: 5.5, 176: 5, 1929: 5, 139: 5, 437: 5, 2250: 5, 256: 5, 257: 5, 112: 4.5, 371: 4.5, 368: 4.5, 357: 4.5,
        131: 4.5, 167: 4, 174: 4, 148: 4, 142: 4, 133: 4, 125: 4, 243: 4, 93: 4, 244: 4, 352: 4, 105: 3.5, 109: 3.5, 380: 3.5, 393: 3.5, 331: 3, 94: 3, 89: 3, 127: 3,
        376: 2.5, 398: 2, 102: 3, 166: 3, 2572: 3}
BIG_LEAGUE = {"eng.1": 3, "esp.1": 2, "ita.1": 1.5, "ger.1": 1.5, "fra.1": 1, "ksa.1": .5, "eng.2": .5}
STATS = {"gf": "hg ag", "ga": "ag hg", "sot": "sth sta", "pos": "ph pa", "cor": "ch ca", "yel": "yh ya"}

# kind: (group, needed in a row, test on goals for / against, wording for a run, wording for "x of the last n")
KINDS = {
    "won": ("good", 3, lambda f, a: f > a, "won their last {n}{w}", None),
    "unbeaten": ("good", 5, lambda f, a: f >= a, "unbeaten in their last {n}{w}", "unbeaten in {h} of their last {n}{w}"),
    "lost": ("bad", 3, lambda f, a: f < a, "lost their last {n}{w}", None),
    "winless": ("bad", 5, lambda f, a: f <= a, "without a win in their last {n}{w}", "without a win in {h} of their last {n}{w}"),
    "scored": ("attack", 8, lambda f, a: f > 0, "scored in each of their last {n}{w}", "scored in {h} of their last {n}{w}"),
    "blank": ("attack", 3, lambda f, a: f == 0, "no goal in their last {n}{w}", None),
    "conceded": ("defence", 8, lambda f, a: a > 0, "conceded in each of their last {n}{w}", "conceded in {h} of their last {n}{w}"),
    "clean": ("defence", 3, lambda f, a: a == 0, "{n} clean sheets in a row{v}", None),
    "both": ("both", 5, lambda f, a: f > 0 and a > 0, "both teams scored in their last {n}{w}", "both teams scored in {h} of their last {n}{w}"),
    "goals3": ("goals", 5, lambda f, a: f + a > 2, "3 or more goals in each of their last {n}{w}", "3 or more goals in {h} of their last {n}{w}"),
}


def num(x):
    return None if x in ("", None) else float(x)


def load():
    out = []
    with open(ROOT / "data/matches.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r = {k: v if k in ("league", "phase", "date_utc", "status") else num(v) for k, v in r.items()}
            r["id"], r["season"], r["home_id"], r["away_id"] = (int(r[k]) for k in ("id", "season", "home_id", "away_id"))
            r["t"] = datetime.fromisoformat(r["date_utc"])
            r["done"] = r["status"] == "FT" and r["hg"] is not None
            out.append(r)
    return sorted(out, key=lambda r: (r["t"], r["id"]))


def side_of(r, team):
    """One match from one team's point of view."""
    i = 0 if r["home_id"] == team else 1
    g = {k: r[c.split()[i]] for k, c in STATS.items()}
    g.update(home=i == 0, opp=r["away_id"] if i == 0 else r["home_id"], r=r)
    if r["ht_h"] is not None:
        hf, ha = (r["ht_h"], r["ht_a"]) if i == 0 else (r["ht_a"], r["ht_h"])
        g.update(f1=hf, a1=ha, f2=g["gf"] - hf, a2=g["ga"] - ha)
    return g


def mean(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 2) if len(v) >= 3 else None


def table(rows, league, season, where):
    t = {}
    for r in rows:
        for i, (team, f, a) in enumerate(((r["home_id"], r["hg"], r["ag"]), (r["away_id"], r["ag"], r["hg"]))):
            x = t.setdefault(team, dict(id=team, p=0, w=0, d=0, l=0, gf=0, ga=0, pts=0))
            if where == "all" or (where == "home") == (i == 0):
                x["p"] += 1; x["w"] += f > a; x["d"] += f == a; x["l"] += f < a; x["gf"] += int(f); x["ga"] += int(a)
                x["pts"] += 3 * (f > a) + (f == a)
    if where == "all":
        for x in t.values():
            x["pts"] -= DEDUCTIONS.get((league, season, x["id"]), 0)
    return sorted(t.values(), key=lambda x: (-x["pts"], x["ga"] - x["gf"], -x["gf"], x["id"]))


def at_least(n, hits, p):
    """Chance that an ordinary team of this league does this at least `hits` times in `n` games. Lower = more unusual."""
    return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(hits, n + 1))


def streaks(games, usual, home):
    """A team's unusual runs, rarest first, one per group. games: oldest first."""
    best = {}
    for scope, gs in (("all", games), ("side", [g for g in games if g["home"] == home])):
        w = " league games" if scope == "all" else f" {'home' if home else 'away'} league games"
        v = "" if scope == "all" else f" {'at home' if home else 'away from home'}"
        for kind, (grp, need, test, run_txt, of_txt) in KINDS.items():
            hits = [test(g["gf"], g["ga"]) for g in reversed(gs)]
            n = next((i for i, h in enumerate(hits) if not h), len(hits))
            found = [(n, n, run_txt)] if n >= need else []
            miss = 0
            for i, h in enumerate(hits, 1):                     # long patterns: 15+ games with one miss, 20+ with two
                miss += not h
                if miss > 2:
                    break
                if of_txt and h and miss and i >= 15 and miss <= i // 10:
                    found.append((i, i - miss, of_txt))
            for n, h, txt in found:
                x = dict(kind=kind, rare=at_least(n, h, usual[kind]), n=n, hits=h, text=txt.format(n=n, h=h, w=w, v=v))
                if grp not in best or x["rare"] < best[grp]["rare"]:
                    best[grp] = x
    return sorted((x for x in best.values() if x["rare"] < 0.12), key=lambda x: x["rare"])


def own(name):
    return name + ("'" if name.endswith("s") else "'s")


def line(pos):
    """0 keeper, 1 defence, 2 midfield, 3 attack, from ESPN's position code."""
    p = (pos or "").upper()
    return 0 if p == "G" else 1 if re.match(r"(D|CD|RB|LB|SW|RWB|LWB)($|-)", p) else 3 if re.match(r"(F|ST|RF|LF|RCF|LCF|CF)($|-)", p) else 2


def across(pos):
    """Left to right within a line."""
    p = (pos or "").upper()
    return -2 if re.match(r"L(B|M|F|WB)$", p) else 2 if re.match(r"R(B|M|F|WB)$", p) else -1 if p.endswith("-L") else 1 if p.endswith("-R") else 0


def strongest(games):
    """The strongest XI a club can name, from its recent league squads. games: newest first, each [[id, name, position, started, sent off, goals + assists], ...].
    Players are ranked by how often they start (recent games count more) with a little for goals and assists, and lined up in the club's most used
    shape. Left out: anyone missing from the newest squad, or sent off in that match."""
    if len(games) < 3:
        return None
    score, lines, spot, name, shapes, total = defaultdict(float), defaultdict(lambda: defaultdict(float)), {}, {}, defaultdict(float), 0
    for k, squad in enumerate(games):
        w = .88 ** k
        total += w
        n = [0, 0, 0, 0]
        for i, who, pos, start, _, ga in squad:
            name.setdefault(i, who)
            if start:
                n[line(pos)] += 1
                score[i] += w
                lines[i][line(pos)] += w
                spot.setdefault((i, line(pos)), pos)
            score[i] += .12 * w * min(ga, 3)
        shapes[tuple(n)] += w
    shape = max(shapes, key=shapes.get)
    here = {p[0] for p in games[0]}
    off = {p[0] for p in games[0] if p[4]}
    free = sorted((i for i in score if i in here and i not in off and lines[i]), key=lambda i: -score[i])
    used, team = set(), []
    for l in range(4):
        for i in [i for i in free if max(lines[i], key=lines[i].get) == l][:shape[l]]:
            used.add(i)
            team.append([i, l])
    for l in range(4):                                    # a line that is short gets someone who has started there, then the best of the rest
        while sum(x[1] == l for x in team) < shape[l]:
            rest = [i for i in free if i not in used and (l == 0) == (0 in lines[i])]
            if not rest:
                return None
            i = max(rest, key=lambda i: (l in lines[i], score[i]))
            used.add(i)
            team.append([i, l])
    team.sort(key=lambda x: (x[1], across(spot.get(tuple(x), ""))))
    out = [[name[i], "sent off" if i in off else "not in the last squad"] for i in sorted(score, key=lambda i: -score[i])
           if (i in off or i not in here) and sum(lines[i].values()) >= .5 * total]
    return {"xi": [[name[i], l] for i, l in team], "out": out, "games": len(games)}


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def feel(m, home, away, pos, pts, avg, name):
    """Two to four plain sentences describing the match-up from this season's numbers."""
    h, a, out = m["home_id"], m["away_id"], []
    if h in pos and a in pos:
        gap = abs(pts[h] - pts[a])
        out.append(f"{name[h]} are {ordinal(pos[h])} and {name[a]} are {ordinal(pos[a])}, " +
                   ("level on points." if gap == 0 else f"{gap} point{'s' if gap > 1 else ''} apart."))
    hh, aa = [g for g in home if g["home"]], [g for g in away if not g["home"]]
    if len(hh) >= MIN_GAMES and len(aa) >= MIN_GAMES:
        x, y = mean([g["gf"] + g["ga"] for g in hh]), mean([g["gf"] + g["ga"] for g in aa])
        both = (x + y) / 2
        kind = "both on the lively side" if min(x, y) > avg["goals"] * 1.06 else "both on the quiet side" if max(x, y) < avg["goals"] * .94 else None
        out.append(f"{own(name[h])} home games average {x:.1f} goals and {own(name[a])} away games {y:.1f}" +
                   (f", {kind} for this league ({avg['goals']:.1f})." if kind else f". The league average is {avg['goals']:.1f}."))
    halves = []
    for t, gs in ((h, home), (a, away)):
        gs = [g for g in gs if "f1" in g]
        for who, k in (("score", "f"), ("concede", "a")):
            s1, s2 = sum(g[k + "1"] for g in gs), sum(g[k + "2"] for g in gs)
            if s1 + s2 >= 12:
                halves.append((abs(s2 / (s1 + s2) - avg["second"]), t, who, int(s1), int(s2)))
    if halves and max(halves)[0] >= .12:
        _, t, who, s1, s2 = max(halves)
        late = s2 > s1
        out.append(f"{name[t]} {who} mostly {'after' if late else 'before'} the break: {max(s1, s2)} of their {s1 + s2} league goals{' against' if who == 'concede' else ''}.")
    cards = mean([g["yel"] for g in home] ), mean([g["yel"] for g in away])
    if None not in cards and avg["cards"] and abs(sum(cards) / avg["cards"] - 1) >= .15:
        out.append(f"Both sides' bookings point to a {'feisty' if sum(cards) > avg['cards'] else 'calm'} one: {sum(cards):.1f} yellow cards a game between them, against a league average of {avg['cards']:.1f}.")
    return out


LOG = "id league kickoff home_id away_id made_at home draw away score_h score_a".split()


CALL_LOG = "id league kickoff home_id away_id made_at kind side least chance".split()
SIDES = {"home": 0, "away": 1, "": None}


CALLS_FROM = datetime(2027, 1, 2, tzinfo=timezone.utc)      # the 90% rule began; earlier calls (82% rule) stay in data/calls.csv but are not counted


def log_calls(ms, coming, now):
    """Likely calls for the coming matches, kept in data/calls.csv as they stood before kick-off. Returns ({id: calls}, record)."""
    path, log = ROOT / "data/calls.csv", defaultdict(list)
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                log[int(r["id"])].append(r)
    done = [r for r in ms if r["done"]]
    for lg in {m["league"] for m in coming}:
        rows = [r for r in done if r["league"] == lg]
        R, C = predict.ratings(rows, now), predict.count_ratings(rows, now)
        cur, played = max(r["season"] for r in rows), defaultdict(int)
        for r in rows:
            if r["season"] == cur:
                played[r["home_id"]] += 1; played[r["away_id"]] += 1
        for m in coming:
            h, a = m["home_id"], m["away_id"]
            if m["league"] != lg or m["t"] <= now or not R or min(played[h], played[a]) < MIN_GAMES:
                continue
            new = [dict(zip(CALL_LOG, [m["id"], lg, m["date_utc"], h, a, now.isoformat(timespec="minutes"), k, {0: "home", 1: "away", None: ""}[s], n, f"{v:.2f}"]))
                   for (k, s, n), v in predict.sure(predict.calls(predict.scoreline(R, h, a), C, h, a))]
            same = lambda x: [[str(c[k]) for k in CALL_LOG if k != "made_at"] for c in x]      # noqa: E731
            if same(new) != same(log.get(m["id"], [])):
                log[m["id"]] = new
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, CALL_LOG, lineterminator="\n"); w.writeheader()
        w.writerows(c for cs in sorted((c for c in log.values() if c), key=lambda c: (c[0]["kickoff"], int(c[0]["id"]))) for c in cs)
    res, n, right, recent, out, kinds = {r["id"]: r for r in done}, 0, 0, [], {}, defaultdict(lambda: [0, 0])
    for i, cs in log.items():
        out[i] = [[c["kind"], SIDES[c["side"]], int(c["least"]), float(c["chance"])] for c in cs]
        r = res.get(i)
        if not r or r["t"] < CALLS_FROM:
            continue
        hits = [predict.happened((c["kind"], SIDES[c["side"]], int(c["least"])), r) if datetime.fromisoformat(c["made_at"]) < r["t"] else None for c in cs]
        if any(h is not None for h in hits):
            n += sum(h is not None for h in hits); right += sum(h is True for h in hits)
            for c, h in zip(cs, hits):
                if h is not None:
                    kinds[c["kind"]][0] += 1; kinds[c["kind"]][1] += h
            recent.append({"t": r["date_utc"], "h": r["home_id"], "a": r["away_id"], "s": [int(r["hg"]), int(r["ag"])], "calls": [[*c, h] for c, h in zip(out[i], hits) if h is not None]})
    recent.sort(key=lambda x: x["t"], reverse=True)
    return out, {"n": n, "right": right, "kinds": kinds, "recent": recent[:12]}


def log_predictions(ms, coming, now):
    """Predict every coming match and keep the last prediction made before kick-off in data/predictions.csv. Returns ({id: prediction}, record)."""
    path = ROOT / "data/predictions.csv"
    log = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            log = {int(r["id"]): r for r in csv.DictReader(f)}
    done, tops = [r for r in ms if r["done"]], {}
    for lg in {m["league"] for m in coming}:
        rows = [r for r in done if r["league"] == lg]
        R = predict.ratings(rows, now)
        cur = max(r["season"] for r in rows)
        played = defaultdict(int)
        for r in rows:
            if r["season"] == cur:
                played[r["home_id"]] += 1; played[r["away_id"]] += 1
        for m in coming:
            if m["league"] != lg or m["t"] <= now or not R or min(played[m["home_id"]], played[m["away_id"]]) < MIN_GAMES:
                continue
            s = predict.summary(predict.scoreline(R, m["home_id"], m["away_id"]))
            tops[m["id"]] = [[i, j, round(v, 3)] for i, j, v in s["top"]]
            new = dict(zip(LOG, [m["id"], lg, m["date_utc"], m["home_id"], m["away_id"], now.isoformat(timespec="minutes"), *(f"{x:.3f}" for x in s["res"]), *s["score"]]))
            old = log.get(m["id"])
            if not old or any(str(old[k]) != str(new[k]) for k in LOG if k != "made_at"):
                log[m["id"]] = new
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, LOG, lineterminator="\n"); w.writeheader()
        w.writerows(sorted(log.values(), key=lambda r: (r["kickoff"], int(r["id"]))))
    res, n, right, exact, safe, recent = {r["id"]: r for r in done}, 0, 0, 0, 0, []
    for i, p in log.items():
        r = res.get(i)
        if r and datetime.fromisoformat(p["made_at"]) < r["t"]:
            chances = [float(p[k]) for k in ("home", "draw", "away")]
            ok = chances.index(max(chances)) == outcome(r)
            safe += outcome(r) == 1 or outcome(r) == (0 if chances[0] >= chances[2] else 2)
            recent.append({"t": r["date_utc"], "h": r["home_id"], "a": r["away_id"], "s": [int(r["hg"]), int(r["ag"])], "said": chances.index(max(chances)), "ok": ok})
            n += 1; right += ok; exact += (int(p["score_h"]), int(p["score_a"])) == (r["hg"], r["ag"])
    out = {i: {"p": [float(p[k]) for k in ("home", "draw", "away")], "s": [int(p["score_h"]), int(p["score_a"])], "top": tops.get(i, [])} for i, p in log.items()}
    recent.sort(key=lambda x: x["t"], reverse=True)
    return out, {"n": n, "right": right, "exact": exact, "safe": safe, "recent": recent[:12]}


def outcome(r):
    return 0 if r["hg"] > r["ag"] else 1 if r["hg"] == r["ag"] else 2


def main(now=None):
    now = now or datetime.now(timezone.utc)
    ms = load()
    teams = json.loads((ROOT / "data/teams.json").read_text(encoding="utf-8"))
    xis = json.loads((ROOT / "data/squads.json").read_text(encoding="utf-8")) if (ROOT / "data/squads.json").exists() else {}
    name = {int(k): (v["short"] or v["name"]).strip() for k, v in teams.items()}
    log = defaultdict(list)
    for r in ms:
        if r["done"]:
            for t in (r["home_id"], r["away_id"]):
                log[t].append(side_of(r, t))
    season = {lg: max(r["season"] for r in ms if r["league"] == lg) for lg in LEAGUES}
    coming = [r for r in ms if not r["done"] and r["status"] in ("NS", "LIVE") and now - timedelta(hours=14) < r["t"] < now + timedelta(days=DAYS)]
    out = {"built": now.isoformat(timespec="minutes"), "results_to": max(r["t"] for r in ms if r["done"]).isoformat(), "leagues": {}, "teams": {}, "matches": []}
    ctx = {}
    guess, out["record"] = log_predictions(ms, coming, now)
    sure, out["calls"] = log_calls(ms, coming, now)
    out["tested"] = json.loads((ROOT / "data/backtest.json").read_text())
    out["results"] = {r["id"]: outcome(r) for r in ms if r["done"] and r["t"] > now - timedelta(days=45)}      # to mark visitors' own picks
    for lg, (title, land) in LEAGUES.items():
        rows = [r for r in ms if r["league"] == lg and r["season"] == season[lg] and r["done"]]
        hist = [g for r in ms if r["league"] == lg and r["done"] for g in (side_of(r, r["home_id"]), side_of(r, r["away_id"]))]
        cur = [(side_of(r, r["home_id"]), side_of(r, r["away_id"])) for r in rows]
        tabs = {w: table(rows, lg, season[lg], w) for w in ("all", "home", "away")}
        ht = [r for r in rows if r["ht_h"] is not None]
        goals = sum(r["hg"] + r["ag"] for r in ht)
        avg = {"goals": mean([r["hg"] + r["ag"] for r in rows]), "cards": mean([r["yh"] + r["ya"] for r in rows if r["yh"] is not None]),
               "second": 1 - sum(r["ht_h"] + r["ht_a"] for r in ht) / goals}
        ctx[lg] = dict(avg=avg, usual={k: sum(v[2](g["gf"], g["ga"]) for g in hist) / len(hist) for k, v in KINDS.items()},
                       pos={x["id"]: i for i, x in enumerate(tabs["all"], 1)}, pts={x["id"]: x["pts"] for x in tabs["all"]})
        out["leagues"][lg] = {"name": title, "country": land, "early": EARLY.get(lg, 60), "second": round(avg["second"], 4), "table": {w: [[x[k] for k in ("id", "p", "w", "d", "l", "gf", "ga", "pts")] for x in t] for w, t in tabs.items()},
                              "avg": {"home": {k: mean([h[k] for h, _ in cur]) for k in STATS}, "away": {k: mean([a[k] for _, a in cur]) for k in STATS},
                                      "all": {k: mean([g[k] for p in cur for g in p]) for k in STATS}},
                              "note": "Southampton's total includes a 4-point deduction." if (lg, season[lg], 376) in DEDUCTIONS else ""}
    strength = {lg: predict.ratings([r for r in ms if r["done"] and r["league"] == lg], now) for lg in {m["league"] for m in coming}}
    half = defaultdict(lambda: [0, 0, 0])          # what became of each half-time score
    for r in ms:
        if r["done"] and r["ht_h"] is not None:
            half[f"{int(r['ht_h'])}-{int(r['ht_a'])}"][outcome(r)] += 1
    out["half"] = {k: v for k, v in half.items() if sum(v) >= 50}
    for m in coming:
        lg, h, a = m["league"], m["home_id"], m["away_id"]
        c, R = ctx[lg], strength[lg]
        wi = [round(float(v), 4) for v in (*predict.rates(R, h, a), *predict.neutral(R, h, a), R["rho"])] if R and m["id"] in guess else None
        runs = []
        for t, home in ((h, True), (a, False)):
            if any(g["r"]["season"] == season[lg] for g in log[t]):
                runs += [{"team": t, **x} for x in streaks(log[t], c["usual"], home)[:4]]
        runs.sort(key=lambda x: x["rare"])
        now_h, now_a = ([g for g in log[t] if g["r"]["season"] == season[lg] and g["r"]["league"] == lg] for t in (h, a))
        h2h = [g["r"] for g in log[h] if g["opp"] == a]
        out["matches"].append({"id": m["id"], "lg": lg, "t": m["date_utc"], "h": h, "a": a, "ph": c["pos"].get(h), "pa": c["pos"].get(a),
                               "guess": guess.get(m["id"]), "wi": wi, "calls": sure.get(m["id"], []), "big": FANS.get(h, 0) + FANS.get(a, 0) + BIG_LEAGUE.get(lg, 0), "feel": feel(m, now_h, now_a, c["pos"], c["pts"], c["avg"], name),
                               "runs": [{"team": x["team"], "text": x["text"], "n": x["n"], "hits": x["hits"]} for x in runs],
                               "h2h": [[r["date_utc"], r["league"], r["home_id"], r["away_id"], int(r["hg"]), int(r["ag"])] for r in reversed(h2h)]})
        for t in (h, a):
            if t in out["teams"]:
                continue
            gs = [g for g in log[t] if g["r"]["season"] == season[lg] and g["r"]["league"] == lg]
            part = {"all": gs, "home": [g for g in gs if g["home"]], "away": [g for g in gs if not g["home"]]}
            recent = [xis[str(g["r"]["id"])]["home" if g["home"] else "away"] for g in reversed(log[t][-GAMES:]) if str(g["r"]["id"]) in xis]
            out["teams"][t] = {"name": teams[str(t)]["name"], "short": name[t], "col": teams[str(t)]["colours"],
                               "form": [[g["r"]["date_utc"], g["opp"], int(g["home"]), int(g["gf"]), int(g["ga"])] for g in log[t][-18:]],
                               "stats": {w: {"n": len(v), **{k: mean([g[k] for g in v]) for k in STATS}} for w, v in part.items()},
                               "halves": [int(sum(g[k] for g in gs if k in g)) for k in ("f1", "f2", "a1", "a2")],
                               "xi": strongest(recent)}
    need = {x for m in out["matches"] for r in m["h2h"] for x in r[2:4]} | {f[1] for t in out["teams"].values() for f in t["form"]} | \
           {x[k] for w in ("calls", "record") for x in out[w]["recent"] for k in "ha"} | {x[0] for l in out["leagues"].values() for x in l["table"]["all"]}
    for t in need - set(out["teams"]):
        out["teams"][t] = {"name": teams[str(t)]["name"], "short": name[t], "col": teams[str(t)]["colours"]}
    (ROOT / "site/data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out['matches'])} matches, {len(out['teams'])} teams, results to {out['results_to'][:10]}")
    return out


if __name__ == "__main__":
    main(datetime.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else None)
