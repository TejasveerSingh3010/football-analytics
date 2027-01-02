import csv, json, shutil
from datetime import datetime
import pytest
from pipeline import build, update

NOW = datetime.fromisoformat(json.loads((build.ROOT / "site/data.json").read_text(encoding="utf-8"))["built"])      # the data moves on every day, so the tests move with it


@pytest.fixture
def root(tmp_path, monkeypatch):
    shutil.copytree(build.ROOT / "data", tmp_path / "data"); (tmp_path / "site").mkdir()
    monkeypatch.setattr(build, "ROOT", tmp_path); monkeypatch.setattr(update, "ROOT", tmp_path)
    return tmp_path


def event(id=1, done=True, shots="10", score=("2", "1"), name="STATUS_FULL_TIME"):
    goal = lambda t, m: {"scoringPlay": True, "team": {"id": t}, "clock": {"displayValue": m}}
    side = lambda k, t, s: {"homeAway": k, "score": s, "team": {"id": t, "displayName": f"Club {t}", "shortDisplayName": f"C{t}", "color": "ff0000"},
                            "statistics": [{"name": "totalShots", "displayValue": shots}, {"name": "wonCorners", "displayValue": "0"}]}
    return {"id": str(id), "date": "2027-01-02T15:00Z", "season": {"year": 2026, "slug": "regular-season"},
            "status": {"type": {"name": name if done else "STATUS_SCHEDULED", "completed": done, "state": "post" if done else "pre"}},
            "competitions": [{"competitors": [side("home", "359", score[0]), side("away", "373", score[1])],
                              "details": [goal("359", "45'+2'"), goal("373", "60'"), goal("359", "90'+1'"), {"yellowCard": True, "team": {"id": "373"}}] if done else []}]}


def test_parse():
    r, clubs = update.parse(event(), "eng.1")
    assert (r["hg"], r["ag"], r["ht_h"], r["ht_a"], r["ya"], r["sh"]) == (2, 1, 1, 0, 1, 10)
    assert r["ch"] is None, "0 corners for both sides means not collected"
    assert update.parse(event(done=False), "eng.1")[0]["hg"] is None
    assert update.parse(event(shots="0"), "eng.1")[0]["yh"] is None


def test_update_replaces_a_fixture_with_its_result_and_adds_nothing_twice(root):
    before = {r["id"] for r in csv.DictReader(open(root / "data/matches.csv"))}
    fx = next(r for r in csv.DictReader(open(root / "data/matches.csv")) if r["league"] == "eng.1" and r["home_id"] == "359" and r["away_id"] == "373" and r["status"] == "NS")
    get = lambda path, **k: {"events": [event(int(fx["id"]))]} if path == "eng.1/scoreboard" else {}
    update.main(get, NOW); update.main(get, NOW)
    after = {r["id"]: r for r in csv.DictReader(open(root / "data/matches.csv"))}
    assert set(after) == before and after[fx["id"]]["status"] == "FT" and after[fx["id"]]["hg"] == "2"
    build.main(NOW)


def test_nothing_saved_when_the_feed_is_down(root):
    old = (root / "data/matches.csv").read_bytes()
    def get(*a, **k): raise update.requests.ConnectionError("down")
    with pytest.raises(SystemExit):
        update.main(get, NOW)
    assert (root / "data/matches.csv").read_bytes() == old


