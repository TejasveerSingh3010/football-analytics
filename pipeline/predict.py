"""Score predictions, from goals, shots and possession.

Every club has an attack and a defence rating, learnt from its league games so far. Recent games count more, and ratings are pulled towards
what an ordinary club with that much of the ball would have, so a few freak results don't run away with them:

    log(home goals) = level + home advantage + attack[home] + weakness[away]
    log(away goals) = level                  + attack[away] + weakness[home]

The same is fitted to shots, and 30% of the goal forecast comes from them. Poisson chances with the Dixon-Coles low-score correction (1997)
then give every scoreline. How well it does: pipeline/backtest.py."""
from collections import defaultdict

import numpy as np
from scipy.optimize import minimize
from scipy.stats import nbinom, poisson

GOALS, SHOTS = (365.0, 10.0), (120.0, 30.0)      # half-life in days, pull towards the average
SHOT_SHARE, BALL, TOP = 0.3, 0.2, 11             # share of the forecast from shots; pull per 10 points of possession; highest score looked at
ROOM = range(TOP + 1)


def _fit(rows, at, x, y, half, pull, ball=0.0):
    rows = [r for r in rows if r[x] is not None and r[y] is not None]
    if len(rows) < 60:
        return None
    teams = sorted({r["home_id"] for r in rows} | {r["away_id"] for r in rows})
    ix, n = {t: i for i, t in enumerate(teams)}, len(teams)
    h, a = (np.array([ix[r[k]] for r in rows]) for k in ("home_id", "away_id"))
    yh, ya = (np.array([r[k] for r in rows], float) for k in (x, y))
    w = 0.5 ** (np.array([(at - r["t"]).total_seconds() / 86400 for r in rows]) / half)
    lean = np.zeros(n)
    if ball:
        tot, wt = np.zeros(n), np.zeros(n)
        for r, k, i, j in zip(rows, w, h, a):
            if r["ph"] is not None and r["pa"] is not None:
                tot[i] += k * r["ph"]; wt[i] += k; tot[j] += k * r["pa"]; wt[j] += k
        lean = ball * np.where(wt > 0, tot / np.where(wt > 0, wt, 1) - 50, 0) / 10

    def loss(th):
        mu, home, att, weak = th[0], th[1], th[2:2 + n], th[2 + n:]
        eh, ea = mu + home + att[h] + weak[a], mu + att[a] + weak[h]
        lh, la = np.exp(eh), np.exp(ea)
        da, dw, rh, ra = att - lean, weak + lean, w * (lh - yh), w * (la - ya)
        g = np.r_[rh.sum() + ra.sum(), rh.sum(), np.bincount(h, rh, n) + np.bincount(a, ra, n) + pull * da, np.bincount(a, rh, n) + np.bincount(h, ra, n) + pull * dw]
        return (w * (lh - yh * eh + la - ya * ea)).sum() + pull / 2 * (da @ da + dw @ dw), g

    th = minimize(loss, np.r_[np.log(np.average(np.r_[yh, ya], weights=np.r_[w, w])), 0, lean, -lean], jac=True, method="L-BFGS-B").x
    att, weak = (defaultdict(float, zip(teams, map(float, v))) for v in (th[2:2 + n], th[2 + n:]))
    lh, la = np.exp(th[0] + th[1] + th[2 + h] + th[2 + n + a]), np.exp(th[0] + th[2 + a] + th[2 + n + h])
    return {"mu": th[0], "home": th[1], "att": att, "weak": weak, "low": (yh, ya, lh, la, w)}


def _mean(m, h, a):
    return np.array([m["mu"] + m["home"] + m["att"][h] + m["weak"][a], m["mu"] + m["att"][a] + m["weak"][h]])


def _tau(x, y, lh, la, rho):
    return np.select([(x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)],
                     [1 - lh * la * rho, 1 + lh * rho, 1 + la * rho, 1 - rho], 1.0)


def ratings(rows, at):
    """rows: one league's finished matches. Only those before `at` are used. None with too little to go on."""
    rows = [r for r in rows if r["t"] < at]
    goals = _fit(rows, at, "hg", "ag", *GOALS, BALL)
    if not goals:
        return None
    yh, ya, lh, la, w = goals.pop("low")
    ok = [(float((w * np.log(t)).sum()), float(rho)) for rho in np.linspace(-.2, .2, 81) if (t := _tau(yh, ya, lh, la, rho)).min() > 0]
    R = {"goals": goals, "rho": max(ok)[1], "shots": _fit(rows, at, "sh", "sa", *SHOTS)}
    last = [r for r in rows if r["sh"] is not None and r["sa"] is not None][-760:]
    if R["shots"]:
        R["worth"] = np.log([sum(r["hg"] for r in last) / sum(r["sh"] for r in last), sum(r["ag"] for r in last) / sum(r["sa"] for r in last)])
    return R


def rates(R, h, a):
    """Goals to expect from each side."""
    e = _mean(R["goals"], h, a)
    if R["shots"]:
        e = (1 - SHOT_SHARE) * e + SHOT_SHARE * (_mean(R["shots"], h, a) + R["worth"])
    return np.exp(e)


def neutral(R, h, a):
    """The same on neutral ground: halfway between playing it at one club and at the other."""
    (x, y), (y2, x2) = rates(R, h, a), rates(R, a, h)
    return float((x * x2) ** .5), float((y * y2) ** .5)


