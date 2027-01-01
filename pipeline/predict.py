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
from scipy.stats import poisson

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


def scoreline(R, h, a):
    """The chance of every score, as a grid [home goals][away goals]."""
    e = _mean(R["goals"], h, a)
    if R["shots"]:
        e = (1 - SHOT_SHARE) * e + SHOT_SHARE * (_mean(R["shots"], h, a) + R["worth"])
    x, y = np.exp(e)
    k = np.arange(TOP + 1)
    g = np.outer(poisson.pmf(k, x), poisson.pmf(k, y)) * _tau(k[:, None], k[None, :], x, y, R["rho"])
    return (g / g.sum()).tolist()


def summary(g):
    """Chances of home win / draw / away win, the likeliest score that fits the likeliest result, and the three likeliest scores of all."""
    win, draw = sum(g[i][j] for i in ROOM for j in ROOM if i > j), sum(g[i][i] for i in ROOM)
    res = [win, draw, 1 - win - draw]
    k = res.index(max(res))
    fits = [(g[i][j], i, j) for i in ROOM for j in ROOM if (i > j, i == j, i < j)[k]]
    return {"res": res, "score": max(fits)[1:], "top": [(i, j, v) for v, i, j in sorted(((g[i][j], i, j) for i in ROOM for j in ROOM), reverse=True)[:3]]}
