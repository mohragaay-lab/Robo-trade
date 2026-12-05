"""Mo Green engine v2: indicators, rules and one trading step.

A line-by-line port of the website engine (mogreen/engine.js), so a system
behaves the same in the website's backtest and in this program. The test in
tests/test_parity.py checks that both engines make exactly the same trades.
"""
from __future__ import annotations

import json
import math
from datetime import date

INF = float("inf")


def NUL(n):
    return [None] * n

# ---------------------------------------------------------------- data


def from_rows(rows):
    """rows: {SYM: {date: (close, high, low, volume)}} -> aligned arrays, prices carried over days without trades."""
    symbols = sorted(rows)
    dates = sorted({d for s in symbols for d in rows[s]})
    close, high, low, volume = {}, {}, {}, {}
    has_vol = False
    for s in symbols:
        r = rows[s]
        last = None
        C, H, L, V = [], [], [], []
        for d in dates:
            x = r.get(d)
            if x:
                c = x[0]
                last = c
                C.append(c)
                H.append(max(x[1], c) if x[1] and x[1] > 0 else c)
                L.append(min(x[2], c) if x[2] and x[2] > 0 else c)
                if x[3] is not None:
                    has_vol = True
                    V.append(x[3])
                else:
                    V.append(None)
            else:
                C.append(last)
                H.append(last)
                L.append(last)
                V.append(None if last is None else 0)
        close[s], high[s], low[s], volume[s] = C, H, L, V
    return {"symbols": symbols, "dates": dates, "close": close, "high": high, "low": low, "volume": volume, "hasVol": has_vol}

# ---------------------------------------------------------- indicators


def first(a):
    for i, x in enumerate(a):
        if x is not None:
            return i
    return -1


def seg(arrs, fn):
    n = len(arrs[0])
    f = 0
    for a in arrs:
        x = first(a)
        if x < 0:
            return None
        f = max(f, x)
    out = fn(*[a[f:] for a in arrs])
    if isinstance(out, list):
        return NUL(f) + out
    return {k: NUL(f) + v for k, v in out.items()}


def nn(a, fn):
    f = first(a)
    if f < 0:
        return NUL(len(a))
    return NUL(f) + fn(a[f:])


def sma_(a, n):
    o = NUL(len(a))
    s = 0.0
    for i in range(len(a)):
        s += a[i]
        if i >= n:
            s -= a[i - n]
        if i >= n - 1:
            o[i] = s / n
    return o


def ema_(a, n):
    o = NUL(len(a))
    k = 2 / (n + 1)
    e = None
    s = 0.0
    for i in range(len(a)):
        if i < n - 1:
            s += a[i]
            continue
        if i == n - 1:
            s += a[i]
            e = s / n
        else:
            e = a[i] * k + e * (1 - k)
        o[i] = e
    return o


def rma_(a, n):
    o = NUL(len(a))
    e = None
    s = 0.0
    for i in range(len(a)):
        if i < n - 1:
            s += a[i]
            continue
        if i == n - 1:
            s += a[i]
            e = s / n
        else:
            e = (e * (n - 1) + a[i]) / n
        o[i] = e
    return o


def wma_(a, n):
    o = NUL(len(a))
    w = n * (n + 1) / 2
    for i in range(n - 1, len(a)):
        s = 0.0
        for j in range(n):
            s += a[i - j] * (n - j)
        o[i] = s / w
    return o


def std_(a, n, mid):
    o = NUL(len(a))
    for i in range(n - 1, len(a)):
        v = 0.0
        for j in range(i - n + 1, i + 1):
            v += (a[j] - mid[i]) ** 2
        o[i] = math.sqrt(v / n)
    return o


def hh_(a, n, skip):
    o = NUL(len(a))
    for i in range(n - 1 + skip, len(a)):
        m = -INF
        for j in range(i - skip - n + 1, i - skip + 1):
            if a[j] > m:
                m = a[j]
        o[i] = m
    return o


def ll_(a, n, skip):
    o = NUL(len(a))
    for i in range(n - 1 + skip, len(a)):
        m = INF
        for j in range(i - skip - n + 1, i - skip + 1):
            if a[j] < m:
                m = a[j]
        o[i] = m
    return o


