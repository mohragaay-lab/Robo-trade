"""A live trading run against a fake broker: rules, liquidity, amount and safety limits."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import *

s0 = config.load()
(work / "robo.json").write_text(json.dumps(SYSTEM))
os.environ.update({"BUDGET_EGP": "20000", "MAX_ORDER_EGP": "6000", "MAX_DAY_EGP": "20000", "TRADING_ID": "x", "API_KEY": "y"})
s = config.load()
state = trader.load_state()
c = Fake()
plan = trader.build_plan(c, s, state)
print(trader.describe(plan, s))
buys = [o for o in plan.orders if o.side == "BUY"]
check(len(buys) > 0, "the system buys on the first check")
check(all(o.sym in LIQUID for o in buys), "thin stocks are never bought (liquidity minimum)")
check(sum(o.value for o in buys) <= 20000 + 1, "never spends more than the chosen amount")
check(all(o.value <= 6000 + 1 for o in buys), "each order within the per-order limit")
check(len(buys) <= 4, "at most the system's number of stocks")
res = trader.execute(c, plan, s, state)
check(all("sent" in r for r in res), "orders placed")
check(set(state["meta"]) == {o.sym for o in buys}, "Mo Green remembers which stocks it bought")
# a stock the user holds outside Mo Green is never touched
ACCOUNT["pos"]["SWDY_OWN"] = {"qty": 10, "avg": 5.0}
state["today"] = {}
plan2 = trader.build_plan(c, s, state)
check(all(o.sym != "SWDY_OWN" for o in plan2.orders), "the user's own stocks are left alone")
# a stop loss sells
sym = buys[0].sym
ACCOUNT["pos"][sym]["avg"] = ACCOUNT["pos"][sym]["avg"] * 1.5
state["meta"][sym]["entry"] = ACCOUNT["pos"][sym]["avg"]
state["today"] = {}
plan3 = trader.build_plan(c, s, state)
check(any(o.side == "SELL" and o.sym == sym for o in plan3.orders), "stop loss sells a stock that fell 10%")
# an old Trading Lab robo is refused with a clear message
(work / "robo.json").write_text(json.dumps({"name": "old", "buy": {"k": "trend"}}))
try:
    trader.load_robo(work / "robo.json"); check(False, "old robo refused")
except SystemExit as e:
    check("old Trading Lab" in str(e), "old robo refused with a clear message")
(work / "robo.json").write_text(json.dumps({**SYSTEM, "entry": {"a": {"ind": "magic"}, "op": ">", "b": 1}}))
try:
    trader.load_robo(work / "robo.json"); check(False, "unknown indicator refused")
except SystemExit as e:
    check("problem" in str(e), "a system with an unknown indicator is refused")
print("ALL PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