def left(minute, second):
    """Share of a match's goals still to come after this minute. `second` is the share scored after half-time."""
    return second * (90 - minute) / 45 if minute > 45 else second + (1 - second) * (45 - minute) / 45


CHASE = 1.1          # a side that is behind scores a bit more than usual (measured on 2024-25, checked on matches since)


def what_if(x, y, rho, second, score=(0, 0), minute=0):
    """Chances of home win / draw / away win from this score at this minute. site/app.js does the same sum in the browser."""
    k, f = np.arange(TOP + 1), left(minute, second)
    x, y = x * (CHASE if score[0] < score[1] else 1), y * (CHASE if score[1] < score[0] else 1)
    g = np.outer(poisson.pmf(k, x * f), poisson.pmf(k, y * f))
    if score == (0, 0):
        g = g * _tau(k[:, None], k[None, :], x * f, y * f, rho * f)
    d = score[0] - score[1] + k[:, None] - k[None, :]
    return [float(g[w].sum() / g.sum()) for w in (d > 0, d == 0, d < 0)]


def scoreline(R, h, a):
    """The chance of every score, as a grid [home goals][away goals]."""
    x, y = rates(R, h, a)
    k = np.arange(TOP + 1)
    g = np.outer(poisson.pmf(k, x), poisson.pmf(k, y)) * _tau(k[:, None], k[None, :], x, y, R["rho"])
    return (g / g.sum()).tolist()


COUNTS = {"corners": (("ch", "ca"), (240.0, 60.0)), "cards": (("kh", "ka"), (240.0, 30.0)), "target": (("sth", "sta"), (240.0, 30.0))}


def count_ratings(rows, at):
    """The same ratings for corners, cards and shots on target. These vary more than goals do, so each also gets its own spread."""
    rows, out = [r for r in rows if r["t"] < at], {}
    for name, ((x, y), (half, pull)) in COUNTS.items():
        m = _fit([dict(r, kh=_add(r, "h"), ka=_add(r, "a")) for r in rows] if name == "cards" else rows, at, x, y, half, pull)
        if m:
            yh, ya, lh, la, w = m.pop("low")
            v, e, k = np.r_[yh, ya], np.r_[lh, la], np.r_[w, w]
            m["spread"] = max(1e-6, float((k * ((v - e) ** 2 - e)).sum() / (k * e ** 2).sum()))
            out[name] = m
    return out


def _add(r, side):
    return None if r["y" + side] is None else r["y" + side] + (r["r" + side] or 0)


def calls(g, C, h, a):
    """{call: chance} for things that can happen in a match. side 0 = home, 1 = away, None = both teams together."""
    g, k = np.array(g), np.arange(TOP + 1)
    i, j = k[:, None], k[None, :]
    out = {("nolose", 0, 0): float((g * (i >= j)).sum()), ("nolose", 1, 0): float((g * (i <= j)).sum())}
    for s, x in ((0, i), (1, j)):
        for n in (1, 2):
            out["goals", s, n] = float((g * (x >= n)).sum())
    for n in (1, 2, 3):
        out["goals", None, n] = float((g * (i + j >= n)).sum())
    for name, m in C.items():
        n = np.arange(41)
        p, q = (nbinom.pmf(n, 1 / m["spread"], 1 / (1 + m["spread"] * e)) for e in np.exp(_mean(m, h, a)))
        both = np.convolve(p, q)
        for least in {"corners": (4, 5, 6, 7, 8, 9), "cards": (1, 2, 3, 4), "target": (3, 4, 5, 6, 7, 8)}[name]:
            out[name, None, least] = float(1 - both[:least].sum())
        for least in {"corners": (2, 3, 4, 5), "cards": (1, 2), "target": (1, 2, 3, 4, 5)}[name]:
            out[name, 0, least], out[name, 1, least] = float(1 - p[:least].sum()), float(1 - q[:least].sum())
    return out


SURE = 0.9          # 0.82 until 2 January 2027


def sure(chances):
    """What we show for a match: per kind, the boldest call that is still at least SURE likely. [(call, chance)], results and goals first."""
    best = {}
    for c, v in chances.items():
        if v >= SURE and (c[0] not in best or v < best[c[0]][1]):
            best[c[0]] = (c, v)
    return [best[k] for k in ("nolose", "goals", "corners", "target", "cards") if k in best]


def happened(call, r):
    """Did it? None when that stat was not recorded."""
    kind, side, n = call
    if kind == "nolose":
        return r["hg"] >= r["ag"] if side == 0 else r["ag"] >= r["hg"]
    v = {"goals": (r["hg"], r["ag"]), "corners": (r["ch"], r["ca"]), "cards": (_add(r, "h"), _add(r, "a")), "target": (r["sth"], r["sta"])}[kind]
    return None if None in v else (sum(v) if side is None else v[side]) >= n


def summary(g):
    """Chances of home win / draw / away win, the likeliest score that fits the likeliest result, and the three likeliest scores of all."""
    win, draw = sum(g[i][j] for i in ROOM for j in ROOM if i > j), sum(g[i][i] for i in ROOM)
    res = [win, draw, 1 - win - draw]
    k = res.index(max(res))
    fits = [(g[i][j], i, j) for i in ROOM for j in ROOM if (i > j, i == j, i < j)[k]]
    return {"res": res, "score": max(fits)[1:], "top": [(i, j, v) for v, i, j in sorted(((g[i][j], i, j) for i in ROOM for j in ROOM), reverse=True)[:3]]}
