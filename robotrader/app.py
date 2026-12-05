"""The Mo Green program: screens on your own computer (http://127.0.0.1:8765) plus the automatic trading.

It only listens on this computer. Nothing on the internet can open it.
Your account, your broker key and your money details never leave this computer.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import traceback
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, engine, trader
from .config import HOME

PORT = int(os.environ.get("ROBO_PORT", "8765"))
BUILDER_URL = os.environ.get("MOGREEN_BUILDER", "https://claude.ai/artifact/1n3MvzJSRQwNxxCh9FN2WG")
TOKEN = secrets.token_urlsafe(24)
SESSIONS: dict[str, float] = {}
SESSION_HOURS = 12
SERVER = {"srv": None}
LOCK = threading.Lock()
BUSY = {"what": None, "detail": None}
TRADING_DAYS = (6, 0, 1, 2, 3)  # Sunday to Thursday


def run_at() -> tuple[int, int]:
    """Daily trading time, Cairo, from RUN_TIME (10:30 to 14:00). Default 13:30."""
    try:
        h, m = (int(x) for x in os.environ.get("RUN_TIME", "13:30").split(":"))
        if (10, 30) <= (h, m) <= (14, 0):
            return h, m
    except ValueError:
        pass
    return 13, 30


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


# ----------------------------------------------------------------- account (on this computer only)

def _hash(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()


def password_problem(pw: str) -> str | None:
    if len(pw) < 10:
        return "Use at least 10 characters."
    kinds = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    if kinds < 3:
        return "Mix at least three of: small letters, capital letters, numbers, symbols."
    if pw.lower() in ("password123", "mogreen1234", "1234567890", "qwertyuiop"):
        return "That password is too easy to guess."
    return None


def new_session() -> str:
    tok = secrets.token_urlsafe(24)
    SESSIONS[tok] = time.time() + SESSION_HOURS * 3600
    return tok


def session_ok(tok: str | None) -> bool:
    exp = SESSIONS.get(tok or "")
    if not exp or exp < time.time():
        SESSIONS.pop(tok or "", None)
        return False
    return True


# ----------------------------------------------------------------- system files from the builder

def system_sig(r: dict) -> str:
    keys = ("universe", "check", "entry", "exit", "marketExit", "rank", "maxPositions", "cashReserve", "stopLoss",
            "takeProfit", "trailingStop", "maxHoldDays", "liquidity", "topUp", "name")
    return hashlib.sha1(json.dumps({k: r.get(k) for k in keys}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def download_dirs() -> list[Path]:
    dirs = []
    if os.environ.get("ROBO_DOWNLOADS"):
        dirs.append(Path(os.environ["ROBO_DOWNLOADS"]))
    dirs.append(Path.home() / "Downloads")
    if os.environ.get("OneDrive"):
        dirs.append(Path(os.environ["OneDrive"]) / "Downloads")
    return [d for d in dirs if d.is_dir()]


def newest_system_file():
    """The newest system sent from the Mo Green builder into Downloads."""
    best = None
    for d in download_dirs():
        for f in d.glob("*.json"):
            try:
                st = f.stat()
                if st.st_size > 200_000 or time.time() - st.st_mtime > 90 * 86400 or (best and st.st_mtime <= best[1]):
                    continue
                j = json.loads(f.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(j, dict) and j.get("kind") == "mogreen-system":
                best = (f, st.st_mtime, j)
    return best


def import_system(j: dict, state: dict, source: str) -> None:
    s = config.load()
    tmp = HOME / "robo.json.new"
    tmp.write_text(json.dumps(j, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        trader.load_robo(tmp)
    except SystemExit:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(s.robo_file)
    state["last_check"] = None
    state.pop("pending_system", None)
    event(state, f"System loaded: {j.get('name') or 'my system'}.", "info")


def check_downloads(state: dict) -> bool:
    """Takes the first system by itself; for a newer, different one it asks on the home screen."""
    found = newest_system_file()
    if not found:
        return False
    f, mtime, j = found
    if mtime <= state.get("system_seen_mtime", 0) or (state.get("pending_system") or {}).get("mtime") == mtime:
        return False
    s = config.load()
    current = None
    if s.robo_file.exists():
        try:
            current = trader.load_robo(s.robo_file)
        except SystemExit:
            current = None
    if current is None or not state.get("live"):
        try:
            import_system(j, state, f.name)
        except SystemExit as e:
            event(state, f"Found {f.name} but could not use it: {e}", "error")
        state["system_seen_mtime"] = mtime
    elif system_sig(current) == system_sig(j):
        state["system_seen_mtime"] = mtime
    else:
        state["pending_system"] = {"file": str(f), "name": j.get("name") or f.stem, "mtime": mtime}
    return True


# ----------------------------------------------------------------- events and portfolio

def event(state: dict, text: str, kind: str = "info") -> None:
    now = trader.now_cairo().strftime("%Y-%m-%d %H:%M")
    ev = state.setdefault("events", [])
    if ev and ev[-1]["text"] == text and ev[-1]["t"] == now:
        return
    state.setdefault("events", []).append({"t": trader.now_cairo().strftime("%Y-%m-%d %H:%M"), "kind": kind, "text": text})
    state["events"] = state["events"][-80:]


def any_symbol() -> str:
    rows = trader.D.read_csv(trader.PRICES) if trader.PRICES.exists() else {}
    return "COMI" if not rows or "COMI" in rows else sorted(rows)[0]


def available_cash(client) -> float:
    try:
        return float(client.buying_power(any_symbol()).buying_power)
    except Exception:
        return float(client.portfolio().total_cash)


def snapshot(client, s, state) -> None:
    pos, _ = client.positions_split()
    meta = state.get("meta", {})
    rows = []
    for p in pos:
        if not p.symbol or p.quantity <= 0:
            continue
        rows.append({"sym": p.symbol, "qty": p.quantity, "avg": p.average_price, "price": p.market_price,
                     "value": p.quantity * (p.market_price or 0), "pnl_pct": p.unrealized_pnl_pct, "mine": p.symbol in meta})
    cash = available_cash(client)
    sys_value = sum(r["value"] for r in rows if r["mine"])
    sys_cash = max(0.0, min(cash, s.budget - sys_value))
    state["snapshot"] = {"time": trader.now_cairo().strftime("%Y-%m-%d %H:%M"), "positions": rows, "cash": cash,
                         "sys_value": sys_value, "sys_cash": sys_cash}
    today = trader.now_cairo().date().isoformat()
    point = {"date": today, "value": sys_value + sys_cash, "stocks": sys_value, "cash": sys_cash}
    eq = state.setdefault("equity", [])
    if eq and eq[-1]["date"] == today:
        eq[-1] = point
    else:
        eq.append(point)


# ----------------------------------------------------------------- runs

def run_once(force: bool = False, send: bool = True) -> str:
    """One trading run. With send=False it only returns what it would do."""
    s = config.load()
    with LOCK:
        BUSY["what"] = "run" if send else "plan"
        state = trader.load_state()
        ev0 = list(state.get("events", []))
        try:
            if send and trader.STOP.exists():
                return "Stopped."
            if not keys_set():
                return "Broker key missing."
            with client_factory() as c:
                if send and not force and c.market_status() == "closed":
                    event(state, "EGX is closed today. No trading.", "info")
                    state["last_auto_run"] = trader.now_cairo().date().isoformat()
                    return "Market closed."
                plan = trader.build_plan(c, s, state)
                text = trader.describe(plan, s)
                if not send:
                    return text
                if plan.orders:
                    results = trader.execute(c, plan, s, state)
                    event(state, "\n".join(results), "trade")
                else:
                    event(state, "Checked the rules: no trades today." if plan.check_day else "Checked the stops: no trades today.", "info")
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
        if day.weekday() not in TRADING_DAYS:
            continue
        ra = run_at()
        at = day.replace(hour=ra[0], minute=ra[1], second=0, microsecond=0)
        if d == 0 and (at < t - timedelta(minutes=40) or state.get("last_auto_run") == t.date().isoformat()):
            continue
        return at.strftime("%Y-%m-%d %H:%M")
    return ""


def download_prices(all_stocks: bool = True) -> None:
    """Downloads daily prices (close, high, low, volume) for every EGX stock, in the background."""
    if BUSY["what"] == "prices":
        return

    def job():
        BUSY["what"] = "prices"
        s = config.load()
        st = trader.load_state()
        try:
            with client_factory() as c:
                have = sorted(trader.D.read_csv(trader.PRICES))
                syms = list(have)
                if all_stocks:
                    listed = sorted({x.symbol.strip().upper() for x in c.list_by_class("LocalSecurity_IN") if x.symbol and x.symbol.strip()})
                    syms = sorted(set(syms) | set(listed))
                syms = [x for x in syms if "_R" not in x]  # leave out subscription rights
                done = [0]

                def prog(*_):
                    done[0] += 1
                    BUSY["detail"] = f"{done[0]}/{len(syms)}"
                BUSY["detail"] = f"0/{len(syms)}"
                rows = trader.D.update_history(c, syms, trader.PRICES, s.history_years, log=prog)
            st = trader.load_state()
            st["history_date"] = trader.now_cairo().date().isoformat()
            event(st, f"Prices updated: {len(rows)} stocks.", "info")
        except Exception as exc:
            st = trader.load_state()
            event(st, f"Price update failed: {type(exc).__name__}: {exc}", "error")
        finally:
            trader.save_state(st)
            BUSY["what"] = None
            BUSY["detail"] = None
    threading.Thread(target=job, daemon=True).start()


def scheduler() -> None:
    while True:
        try:
            t = trader.now_cairo()
            today = t.date().isoformat()
            st = trader.load_state()
            trading_day = t.weekday() in TRADING_DAYS
            live = bool(st.get("live")) and keys_set() and not trader.STOP.exists()
            # 1. Prices for every stock, once a day after the open (about 20 minutes, in the background).
            if live and trading_day and (t.hour, t.minute) >= (10, 5) and st.get("history_date") != today and not BUSY["what"]:
                download_prices()
            # 2. The daily trading run at the chosen time.
            due = trading_day and (t.hour, t.minute) >= run_at() and trader.market_hours(t) and st.get("last_auto_run") != today
            if due and live and BUSY["what"] != "prices":
                run_once()
            # 3. Portfolio and prices refresh every hour during trading hours, and once after the close.
            hour_key = f"{today} {t.hour:02d}"
            in_hours = trading_day and (10, 0) <= (t.hour, t.minute) <= (14, 30)
            after_close = trading_day and (t.hour, t.minute) >= (14, 40) and st.get("close_snap") != today
            if live and not BUSY["what"] and ((in_hours and st.get("hour_snap") != hour_key) or after_close):
                with LOCK:
                    st = trader.load_state()
                    try:
                        with client_factory() as c:
                            snapshot(c, config.load(), st)
                    except Exception as exc:
                        event(st, f"Portfolio refresh failed: {type(exc).__name__}", "error")
                    st["hour_snap"] = hour_key
                    if after_close:
                        st["close_snap"] = today
                    trader.save_state(st)
            # 4. A new system from the builder.
            if not BUSY["what"]:
                st = trader.load_state()
                if check_downloads(st):
                    trader.save_state(st)
        except Exception:
            traceback.print_exc()
        time.sleep(30)


# ----------------------------------------------------------------- screens' data

def stage(st: dict, system) -> str:
    if not st.get("account"):
        return "welcome"
    if not system:
        return "build"
    if not st.get("live"):
        return "system"
    return "home"


def status() -> dict:
    s = config.load()
    st = trader.load_state()
    system, sys_err = None, None
    try:
        system = trader.load_robo(s.robo_file)
    except SystemExit as e:
        if s.robo_file.exists():
            sys_err = str(e)
    key_days = None
    if st.get("key_date"):
        key_days = 7 - (trader.now_cairo().date() - datetime.fromisoformat(st["key_date"]).date()).days
    acc = st.get("account") or {}
    return {
        "stage": stage(st, system), "name": acc.get("name"), "builder": BUILDER_URL,
        "keys": keys_set(), "key_days_left": key_days, "paper": s.paper,
        "budget": s.budget, "live": bool(st.get("live")), "live_since": st.get("live_since"),
        "system": system, "system_error": sys_err, "stopped": trader.STOP.exists(),
        "busy": BUSY["what"], "busy_detail": BUSY.get("detail"), "next_run": next_run_text(st), "last_check": st.get("last_check"),
        "snapshot": st.get("snapshot"), "events": list(reversed(st.get("events", [])))[:40],
        "pending_system": st.get("pending_system"), "trades_count": len(st.get("trades", [])),
        "run_time": "%02d:%02d" % run_at(), "history_date": st.get("history_date"), "has_prices": trader.PRICES.exists(),
        "now": trader.now_cairo().strftime("%Y-%m-%d %H:%M"),
    }


def stop_trading(where: str) -> None:
    """Emergency stop: no more trading, and today's open orders are cancelled."""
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
    event(st, "Stopped." + (" " + "; ".join(msgs) if msgs else ""), "warn")
    trader.save_state(st)


