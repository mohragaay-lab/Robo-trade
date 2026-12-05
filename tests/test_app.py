"""Drives the dashboard in a real browser against a fake EFG account."""
import json, os, sys, types, pathlib, tempfile, shutil, threading, subprocess, time
from datetime import date, timedelta
HERE = pathlib.Path(__file__).parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
work = pathlib.Path(tempfile.mkdtemp())
for f in ["stocks.txt", ".env.example"]:
    shutil.copy(ROOT / f, work / f)
for k in list(os.environ):
    if k in ("TRADING_ID", "API_KEY", "EFG_PAPER_TRADING", "RUN_TIME", "BUDGET_EGP"):
        del os.environ[k]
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
st = trader.load_state(); st["history_date"] = trader.now_cairo().date().isoformat(); trader.save_state(st)

class LP:
    def __init__(s, last): s.last, s.min_price, s.max_price, s.source = last, last * .9, last * 1.1, "stream"
ACCOUNT = {"cash": 100000.0, "pos": {}}
class Fake:
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def live_price(s, sym): return LP(rows[sym][max(rows[sym])] * 1.002)
    def market_status(s): return "open"
    def positions_split(s):
        P = types.SimpleNamespace
        return [P(symbol=k, quantity=v["qty"], qty_valid_for_sale=v["qty"], average_price=v["avg"], market_price=v["avg"], unrealized_pnl_pct=0.0) for k, v in ACCOUNT["pos"].items()], []
    def buying_power(s, sym): return types.SimpleNamespace(buying_power=ACCOUNT["cash"])
    def portfolio(s): return types.SimpleNamespace(total_cash=ACCOUNT["cash"])
    def buy_limit(s, sym, qty, price):
        ACCOUNT["cash"] -= qty * price; ACCOUNT["pos"][sym] = {"qty": qty, "avg": price}
        return types.SimpleNamespace(order_id=-1, status_text="Filled")
    def sell_limit(s, sym, qty, price):
        ACCOUNT["cash"] += qty * price; ACCOUNT["pos"].pop(sym, None); return types.SimpleNamespace(order_id=-2, status_text="Filled")
    def cancel_order(s, oid): return False
app.client_factory = Fake
app.PORT = 8799
threading.Thread(target=lambda: app.serve(open_browser=False), daemon=True).start(); time.sleep(1)

robo = json.dumps({"version": 1, "name": "مو الأخضر", "face": "falcon", "universe": {"mode": "all", "picks": []}, "buy": {"k": "trend", "n": 21, "a": 21, "b": 50, "v": 10},
                   "sells": ["trendbreak"], "sellPar": {"profit": 20, "trail": 15}, "wait": {"market": "none", "hot": False}, "limits": {"stop": 10, "cash": 0}, "vision": {"goal": "grow", "freq": "daily", "maxPos": 4}})
from playwright.sync_api import sync_playwright
fails = 0
def check(c, m):
    global fails; print(("PASS " if c else "FAIL ") + m); fails += (not c)
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, tag in [(390, "m"), (1100, "d")]:
        pg = b.new_page(viewport={"width": w, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{app.PORT}/"); pg.wait_for_timeout(500)
        if tag == "m":
            check("إعداد الروبو" in pg.inner_text("#app"), "first open shows the setup screen in Arabic")
            pg.screenshot(path="/tmp/app1.png", full_page=True)
            pg.fill("#fTid", "12345"); pg.fill("#fKey", "secret-key"); pg.click("[data-act=setup]"); pg.wait_for_timeout(1200)
            check("API_KEY=secret-key" in (work / ".env").read_text(), "key saved to .env on this computer")
            pg.fill("#fRobo", robo); pg.click("[data-act=robo]"); pg.wait_for_timeout(1200)
            check("كم من المال" in pg.inner_text("#app") and "[data-act=stop]" and not pg.query_selector("[data-act=stop]"), "budget step is asked before the robo can start")
            pg.click("[data-bud='25000']"); pg.click("[data-act=budget]"); pg.wait_for_timeout(1200)
            env = (work / ".env").read_text()
            check("BUDGET_EGP=25000" in env and "MAX_DAY_EGP=25000" in env, "chosen budget saved, with matching daily limit")
            check("MAX_ORDER_EGP=7500" in env, "per-order limit follows the robo's number of stocks (25000/4*1.2)")
            txt = pg.inner_text("#app")
            check("ماذا يحدث بعد ذلك" in txt and "25,000" in txt and "4 أسهم" in txt, "'What happens next' explains the budget, stock count and next run")
            pg.screenshot(path="/tmp/app_next.png", full_page=True)
            check("مو الأخضر" in pg.inner_text("#app"), "dashboard shows the robo after setup")
            check("secret-key" not in pg.content(), "the API key is never shown back on the page")
            app.run_once(force=True); pg.reload(); pg.wait_for_timeout(800)
            check(len(ACCOUNT["pos"]) > 0, "automatic run bought stocks with no approval step")
            check("ماذا يحدث بعد ذلك" not in pg.inner_text("#app"), "'What happens next' disappears after the first trades")
            check("Buy" in pg.inner_text("#app") or "شراء" in pg.inner_text("#app") or "sent" in pg.inner_text("#app"), "the trades appear in Activity")
            pg.click("[data-act=stop]"); pg.wait_for_timeout(800)
            check((work / "STOP").exists() and "متوقف" in pg.inner_text("#app"), "Stop button stops the robo")
            check(app.run_once() == "Stopped.", "a stopped robo does not trade")
            pg.click("[data-act=resume]"); pg.wait_for_timeout(800)
            check(not (work / "STOP").exists(), "Resume works")
            pg.click("#setBox summary"); pg.fill("#fReal", "yes"); pg.click("[data-act=real]"); pg.wait_for_timeout(600)
            check("EFG_PAPER_TRADING=true" in (work / ".env").read_text(), "real money needs the word REAL")
            pg.fill("#fRun", "13:45"); pg.click("[data-act=limits]"); pg.wait_for_timeout(600)
            check("RUN_TIME=13:45" in (work / ".env").read_text(), "run time can be changed")
            pg.screenshot(path="/tmp/app2.png", full_page=True)
        else:
            pg.click("#langBtn"); pg.wait_for_timeout(300); pg.click("[data-act=plan]"); pg.wait_for_timeout(2500)
            check("Robo holdings" in pg.inner_text("#app"), "'What would it do now' shows the plan, in English")
            pg.screenshot(path="/tmp/app3.png", full_page=True)
        r = __import__("urllib.request").request
        try:
            r.urlopen(r.Request(f"http://127.0.0.1:{app.PORT}/api/stop", data=b"{}", method="POST")); bad = True
        except Exception:
            bad = False
        check(not bad, "other web pages cannot press buttons (token required)")
        check(not errs, f"no page errors {errs}")
print("ALL PASSED" if not fails else f"{fails} FAILED"); shutil.rmtree(work); sys.exit(1 if fails else 0)
