"""One trading run: read the robo, check its rules on today's prices, ask you, place the orders."""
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
    if not path.exists():
        raise SystemExit("No robo yet. On the Trading Lab website, open Test and press 'Download only this robo': "
                         "the app finds it in your Downloads folder by itself.")
    try:
        r = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path.name} is not valid. Copy it again from the website. ({exc})")
    for k in ("universe", "buy", "sells", "sellPar", "wait", "limits", "vision"):
        if k not in r:
            raise SystemExit(f"{path.name} is missing '{k}'. Copy it again from the website.")
    if not r["buy"].get("k"):
        raise SystemExit("This robo has no buy rule. Finish it on the website first.")
    r["limits"].setdefault("stop", 0)
    r["wait"].setdefault("market", "none")
    return r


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


def build_plan(client, s: Settings, state: dict, log=print, refresh_history=True) -> Plan:
    robo = load_robo(s.robo_file)
    stocks = D.load_stocks(s.stocks_file)
    today = now_cairo().date().isoformat()

    if refresh_history and state.get("history_date") != today:
        log("Updating price history from your broker…")
        rows = D.update_history(client, stocks, PRICES, s.history_years, log)
        state["history_date"] = today
    else:
        rows = D.read_csv(PRICES)
    data = D.to_data(rows, stocks)
    if len(data["dates"]) < 210:
        raise SystemExit("Not enough price history yet (the rules need about 200 trading days). Run: robotrader prices")

    live = {}
    for sym in data["symbols"]:
        try:
            lp = client.live_price(sym)
            if lp.last and lp.last > 0:
                live[sym] = lp
        except Exception as exc:
            log(f"  {sym}: no live price ({type(exc).__name__})")
    if data["dates"][-1] < today and live:  # today's daily candle only appears tomorrow, so add today's price
        data["dates"].append(today)
        for sym in data["symbols"]:
            data["close"][sym].append(live[sym].last if sym in live else data["close"][sym][-1])
    i = len(data["dates"]) - 1
    rules = engine.to_rules(robo, data, i)

    # What the robo already holds: only stocks it bought itself (kept in state['meta']).
    stock_pos, _ = client.positions_split()
    held = {p.symbol: p for p in stock_pos if p.symbol and p.quantity > 0}
    meta = state.setdefault("meta", {})
    for sym in list(meta):
        if sym not in held:
            del meta[sym]
    book = engine.Book(cash=0.0)
    managed_value = 0.0
    for sym, m in meta.items():
        if sym not in data["close"]:
            continue
        p = held[sym]
        price = live[sym].last if sym in live else (p.market_price or m["entry"])
        entry = p.average_price or m["entry"]
        since = [x for d, x in zip(data["dates"], data["close"][sym]) if d >= m["date"] and x]
        peak = max([m.get("peak", entry)] + since)
        book.pos[sym] = engine.Pos(qty=p.quantity, entry=entry, cost=p.quantity * entry, last=price, peak=peak, date=m["date"])
        managed_value += p.quantity * price
    try:
        buying_power = client.buying_power(stocks[0]).buying_power
    except Exception:
        buying_power = client.portfolio().total_cash
    book.cash = max(0.0, min(buying_power, s.budget - managed_value))

    plan = Plan(robo=robo, today=today, check_day=engine.is_check_day(rules["freq"], state.get("last_check"), today),
                cash=book.cash, managed_value=managed_value)
    run = engine.Stepper(rules, data)
    run.update_marks(book, i)
    run.stops(book, i)
    if plan.check_day:
        prev = i - 1 if rules["freq"] == "daily" else (data["dates"].index(state["last_check"]) if state.get("last_check") in data["dates"] else -1)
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
    plan.orders = safety_filter(plan, s, state, stocks, live)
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
            why_not = "not on your approved list"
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
    name = plan.robo.get("name") or "Your robo"
    head = f"🤖 {name} · {plan.today} · {'PAPER (no real money)' if s.paper else 'REAL MONEY'}"
    lines = [head]
    if plan.orders:
        for o in plan.orders:
            verb = "Buy" if o.side == "BUY" else "Sell"
            lines.append(f"• {verb} {o.qty:,} {o.sym} at {'up to' if o.side == 'BUY' else 'at least'} {o.limit:,.2f} ≈ {o.value:,.0f} EGP ({o.why})")
    else:
        lines.append("No trades today." if plan.check_day else "Not a check day; only stop rules were checked. No trades.")
    lines.append(f"Robo holdings ≈ {plan.managed_value:,.0f} EGP · cash it may use ≈ {plan.cash:,.0f} EGP")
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