def rsi_(c, n):
    o = NUL(len(c))
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up
            l += dn
            if i == n:
                g /= n
                l /= n
                o[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
            o[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
    return o


def tr_(h, l, c):
    return [h[0] - l[0] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(len(c))]


def adx_(h, l, c, n):
    N = len(c)
    pdm, mdm = [0.0], [0.0]
    for i in range(1, N):
        u, d = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(u if u > d and u > 0 else 0)
        mdm.append(d if d > u and d > 0 else 0)
    tr = tr_(h, l, c)
    a, p, m = rma_(tr[1:], n), rma_(pdm[1:], n), rma_(mdm[1:], n)
    pdi, mdi, dx = NUL(N), NUL(N), NUL(N)
    for i in range(1, N):
        t = a[i - 1]
        if t is None:
            continue
        pdi[i] = 100 * p[i - 1] / t if t > 0 else 0
        mdi[i] = 100 * m[i - 1] / t if t > 0 else 0
        s = pdi[i] + mdi[i]
        dx[i] = 100 * abs(pdi[i] - mdi[i]) / s if s > 0 else 0
    return {"adx": nn(dx, lambda x: rma_(x, n)), "pdi": pdi, "mdi": mdi}


def psar_(h, l, step, mx):
    N = len(h)
    o = NUL(N)
    if N < 2:
        return o
    up = h[1] >= h[0]
    sar = l[0] if up else h[0]
    ep = h[1] if up else l[1]
    af = step
    o[1] = sar
    for i in range(2, N):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, l[i - 1], l[i - 2])
            if l[i] < sar:
                up, sar, ep, af = False, ep, l[i], step
            elif h[i] > ep:
                ep = h[i]
                af = min(af + step, mx)
        else:
            sar = max(sar, h[i - 1], h[i - 2])
            if h[i] > sar:
                up, sar, ep, af = True, ep, h[i], step
            elif l[i] < ep:
                ep = l[i]
                af = min(af + step, mx)
        o[i] = sar
    return o


def supertrend_(h, l, c, n, k):
    N = len(c)
    atr = rma_(tr_(h, l, c), n)
    line, dr = NUL(N), NUL(N)
    fu = fl = None
    d = 1
    for i in range(N):
        if atr[i] is None:
            continue
        m = (h[i] + l[i]) / 2
        bu, bl = m + k * atr[i], m - k * atr[i]
        if fu is None:
            fu, fl = bu, bl
        else:
            fu = bu if (bu < fu or c[i - 1] > fu) else fu
            fl = bl if (bl > fl or c[i - 1] < fl) else fl
        if d == 1 and c[i] < fl:
            d = -1
        elif d == -1 and c[i] > fu:
            d = 1
        line[i] = fl if d == 1 else fu
        dr[i] = d
    return {"line": line, "dir": dr}


def aroon_(h, l, n):
    N = len(h)
    up, dn, osc = NUL(N), NUL(N), NUL(N)
    for i in range(n, N):
        hi = lo = i
        for j in range(i - n, i + 1):
            if h[j] >= h[hi]:
                hi = j
            if l[j] <= l[lo]:
                lo = j
        up[i] = 100 * (n - (i - hi)) / n
        dn[i] = 100 * (n - (i - lo)) / n
        osc[i] = up[i] - dn[i]
    return {"up": up, "down": dn, "osc": osc}


def shift(a, k):
    return NUL(min(k, len(a))) + a[:max(0, len(a) - k)]


def ichimoku_(h, l, t, k, b):
    def mid(n):
        H, L = hh_(h, n, 0), ll_(l, n, 0)
        return [None if x is None else (x + L[i]) / 2 for i, x in enumerate(H)]
    ten, kij, sb = mid(t), mid(k), mid(b)
    sa = [None if x is None or kij[i] is None else (x + kij[i]) / 2 for i, x in enumerate(ten)]
    spanA, spanB = shift(sa, k), shift(sb, k)
    top = [None if x is None or spanB[i] is None else max(x, spanB[i]) for i, x in enumerate(spanA)]
    bot = [None if x is None or spanB[i] is None else min(x, spanB[i]) for i, x in enumerate(spanA)]
    return {"tenkan": ten, "kijun": kij, "spanA": spanA, "spanB": spanB, "cloudTop": top, "cloudBottom": bot}


def _macd(c, p):
    f, s = ema_(c, p["fast"]), ema_(c, p["slow"])
    line = [f[i] - s[i] if f[i] is not None and s[i] is not None else None for i in range(len(c))]
    signal = nn(line, lambda x: ema_(x, p["signal"]))
    hist = [x - signal[i] if x is not None and signal[i] is not None else None for i, x in enumerate(line)]
    return {"line": line, "signal": signal, "hist": hist}


def _stoch(h, l, c, p):
    H, L = hh_(h, p["n"], 0), ll_(l, p["n"], 0)
    raw = [None if H[i] is None else (50 if H[i] == L[i] else 100 * (x - L[i]) / (H[i] - L[i])) for i, x in enumerate(c)]
    k = nn(raw, lambda x: sma_(x, p["smooth"]))
    return {"k": k, "d": nn(k, lambda x: sma_(x, p["d"]))}


def _cci(h, l, c, p):
    n = p["n"]
    tp = [(h[i] + l[i] + x) / 3 for i, x in enumerate(c)]
    m = sma_(tp, n)
    o = []
    for i, x in enumerate(tp):
        if m[i] is None:
            o.append(None)
            continue
        d = 0.0
        for j in range(i - n + 1, i + 1):
            d += abs(tp[j] - m[i])
        d /= n
        o.append(0 if d == 0 else (x - m[i]) / (0.015 * d))
    return o


def _willr(h, l, c, p):
    H, L = hh_(h, p["n"], 0), ll_(l, p["n"], 0)
    return [None if H[i] is None else (-50 if H[i] == L[i] else -100 * (H[i] - x) / (H[i] - L[i])) for i, x in enumerate(c)]


def _bb(c, p):
    m = sma_(c, p["n"])
    sd = std_(c, p["n"], m)
    u = [None if x is None else x + p["k"] * sd[i] for i, x in enumerate(m)]
    lo = [None if x is None else x - p["k"] * sd[i] for i, x in enumerate(m)]
    width = [None if x is None or x == 0 else (u[i] - lo[i]) / x * 100 for i, x in enumerate(m)]
    pctb = [None if u[i] is None else (0.5 if u[i] == lo[i] else (x - lo[i]) / (u[i] - lo[i])) for i, x in enumerate(c)]
    return {"upper": u, "middle": m, "lower": lo, "width": width, "pctb": pctb}


def _keltner(h, l, c, p):
    m, a = ema_(c, p["n"]), rma_(tr_(h, l, c), p["n"])
    return {"upper": [None if x is None or a[i] is None else x + p["k"] * a[i] for i, x in enumerate(m)], "middle": m,
            "lower": [None if x is None or a[i] is None else x - p["k"] * a[i] for i, x in enumerate(m)]}


def _donchian(h, l, p):
    u, lo = hh_(h, p["n"], 1), ll_(l, p["n"], 1)
    return {"upper": u, "lower": lo, "middle": [None if x is None else (x + lo[i]) / 2 for i, x in enumerate(u)]}


def _obv(c, v):
    o = 0.0
    out = []
    for i, x in enumerate(c):
        if i > 0:
            o += v[i] if x > c[i - 1] else (-v[i] if x < c[i - 1] else 0)
        out.append(o)
    return out


def _mfi(h, l, c, v, p):
    n = p["n"]
    tp = [(h[i] + l[i] + x) / 3 for i, x in enumerate(c)]
    o = NUL(len(c))
    for i in range(n, len(c)):
        pos = neg = 0.0
        for j in range(i - n + 1, i + 1):
            f = tp[j] * v[j]
            if tp[j] > tp[j - 1]:
                pos += f
            elif tp[j] < tp[j - 1]:
                neg += f
        o[i] = 100 if neg == 0 else 100 - 100 / (1 + pos / neg)
    return o


def _vwap(h, l, c, v, p):
    n = p["n"]
    o = NUL(len(c))
    for i in range(n - 1, len(c)):
        a = b = 0.0
        for j in range(i - n + 1, i + 1):
            a += (h[j] + l[j] + c[j]) / 3 * v[j]
            b += v[j]
        o[i] = a / b if b > 0 else None
    return o


def _distma(c, p):
    m = ema_(c, p["n"]) if p["ma"] == "ema" else sma_(c, p["n"])
    return [None if m[i] is None else (x / m[i] - 1) * 100 for i, x in enumerate(c)]


IND = {
    "price": {"p": {}, "f": lambda S, p: S["c"]},
    "high": {"p": {}, "f": lambda S, p: S["h"]},
    "low": {"p": {}, "f": lambda S, p: S["l"]},
    "volume": {"p": {}, "f": lambda S, p: S["v"]},
    "value": {"p": {}, "f": lambda S, p: [None if x is None or S["v"][i] is None else x * S["v"][i] for i, x in enumerate(S["c"])]},
    "sma": {"p": {"n": 50}, "f": lambda S, p: seg([S["c"]], lambda c: sma_(c, p["n"]))},
    "ema": {"p": {"n": 21}, "f": lambda S, p: seg([S["c"]], lambda c: ema_(c, p["n"]))},
    "wma": {"p": {"n": 20}, "f": lambda S, p: seg([S["c"]], lambda c: wma_(c, p["n"]))},
    "rsi": {"p": {"n": 14}, "f": lambda S, p: seg([S["c"]], lambda c: rsi_(c, p["n"]))},
    "macd": {"p": {"fast": 12, "slow": 26, "signal": 9}, "outs": ["line", "signal", "hist"], "f": lambda S, p: seg([S["c"]], lambda c: _macd(c, p))},
    "stoch": {"p": {"n": 14, "d": 3, "smooth": 3}, "outs": ["k", "d"], "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: _stoch(h, l, c, p))},
    "cci": {"p": {"n": 20}, "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: _cci(h, l, c, p))},
    "willr": {"p": {"n": 14}, "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: _willr(h, l, c, p))},
    "roc": {"p": {"n": 63}, "f": lambda S, p: seg([S["c"]], lambda c: [None if i < p["n"] else (x / c[i - p["n"]] - 1) * 100 for i, x in enumerate(c)])},
    "bb": {"p": {"n": 20, "k": 2}, "outs": ["upper", "middle", "lower", "width", "pctb"], "f": lambda S, p: seg([S["c"]], lambda c: _bb(c, p))},
    "atr": {"p": {"n": 14}, "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: rma_(tr_(h, l, c), p["n"]))},
    "atrp": {"p": {"n": 14}, "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: [None if x is None else x / c[i] * 100 for i, x in enumerate(rma_(tr_(h, l, c), p["n"]))])},
    "keltner": {"p": {"n": 20, "k": 2}, "outs": ["upper", "middle", "lower"], "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: _keltner(h, l, c, p))},
    "donchian": {"p": {"n": 20}, "outs": ["upper", "lower", "middle"], "f": lambda S, p: seg([S["h"], S["l"]], lambda h, l: _donchian(h, l, p))},
    "highest": {"p": {"n": 252}, "f": lambda S, p: seg([S["c"]], lambda c: hh_(c, p["n"], 1))},
    "lowest": {"p": {"n": 252}, "f": lambda S, p: seg([S["c"]], lambda c: ll_(c, p["n"], 1))},
    "adx": {"p": {"n": 14}, "outs": ["adx", "pdi", "mdi"], "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: adx_(h, l, c, p["n"]))},
    "psar": {"p": {"step": 0.02, "max": 0.2}, "f": lambda S, p: seg([S["h"], S["l"]], lambda h, l: psar_(h, l, p["step"], p["max"]))},
    "supertrend": {"p": {"n": 10, "k": 3}, "outs": ["line", "dir"], "f": lambda S, p: seg([S["h"], S["l"], S["c"]], lambda h, l, c: supertrend_(h, l, c, p["n"], p["k"]))},
    "aroon": {"p": {"n": 25}, "outs": ["up", "down", "osc"], "f": lambda S, p: seg([S["h"], S["l"]], lambda h, l: aroon_(h, l, p["n"]))},
    "ichimoku": {"p": {"tenkan": 9, "kijun": 26, "senkou": 52}, "outs": ["tenkan", "kijun", "spanA", "spanB", "cloudTop", "cloudBottom"],
                 "f": lambda S, p: seg([S["h"], S["l"]], lambda h, l: ichimoku_(h, l, p["tenkan"], p["kijun"], p["senkou"]))},
    "obv": {"p": {}, "f": lambda S, p: seg([S["c"], S["v"]], _obv)},
    "mfi": {"p": {"n": 14}, "f": lambda S, p: seg([S["h"], S["l"], S["c"], S["v"]], lambda h, l, c, v: _mfi(h, l, c, v, p))},
    "vwap": {"p": {"n": 20}, "f": lambda S, p: seg([S["h"], S["l"], S["c"], S["v"]], lambda h, l, c, v: _vwap(h, l, c, v, p))},
    "volavg": {"p": {"n": 20}, "f": lambda S, p: seg([S["v"]], lambda v: sma_(v, p["n"]))},
    "valavg": {"p": {"n": 20}, "f": lambda S, p: seg([S["c"], S["v"]], lambda c, v: sma_([x * v[i] for i, x in enumerate(c)], p["n"]))},
    "distma": {"p": {"n": 50, "ma": "sma"}, "f": lambda S, p: seg([S["c"]], lambda c: _distma(c, p))},
    "breadth": {"p": {"n": 50}, "market": True},
    "held_days": {"p": {}, "pos": True},
    "pnl": {"p": {}, "pos": True},
}


def market_index(data, syms):
    D = data["dates"]
    o = NUL(len(D))
    v = 100.0
    o[0] = 100.0
    for i in range(1, len(D)):
        s = 0.0
        c = 0
        for k in syms:
            a, b = data["close"][k][i - 1], data["close"][k][i]
            if a and b and a > 0 and b > 0:
                s += b / a - 1
                c += 1
        v *= 1 + (s / c if c else 0)
        o[i] = v
    return o

# ------------------------------------------------------- system format

FLOATP = ("k", "step", "max")
LIQ = {"minValue": 5e6, "minDays": 18, "maxOrderPct": 2}


def _num(x, d=0.0):
    try:
        v = float(x)
        return v if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


def normalize(sys):
    s = json.loads(json.dumps(sys or {}))
    s["universe"] = s.get("universe") or {"mode": "all"}
    s["check"] = s.get("check") if s.get("check") in ("daily", "weekly", "monthly") else "weekly"
    s["maxPositions"] = max(1, min(30, int(math.floor(_num(s.get("maxPositions"), 5) + 0.5)) or 5))
    s["cashReserve"] = max(0, min(90, _num(s.get("cashReserve"))))
    for k in ("stopLoss", "takeProfit", "trailingStop", "maxHoldDays"):
        s[k] = max(0, _num(s.get(k)))
    L = s.get("liquidity") or {}
    s["liquidity"] = {"minValue": max(LIQ["minValue"], _num(L.get("minValue"))),
                      "minDays": max(LIQ["minDays"], min(20, _num(L.get("minDays")))),
                      "maxOrderPct": min(LIQ["maxOrderPct"], _num(L.get("maxOrderPct")) or LIQ["maxOrderPct"])}
    s["fee"] = 0.2 if s.get("fee") is None else max(0, _num(s.get("fee")))
    s["topUp"] = s.get("topUp") is not False
    return s


def _js_round(x):
    return int(math.floor(x + 0.5))


class Ctx:
    def __init__(self, data, syms):
        self.data = data
        self.cache = {}
        self.syms = syms
        self.mkt = None

    def stock(self, s):
        d = self.data
        return {"c": d["close"][s], "h": d["high"][s], "l": d["low"][s], "v": d["volume"][s]}

    def market(self):
        if self.mkt is None:
            m = market_index(self.data, self.syms)
            self.mkt = {"c": m, "h": m, "l": m, "v": [None] * len(m)}
        return self.mkt

    def series(self, o, s):
        d = IND[o["ind"]]
        p = {}
        for k, dv in d["p"].items():
            v = o.get(k)
            if v is None:
                p[k] = dv
            elif isinstance(dv, (int, float)):
                p[k] = float(v) if k in FLOATP else max(1, _js_round(float(v)))
            else:
                p[k] = v
        of = "@mkt" if (o.get("of") == "market" or d.get("market")) else s
        key = (of, o["ind"], json.dumps(p, sort_keys=True))
        if key not in self.cache:
            n = len(self.data["dates"])
            if o["ind"] == "breadth":
                cnt, tot = [0] * n, [0] * n
                for x in self.syms:
                    c = self.data["close"][x]
                    m = seg([c], lambda a: sma_(a, int(p["n"]))) or NUL(n)
                    for i in range(n):
                        if m[i] is not None:
                            tot[i] += 1
                            if c[i] > m[i]:
                                cnt[i] += 1
                r = [100 * x / tot[i] if tot[i] else None for i, x in enumerate(cnt)]
            else:
                S = self.market() if of == "@mkt" else self.stock(s)
                r = d["f"](S, p) or NUL(n)
            self.cache[key] = r
        r = self.cache[key]
        if isinstance(r, list):
            return r
        return r[o.get("out") or d["outs"][0]]

    def val(self, o, s, i, pos):
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            return float(o)
        if IND[o["ind"]].get("pos"):
            if pos is None:
                return None
            if o["ind"] == "pnl":
                x = self.data["close"][s][i]
                return None if x is None else (x / pos.entry - 1) * 100
            try:
                j = self.data["dates"].index(pos.date)
            except ValueError:
                return None
            return i - j
        a = self.series(o, s)
        return None if i < 0 else a[i]

    def cmp(self, c, s, i, prev, pos):
        a, b = self.val(c["a"], s, i, pos), self.val(c["b"], s, i, pos)
        if a is None or b is None:
            return False
        op = c["op"]
        if op == ">":
            return a > b
        if op == "<":
            return a < b
        if op == ">=":
            return a >= b
        if op == "<=":
            return a <= b
        if prev < 0:
            return False
        a0, b0 = self.val(c["a"], s, prev, pos), self.val(c["b"], s, prev, pos)
        if a0 is None or b0 is None:
            return False
        return (a > b and a0 <= b0) if op == "crosses_above" else (a < b and a0 >= b0)

    def test(self, c, s, i, prev, pos):
        if c.get("all"):
            return all(self.test(x, s, i, prev, pos) for x in c["all"])
        if c.get("any"):
            return any(self.test(x, s, i, prev, pos) for x in c["any"])
        if c.get("not"):
            return not self.test(c["not"], s, i, prev, pos)
        n = max(1, _js_round(_num(c.get("for"), 1) or 1))
        if n == 1 or c["op"].startswith("crosses"):
            return self.cmp(c, s, i, prev, pos)
        for j in range(i - n + 1, i + 1):
            if j < 0 or not self.cmp(c, s, j, j - 1, pos):
                return False
        return True

# ------------------------------------------------------- the trading step


class Pos:
    def __init__(self, qty, entry, cost, last, peak, date):
        self.qty, self.entry, self.cost, self.last, self.peak, self.date = qty, entry, cost, last, peak, date


class Book:
    def __init__(self, cash=0.0):
        self.cash = float(cash)
        self.pos = {}
        self.fees = 0.0
        self.trades = []


def is_check_day(freq, prev_date, today):
    if prev_date is None or freq == "daily":
        return True
    if freq == "monthly":
        return prev_date[:7] != today[:7]
    da, db = date.fromisoformat(prev_date), date.fromisoformat(today)
    js_day = lambda d: (d.weekday() + 1) % 7  # JavaScript getUTCDay: Sunday=0
    return js_day(db) < js_day(da) or (db - da).days > 6


class Stepper:
    def __init__(self, sys, data):
        self.s = normalize(sys)
        self.data = data
        allsyms = data["symbols"]
        u = self.s["universe"]
        self.syms = [x for x in (u.get("symbols") or []) if x in allsyms] if u.get("mode") == "list" else list(allsyms)
        self.ctx = Ctx(data, self.syms)
        self.fee = self.s["fee"] / 100

    def px(self, s, i):
        return self.data["close"][s][i]

    def value(self, b, i):
        v = b.cash
        for s, p in b.pos.items():
            x = self.px(s, i)
            v += p.qty * (x if x is not None else p.last)
        return v

    def liquid(self, s, i):
        L = self.s["liquidity"]
        c, v = self.data["close"][s], self.data["volume"][s]
        if not self.data.get("hasVol"):
            return True, INF
        if i < 19:
            return False, 0
        val = 0.0
        days = 0
        for j in range(i - 19, i + 1):
            q = v[j]
            if q is None or c[j] is None:
                return False, 0
            if q > 0:
                days += 1
            val += c[j] * q
        val /= 20
        return (val >= L["minValue"] and days >= L["minDays"]), val * L["maxOrderPct"] / 100

    def buy(self, b, s, i, amt, why):
        p = self.px(s, i)
        if not (p and p > 0) or amt < 1:
            return
        qty = amt / (1 + self.fee) / p
        b.cash -= amt
        b.fees += amt - amt / (1 + self.fee)
        had = s in b.pos
        if had:
            P = b.pos[s]
            P.qty += qty
            P.cost += amt
            P.entry = P.cost / P.qty
        else:
            b.pos[s] = Pos(qty, p * (1 + self.fee), amt, p, p, self.data["dates"][i])
        b.trades.append({"date": self.data["dates"][i], "sym": s, "side": "Add" if had else "Buy", "price": p, "value": amt, "why": why})

    def sell(self, b, s, i, why):
        P = b.pos[s]
        x = self.px(s, i)
        p = x if x is not None else P.last
        gross = P.qty * p
        net = gross * (1 - self.fee)
        b.cash += net
        b.fees += gross * self.fee
        b.trades.append({"date": self.data["dates"][i], "sym": s, "side": "Sell", "price": p, "value": net, "why": why, "ret": net / P.cost - 1})
        del b.pos[s]

    def update_marks(self, b, i):
        for s, P in b.pos.items():
            x = self.px(s, i)
            if x is not None:
                P.last = x
                P.peak = max(P.peak or 0, x)

    def stops(self, b, i):
        S = self.s
        for s in list(b.pos.keys()):
            p = self.px(s, i)
            if p is None:
                continue
            P = b.pos[s]
            r = p / P.entry - 1
            if S["stopLoss"] and r <= -S["stopLoss"] / 100:
                self.sell(b, s, i, "Stop loss")
            elif S["takeProfit"] and r >= S["takeProfit"] / 100:
                self.sell(b, s, i, "Take profit")
            elif S["trailingStop"] and p <= P.peak * (1 - S["trailingStop"] / 100):
                self.sell(b, s, i, "Trailing stop")
            elif S["maxHoldDays"]:
                try:
                    j = self.data["dates"].index(P.date)
                except ValueError:
                    j = -1
                if j >= 0 and i - j >= S["maxHoldDays"]:
                    self.sell(b, s, i, "Time limit")

    def check(self, b, i, prev):
        S, ctx = self.s, self.ctx
        if S.get("exit"):
            for s in list(b.pos.keys()):
                if ctx.test(S["exit"], s, i, prev, b.pos[s]):
                    self.sell(b, s, i, "Sell rule")
        if S.get("marketExit") and ctx.test(S["marketExit"], None, i, prev, None):
            for s in list(b.pos.keys()):
                self.sell(b, s, i, "Market exit")
            return
        passing = [s for s in self.syms if (self.px(s, i) or 0) > 0 and ctx.test(S["entry"], s, i, prev, None)]
        rank = S.get("rank") or {}
        rk = rank.get("by") or {"ind": "roc", "n": 63}
        dr = 1 if rank.get("dir") == "asc" else -1
        scored = [(s, ctx.val(rk, s, i, None)) for s in passing if s not in b.pos]
        # nulls last, then by value (desc unless asc), then by code
        scored.sort(key=lambda x: (x[1] is None, 0 if x[1] is None else dr * x[1], x[0]))
        fresh = [x[0] for x in scored]
        inv = 1 - S["cashReserve"] / 100
        v_now = self.value(b, i)
        target = v_now * inv / S["maxPositions"]
        spend = lambda: b.cash - v_now * (1 - inv)
        slots = S["maxPositions"] - len(b.pos)
        for s in fresh:
            if slots <= 0 or spend() < 1:
                break
            ok, cap = self.liquid(s, i)
            if not ok:
                continue
            self.buy(b, s, i, min(target, spend(), cap), "Buy rule")
            slots -= 1
        if S["topUp"]:
            for s in [s for s in passing if s in b.pos]:
                ok, cap = self.liquid(s, i)
                if not ok:
                    continue
                need = target - b.pos[s].qty * self.px(s, i)
                if need >= max(1, target * 0.05) and spend() >= 1:
                    self.buy(b, s, i, min(need, spend(), cap), "Top up")


def backtest(sys, data, start_idx, end_idx=None, initial=10000.0, monthly=0.0):
    D = data["dates"]
    end = min(len(D) - 1, end_idx if end_idx is not None else len(D) - 1)
    run = Stepper(sys, data)
    if not run.syms:
        raise ValueError("No stocks to trade in this system.")
    b = Book(initial)
    contributed = float(initial)
    prev_check = -1
    series = []
    for i in range(start_idx, end + 1):
        run.update_marks(b, i)
        if i > start_idx and D[i][:7] != D[i - 1][:7] and monthly > 0:
            b.cash += monthly
            contributed += monthly
        run.stops(b, i)
        if i == start_idx or is_check_day(run.s["check"], D[i - 1], D[i]):
            prev = i - 1 if run.s["check"] == "daily" else prev_check
            run.check(b, i, prev)
            prev_check = i
        series.append({"d": D[i], "v": run.value(b, i), "c": contributed})
    return b, series
