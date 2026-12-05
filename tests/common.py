"""Shared test setup: a temporary data folder, made-up EGX prices with volume, and a fake broker account."""
import os, sys, types, pathlib, tempfile, shutil, random, math
from datetime import date, timedelta
HERE = pathlib.Path(__file__).parent; ROOT = HERE.parent; sys.path.insert(0, str(ROOT))
work = pathlib.Path(tempfile.mkdtemp()); dl = work / "Downloads"; dl.mkdir()
shutil.copy(ROOT / ".env.example", work / ".env.example")
for k in list(os.environ):
    if k in ("TRADING_ID", "API_KEY", "EFG_PAPER_TRADING", "RUN_TIME", "BUDGET_EGP", "MAX_ORDER_EGP", "MAX_DAY_EGP"):
        del os.environ[k]
os.environ["ROBO_DOWNLOADS"] = str(dl)
import robotrader.config as config; config.HOME = work
import robotrader.trader as trader
trader.HOME, trader.STATE, trader.STOP, trader.PRICES = work, work / "state.json", work / "STOP", work / "prices.csv"
trader.time.sleep = lambda s: None
from robotrader import engine, data as D

LIQUID = ["COMI", "ETEL", "EAST", "HRHO", "TMGH", "SWDY", "ABUK", "FWRY"]
THIN = ["THIN1", "THIN2", "THIN3"]

def make_rows(seed=3, days=500):
    r = random.Random(seed); out = {}
    end = date.today() - timedelta(days=1); ds = []; d = end
    while len(ds) < days:
        if d.weekday() not in (4, 5): ds.append(d.isoformat())
        d -= timedelta(days=1)
    ds.reverse()
    for k, s in enumerate(LIQUID + THIN):
        px = 10 + 7 * k; out[s] = {}
        for i, x in enumerate(ds):
            px *= math.exp(r.gauss(0.0012 if s in LIQUID else 0.003, 0.018))
            vol = (r.uniform(4e5, 1.2e6) * 60 / px) if s in LIQUID else r.uniform(200, 900)
            out[s][x] = (round(px, 2), round(px * 1.01, 2), round(px * 0.99, 2), int(vol))
    return out

rows = make_rows()
D.write_csv(trader.PRICES, rows)

class LP:
    def __init__(s, last): s.last, s.min_price, s.max_price, s.source = last, last * .9, last * 1.1, "stream"

ACCOUNT = {"cash": 50000.0, "pos": {}, "orders": []}
class Fake:
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def live_price(s, sym): return LP(rows[sym][max(rows[sym])][0] * 1.002)
    def market_status(s): return "open"
    def positions_split(s):
        P = types.SimpleNamespace
        return [P(symbol=k, quantity=v["qty"], qty_valid_for_sale=v["qty"], average_price=v["avg"], market_price=v["avg"], unrealized_pnl_pct=1.5) for k, v in ACCOUNT["pos"].items()], []
    def buying_power(s, sym): return types.SimpleNamespace(buying_power=ACCOUNT["cash"])
    def portfolio(s): return types.SimpleNamespace(total_cash=ACCOUNT["cash"])
    def buy_limit(s, sym, qty, price):
        ACCOUNT["cash"] -= qty * price; ACCOUNT["pos"][sym] = {"qty": qty, "avg": price}; ACCOUNT["orders"].append(("BUY", sym, qty, price))
        return types.SimpleNamespace(order_id=len(ACCOUNT["orders"]), status_text="Filled")
    def sell_limit(s, sym, qty, price):
        ACCOUNT["cash"] += qty * price; ACCOUNT["pos"].pop(sym, None); ACCOUNT["orders"].append(("SELL", sym, qty, price))
        return types.SimpleNamespace(order_id=len(ACCOUNT["orders"]), status_text="Filled")
    def cancel_order(s, oid): return False
    def list_by_class(s, *n): return [types.SimpleNamespace(symbol=x) for x in LIQUID + THIN]
    def historical_prices(s, sym, period, date_from, date_to): return []

# Buys anything above its 20-day average, most momentum first; the thin stocks rise fastest, so liquidity must block them.
SYSTEM = {"kind": "mogreen-system", "v": 2, "name": "Test system", "universe": {"mode": "all"}, "check": "daily",
          "entry": {"a": {"ind": "price"}, "op": ">", "b": {"ind": "sma", "n": 20}}, "exit": {"a": {"ind": "price"}, "op": "<", "b": {"ind": "sma", "n": 50}},
          "rank": {"by": {"ind": "roc", "n": 63}, "dir": "desc"}, "maxPositions": 4, "stopLoss": 10,
          "summary": {"en": ["Buys when: price is above SMA 20"], "ar": ["يشتري عندما: السعر أعلى من المتوسط البسيط 20"]}}

fails = 0
def check(c, m):
    global fails; print(("PASS " if c else "FAIL ") + m); fails += (not c)
