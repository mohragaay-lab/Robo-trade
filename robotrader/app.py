"""The Robo Trader app: a dashboard on your own computer (http://127.0.0.1:8765) plus the daily automatic run.

Start it with:  uv run robotrader app     (or double-click "Robo Trader.bat")
It only listens on this computer. Nothing on the internet can open it.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
import traceback
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, trader
from .config import HOME

PORT = int(os.environ.get("ROBO_PORT", "8765"))


def run_at() -> tuple[int, int]:
    """Daily run time, Cairo, from RUN_TIME in .env (10:30 to 14:00). Default 13:30."""
    try:
        h, m = (int(x) for x in os.environ.get("RUN_TIME", "13:30").split(":"))
        if (10, 30) <= (h, m) <= (14, 0):
            return h, m
    except ValueError:
        pass
    return 13, 30
TOKEN = secrets.token_urlsafe(24)
SERVER = {"srv": None}
LOCK = threading.Lock()
BUSY = {"what": None, "detail": None}


def client_factory():
    from younit import Client
    return Client()


# ----------------------------------------------------------------- .env

def set_env(values: dict[str, str]) -> None:
    env = HOME / ".env"
    if not env.exists():
        src = HOME / ".env.example"
        env.write_text(src.read_text(encoding="utf-8") if src.exists() else "", encoding="utf-8")
    lines = env.read_text(encoding="utf-8").splitlines()
    left = dict(values)
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip()
        if not line.lstrip().startswith("#") and k in left:
            lines[i] = f"{k}={left.pop(k)}"
    lines += [f"{k}={v}" for k, v in left.items()]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ.update({k: str(v) for k, v in values.items()})


def keys_set() -> bool:
    tid, key = os.environ.get("TRADING_ID", ""), os.environ.get("API_KEY", "")
    return bool(tid and key and "your-" not in tid and "your-" not in key)


# ----------------------------------------------------------------- robo files

ROBO_KEYS = ("name", "face", "universe", "buy", "sells", "sellPar", "wait", "limits", "vision")


def robo_sig(r: dict) -> str:
    return hashlib.sha1(json.dumps({k: r.get(k) for k in ROBO_KEYS}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def download_dirs() -> list[Path]:
    dirs = []
    if os.environ.get("ROBO_DOWNLOADS"):
        dirs.append(Path(os.environ["ROBO_DOWNLOADS"]))
    dirs.append(Path.home() / "Downloads")
    if os.environ.get("OneDrive"):
        dirs.append(Path(os.environ["OneDrive"]) / "Downloads")
    return [d for d in dirs if d.is_dir()]


def newest_robo_file():
    """The newest robo saved from the Trading Lab website in Downloads (any .json file it made)."""
    best = None
    for d in download_dirs():
        for f in d.glob("*.json"):
            try:
                st = f.stat()
                if st.st_size > 50_000 or time.time() - st.st_mtime > 90 * 86400 or (best and st.st_mtime <= best[1]):
                    continue
                j = json.loads(f.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(j, dict) and j.get("kind") == "tradinglab-robo":
                best = (f, st.st_mtime, j)
    return best


def import_robo(j: dict, state: dict, source: str) -> None:
    s = config.load()
    tmp = HOME / "robo.json.new"
    tmp.write_text(json.dumps(j, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        trader.load_robo(tmp)
    except SystemExit:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(s.robo_file)
    state["last_check"] = None  # a new robo checks its buy rules on the next run
    state.pop("pending_robo", None)
    event(state, f"Robo loaded: {j.get('name') or 'robo'} (from {source}).", "info")


def check_downloads(state: dict) -> bool:
    """Loads the first robo by itself; for a newer, different robo it asks on the dashboard. Returns True if state changed."""
    found = newest_robo_file()
    if not found:
        return False
    f, mtime, j = found
    if mtime <= state.get("robo_seen_mtime", 0) or (state.get("pending_robo") or {}).get("mtime") == mtime:
        return False
    s = config.load()
    current = None
    if s.robo_file.exists():
        try:
            current = trader.load_robo(s.robo_file)
        except SystemExit:
            current = None
    if current is None:
        try:
            import_robo(j, state, f.name)
        except SystemExit as e:
            event(state, f"Found {f.name} but could not use it: {e}", "error")
        state["robo_seen_mtime"] = mtime
    elif robo_sig(current) == robo_sig(j):
        state["robo_seen_mtime"] = mtime
    else:
        state["pending_robo"] = {"file": str(f), "name": j.get("name") or f.stem, "mtime": mtime}
    return True


# ----------------------------------------------------------------- events

def event(state: dict, text: str, kind: str = "info") -> None:
    state.setdefault("events", []).append({"t": trader.now_cairo().strftime("%Y-%m-%d %H:%M"), "kind": kind, "text": text})
    state["events"] = state["events"][-80:]


def snapshot(client, s, state) -> None:
    pos, _ = client.positions_split()
    meta = state.get("meta", {})
    rows = []
    for p in pos:
        if not p.symbol or p.quantity <= 0:
            continue
        rows.append({"sym": p.symbol, "qty": p.quantity, "avg": p.average_price, "price": p.market_price,
                     "value": p.quantity * (p.market_price or 0), "pnl_pct": p.unrealized_pnl_pct, "robo": p.symbol in meta})
    try:
        stocks = trader.D.load_stocks(s.stocks_file)
        cash = client.buying_power(stocks[0]).buying_power
    except Exception:
        cash = client.portfolio().total_cash
    robo_value = sum(r["value"] for r in rows if r["robo"])
    robo_cash = max(0.0, min(cash, s.budget - robo_value))
    state["snapshot"] = {"time": trader.now_cairo().strftime("%Y-%m-%d %H:%M"), "positions": rows, "cash": cash,
                         "robo_value": robo_value, "robo_cash": robo_cash}
    today = trader.now_cairo().date().isoformat()
    point = {"date": today, "value": robo_value + robo_cash, "stocks": robo_value, "cash": robo_cash}
    eq = state.setdefault("equity", [])
    if eq and eq[-1]["date"] == today:
        eq[-1] = point
    else:
        eq.append(point)


# ----------------------------------------------------------------- runs

def run_once(force: bool = False, send: bool = True) -> str:
    """One robo run. With send=False it only returns the plan."""
    s = config.load()
    with LOCK:
        BUSY["what"] = "run" if send else "plan"
        state = trader.load_state()
        ev0 = list(state.get("events", []))
        try:
            if send and trader.STOP.exists():
                return "Stopped."
            if not keys_set():
                return "Keys missing."
            with client_factory() as c:
                if send and not force and c.market_status() == "closed":
                    event(state, "EGX is closed today. No run.", "info")
                    state["last_auto_run"] = trader.now_cairo().date().isoformat()
                    return "Market closed."
                plan = trader.build_plan(c, s, state)
                text = trader.describe(plan, s)
                if not send:
                    return text
                if plan.orders:
                    results = trader.execute(c, plan, s, state)
                    event(state, text + "\n" + "\n".join(results), "trade")
                else:
                    event(state, text, "info")
                if plan.check_day:
                    state["last_check"] = plan.today
                state["last_auto_run"] = plan.today
                try:
                    snapshot(c, s, state)
                except Exception:
                    pass
                return text
        except Exception as exc:
            from .__main__ import _key_problem
            msg = _key_problem(exc) or f"{type(exc).__name__}: {exc}"
            event(state, msg, "error")
            if send:
                state["last_auto_run"] = trader.now_cairo().date().isoformat()
            traceback.print_exc()
            return msg
        finally:
            # Other screens may have changed the state during this run (for example Stop, or a new robo):
            # keep their changes and add only what this run did.
            fresh = trader.load_state()
            for k in ("last_check", "last_auto_run", "meta", "today", "trades", "snapshot", "equity", "history_date", "log"):
                if k in state:
                    fresh[k] = state[k]
            new_events = [e for e in state.get("events", []) if e not in ev0]
            fresh["events"] = (fresh.get("events", []) + new_events)[-80:]
            trader.save_state(fresh)
            BUSY["what"] = None


def next_run_text(state) -> str:
    t = trader.now_cairo()
    for d in range(0, 8):
        day = t + timedelta(days=d)
        if day.weekday() not in (6, 0, 1, 2, 3):
            continue
        ra = run_at()
        at = day.replace(hour=ra[0], minute=ra[1], second=0, microsecond=0)
        if d == 0 and (at < t - timedelta(minutes=40) or state.get("last_auto_run") == t.date().isoformat()):
            continue
        return at.strftime("%Y-%m-%d %H:%M")
    return ""


def scheduler() -> None:
    while True:
        try:
            t = trader.now_cairo()
            st = trader.load_state()
            due = (t.weekday() in (6, 0, 1, 2, 3) and (t.hour, t.minute) >= run_at() and trader.market_hours(t)
                   and st.get("last_auto_run") != t.date().isoformat())
            if due and not trader.STOP.exists() and keys_set() and st.get("budget_set"):
                run_once()
            if not BUSY["what"]:
                st = trader.load_state()
                if check_downloads(st):
                    trader.save_state(st)
            st = trader.load_state()
            today = t.date().isoformat()
            if (t.weekday() in (6, 0, 1, 2, 3) and (t.hour, t.minute) >= (14, 40) and st.get("close_snap") != today
                    and keys_set() and not BUSY["what"]):
                with LOCK:
                    st = trader.load_state()
                    try:
                        with client_factory() as c:
                            snapshot(c, config.load(), st)
                    except Exception as exc:
                        event(st, f"Closing check failed: {type(exc).__name__}", "error")
                    st["close_snap"] = today
                    trader.save_state(st)
        except Exception:
            traceback.print_exc()
        time.sleep(30)


# ----------------------------------------------------------------- web

def status() -> dict:
    s = config.load()
    st = trader.load_state()
    robo, robo_err = None, None
    try:
        robo = trader.load_robo(s.robo_file)
    except SystemExit as e:
        robo_err = str(e)
    try:
        stocks = trader.D.load_stocks(s.stocks_file)
    except SystemExit:
        stocks = []
    key_date = st.get("key_date")
    key_days = None
    if key_date:
        key_days = 7 - (trader.now_cairo().date() - datetime.fromisoformat(key_date).date()).days
    tid = os.environ.get("TRADING_ID", "")
    return {
        "keys": keys_set(), "trading_id": (tid[:2] + "•••" + tid[-2:]) if keys_set() else "", "key_days_left": key_days,
        "paper": s.paper, "budget": s.budget, "max_order": s.max_order, "max_day": s.max_day,
        "robo": robo, "robo_error": robo_err, "stocks": stocks, "stopped": trader.STOP.exists(),
        "busy": BUSY["what"], "busy_detail": BUSY.get("detail"), "next_run": next_run_text(st), "last_check": st.get("last_check"),
        "today": st.get("today", {}), "snapshot": st.get("snapshot"), "events": list(reversed(st.get("events", [])))[:40],
        "pending_robo": st.get("pending_robo"), "budget_set": bool(st.get("budget_set")), "trades_count": len(st.get("trades", [])),
        "run_time": "%02d:%02d" % run_at(), "history_date": st.get("history_date"), "has_prices": trader.PRICES.exists(),
    }


def stop_robo(where: str) -> None:
    """Emergency stop: no more runs, and today's open robo orders are cancelled."""
    trader.STOP.write_text(f"Stopped from {where}.\n", encoding="utf-8")
    st = trader.load_state()
    msgs = []
    ids = [o["order_id"] for o in st.get("today", {}).get("orders", []) if o.get("order_id")]
    if ids and keys_set():
        try:
            with client_factory() as c:
                for oid in ids:
                    try:
                        msgs.append(f"order {oid}: {'cancelled' if c.cancel_order(oid) else 'not open'}")
                    except Exception as exc:
                        msgs.append(f"order {oid}: {type(exc).__name__}")
        except Exception as exc:
            msgs.append(f"could not reach your broker to cancel orders ({type(exc).__name__})")
    event(st, "STOPPED. " + "; ".join(msgs), "warn")
    trader.save_state(st)