def test_every_claim_matches_the_raw_results(root):
    """Count each streak again straight from the file, without build.py's helpers."""
    d = build.main(NOW)
    rows = [r for r in csv.DictReader(open(root / "data/matches.csv")) if r["status"] == "FT"]
    rows.sort(key=lambda r: (r["date_utc"], int(r["id"])), reverse=True)
    checked = 0
    for m in d["matches"]:
        for x in m["runs"]:
            t, txt = str(x["team"]), x["text"]
            venue = "home" if "home league" in txt or "at home" in txt else "away" if "away league" in txt or "away from" in txt else None
            gs = [r for r in rows if t in (r["home_id"], r["away_id"]) and (venue is None or r[venue + "_id"] == t)][:x["n"]]
            hits = 0
            for r in gs:
                f, a = (float(r["hg"]), float(r["ag"])) if r["home_id"] == t else (float(r["ag"]), float(r["hg"]))
                hits += (a == 0 if "clean sheet" in txt else f > 0 and a > 0 if "both teams" in txt else f + a >= 3 if "3 or more" in txt else a > 0 if "conceded" in txt else
                         f == 0 if "no goal" in txt else f > 0 if "scored" in txt else f >= a if "unbeaten" in txt else f <= a if "without a win" in txt else f > a if "won" in txt else f < a)
            assert hits == x["hits"] and str(x["n"]) in txt, (txt, hits)
            checked += 1
    assert checked > 100


def test_no_betting_words_on_the_site(root):
    import re
    build.main(NOW)
    site = build.Path(build.__file__).parent.parent / "site"
    text = " ".join((site / f).read_text() for f in ("index.html", "app.js")) + json.dumps([[m["feel"], m["runs"]] for m in json.load(open(root / "site/data.json"))["matches"]])
    assert not re.search(r"\b(bets?|betting|odds|stake|bookmaker|tips?|wager|over 2\.5|btts|handicap)\b", text, re.I)