def resume_trading() -> None:
    trader.STOP.unlink(missing_ok=True)
    st = trader.load_state()
    event(st, "Trading resumed.", "info")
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
        "fees": fees, "expected_ret": None, "buyhold_ret": None}}
    if len(eq) < 2:
        out["equity"] = eq
        return out
    key = (len(eq), eq[-1]["date"], round(eq[-1]["value"], 2), trader.PRICES.stat().st_mtime if trader.PRICES.exists() else 0)
    if _PERF["key"] == key:
        return {**out, **_PERF["val"]}
    exp, bh = {}, {}
    try:
        system = trader.load_robo(s.robo_file)
        rows = trader.D.read_csv(trader.PRICES)
        data = trader.D.to_data(rows, trader.universe_of(system, rows))
        D = data["dates"]
        s0 = next((i for i, d in enumerate(D) if d >= eq[0]["date"]), None)
        if s0 is not None:
            _, series = engine.backtest(system, data, s0, initial=eq[0]["value"])
            exp = {p["d"]: p["v"] for p in series}
            m = engine.market_index(data, data["symbols"])
            for i in range(s0, len(D)):
                bh[D[i]] = eq[0]["value"] * m[i] / m[s0]
    except (SystemExit, Exception):
        traceback.print_exc()

    def near(mp, d):
        ks = [k for k in mp if k <= d]
        return mp[max(ks)] if ks else None
    series = [{**p, "exp": near(exp, p["date"]), "bh": near(bh, p["date"])} for p in eq]
    stats = dict(out["stats"])
    if series[-1]["exp"]:
        stats["expected_ret"] = series[-1]["exp"] / eq[0]["value"] - 1
    if series[-1]["bh"]:
        stats["buyhold_ret"] = series[-1]["bh"] / eq[0]["value"] - 1
    val = {"equity": series, "stats": stats}
    _PERF.update(key=key, val=val)
    return {**out, **val}


