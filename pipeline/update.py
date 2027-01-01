"""Keep data/ up to date from ESPN's public match feed: fixtures, results, stats, and each coming team's last line-up."""
from __future__ import annotations

import csv
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.build import DAYS, GAMES, LEAGUES          # noqa: E402

BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
COLS = "id league season phase date_utc status home_id away_id hg ag ht_h ht_a sh sa sth sta ch ca fh fa yh ya rh ra ph pa".split()
PAIRS = {"s": "totalShots", "st": "shotsOnTarget", "c": "wonCorners", "f": "foulsCommitted", "p": "possessionPct"}


def _minute(detail: dict) -> int | None:
    txt = ((detail.get("clock") or {}).get("displayValue") or "").strip()
    head = txt.split("'")[0].strip()
    try:
        return int(head)
    except ValueError:
        v = (detail.get("clock") or {}).get("value")
        return int(v // 60) + 1 if isinstance(v, (int, float)) else None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _iso(ts: str | None) -> str | None:
    """ESPN '2026-12-08T17:45Z' -> '2026-12-08T17:45:00+00:00' (the format football-data rows use)."""
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return ts
    return d.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _status(ev: dict) -> str:
    t = ((ev.get("status") or {}).get("type") or {})
    name, state = t.get("name", ""), t.get("state", "")
    if "POSTPONED" in name:
        return "PST"
    if "CANCELED" in name or "CANCELLED" in name or "ABANDONED" in name:
        return "CANC"
    if t.get("completed"):
        if "PEN" in name or "SHOOTOUT" in name:
            return "PEN"
        if "AET" in name or "EXTRA" in name:
            return "AET"
        return "FT"
    if state == "in":
        return "LIVE"
    return "NS"


def _timeline(details: list, hid: str, aid: str, hg_full, ag_full):
    """Half-time score, 90-minute score and the biggest lead each side held, from the goal
    timeline. Returns None for anything the timeline can't support (incomplete / inconsistent)."""
    goals = [d for d in details if d.get("scoringPlay") and not d.get("shootout")]
    tagged = []
    for d in goals:
        tid = str((d.get("team") or {}).get("id"))
        m = _minute(d)
        if tid not in (hid, aid) or m is None:
            return None
        tagged.append((m, tid, bool(d.get("ownGoal"))))
    # ESPN credits an own goal to one of the two teams; pick whichever reading matches the score
    for og_flip in (False, True):
        seq = []
        for m, tid, og in tagged:
            side = tid
            if og and og_flip:
                side = aid if tid == hid else hid
            seq.append((m, side))
        nh = sum(1 for _, s in seq if s == hid)
        na = sum(1 for _, s in seq if s == aid)
        if hg_full is None or (nh == hg_full and na == ag_full):
            break
    else:
        return None
    seq.sort(key=lambda x: x[0])
    ht = (sum(1 for m, s in seq if m <= 45 and s == hid), sum(1 for m, s in seq if m <= 45 and s == aid))
    reg = [(m, s) for m, s in seq if m <= 90]
    ft = (sum(1 for _, s in reg if s == hid), sum(1 for _, s in reg if s == aid))
    h = a = lead_h = lead_a = 0
    for _, s in reg:
        h, a = (h + 1, a) if s == hid else (h, a + 1)
        lead_h, lead_a = max(lead_h, h - a), max(lead_a, a - h)
    return ht, ft, (lead_h, lead_a)


def parse(ev: dict, league: str) -> tuple[dict, dict] | None:
    """One match as a row for matches.csv, plus its two clubs."""
    comp = (ev.get("competitions") or [{}])[0]
    side = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    if not side.get("home") or not side.get("away"):
        return None
    status, ids = _status(ev), {k: str(c["team"]["id"]) for k, c in side.items()}
    row = dict.fromkeys(COLS)
    row.update(id=int(ev["id"]), league=league, season=(ev.get("season") or {}).get("year"), phase=(ev.get("season") or {}).get("slug"),
               date_utc=_iso(comp.get("date") or ev.get("date")), status=status, home_id=int(ids["home"]), away_id=int(ids["away"]))
    if status == "FT":
        details = comp.get("details") or []
        row["hg"], row["ag"] = (int(side[k]["score"]) for k in ("home", "away"))
        tl = _timeline(details, ids["home"], ids["away"], row["hg"], row["ag"])
        if tl:
            row["ht_h"], row["ht_a"] = tl[0]
        st = {k: {x.get("name"): _num(x.get("displayValue")) for x in side[k].get("statistics") or []} for k in side}
        # the feed writes 0 for a stat it did not collect: both sides on 0 means "not known"
        if (st["home"].get("totalShots") or 0) + (st["away"].get("totalShots") or 0) > 0:
            for short, name in PAIRS.items():
                h, a = st["home"].get(name), st["away"].get(name)
                if (h or 0) + (a or 0) > 0:
                    row[short + "h"], row[short + "a"] = h, a
            for key, flag in (("y", "yellowCard"), ("r", "redCard")):
                for s, k in (("h", "home"), ("a", "away")):
                    row[key + s] = sum(1 for d in details if d.get(flag) and str((d.get("team") or {}).get("id")) == ids[k])
    clubs = {ids[k]: {"name": c["team"].get("displayName"), "short": c["team"].get("shortDisplayName"),
                      "colours": [c["team"].get("color") or "8a8f99", c["team"].get("alternateColor") or "ffffff"]} for k, c in side.items()}
    return row, clubs


def get(path: str, **params) -> dict:
    for wait in (2, 6, None):
        try:
            r = requests.get(f"{BASE}/{path}", params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if wait is None:
                raise
            time.sleep(wait)


def squads(summary: dict) -> dict | None:
    """{home / away: [[player id, name, position, started, sent off, goals + assists], ...]} for everyone in the matchday squad; None until both XIs are complete."""
    out = {}
    for t in summary.get("rosters") or []:
        rows = []
        for p in t.get("roster") or []:
            a, st = p.get("athlete") or {}, {x.get("name"): x.get("value") for x in p.get("stats") or []}
            if a.get("id"):
                rows.append([int(a["id"]), a.get("displayName") or "?", (p.get("position") or {}).get("abbreviation") or "", int(bool(p.get("starter"))),
                             int(bool(st.get("redCards"))), int((st.get("totalGoals") or 0) + (st.get("goalAssists") or 0))])
        out[t.get("homeAway")] = rows
    return out if all(sum(r[3] for r in out.get(k) or []) == 11 for k in ("home", "away")) else None


def save(path: Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def main(get=get, now=None) -> None:
    now, began = now or datetime.now(timezone.utc), time.monotonic()
    with open(ROOT / "data/matches.csv", encoding="utf-8") as f:
        rows = {int(r["id"]): r for r in csv.DictReader(f)}
    teams = json.loads((ROOT / "data/teams.json").read_text(encoding="utf-8"))
    xis = json.loads((ROOT / "data/squads.json").read_text(encoding="utf-8")) if (ROOT / "data/squads.json").exists() else {}
    months = sorted({(now + timedelta(days=d)).strftime("%Y%m") for d in (-10, 0, 10)})
    failed = []
    for league in LEAGUES:
        for month in months:
            try:
                events = get(f"{league}/scoreboard", dates=month, limit=400).get("events") or []
            except requests.RequestException as e:
                failed.append(f"{league} {month}: {e}")
                continue
            for ev in events:
                got = parse(ev, league)
                if got:
                    rows[got[0]["id"]] = got[0]
                    for k, v in got[1].items():
                        teams.setdefault(k, v)
    if len(failed) > len(LEAGUES):
        raise SystemExit("Most of the feed could not be read, nothing saved:\n" + "\n".join(failed))
    when = lambda r: datetime.fromisoformat(r["date_utc"])      # noqa: E731
    order = sorted(rows.values(), key=lambda r: (r["date_utc"], int(r["id"])))
    last, soon = defaultdict(list), set()
    for r in order:
        for t in (int(r["home_id"]), int(r["away_id"])):
            if r["status"] == "FT":
                last[t] = [*last[t][-GAMES + 1:], r]
            elif r["status"] == "NS" and now < when(r) < now + timedelta(days=DAYS):
                soon.add(t)
    want = {str(r["id"]): r for t in soon for r in last[t]}
    for i, r in sorted(want.items(), key=lambda x: x[1]["date_utc"], reverse=True):          # newest first, in case time runs out
        if i not in xis and time.monotonic() - began < 480:
            try:
                got = squads(get(f"{r['league']}/summary", event=i))
            except requests.RequestException as e:
                failed.append(f"line-up {i}: {e}")
                continue
            if got:
                xis[i] = got
    keep = {str(r["id"]) for rs in last.values() for r in rs}
    num = lambda v: "" if v is None else f"{v:g}" if isinstance(v, float) else v      # noqa: E731
    lines = [",".join(COLS)] + [",".join(str(num(r[c])) for c in COLS) for r in order]
    save(ROOT / "data/matches.csv", "\n".join(lines) + "\n")
    save(ROOT / "data/teams.json", json.dumps(teams, ensure_ascii=False, indent=0, sort_keys=True))
    save(ROOT / "data/squads.json", json.dumps({k: v for k, v in sorted(xis.items()) if k in keep}, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(rows)} matches, {len(failed)} requests failed", *failed, sep="\n")


if __name__ == "__main__":
    main()
