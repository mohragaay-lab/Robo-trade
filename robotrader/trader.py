"""One trading run: read the user's system, check its rules on today's prices, place the orders."""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import data as D
from . import engine
from .config import HOME, Settings

CAIRO = ZoneInfo("Africa/Cairo")
STATE = HOME / "state.json"
STOP = HOME / "STOP"
PRICES = HOME / "prices.csv"
EGX_FEE = 0.0015  # 10 bps commission + 5 bps stamp duty (EFG's paper-trading fee rule)


def now_cairo() -> datetime:
    return datetime.now(CAIRO)


def market_hours(t: datetime) -> bool:
    """Sunday to Thursday, 10:00 to 14:15 Cairo time (we stay away from the last 15 minutes)."""
    return t.weekday() in (6, 0, 1, 2, 3) and (10, 0) <= (t.hour, t.minute) <= (14, 15)


# ------------------------------------------------------------------ state

def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"last_check": None, "meta": {}, "today": {}, "history_date": None, "log": []}


_SAVE_LOCK = threading.Lock()


def save_state(st: dict) -> None:
    st["log"] = st.get("log", [])[-300:]
    st["trades"] = st.get("trades", [])[-2000:]
    st["equity"] = st.get("equity", [])[-2000:]
    with _SAVE_LOCK:
        tmp = STATE.with_name(f"state.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE)


def load_robo(path: Path) -> dict:
    """The user's trading system, as saved by the Mo Green builder (kind 'mogreen-system')."""
    if not path.exists():
        raise SystemExit("No trading system yet. Build one in the Mo Green builder: the app picks it up by itself.")
    try:
        r = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path.name} is not valid. Send it again from the builder. ({exc})")
    if r.get("kind") != "mogreen-system":
        raise SystemExit("This file is from the old Trading Lab. Build your system again in the Mo Green builder.")
    errs = engine_validate(r)
    if errs:
        raise SystemExit("This system has a problem: " + "; ".join(errs[:3]))
    return r


def engine_validate(r: dict) -> list[str]:
    """Same checks as the website: every indicator, output and setting must be known."""
    errs = []
    ops = (">", "<", ">=", "<=", "crosses_above", "crosses_below")

    def op(o, where):
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            return
        d = engine.IND.get(o.get("ind")) if isinstance(o, dict) else None
        if not d:
            errs.append(f"{where}: unknown indicator")
            return
        if d.get("outs") and o.get("out") and o["out"] not in d["outs"]:
            errs.append(f"{where}: {o['ind']} has no output {o['out']}")
        for k in o:
            if k not in ("ind", "out", "of") and k not in d["p"]:
                errs.append(f"{where}: {o['ind']} has no setting {k}")

    def cond(c, where):
        if not isinstance(c, dict):
            errs.append(f"{where}: empty rule")
            return
        if c.get("all") or c.get("any"):
            for x in c.get("all") or c.get("any"):
                cond(x, where)
            return
        if c.get("not"):
            cond(c["not"], where)
            return
        if c.get("op") not in ops:
            errs.append(f"{where}: unknown comparison")
        op(c.get("a"), where)
        op(c.get("b"), where)

    if not r.get("entry"):
        errs.append("no buy rule")
    else:
        cond(r["entry"], "buy rule")
    for k, w in (("exit", "sell rule"), ("marketExit", "market exit")):
        if r.get(k):
            cond(r[k], w)
    if (r.get("rank") or {}).get("by"):
        op(r["rank"]["by"], "ranking")
    return errs


# ------------------------------------------------------------------ plan

@dataclass
class Order:
    side: str          # "BUY" or "SELL"
    sym: str
    qty: int
    limit: float
    why: str
    entry: float = 0.0  # average cost, for sells (to record the result)

    @property
    def value(self) -> float:
        return self.qty * self.limit


@dataclass
class Plan:
    robo: dict
    today: str
    check_day: bool
    orders: list[Order] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cash: float = 0.0
    managed_value: float = 0.0


