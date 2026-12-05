"""New-robo pickup from Downloads, robo shipped inside the app folder, performance and history tabs."""
import json, os, sys, types, pathlib, tempfile, shutil, threading, subprocess, time
from datetime import date, timedelta
HERE = pathlib.Path(__file__).parent; ROOT = HERE.parent; sys.path.insert(0, str(ROOT))
work = pathlib.Path(tempfile.mkdtemp()); dl = pathlib.Path(tempfile.mkdtemp())
for f in ["stocks.txt", ".env.example"]: shutil.copy(ROOT / f, work / f)
for k in ("TRADING_ID", "API_KEY", "EFG_PAPER_TRADING", "RUN_TIME"): os.environ.pop(k, None)
os.environ["ROBO_DOWNLOADS"] = str(dl)
import robotrader.config as config; config.HOME = work
import robotrader.trader as trader
trader.HOME, trader.STATE, trader.STOP, trader.PRICES = work, work / "state.json", work / "STOP", work / "prices.csv"
trader.time.sleep = lambda s: None
import robotrader.app as app; app.HOME = work
from robotrader import data as D
site = ROOT.parent / "trading-lab" / "index.html"
ref = json.loads(subprocess.check_output(["node", "-e", f"""const fs=require('fs');const h=fs.readFileSync('{site}','utf8');const E=eval(h.match(/<script id="engine">([\\s\\S]*?)<\\/script>/)[1]+';ENGINE');process.stdout.write(JSON.stringify(E.sample()))"""]))
names = dict(zip(ref["symbols"], ["COMI", "ETEL", "EAST", "HRHO", "TMGH", "SWDY", "ABUK", "FWRY"]))
shift = (date.today() - timedelta(days=1)) - date.fromisoformat(ref["dates"][-1])
rows = {names[s]: {(date.fromisoformat(d) + shift).isoformat(): ref["close"][s][i] for i, d in enumerate(ref["dates"])} for s in ref["symbols"]}
D.write_csv(trader.PRICES, rows)
robo = {"kind": "tradinglab-robo", "version": 1, "name": "Steady", "face": "sprout", "universe": {"mode": "all", "picks": []}, "buy": {"k": "trend", "n": 50, "a": 21, "b": 50, "v": 10},
        "sells": ["trendbreak"], "sellPar": {"profit": 20, "trail": 15}, "wait": {"market": "none", "hot": False}, "limits": {"stop": 10, "cash": 0}, "vision": {"goal": "grow", "freq": "weekly", "maxPos": 5}}
(work / "robo.json").write_text(json.dumps(robo))  # as if it came inside the downloaded zip
class Fake:
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def live_price(s, sym): return types.SimpleNamespace(last=rows[sym][max(rows[sym])], min_price=0, max_price=0, source="x")
app.client_factory = Fake; app.PORT = 8798
threading.Thread(target=lambda: app.serve(open_browser=False), daemon=True).start(); time.sleep(1)
st0 = trader.load_state(); st0["budget_set"] = True; trader.save_state(st0)
from playwright.sync_api import sync_playwright
fails = 0
def check(c, m):
    global fails; print(("PASS " if c else "FAIL ") + m); fails += (not c)
with sync_playwright() as p:
    pg = p.chromium.launch().new_page(viewport={"width": 1000, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{app.PORT}/"); pg.wait_for_timeout(500)
    txt = pg.inner_text("#app")
    check("✅" in txt and "Steady" in txt and "#fRobo" not in pg.content(), "robo inside the app folder is used automatically; only the key is asked")
    pg.fill("#fTid", "1"); pg.fill("#fKey", "k"); pg.click("[data-act=setup]"); pg.wait_for_timeout(1000)
    # a new version is downloaded from the website
    robo2 = dict(robo, name="Night Owl", face="hoot", buy={"k": "dip", "n": 21, "a": 21, "b": 50, "v": 10})
    (dl / "Night Owl - Trading Lab robo.json").write_text(json.dumps(robo2))
    (dl / "some other file.json").write_text('{"hello":1}')
    st = trader.load_state(); app.check_downloads(st); trader.save_state(st)
    pg.reload(); pg.wait_for_timeout(600)
    check("Night Owl" in pg.inner_text("#app") and "روبو جديد" in pg.inner_text("#app"), "a newer robo in Downloads shows a Switch banner")
    pg.screenshot(path="/tmp/pk1.png", full_page=False)
    pg.click("[data-act=switch]"); pg.wait_for_timeout(800)
    check(json.loads((work / "robo.json").read_text())["name"] == "Night Owl", "Switch loads the new robo")
    st = trader.load_state(); check(not app.check_downloads(st), "the same file is not offered again")
    # a week of daily values and some trades
    dates = sorted(rows["COMI"])[-6:]
    st["equity"] = [{"date": d, "value": 10000 * (1 + 0.004 * i - (0.01 if i == 3 else 0)), "stocks": 6000, "cash": 4000} for i, d in enumerate(dates)]
    st["trades"] = [{"date": dates[1], "time": "13:31", "sym": "COMI", "side": "BUY", "qty": 10, "price": 80.0, "value": 800.0, "why": "Buy rule", "ret": None},
                    {"date": dates[4], "time": "13:31", "sym": "COMI", "side": "SELL", "qty": 10, "price": 84.0, "value": 840.0, "why": "Sell rule", "ret": 0.05}]
    trader.save_state(st)
    pg.click("[data-tab=perf]"); pg.wait_for_timeout(1200)
    t = pg.inner_text("#app")
    check("+2.0%" in t, "performance shows the return since start")
    check(pg.locator("svg.chart path").count() == 3, "chart draws real, test-expected and buy-and-hold lines")
    perf = json.loads(__import__("urllib.request").request.urlopen(f"http://127.0.0.1:{app.PORT}/api/performance").read())
    check(perf["stats"]["expected_ret"] is not None and perf["stats"]["buyhold_ret"] is not None, "test expectation and buy-and-hold are calculated")
    check(perf["stats"]["win"] == 1.0, "winning sells counted")
    pg.screenshot(path="/tmp/pk2.png", full_page=True)
    pg.click("[data-tab=hist]"); pg.wait_for_timeout(500)
    check(pg.locator("tbody tr").count() == 2 and "+5.0%" in pg.inner_text("#app"), "history lists every trade with its result")
    pg.screenshot(path="/tmp/pk3.png", full_page=True)
    check(not errs, f"no page errors {errs}")
print("ALL PASSED" if not fails else f"{fails} FAILED"); shutil.rmtree(work, ignore_errors=True); shutil.rmtree(dl, ignore_errors=True); sys.exit(1 if fails else 0)
