"""The robo rules engine: indicators, robo settings -> rules, and one trading step.

This is a line-by-line port of the Trading Lab website engine (JavaScript), so a
robo behaves the same in the website's backtest and in this program. The test
in tests/test_parity.py checks that both engines make exactly the same trades.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

# ---------------------------------------------------------------- indicators

def sma(a, n):
    o = [None] * len(a)
    s = 0.0
    c = 0
    for i, x in enumerate(a):
        if x is None:
            s = 0.0
            c = 0
            continue
        s += x
        c += 1
        if c > n:
            s -= a[i - n]
            c = n
        if c == n:
            o[i] = s / n
    return o


def ema(a, n):
    o = [None] * len(a)
    k = 2 / (n + 1)
    e = None
    c = 0
    s = 0.0
    for i, x in enumerate(a):
        if x is None:
            continue
        if e is None:
            s += x
            c += 1
            if c == n:
                e = s / n
                o[i] = e
        else:
            e = x * k + e * (1 - k)
            o[i] = e
    return o


def rsi(a, n):
    o = [None] * len(a)
    g = l = 0.0
    c = 0
    prev = None
    for i, x in enumerate(a):
        if x is None:
            continue
        if prev is not None:
            d = x - prev
            up = max(d, 0)
            dn = max(-d, 0)
            if c < n:
                g += up
                l += dn
                c += 1
                if c == n:
                    g /= n
                    l /= n
                    o[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
            else:
                g = (g * (n - 1) + up) / n
                l = (l * (n - 1) + dn) / n
                o[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
        prev = x
    return o


def macd(a):
    f = ema(a, 12)
    s = ema(a, 26)
    m = [f[i] - s[i] if f[i] is not None and s[i] is not None else None for i in range(len(a))]
    sig = [None] * len(a)
    first = next((i for i, v in enumerate(m) if v is not None), -1)
    if first >= 0:
        e = ema(m[first:], 9)
        for j, v in enumerate(e):
            sig[first + j] = v
    return m, sig


def boll(a, n, k):
    mid = sma(a, n)
    up, lo = [], []
    for i in range(len(a)):
        if mid[i] is None:
            up.append(None)
            lo.append(None)
            continue
        v = 0.0
        for j in range(i - n + 1, i + 1):
            v += (a[j] - mid[i]) ** 2
        sd = math.sqrt(v / n)
        up.append(mid[i] + k * sd)
        lo.append(mid[i] - k * sd)
    return up, lo


def ma_of(kind, a, n):
    return ema(a, n) if kind == "EMA" else sma(a, n)


def market_index(data):
    dates = data["dates"]
    o = [None] * len(dates)
    v = 100.0
    o[0] = 100.0
    for i in range(1, len(dates)):
        s = 0.0
        c = 0
        for k in data["symbols"]:
            a = data["close"][k][i - 1]
            b = data["close"][k][i]
            if a and b and a > 0 and b > 0:
                s += b / a - 1
                c += 1
        v *= 1 + (s / c if c else 0)
        o[i] = v
    return o


def vol_of(data, s, end_idx=None):
    a = data["close"][s]
    e = min(len(a) - 1, end_idx if end_idx is not None else len(a) - 1)
    r = []
    for i in range(max(1, e - 250), e + 1):
        if a[i] and a[i - 1] and a[i] > 0 and a[i - 1] > 0:
            r.append(math.log(a[i] / a[i - 1]))
    if len(r) < 20:
        return None
    m = sum(r) / len(r)
    return math.sqrt(sum((y - m) ** 2 for y in r) / len(r) * 250)

# ------------------------------------------------------------ rule testing


class Ctx:
    """Caches indicators per stock and tests one rule on one day."""

    def __init__(self, data):
        self.data = data
        self.cache = {}

    def _get(self, key, fn):
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]

    @staticmethod
    def _rel(A, B, i, prev, op):
        a, b = A[i], B[i]
        if a is None or b is None:
            return False
        if op == "above":
            return a > b
        if op == "below":
            return a < b
        if prev < 0 or A[prev] is None or B[prev] is None:
            return False
        if op == "xup":
            return a > b and A[prev] <= B[prev]
        if op == "xdown":
            return a < b and A[prev] >= B[prev]
        return False

    def test(self, c, sym, i, prev):
        px = self.data["close"][sym]
        t = c["t"]
        if t == "price_ma":
            ma = self._get(f"{sym}|{c['ma']}{c['n']}", lambda: ma_of(c["ma"], px, int(c["n"])))
            return self._rel(px, ma, i, prev, c["op"])
        if t == "ma_ma":
            A = self._get(f"{sym}|{c['ma']}{c['a']}", lambda: ma_of(c["ma"], px, int(c["a"])))
            B = self._get(f"{sym}|{c['ma']}{c['b']}", lambda: ma_of(c["ma"], px, int(c["b"])))
            return self._rel(A, B, i, prev, c["op"])
        if t == "rsi":
            r = self._get(f"{sym}|rsi{c['n']}", lambda: rsi(px, int(c["n"])))[i]
            return r is not None and (r < float(c["v"]) if c["op"] == "lt" else r > float(c["v"]))
        if t == "macd":
            m, s = self._get(f"{sym}|macd", lambda: macd(px))
            return self._rel(m, s, i, prev, c["op"])
        if t == "mom":
            n = int(c["n"])
            if i < n or px[i] is None or px[i - n] is None:
                return False
            r = (px[i] / px[i - n] - 1) * 100
            return r > float(c["v"]) if c["op"] == "gt" else r < float(c["v"])
        if t == "boll":
            up, lo = self._get(f"{sym}|bb{c['n']}_{c['k']}", lambda: boll(px, int(c["n"]), float(c["k"])))
            if px[i] is None:
                return False
            if c["op"] == "below_lower":
                return lo[i] is not None and px[i] < lo[i]
            return up[i] is not None and px[i] > up[i]
        return False

# ------------------------------------------------- robo settings -> rules


def entry_conds(r):
    b = r["buy"]
    return {
        "trend": [{"t": "price_ma", "ma": "EMA", "n": b["n"], "op": "above"}],
        "cross": [{"t": "ma_ma", "ma": "EMA", "a": b["a"], "b": b["b"], "op": "above"}],
        "momentum": [{"t": "mom", "n": 63, "op": "gt", "v": b["v"]}],
        "dip": [{"t": "price_ma", "ma": "SMA", "n": 200, "op": "above"}, {"t": "rsi", "n": 14, "op": "lt", "v": 35}],
        "bounce": [{"t": "boll", "n": 20, "k": 2, "op": "below_lower"}],
    }.get(b["k"], [])


def exit_conds(r):
    b = r["buy"]
    return {
        "trend": [{"t": "price_ma", "ma": "EMA", "n": b["n"], "op": "below"}],
        "cross": [{"t": "ma_ma", "ma": "EMA", "a": b["a"], "b": b["b"], "op": "below"}],
        "momentum": [{"t": "mom", "n": 63, "op": "lt", "v": 0}],
        "dip": [{"t": "rsi", "n": 14, "op": "gt", "v": 60}],
        "bounce": [{"t": "rsi", "n": 14, "op": "gt", "v": 60}],
    }.get(b["k"], [])


def universe(r, data, idx):
    allsyms = data["symbols"]
    u = r["universe"]
    if u["mode"] == "pick":
        p = [s for s in u.get("picks", []) if s in allsyms]
        return p or allsyms
    if u["mode"] in ("calm", "lively"):
        v = [(s, vol_of(data, s, idx)) for s in allsyms]
        v = sorted([x for x in v if x[1] is not None], key=lambda x: x[1])
        if len(v) < 4:
            return allsyms
        h = math.ceil(len(v) / 2)
        part = v[:h] if u["mode"] == "calm" else v[-h:]
        return [x[0] for x in part]
    return allsyms


def to_rules(r, data, idx):
    ex = []
    if "trendbreak" in r["sells"]:
        ex += exit_conds(r)
    if "overbought" in r["sells"]:
        ex.append({"t": "rsi", "n": 14, "op": "gt", "v": 75})
    return {
        "freq": r["vision"]["freq"],
        "maxPos": r["vision"]["maxPos"],
        "fee": 0.2,
        "topUp": True,
        "invest": 1 - (r["limits"].get("cash") or 0) / 100,
        "stopLoss": r["limits"].get("stop") or 0,
        "takeProfit": r["sellPar"]["profit"] if "profit" in r["sells"] else 0,
        "trail": r["sellPar"]["trail"] if "trail" in r["sells"] else 0,
        "entry": entry_conds(r),
        "exit": ex,
        "avoid": [{"t": "rsi", "n": 14, "op": "gt", "v": 70}] if r["wait"].get("hot") else [],
        "market": None if r["wait"]["market"] == "none" else {"n": 200, "mode": r["wait"]["market"]},
        "symbols": universe(r, data, idx),
    }

# ------------------------------------------------------- the trading step


@dataclass
class Pos:
    qty: float
    entry: float
    cost: float
    last: float
    peak: float
    date: str


@dataclass
class Book:
    cash: float
    pos: dict = field(default_factory=dict)
    fees: float = 0.0
    trades: list = field(default_factory=list)


def is_check_day(freq, prev_date: str | None, today: str) -> bool:
    """Same rule as the website: daily always; weekly when a new Sunday-based week starts; monthly on a new month."""
    if prev_date is None or freq == "daily":
        return True
    if freq == "monthly":
        return prev_date[:7] != today[:7]
    da, db = date.fromisoformat(prev_date), date.fromisoformat(today)
    js_day = lambda d: (d.weekday() + 1) % 7  # JavaScript getUTCDay: Sunday=0
    return js_day(db) < js_day(da) or (db - da).days > 6


class Stepper:
    """Runs the robo's rules for one day. Used by the backtest and by live trading."""

    def __init__(self, st, data):
        self.st = st
        self.data = data
        self.ctx = Ctx(data)
        self.fee = (st.get("fee") or 0) / 100
        self.max_pos = max(1, int(st.get("maxPos") or 1))
        self.sl = (st.get("stopLoss") or 0) / 100
        self.tp = (st.get("takeProfit") or 0) / 100
        self.trail = (st.get("trail") or 0) / 100
        self.syms = [s for s in st.get("symbols", []) if s in data["close"]]
        self.mkt = st.get("market")
        self.mi = market_index(data) if self.mkt else None
        self.mma = sma(self.mi, int(self.mkt.get("n") or 200)) if self.mkt else None

    def px(self, s, i):
        return self.data["close"][s][i]

    def value(self, book, i):
        v = book.cash
        for s, p in book.pos.items():
            x = self.px(s, i)
            v += p.qty * (x if x is not None else p.last)
        return v

    def buy(self, book, s, i, amt, why):
        p = self.px(s, i)
        if not (p and p > 0) or amt < 1:
            return
        fee = self.fee
        qty = amt / (1 + fee) / p
        book.cash -= amt
        book.fees += amt - amt / (1 + fee)
        if s in book.pos:
            q = book.pos[s].qty + qty
            book.pos[s].cost += amt
            book.pos[s].qty = q
            book.pos[s].entry = book.pos[s].cost / q
        else:
            book.pos[s] = Pos(qty=qty, entry=p * (1 + fee), cost=amt, last=p, peak=p, date=self.data["dates"][i])
        side = "Add" if book.pos[s].cost > amt else "Buy"
        book.trades.append({"date": self.data["dates"][i], "sym": s, "side": side, "price": p, "value": amt, "why": why})

    def sell(self, book, s, i, why):
        x = self.px(s, i)
        p = x if x is not None else book.pos[s].last
        gross = book.pos[s].qty * p
        net = gross * (1 - self.fee)
        book.cash += net
        book.fees += gross * self.fee
        book.trades.append({"date": self.data["dates"][i], "sym": s, "side": "Sell", "price": p, "value": net, "why": why,
                            "ret": net / book.pos[s].cost - 1})
        del book.pos[s]

    def update_marks(self, book, i):
        for s, p in book.pos.items():
            x = self.px(s, i)
            if x is not None:
                p.last = x
                p.peak = max(p.peak or 0, x)

    def stops(self, book, i):
        for s in list(book.pos.keys()):
            p = self.px(s, i)
            if p is None:
                continue
            pos = book.pos[s]
            r = p / pos.entry - 1
            if self.sl and r <= -self.sl:
                self.sell(book, s, i, "Stop loss")
            elif self.tp and r >= self.tp:
                self.sell(book, s, i, "Take profit")
            elif self.trail and p <= pos.peak * (1 - self.trail):
                self.sell(book, s, i, "Fell from its best")

    def check(self, book, i, prev):
        st, ctx = self.st, self.ctx
        exits = st.get("exit") or []
        entries = st.get("entry") or []
        avoid = st.get("avoid") or []
        for s in list(book.pos.keys()):
            if exits and any(ctx.test(c, s, i, prev) for c in exits):
                self.sell(book, s, i, "Sell rule")
        down = bool(self.mkt and self.mi[i] is not None and self.mma[i] is not None and self.mi[i] < self.mma[i])
        if down and self.mkt.get("mode") == "sell":
            for s in list(book.pos.keys()):
                self.sell(book, s, i, "Market falling")
        if down:
            passing = []
        else:
            passing = [s for s in self.syms
                       if (self.px(s, i) or 0) > 0 and entries
                       and all(ctx.test(c, s, i, prev) for c in entries)
                       and not any(ctx.test(c, s, i, prev) for c in avoid)]

        def mom(s):
            a = self.px(s, i - 63) if i >= 63 else None
            return self.px(s, i) / a if (i >= 63 and a) else 1

        fresh = sorted([s for s in passing if s not in book.pos], key=lambda s: -mom(s))
        inv = min(1, max(0, st.get("invest", 1) if st.get("invest") is not None else 1))
        v_now = self.value(book, i)
        target = v_now * inv / self.max_pos
        spend = lambda: book.cash - v_now * (1 - inv)
        slots = self.max_pos - len(book.pos)
        for s in fresh:
            if slots <= 0 or spend() < 1:
                break
            self.buy(book, s, i, min(target, spend()), "Buy rule")
            slots -= 1
        if st.get("topUp"):
            for s in [s for s in passing if s in book.pos]:
                need = target - book.pos[s].qty * self.px(s, i)
                if need >= 1 and spend() >= 1:
                    self.buy(book, s, i, min(need, spend()), "Top up")


def backtest(st, data, start_idx, end_idx=None, initial=0.0, monthly=0.0):
    """The website's backtest, in Python. Returns the book and the daily values."""
    D = data["dates"]
    end = min(len(D) - 1, end_idx if end_idx is not None else len(D) - 1)
    run = Stepper(st, data)
    if not run.syms:
        raise ValueError("Pick at least one stock in this strategy.")
    book = Book(cash=float(initial))
    contributed = float(initial)
    prev_check = -1
    series = []
    for i in range(start_idx, end + 1):
        run.update_marks(book, i)
        if i > start_idx and D[i][:7] != D[i - 1][:7] and monthly > 0:
            book.cash += monthly
            contributed += monthly
        run.stops(book, i)
        if i == start_idx or is_check_day(st["freq"], D[i - 1], D[i]):
            prev = i - 1 if st["freq"] == "daily" else prev_check
            run.check(book, i, prev)
            prev_check = i
        series.append({"d": D[i], "v": run.value(book, i), "c": contributed})
    return book, series