def _tick(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100


def universe_of(system: dict, rows: dict) -> list[str]:
    u = system.get("universe") or {}
    syms = sorted(rows)
    if u.get("mode") == "list":
        syms = [x for x in (u.get("symbols") or []) if x in rows]
    return syms


def build_plan(client, s: Settings, state: dict, log=print, refresh_history=False) -> Plan:
    robo = load_robo(s.robo_file)
    today = now_cairo().date().isoformat()
    rows = D.read_csv(PRICES)
    if not rows:
        raise SystemExit("No price history yet. Open Settings and press 'Download all EGX prices'.")
    held_meta = state.setdefault("meta", {})
    stocks = sorted(set(universe_of(robo, rows)) | {x for x in held_meta if x in rows})
    data = D.to_data(rows, stocks)
    if len(data["dates"]) < 60:
        raise SystemExit("Not enough price history yet. Open Settings and press 'Download all EGX prices'.")

    # Live prices: only for stocks the robo holds and stocks liquid enough to be bought (saves hundreds of requests).
    probe = engine.Stepper(robo, data)
    last = len(data["dates"]) - 1
    want = [x for x in data["symbols"] if x in held_meta or probe.liquid(x, last)[0]]
    live = {}
    for sym in want:
        try:
            lp = client.live_price(sym)
            if lp.last and lp.last > 0:
                live[sym] = lp
        except Exception as exc:
            log(f"  {sym}: no live price ({type(exc).__name__})")
    if data["dates"][-1] < today and live:
        # Today's daily candle only appears tomorrow, so today's row is the live price. Today's volume is not known
        # yet, so yesterday's volume stands in for it (liquidity uses the last 20 days).
        data["dates"].append(today)
        for sym in data["symbols"]:
            c = live[sym].last if sym in live else data["close"][sym][-1]
            data["close"][sym].append(c)
            data["high"][sym].append(c)
            data["low"][sym].append(c)
            data["volume"][sym].append(data["volume"][sym][-1])
    i = len(data["dates"]) - 1
    freq = engine.normalize(robo)["check"]

    # What the robo already holds: only stocks it bought itself (kept in state['meta']).
    stock_pos, _ = client.positions_split()
    held = {p.symbol: p for p in stock_pos if p.symbol and p.quantity > 0}
    meta = state.setdefault("meta", {})
    for sym in list(meta):
        if sym not in held:
            del meta[sym]
    book = engine.Book(0.0)
    managed_value = 0.0
    for sym, m in meta.items():
        if sym not in data["close"]:
            continue
        p = held[sym]
        price = live[sym].last if sym in live else (p.market_price or m["entry"])
        entry = p.average_price or m["entry"]
        since = [x for d, x in zip(data["dates"], data["close"][sym]) if d >= m["date"] and x]
        peak = max([m.get("peak", entry)] + since)
        book.pos[sym] = engine.Pos(p.quantity, entry, p.quantity * entry, price, peak, m["date"])
        managed_value += p.quantity * price
    try:
        buying_power = client.buying_power(data["symbols"][0]).buying_power
    except Exception:
        buying_power = client.portfolio().total_cash
    book.cash = max(0.0, min(buying_power, s.budget - managed_value))

    plan = Plan(robo=robo, today=today, check_day=engine.is_check_day(freq, state.get("last_check"), today),
                cash=book.cash, managed_value=managed_value)
    run = engine.Stepper(robo, data)
    run.update_marks(book, i)
    run.stops(book, i)
    if plan.check_day:
        prev = i - 1 if freq == "daily" else (data["dates"].index(state["last_check"]) if state.get("last_check") in data["dates"] else -1)
        run.check(book, i, prev)

    # Turn the engine's decisions into whole-share limit orders.
    buys: dict[str, tuple[float, str]] = {}
    for t in book.trades:
        if t["side"] == "Sell":
            p = held.get(t["sym"])
            qty = int(p.qty_valid_for_sale) if p else 0
            if qty <= 0:
                plan.notes.append(f"{t['sym']}: should sell ({t['why']}) but no shares are free to sell yet (settlement).")
                continue
            lp = live.get(t["sym"])
            if not lp:
                plan.notes.append(f"{t['sym']}: no live price, sell skipped.")
                continue
            limit = _tick(max(lp.min_price or 0, lp.last * (1 - s.buffer_pct / 100)))
            plan.orders.append(Order("SELL", t["sym"], qty, limit, t["why"], entry=float(p.average_price or 0)))
        else:
            amt, why = buys.get(t["sym"], (0.0, t["why"]))
            buys[t["sym"]] = (amt + t["value"], why)
    for sym, (amt, why) in buys.items():
        lp = live.get(sym)
        if not lp:
            plan.notes.append(f"{sym}: no live price, buy skipped.")
            continue
        top = lp.max_price if lp.max_price else lp.last * 1.05
        limit = _tick(min(top, lp.last * (1 + s.buffer_pct / 100)))
        qty = int(amt // (limit * (1 + EGX_FEE)))
        if qty * limit > s.max_order:
            qty = int(s.max_order // limit)
            plan.notes.append(f"{sym}: buy cut to the {s.max_order:,.0f} EGP per-order limit.")
        if qty < 1 or qty * limit < s.min_order:
            plan.notes.append(f"{sym}: buy of about {amt:,.0f} EGP is below the {s.min_order:,.0f} EGP minimum, skipped.")
            continue
        plan.orders.append(Order("BUY", sym, qty, limit, why))
    plan.orders = safety_filter(plan, s, state, data["symbols"], live)
    return plan


def safety_filter(plan: Plan, s: Settings, state: dict, stocks: list[str], live: dict) -> list[Order]:
    """Hard limits that no robo rule can override."""
    today = state.get("today", {})
    if today.get("date") != plan.today:
        today = {"date": plan.today, "orders": [], "spent": 0.0}
    done_sides = {(o["sym"], o["side"]) for o in today["orders"]}
    count, spent = len(today["orders"]), today["spent"]
    ok = []
    for o in sorted(plan.orders, key=lambda o: o.side != "SELL"):  # sells first
        lp = live.get(o.sym)
        why_not = None
        if o.sym not in stocks:
            why_not = "not in your system's list of stocks"
        elif (o.sym, o.side) in done_sides:
            why_not = "already traded today"
        elif (o.sym, "BUY" if o.side == "SELL" else "SELL") in done_sides:
            why_not = "the opposite trade was sent today (no buying and selling the same stock on one day)"
        elif lp and lp.min_price and lp.max_price and not (lp.min_price <= o.limit <= lp.max_price):
            why_not = "price outside today's allowed range"
        elif lp and abs(o.limit / lp.last - 1) > 0.02:
            why_not = "price more than 2% away from the market"
        elif count >= s.max_orders_day:
            why_not = f"daily limit of {s.max_orders_day} orders reached"
        elif o.side == "BUY" and spent + o.value > s.max_day:
            why_not = f"daily spending limit of {s.max_day:,.0f} EGP reached"
        if why_not:
            plan.notes.append(f"{o.side} {o.sym} blocked: {why_not}.")
            continue
        ok.append(o)
        count += 1
        if o.side == "BUY":
            spent += o.value
    return ok


def describe(plan: Plan, s: Settings) -> str:
    name = plan.robo.get("name") or "Your system"
    head = f"Mo Green · {name} · {plan.today} · {'PAPER (no real money)' if s.paper else 'REAL MONEY'}"
    lines = [head]
    if plan.orders:
        for o in plan.orders:
            verb = "Buy" if o.side == "BUY" else "Sell"
            lines.append(f"• {verb} {o.qty:,} {o.sym} at {'up to' if o.side == 'BUY' else 'at least'} {o.limit:,.2f} ≈ {o.value:,.0f} EGP ({o.why})")
    else:
        lines.append("No trades today." if plan.check_day else "Not a check day; only stop rules were checked. No trades.")
    lines.append(f"System holdings ≈ {plan.managed_value:,.0f} EGP · cash it may use ≈ {plan.cash:,.0f} EGP")
    lines += [f"Note: {n}" for n in plan.notes]
    return "\n".join(lines)


# ------------------------------------------------------------------ run

def execute(client, plan: Plan, s: Settings, state: dict, log=print) -> list[str]:
    from younit import RateLimited
    today = state.get("today", {})
    if today.get("date") != plan.today:
        today = {"date": plan.today, "orders": [], "spent": 0.0}
    state["today"] = today
    results = []
    for n, o in enumerate(plan.orders):
        if STOP.exists():
            results.append("Stopped: STOP file found, remaining orders not sent.")
            break
        if n:
            time.sleep(16)  # EFG allows at most 4 new orders a minute
        try:
            if o.side == "BUY":
                res = client.buy_limit(o.sym, o.qty, o.limit)
            else:
                res = client.sell_limit(o.sym, o.qty, o.limit)
        except RateLimited:
            results.append(f"{o.side} {o.sym}: broker rate limit hit, stopping for today.")
            break
        except Exception as exc:
            results.append(f"{o.side} {o.sym}: not placed ({type(exc).__name__}: {exc})")
            continue
        oid = getattr(res, "order_id", None)
        status = getattr(res, "status_text", None) or getattr(res, "status", None)
        today["orders"].append({"sym": o.sym, "side": o.side, "qty": o.qty, "limit": o.limit, "order_id": oid, "status": status,
                                "time": datetime.now(CAIRO).strftime("%H:%M")})
        if o.side == "BUY":
            today["spent"] = today.get("spent", 0.0) + o.value
            m = state["meta"].get(o.sym)
            state["meta"][o.sym] = m or {"entry": o.limit, "peak": o.limit, "date": plan.today}
        state.setdefault("trades", []).append({"date": plan.today, "time": datetime.now(CAIRO).strftime("%H:%M"), "sym": o.sym, "side": o.side,
                                               "qty": o.qty, "price": o.limit, "value": o.value, "why": o.why, "order_id": oid, "status": status,
                                               "ret": (o.limit / o.entry - 1) if (o.side == "SELL" and o.entry) else None})
        results.append(f"{o.side} {o.qty:,} {o.sym} at {o.limit:,.2f}: sent (order {oid}, {status})")
        save_state(state)
    return results
