"""End-to-end test of a trading run against a fake EFG client (no network, no real orders)."""
import json, os, subprocess, sys, types, pathlib, tempfile, shutil
from datetime import date, datetime, timedelta

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

# Work in a temporary copy so the test never touches real files.
work = pathlib.Path(tempfile.mkdtemp())
for f in ["stocks.txt"]:
    shutil.copy(ROOT / f, work / f)
import robotrader.config as config
config.HOME = work
import robotrader.trader as trader
trader.HOME, trader.STATE, trader.STOP, trader.PRICES = work, work / "state.json", work / "STOP", work / "prices.csv"
trader.time.sleep = lambda s: None
from robotrader import engine, data as D

# Price history: the website's sample data, renamed to real codes and moved so it ends yesterday.
site = ROOT.parent / "trading-lab" / "index.html"
ref = json.loads(subprocess.check_output(["node", "-e", f"""
const fs=require('fs');const h=fs.readFileSync('{site}','utf8');const E=eval(h.match(/<script id="engine">([\\s\\S]*?)<\\/script>/)[1]+';ENGINE');
process.stdout.write(JSON.stringify(E.sample()))"""]))
names = dict(zip(ref["symbols"], ["COMI", "ETEL", "EAST", "HRHO", "TMGH", "SWDY", "ABUK", "FWRY"]))
shift = (date.today() - timedelta(days=1)) - date.fromisoformat(ref["dates"][-1])
rows = {names[s]: {(date.fromisoformat(d) + shift).isoformat(): ref["close"][s][i] for i, d in enumerate(ref["dates"])} for s in ref["symbols"]}
D.write_csv(trader.PRICES, rows)
TODAY = trader.now_cairo().date().isoformat()

class LP:
    def __init__(self, last): self.last, self.min_price, self.max_price, self.source = last, last * 0.9, last * 1.1, "stream"

class FakeClient:
    def __init__(self, cash=100000):
        self.cash, self.pos, self.orders = cash, {}, []
    def live_price(self, sym): return LP(rows[sym][max(rows[sym])] * 1.003)
    def positions_split(self):
        P = types.SimpleNamespace
        return [P(symbol=s, quantity=q["qty"], qty_valid_for_sale=q["qty"], average_price=q["avg"], market_price=q["avg"]) for s, q in self.pos.items()], []
    def buying_power(self, sym): return types.SimpleNamespace(buying_power=self.cash)
    def portfolio(self): return types.SimpleNamespace(total_cash=self.cash)
    def _fill(self, sym, qty, price, side):
        self.orders.append((side, sym, qty, price))
        if side == "BUY":
            self.cash -= qty * price * 1.0015
            p = self.pos.setdefault(sym, {"qty": 0, "avg": price}); p["avg"] = (p["avg"] * p["qty"] + price * qty) / (p["qty"] + qty); p["qty"] += qty
        else:
            self.cash += qty * price * 0.9985; self.pos.pop(sym)
        return types.SimpleNamespace(order_id=-len(self.orders), status_text="Filled")
    def buy_limit(self, sym, qty, price): return self._fill(sym, qty, price, "BUY")
    def sell_limit(self, sym, qty, price): return self._fill(sym, qty, price, "SELL")

robo = {"name": "Mo Green", "universe": {"mode": "all", "picks": []}, "buy": {"k": "trend", "n": 21, "a": 21, "b": 50, "v": 10},
        "sells": ["trendbreak"], "sellPar": {"profit": 20, "trail": 15}, "wait": {"market": "none", "hot": False},
        "limits": {"stop": 10, "cash": 0}, "vision": {"freq": "daily", "maxPos": 4}}
(work / "robo.json").write_text(json.dumps(robo))
os.environ.update({"BUDGET_EGP": "8000", "MAX_ORDER_EGP": "1500", "MAX_DAY_EGP": "4000", "MAX_ORDERS_PER_DAY": "6", "MIN_ORDER_EGP": "300"})
s = config.load()
fails = 0
def check(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg); fails += (not cond)

# 1. First run: buys only, all within the limits.
c = FakeClient(); st = trader.load_state()
plan = trader.build_plan(c, s, st, refresh_history=False)
print(trader.describe(plan, s))
buys = [o for o in plan.orders if o.side == "BUY"]
check(plan.check_day, "first run is a check day")
check(all(o.value <= s.max_order + 1e-9 for o in buys), "every buy is under the per-order cap")
check(sum(o.value for o in buys) <= s.max_day + 1e-9, "total buys are under the daily cap")
check(all(o.sym in D.load_stocks(work / "stocks.txt") for o in plan.orders), "only approved stocks")
check(all(abs(o.limit / c.live_price(o.sym).last - 1) <= 0.0051 for o in plan.orders), "limit prices within 0.5% of the market")
res = trader.execute(c, plan, s, st)
check(len(c.orders) == len(plan.orders) and all("sent" in r for r in res), "all planned orders were sent")
check(set(st["meta"]) == {o.sym for o in buys}, "the robo remembers what it bought")

# 2. Same day again: nothing is bought twice.
plan2 = trader.build_plan(c, s, st, refresh_history=False)
check(not any(o.side == "BUY" and o.sym in st["meta"] for o in plan2.orders), "no second buy of the same stock on the same day")

# 3. A crash in a held stock triggers the stop loss next day, and the sell gets through.
st["today"] = {}; held = next(iter(c.pos)); c.live_price = lambda sym, f=c.live_price: LP(f(sym).last * (0.85 if sym == held else 1))
plan3 = trader.build_plan(c, s, st, refresh_history=False)
sells = [o for o in plan3.orders if o.side == "SELL"]
check(any(o.sym == held and o.why == "Stop loss" for o in sells), f"stop loss sells {held} after a 15% fall")
check(all(o.qty == c.pos[o.sym]["qty"] for o in sells), "sells the whole position")

# 4. Weekly robos only act once a week, like the website.
check(engine.is_check_day("weekly", "2026-11-29", "2026-12-03") is False, "weekly: same week is not a check day")
check(engine.is_check_day("weekly", "2026-12-03", "2026-12-06") is True, "weekly: Sunday starts a new week")
check(engine.is_check_day("monthly", "2026-11-30", "2026-12-01") is True, "monthly: new month is a check day")

# 5. Money outside the budget is never used.
c2 = FakeClient(cash=1_000_000); st2 = trader.load_state(); st2["meta"] = {}
plan5 = trader.build_plan(c2, s, st2, refresh_history=False)
check(plan5.cash <= s.budget, "the robo only sees its budget, not the whole account")

# 6. STOP file blocks a run.
trader.STOP.write_text("x")
from robotrader import __main__ as cli
cli.STOP = trader.STOP
import io, contextlib
out = io.StringIO()
with contextlib.redirect_stdout(out):
    cli.cmd_run(s)
check("stopped" in out.getvalue().lower(), "STOP file blocks trading")
trader.STOP.unlink()

print("ALL PASSED" if not fails else f"{fails} FAILED")
shutil.rmtree(work)
sys.exit(1 if fails else 0)