# ----------------------------------------------------------------- web server

OPEN_PATHS = {"/api/hello", "/api/account/create", "/api/account/login", "/api/account/reset"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _local(self) -> bool:
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "forbidden"})
        if self.path in ("/", "/index.html"):
            html = (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
            return self._send(200, html, "text/html")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.headers.get("X-Token") != TOKEN or not self._local():
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(n, 300_000)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad request"})
        if self.path not in OPEN_PATHS and not session_ok(self.headers.get("X-Session")):
            return self._send(200, {"ok": False, "locked": True, "msg": "Please sign in."})
        try:
            return self._send(200, self.route(self.path, body))
        except SystemExit as e:
            return self._send(200, {"ok": False, "msg": str(e)})
        except Exception as exc:
            from .__main__ import _key_problem
            traceback.print_exc()
            return self._send(200, {"ok": False, "msg": _key_problem(exc) or f"{type(exc).__name__}: {exc}"})

    def route(self, path, b):
        s = config.load()
        st = trader.load_state()
        acc = st.get("account")

        # ---- account
        if path == "/api/hello":
            preview = None
            if not acc:  # a new user: show the system they built on the website, if it is already in Downloads
                if not BUSY["what"] and check_downloads(st):
                    trader.save_state(st)
                try:
                    y = trader.load_robo(s.robo_file)
                    preview = {"name": y.get("name"), "summary": y.get("summary")}
                except SystemExit:
                    preview = None
            return {"ok": True, "has_account": bool(acc), "name": (acc or {}).get("name"), "session": session_ok(self.headers.get("X-Session")),
                    "system": preview, "builder": BUILDER_URL}
        if path == "/api/account/create":
            if acc:
                return {"ok": False, "msg": "There is already an account on this computer. Sign in."}
            name = str(b.get("name", "")).strip()[:40]
            mobile = re.sub(r"[^\d+]", "", str(b.get("mobile", "")))[:16]
            email = str(b.get("email", "")).strip()[:120]
            pw = str(b.get("password", ""))
            if not name:
                return {"ok": False, "msg": "What should I call you?"}
            if len(re.sub(r"\D", "", mobile)) < 10:
                return {"ok": False, "msg": "Check your mobile number."}
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                return {"ok": False, "msg": "Check your email address."}
            prob = password_problem(pw)
            if prob:
                return {"ok": False, "msg": prob}
            salt = secrets.token_hex(16)
            st["account"] = {"name": name, "mobile": mobile, "email": email, "salt": salt, "hash": _hash(pw, salt),
                             "created": trader.now_cairo().strftime("%Y-%m-%d %H:%M")}
            event(st, f"Welcome, {name}.", "info")
            trader.save_state(st)
            return {"ok": True, "session": new_session()}
        if path == "/api/account/login":
            if not acc:
                return {"ok": False, "msg": "No account on this computer yet."}
            fails = st.get("login_fails", 0)
            wait = st.get("login_wait_until", 0)
            if time.time() < wait:
                return {"ok": False, "msg": f"Too many tries. Wait {int(wait - time.time()) + 1} seconds."}
            if hmac.compare_digest(_hash(str(b.get("password", "")), acc["salt"]), acc["hash"]):
                st["login_fails"] = 0
                trader.save_state(st)
                return {"ok": True, "session": new_session()}
            fails += 1
            st["login_fails"] = fails
            if fails >= 5:
                st["login_wait_until"] = time.time() + 60 * (fails - 4)
            trader.save_state(st)
            return {"ok": False, "msg": "Wrong password."}
        if path == "/api/account/reset":
            # Forgot password: removes the account AND the broker key from this computer. Your money is not touched.
            if str(b.get("confirm", "")).strip().upper() != "RESET":
                return {"ok": False, "msg": "Type RESET to confirm."}
            stop_trading("a password reset")
            st = trader.load_state()
            st.pop("account", None)
            st["live"] = False
            st["login_fails"] = 0
            event(st, "Account reset on this computer. The broker key was removed. Trading is stopped.", "warn")
            trader.save_state(st)
            set_env({"TRADING_ID": "your-trading-id", "API_KEY": "your-api-key"})
            SESSIONS.clear()
            return {"ok": True}
        if path == "/api/account/logout":
            SESSIONS.pop(self.headers.get("X-Session") or "", None)
            return {"ok": True}

        # ---- screens
        if path == "/api/status":
            return {"ok": True, **status()}
        if path == "/api/performance":
            return {"ok": True, **performance()}

        # ---- the system
        if path == "/api/system/paste":
            j = json.loads(str(b.get("text", "")).strip())
            import_system(j, st, "pasted text")
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/system/switch":
            pend = st.get("pending_system")
            if pend:
                if b.get("accept"):
                    j = json.loads(Path(pend["file"]).read_text(encoding="utf-8-sig"))
                    import_system(j, st, Path(pend["file"]).name)
                else:
                    event(st, f"Kept the current system (ignored {pend['name']}).", "info")
                st["system_seen_mtime"] = pend["mtime"]
                st.pop("pending_system", None)
                trader.save_state(st)
            return {"ok": True}
        if path == "/api/system/check":
            if check_downloads(st):
                trader.save_state(st)
            return {"ok": True}

        # ---- going live
        if path == "/api/connect":
            tid, key = str(b.get("trading_id", "")).strip(), str(b.get("api_key", "")).strip()
            if tid == "__keep__":
                tid = os.environ.get("TRADING_ID", "")
            if not tid or not key:
                return {"ok": False, "msg": "Fill in both."}
            set_env({"TRADING_ID": tid, "API_KEY": key, "EFG_PAPER_TRADING": "false"})
            with client_factory() as c:
                cash = available_cash(c)
            st = trader.load_state()
            st["key_date"] = trader.now_cairo().date().isoformat()
            st["available"] = cash
            event(st, "Connected to your broker.", "info")
            trader.save_state(st)
            return {"ok": True, "cash": cash}
        if path == "/api/golive":
            if str(b.get("confirm", "")).strip().upper() not in ("YES", "نعم"):
                return {"ok": False, "msg": "Type YES to confirm."}
            if not keys_set():
                return {"ok": False, "msg": "Connect your broker first."}
            system = trader.load_robo(s.robo_file)
            try:
                amount = float(b.get("amount", 0))
            except (TypeError, ValueError):
                amount = 0
            if amount < 1000:
                return {"ok": False, "msg": "Use at least 1,000 EGP."}
            with client_factory() as c:
                cash = available_cash(c)
            if amount > cash + 1:
                return {"ok": False, "msg": f"Your account has {cash:,.0f} EGP available. Choose that or less."}
            n = engine.normalize(system)["maxPositions"]
            per = max(s.min_order, round(amount / n * 1.2, -1))
            set_env({"BUDGET_EGP": f"{amount:g}", "MAX_ORDER_EGP": f"{min(amount, per):g}", "MAX_DAY_EGP": f"{amount:g}",
                     "EFG_PAPER_TRADING": "false", "MODE": "auto"})
            if b.get("time"):
                h, m = (int(x) for x in str(b["time"]).split(":"))
                if (10, 30) <= (h, m) <= (14, 0):
                    set_env({"RUN_TIME": f"{h:02d}:{m:02d}"})
            st = trader.load_state()
            st["live"] = True
            st["live_since"] = trader.now_cairo().date().isoformat()
            st["last_check"] = None
            event(st, f"Live with {amount:,.0f} EGP. Mo Green trades your system every trading day at {'%02d:%02d' % run_at()}.", "warn")
            trader.save_state(st)
            trader.STOP.unlink(missing_ok=True)
            if not trader.PRICES.exists() or st.get("history_date") != trader.now_cairo().date().isoformat():
                download_prices()
            return {"ok": True}
        if path == "/api/amount":
            amount = float(b.get("amount", 0))
            if amount < 1000:
                return {"ok": False, "msg": "Use at least 1,000 EGP."}
            with client_factory() as c:
                cash = available_cash(c)
            sys_value = (st.get("snapshot") or {}).get("sys_value", 0)
            if amount > cash + sys_value + 1:
                return {"ok": False, "msg": f"That is more than your available money ({cash + sys_value:,.0f} EGP)."}
            system = trader.load_robo(s.robo_file)
            n = engine.normalize(system)["maxPositions"]
            set_env({"BUDGET_EGP": f"{amount:g}", "MAX_ORDER_EGP": f"{min(amount, max(s.min_order, round(amount / n * 1.2, -1))):g}",
                     "MAX_DAY_EGP": f"{amount:g}"})
            event(st, f"Amount changed to {amount:,.0f} EGP.", "info")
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
        if path == "/api/stop":
            stop_trading("the home screen")
            return {"ok": True}
        if path == "/api/resume":
            resume_trading()
            return {"ok": True}
        if path == "/api/plan":
            return {"ok": True, "msg": run_once(send=False)}
        if path == "/api/refresh":
            with client_factory() as c:
                snapshot(c, s, st)
            trader.save_state(st)
            return {"ok": True}
        if path == "/api/prices":
            download_prices(all_stocks=True)
            return {"ok": True}
        if path == "/api/prices/export":
            dd = download_dirs()
            if not dd or not trader.PRICES.exists():
                return {"ok": False, "msg": "No prices to export yet."}
            import shutil
            shutil.copyfile(trader.PRICES, dd[0] / "EGX prices.csv")
            return {"ok": True}
        return {"ok": False, "msg": "Unknown action."}


def serve(open_browser: bool = True, robo_path: str | None = None) -> None:
    config.load()
    st = trader.load_state()
    if robo_path:
        try:
            j = json.loads(Path(robo_path).read_text(encoding="utf-8-sig"))
            import_system(j, st, Path(robo_path).name)
            st["system_seen_mtime"] = Path(robo_path).stat().st_mtime
        except (OSError, ValueError, SystemExit) as e:
            print(f"Could not open {robo_path}: {e}")
    check_downloads(st)
    trader.save_state(st)
    threading.Thread(target=scheduler, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    SERVER["srv"] = srv
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Mo Green is running: {url}")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
