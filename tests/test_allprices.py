"""'Update prices' lists every main-market share, leaves out rights issues, and saves close, high, low and volume.
An older file with closing prices only is refilled in full."""
import sys, pathlib, types, time
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import *
import robotrader.app as app; app.HOME = work
from datetime import datetime, timedelta

D.write_csv(trader.PRICES, {"COMI": {"2026-01-04": (100.0, None, None, None)}})  # an old close-only file
asked = []
class FakeP:
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def list_by_class(s, *names):
        asked.extend(names); S = types.SimpleNamespace
        return [S(symbol="COMI"), S(symbol="ORAS"), S(symbol=" SKPC "), S(symbol=None), S(symbol="ADIB_R3")]
    def historical_prices(s, sym, period, date_from, date_to):
        d0 = datetime.now() - timedelta(days=8)
        return [types.SimpleNamespace(timestamp=d0 + timedelta(days=i), close=10 + i, high=11 + i, low=9 + i, volume=1000 * (i + 1)) for i in range(5)]
app.client_factory = FakeP
app.download_prices()
for _ in range(300):
    __import__("threading").Event().wait(0.1)
    if trader.STATE.exists() and "Prices updated" in str(trader.load_state().get("events")):
        break
rows = D.read_csv(trader.PRICES)
check(asked == ["LocalSecurity_IN"], "asks the broker for every main-market share")
check({"COMI", "ORAS", "SKPC"} <= set(rows) and "ADIB_R3" not in rows, "all shares saved, rights issues left out")
v = rows["ORAS"][max(rows["ORAS"])]
check(v[1] and v[2] and v[3], "high, low and volume are saved")
check(len(rows["COMI"]) >= 5 and all(x[3] is not None for d, x in rows["COMI"].items() if d != "2026-01-04"), "an old close-only stock is refilled with volume")
data = D.to_data(rows, ["ORAS", "SKPC"])
check(data["hasVol"], "the engine sees volume, so the liquidity minimum applies")
print("ALL PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