def resume_robo() -> None:
    trader.STOP.unlink(missing_ok=True)
    st = trader.load_state()
    event(st, "Resumed.", "info")
    trader.save_state(st)


_PERF = {"key": None, "val": None}


def performance() -> dict:
    s = config.load()
    st = trader.load_state()
    eq = st.get("equity", [])
    trades = st.get("trades", [])
    sells = [t for t in trades if t["side"] == "SELL" and t.get("ret") is not None]
    fees = sum(max(2.0, t["value"] * trader.EGX_FEE) for t in trades)
    out = {"equity": [], "trades": list(reversed(trades))[:500], "stats": {
        "start": eq[0]["date"] if eq else None, "start_value": eq[0]["value"] if eq else None,
        "value": eq[-1]["value"] if eq else None, "ret": (eq[-1]["value"] / eq[0]["value"] - 1) if len(eq) > 1 and eq[0]["value"] else None,
        "trades": len(trades), "sells": len(sells), "win": (sum(1 for t in sells if t["ret"] > 0) / len(sells)) if sells else None,
        "best": max(sells, key=lambda t: t["ret"]) if sells else None, "worst": min(sells, key=lambda t: t["ret"]) if sells else None,
        "fees": fees, "expected_ret": None, "buyhold_ret": None}}
    if len(eq) < 2:
        out["equity"] = eq
        return out
    key = (len(eq), eq[-1]["date"], round(eq[-1]["value"], 2), trader.PRICES.stat().st_mtime if trader.PRICES.exists() else 0)
    if _PERF["key"] == key:
        return {**out, **_PERF["val"]}
    exp, bh = {}, {}
    try:
        robo = trader.load_robo(s.robo_file)
        stocks = trader.D.load_stocks(s.stocks_file)
        data = trader.D.to_data(trader.D.read_csv(trader.PRICES), stocks)
        D = data["dates"]
        s0 = next((i for i, d in enumerate(D) if d >= eq[0]["date"]), None)
        if s0 is not None and len(D) > 210:
            from . import engine
            rules = engine.to_rules(robo, data, s0)
            _, series = engine.backtest(rules, data, s0, initial=eq[0]["value"])
            exp = {p["d"]: p["v"] for p in series}
            base = {k: data["close"][k][s0] for k in data["symbols"] if data["close"][k][s0]}
            for i in range(s0, len(D)):
                rs = [data["close"][k][i] / b for k, b in base.items() if data["close"][k][i]]
                if rs:
                    bh[D[i]] = eq[0]["value"] * sum(rs) / len(rs)
    except (SystemExit, Exception):
        traceback.print_exc()

    def near(m, d):
        ks = [k for k in m if k <= d]
        return m[max(ks)] if ks else None
    series = [{**p, "exp": near(exp, p["date"]), "bh": near(bh, p["date"])} for p in eq]
    stats = dict(out["stats"])
    if series[-1]["exp"]:
        stats["expected_ret"] = series[-1]["exp"] / eq[0]["value"] - 1
    if series[-1]["bh"]:
        stats["buyhold_ret"] = series[-1]["bh"] / eq[0]["value"] - 1
    val = {"equity": series, "stats": stats}
    _PERF.update(key=key, val=val)
    return {**out, **val}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
            return self._send(403, {"error": "forbidden"})
        if self.path in ("/", "/index.html"):
            html = (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
            return self._send(200, html, "text/html")
        if self.path == "/api/status":
            return self._send(200, status())
        if self.path == "/api/performance":
            return self._send(200, performance())
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.headers.get("X-Token") != TOKEN or self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(n, 200_000)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad request"})
        try:
            return self._send(200, self.route(self.path, body))
        except SystemExit as e:
            return self._send(200, {"ok": False, "msg": str(e)})
        except Exception as exc:
            from .__main__ import _key_problem
            return self._send(200, {"ok": False, "msg": _key_problem(exc) or f"{type(exc).__name__}: {exc}"})

    def route(self, path, b):
        s = config.load()
        if path == "/api/setup":
            tid, key = str(b.get("trading_id", "")).strip(), str(b.get("api_key", "")).strip()
            if tid == "__keep__":
                tid = os.environ.get("TRADING_ID", "")
            if not tid or not key:
                return {"ok": False, "msg": "Fill in both."}
            set_env({"TRADING_ID": tid, "API_KEY": key})
            stocks = trader.D.load_stocks(s.stocks_file)
            with client_factory() as c:
                lp = c.live_price(stocks[0])
            st = trader.load_state()
            st["key_date"] = trader.now_cairo().date().isoformat()
            event(st, "Connected to your broker. New key saved.", "info")
            trader.save_state(st)
            return {"ok": True, "msg": f"Connected. {stocks[0]} = {lp.last:.2f} EGP"}
        if path == "/api/robo":
            j = json.loads(str(b.get("text", "")).strip())
            st = trader.load_state()
            import_robo(j, st, "pasted text")
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/robo-switch":
            st = trader.load_state()
            pend = st.get("pending_robo")
            if not pend:
                return {"ok": True}
            if b.get("accept"):
                j = json.loads(Path(pend["file"]).read_text(encoding="utf-8-sig"))
                import_robo(j, st, Path(pend["file"]).name)
            else:
                event(st, f"Kept the current robo (ignored {pend['name']}).", "info")
            st["robo_seen_mtime"] = pend["mtime"]
            st.pop("pending_robo", None)
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/stocks":
            codes = [x.strip().upper() for x in str(b.get("text", "")).replace(",", "\n").splitlines() if x.strip()]
            if not codes:
                return {"ok": False, "msg": "Add at least one stock code."}
            s.stocks_file.write_text("\n".join(codes) + "\n", encoding="utf-8")
            return {"ok": True}
        if path == "/api/limits":
            vals = {k: float(b[k]) for k in ("BUDGET_EGP", "MAX_ORDER_EGP", "MAX_DAY_EGP") if k in b}
            if any(v <= 0 for v in vals.values()):
                return {"ok": False, "msg": "Limits must be above zero."}
            set_env({k: f"{v:g}" for k, v in vals.items()})
            if "BUDGET_EGP" in vals:
                st = trader.load_state()
                st["budget_set"] = True
                trader.save_state(st)
            return {"ok": True}
        if path == "/api/budget":
            try:
                bud = float(b.get("budget", 0))
            except (TypeError, ValueError):
                bud = 0
            if bud < 1000:
                return {"ok": False, "msg": "Use at least 1,000 EGP."}
            try:
                n = int(trader.load_robo(s.robo_file)["vision"].get("maxPos") or 5)
            except Exception:
                n = 5
            per = max(s.min_order, round(bud / max(1, n) * 1.2, -1))
            set_env({"BUDGET_EGP": f"{bud:g}", "MAX_ORDER_EGP": f"{min(bud, per):g}", "MAX_DAY_EGP": f"{bud:g}"})
            st = trader.load_state()
            st["budget_set"] = True
            event(st, f"Budget set to {bud:,.0f} EGP.", "info")
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/runtime":
            try:
                h, m = (int(x) for x in str(b.get("time", "")).split(":"))
            except ValueError:
                return {"ok": False, "msg": "Use a time like 13:30."}
            if not (10, 30) <= (h, m) <= (14, 0):
                return {"ok": False, "msg": "Pick a time between 10:30 and 14:00."}
            set_env({"RUN_TIME": f"{h:02d}:{m:02d}"})
            return {"ok": True}
        if path == "/api/mode":
            real = bool(b.get("real"))
            if real and str(b.get("confirm", "")).strip().upper() != "REAL":
                return {"ok": False, "msg": "Type REAL to confirm."}
            set_env({"EFG_PAPER_TRADING": "false" if real else "true"})
            st = trader.load_state()
            event(st, "Switched to REAL MONEY." if real else "Switched to paper trading.", "warn" if real else "info")
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/stop":
            stop_robo("the dashboard")
            return {"ok": True}
        if path == "/api/resume":
            resume_robo()
            return {"ok": True}
        if path == "/api/plan":
            return {"ok": True, "msg": run_once(send=False)}
        if path == "/api/refresh":
            st = trader.load_state()
            with client_factory() as c:
                snapshot(c, s, st)
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/prices":
            def job():
                BUSY["what"] = "prices"
                st = trader.load_state()
                try:
                    with client_factory() as c:
                        syms = trader.D.load_stocks(s.stocks_file)
                        if b.get("all"):
                            listed = sorted({x.symbol.strip().upper() for x in c.list_by_class("LocalSecurity_IN") if x.symbol and x.symbol.strip()})
                            syms = syms + [x for x in listed if x not in syms]
                        done = [0]
                        def prog(*_):
                            done[0] += 1
                            BUSY["detail"] = f"{done[0]}/{len(syms)}"
                        BUSY["detail"] = f"0/{len(syms)}"
                        rows = trader.D.update_history(c, syms, trader.PRICES, s.history_years, log=prog)
                    st = trader.load_state()
                    st["history_date"] = trader.now_cairo().date().isoformat()
                    where = ""
                    dd = download_dirs()
                    if dd:
                        import shutil
                        shutil.copyfile(trader.PRICES, dd[0] / "EGX prices.csv")
                        where = f" A copy is in your Downloads folder as 'EGX prices.csv' (upload it on the Trading Lab website, Prices page)."
                    event(st, f"Price history updated: {len(rows)} stocks, {sum(len(v) for v in rows.values()):,} prices.{where}", "info")
                except Exception as exc:
                    event(st, f"Price download failed: {type(exc).__name__}: {exc}", "error")
                finally:
                    trader.save_state(st)
                    BUSY["what"] = None
                    BUSY["detail"] = None
            threading.Thread(target=job, daemon=True).start()
            return {"ok": True}
        return {"ok": False, "msg": "Unknown action."}


def serve(open_browser: bool = True, robo_path: str | None = None) -> None:
    config.load()
    st = trader.load_state()
    if robo_path:
        try:
            j = json.loads(Path(robo_path).read_text(encoding="utf-8-sig"))
            import_robo(j, st, Path(robo_path).name)
            st["robo_seen_mtime"] = Path(robo_path).stat().st_mtime
        except (OSError, ValueError, SystemExit) as e:
            print(f"Could not open {robo_path}: {e}")
    check_downloads(st)
    trader.save_state(st)
    threading.Thread(target=scheduler, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    SERVER["srv"] = srv
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Robo Trader is running. Dashboard: {url}")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
