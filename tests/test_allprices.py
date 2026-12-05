"""'Download all EGX prices' lists every main-market share, fetches each, and copies the file to Downloads."""
import os, sys, types, pathlib, tempfile, shutil, time
from datetime import datetime, timedelta
HERE = pathlib.Path(__file__).parent; ROOT = HERE.parent; sys.path.insert(0, str(ROOT))
work = pathlib.Path(tempfile.mkdtemp()); dl = work / "dl"; dl.mkdir()
for f in ["stocks.txt", ".env.example"]: shutil.copy(ROOT / f, work / f)
os.environ["ROBO_DOWNLOADS"] = str(dl)
import robotrader.config as config; config.HOME = work
import robotrader.trader as trader
trader.HOME, trader.STATE, trader.STOP, trader.PRICES = work, work / "state.json", work / "STOP", work / "prices.csv"
import robotrader.app as app; app.HOME = work
from robotrader import data as D; D.time = types.SimpleNamespace(sleep=lambda s: None)
asked = []
class Fake:
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def list_by_class(s, *names):
        asked.extend(names); S = types.SimpleNamespace
        return [S(symbol="COMI"), S(symbol="ORAS"), S(symbol=" SKPC "), S(symbol=None)]
    def historical_prices(s, sym, period, date_from, date_to):
        d0 = datetime.now() - timedelta(days=5)
        return [types.SimpleNamespace(timestamp=d0 + timedelta(days=i), close=10 + i) for i in range(5)]
app.client_factory = Fake
h = app.Handler.__new__(app.Handler)
r = h.route("/api/prices", {"all": True})
for _ in range(300):
    time.sleep(0.1)
    if (trader.load_state().get("events") if trader.STATE.exists() else None): break
rows = D.read_csv(trader.PRICES)
stocks = D.load_stocks(work / "stocks.txt")
ok = [r["ok"], asked == ["LocalSecurity_IN"], {"ORAS", "SKPC"} <= set(rows), all(s in rows for s in stocks),
      (dl / "EGX prices.csv").exists(), "Price history updated" in str(trader.load_state().get("events"))]
print(ok); shutil.rmtree(work, ignore_errors=True)
print("ALL PASSED" if all(ok) else "FAILED"); sys.exit(0 if all(ok) else 1)