def test_predictions_are_frozen_at_kick_off_and_scored(root):
    (root / "data/predictions.csv").unlink(missing_ok=True)
    d = build.main(NOW)
    g = {m["id"]: m["guess"] for m in d["matches"]}
    assert sum(x is not None for x in g.values()) > .8 * len(g) and all(abs(sum(x["p"]) - 1) < .01 for x in g.values() if x)
    assert d["record"]["n"] == 0, "nothing counts before a logged match is played"
    first = next(m for m in d["matches"] if m["guess"] and datetime.fromisoformat(m["t"]) > NOW)
    kick = datetime.fromisoformat(first["t"])
    rows = [dict(r) for r in csv.DictReader(open(root / "data/matches.csv"))]
    for r in rows:
        if int(r["id"]) == first["id"]:
            r.update(status="FT", hg=first["guess"]["s"][0], ag=first["guess"]["s"][1])
    with open(root / "data/matches.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0]); w.writeheader(); w.writerows(rows)
    later = build.main(kick + build.timedelta(hours=3))
    assert {k: later["record"][k] for k in ("n", "right", "exact", "safe")} == {"n": 1, "right": 1, "exact": 1, "safe": 1}
    logged = {int(r["id"]): r for r in csv.DictReader(open(root / "data/predictions.csv"))}
    assert datetime.fromisoformat(logged[first["id"]]["made_at"]) == NOW


def test_predictions_never_see_the_future():
    from pipeline import predict
    ms = [r for r in build.load() if r["done"] and r["league"] == "eng.1"]
    at = ms[-100]["t"]
    a, b = predict.ratings(ms, at), predict.ratings([r for r in ms if r["t"] < at], at)
    assert dict(a["goals"]["att"]) == dict(b["goals"]["att"])


def test_calls_are_logged_before_kick_off_and_marked_honestly(root):
    (root / "data/calls.csv").unlink(missing_ok=True)
    d = build.main(NOW)
    assert d["calls"]["n"] == 0 and sum(len(m["calls"]) for m in d["matches"]) > 200
    assert all(c[3] >= build.predict.SURE for m in d["matches"] for c in m["calls"])
    m = next(m for m in d["matches"] if datetime.fromisoformat(m["t"]) > NOW and any(c[0] == "corners" for c in m["calls"]) and any(c[0] == "cards" for c in m["calls"]))
    rows = [dict(r) for r in csv.DictReader(open(root / "data/matches.csv"))]
    for r in rows:
        if int(r["id"]) == m["id"]:
            r.update(status="FT", hg=3, ag=3, ch=20, ca=20, yh=0, ya=0, rh=0, ra=0, sth="", sta="")
    with open(root / "data/matches.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0]); w.writeheader(); w.writerows(rows)
    got = build.main(datetime.fromisoformat(m["t"]) + build.timedelta(hours=3))["calls"]["recent"][0]["calls"]
    assert {c[0]: c[4] for c in got if c[0] in ("corners", "cards", "goals", "nolose")} == {c[0]: c[0] != "cards" for c in m["calls"] if c[0] != "target"}
    assert not any(c[0] == "target" for c in got), "a stat that was not recorded is not counted either way"


def squad(out=(), red=(), bench=(), shape=(4, 3, 3)):
    """Players 1-11 start by default, 12-18 sit on the bench. Ids in `out` are not in the squad and ids in `bench` swap with a substitute of the same line."""
    pos = ["G"] + ["CD"] * shape[0] + ["CM"] * shape[1] + ["F"] * shape[2]
    rows = [[i + 1, f"P{i + 1}", p, 1, int(i + 1 in red), 0] for i, p in enumerate(pos)]
    swap = {1: 12, 3: 13, 7: 14, 10: 15}
    for i in {*out, *bench}:
        r = rows[i - 1]
        rows[i - 1] = [swap[i], f"P{swap[i]}", r[2], 1, 0, 0]
        if i in bench:
            rows.append([i, f"P{i}", "SUB", 0, 0, 0])
    have = {r[0] for r in rows}
    return rows + [[i, f"P{i}", "SUB", 0, 0, 0] for i in (12, 13, 14, 15) if i not in have]


def test_strongest_available_eleven():
    who = lambda games: {n for n, _ in build.strongest(games)["xi"]}
    full = {f"P{i}" for i in range(1, 12)}
    assert who([squad()] * 6) == full
    assert who([squad(bench=(10,))] + [squad()] * 5) == full, "a regular who was only rested still makes it"
    hurt = [squad(out=(10,))] + [squad()] * 5
    assert who(hurt) == full - {"P10"} | {"P15"} and build.strongest(hurt)["out"] == [["P10", "not in the last squad"]]
    off = [squad(red=(3,))] + [squad(out=(3,))] + [squad()] * 5
    assert who(off) == full - {"P3"} | {"P13"} and build.strongest(off)["out"] == [["P3", "sent off"]]
    assert [l for _, l in build.strongest([squad()] * 6)["xi"]].count(1) == 4 and build.strongest([squad()] * 2) is None


def test_form_lists_match_the_raw_results(root):
    """Each club's recent games, newest last, with enough home and away games to show either kind alone."""
    d = build.main(NOW)
    rows = sorted((r for r in csv.DictReader(open(root / "data/matches.csv")) if r["status"] == "FT"), key=lambda r: (r["date_utc"], int(r["id"])))
    for t in {m[k] for m in d["matches"] for k in "ha"}:
        mine = [r for r in rows if str(t) in (r["home_id"], r["away_id"])][-18:]
        want = [[r["date_utc"], int(r["away_id"]), 1, int(float(r["hg"])), int(float(r["ag"]))] if r["home_id"] == str(t) else [r["date_utc"], int(r["home_id"]), 0, int(float(r["ag"])), int(float(r["hg"]))] for r in mine]
        assert d["teams"][t]["form"] == want and all(str(g[1]) in map(str, d["teams"]) for g in want)


def test_what_if_starts_from_our_guess_and_moves_the_right_way(root):
    from pipeline import predict
    d = build.main(NOW)
    ms = [m for m in d["matches"] if m["wi"] and datetime.fromisoformat(m["t"]) > NOW]
    assert len(ms) > 20
    for m in ms:
        x, y, nx, ny, rho = m["wi"]
        s = d["leagues"][m["lg"]]["second"]
        base = predict.what_if(x, y, rho, s)
        assert max(abs(a - b) for a, b in zip(base, m["guess"]["p"])) < .006, "no change gives the same chances as the guess"
        assert predict.what_if(x, y, rho, s, (0, 1), 20)[0] < base[0] < predict.what_if(x, y, rho, s, (1, 0), 20)[0]
        assert predict.what_if(x, y, rho, s, (0, 0), 85)[1] > .7 and predict.what_if(nx, ny, rho, s)[0] < base[0]
