"""Robo Trader: runs a robo built on the Trading Lab website on your own EFG Hermes account.

Commands (run them as: uv run robotrader <command>):
  check           Test your keys and settings. Sends nothing.
  prices          Download daily price history for your approved stocks into prices.csv.
  plan            Show what your robo would do right now. Sends nothing.
  run             The real thing: check the rules, ask you on Telegram, place the orders.
  stop            Emergency stop: block all future runs and cancel today's open orders.
  resume          Allow runs again after a stop.
  telegram-setup  Find your Telegram chat ID after you message your bot.
  backtest YEAR   Test the robo on prices.csv from January YEAR, like the website does.
  app             Open the dashboard and run the robo automatically every trading day.
"""
from __future__ import annotations

import sys

from . import config, trader
from .trader import STOP, load_state, save_state


def _client():
    from younit import Client
    return Client()


def _key_problem(exc: Exception) -> str | None:
    text = f"{type(exc).__name__}: {exc}"
    if any(w in text for w in ("InvalidCredentials", "Unauthorized", "TokenExpired", "AuthError", "expired", "revoked")):
        return ("Your broker key was refused. Keys expire 7 days after you create them. Create a new key on your broker's "
                "website (EFG ONE, API Key page) and paste it in the app's Settings, then try again.")
    if "Missing credentials" in text or "TRADING_ID" in text:
        return "Your keys are missing. Open the .env file and fill in TRADING_ID and API_KEY."
    return None


def cmd_check(s):
    print(f"Mode: {'PAPER (simulated, nothing real is sent)' if s.paper else 'REAL MONEY'} · approvals: {s.mode}")
    print(f"Budget for the robo: {s.budget:,.0f} EGP · per-order cap {s.max_order:,.0f} · daily cap {s.max_day:,.0f}")
    robo = trader.load_robo(s.robo_file)
    stocks = trader.D.load_stocks(s.stocks_file)
    print(f"Robo: {robo.get('name') or '(no name)'} · approved stocks: {', '.join(stocks)}")
    print(f"Telegram: {'set up' if s.telegram else 'not set up (approvals will be asked in this window instead)'}")
    with _client() as c:
        q = c.live_price(stocks[0])
        print(f"Live price check: {stocks[0]} = {q.last:.2f} EGP (source {q.source})")
        bp = c.buying_power(stocks[0])
        print(f"Buying power: {bp.buying_power:,.2f} EGP")
        pos, _ = c.positions_split()
        print(f"Stock positions in the account: {len(pos)}")
        print(f"Market now: {c.market_status()}")
        if not s.paper and hasattr(c, "device_status"):
            print(f"This computer's trading status: {c.device_status()}  (the first real order enrolls it, with one Windows prompt)")
    print("All good.")


def cmd_prices(s):
    stocks = trader.D.load_stocks(s.stocks_file)
    with _client() as c:
        rows = trader.D.update_history(c, stocks, trader.PRICES, s.history_years)
    st = load_state()
    st["history_date"] = trader.now_cairo().date().isoformat()
    save_state(st)
    n = sum(len(v) for v in rows.values())
    print(f"Saved {n:,} prices to prices.csv. You can also upload this file in the website's Prices tab.")


def cmd_plan(s):
    st = load_state()
    with _client() as c:
        plan = trader.build_plan(c, s, st)
    print(trader.describe(plan, s))
    print("\n(This was only a plan. Nothing was sent.)")


def cmd_run(s, force=False):
    from .telegram import Telegram
    tg = Telegram(s.tg_token, s.tg_chat) if s.telegram else None
    say = tg.send if tg else print
    if STOP.exists():
        say("🛑 Robo is stopped (STOP file). Run 'resume' to allow trading again.")
        return
    t = trader.now_cairo()
    if not force and not trader.market_hours(t):
        print(f"Market is closed now ({t:%A %H:%M} Cairo). Nothing to do.")
        return
    st = load_state()
    with _client() as c:
        if not force and c.market_status() == "closed":
            print("EGX says the market is closed today (holiday?). Nothing to do.")
            return
        plan = trader.build_plan(c, s, st)
        text = trader.describe(plan, s)
        if not plan.orders:
            if plan.check_day:
                st["last_check"] = plan.today
                say(text)
            else:
                print(text)
            save_state(st)
            return
        answer = "yes"
        if s.mode == "approve":
            if tg:
                answer = tg.ask(text + "\n\nApprove these orders?", s.approval_minutes)
            elif sys.stdin and sys.stdin.isatty():
                print(text)
                answer = "yes" if input("\nApprove these orders? Type yes to send: ").strip().lower() == "yes" else "no"
            else:
                answer = None
                print(text + "\n\nNo Telegram set up and nobody at the keyboard, so nothing was sent.")
        if answer == "yes":
            results = trader.execute(c, plan, s, st)
            if plan.check_day:
                st["last_check"] = plan.today
            say("📨 Orders:\n" + "\n".join(results))
        elif answer == "no":
            if plan.check_day:
                st["last_check"] = plan.today
            say("❌ Skipped. Nothing was sent.")
        st.setdefault("log", []).append({"date": plan.today, "orders": len(plan.orders), "answer": answer})
        save_state(st)


def cmd_stop(s):
    STOP.write_text("Delete this file (or run 'resume') to allow trading again.\n", encoding="utf-8")
    print("🛑 Stopped. No run will place orders until you run 'resume'.")
    st = load_state()
    ids = [o["order_id"] for o in st.get("today", {}).get("orders", []) if o.get("order_id")]
    if ids:
        with _client() as c:
            for oid in ids:
                try:
                    print(f"Cancel order {oid}: {'done' if c.cancel_order(oid) else 'not open (maybe already filled)'}")
                except Exception as exc:
                    print(f"Cancel order {oid}: {type(exc).__name__}: {exc}")
    print("To sell what the robo holds, use your broker's app yourself.")


def cmd_resume(s):
    if STOP.exists():
        STOP.unlink()
    print("✅ Trading allowed again.")


def cmd_telegram_setup(s):
    from .telegram import find_chat_id
    if not s.tg_token:
        raise SystemExit("First put TELEGRAM_BOT_TOKEN=... in .env (from @BotFather), send your bot any message, then run this again.")
    found = find_chat_id(s.tg_token)
    if not found:
        print("No messages found. Open your bot in Telegram, press Start or send 'hi', then run this again.")
    for cid, name in found:
        print(f"Chat ID {cid}  ({name})  → put TELEGRAM_CHAT_ID={cid} in .env")


def cmd_backtest(s, year):
    from . import engine
    robo = trader.load_robo(s.robo_file)
    stocks = trader.D.load_stocks(s.stocks_file)
    data = trader.D.to_data(trader.D.read_csv(trader.PRICES), stocks)
    s0 = next((i for i, d in enumerate(data["dates"]) if d[:4] == str(year)), None)
    if s0 is None:
        raise SystemExit(f"prices.csv has no data for {year}. Run 'prices' first.")
    rules = engine.to_rules(robo, data, s0)
    book, series = engine.backtest(rules, data, s0, initial=1000)
    print(f"EGP 1,000 from {data['dates'][s0]} → {series[-1]['v']:,.0f} by {series[-1]['d']} · {len(book.trades)} trades · fees {book.fees:,.0f}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    s = config.load()
    cmd = argv[0]
    try:
        if cmd == "check":
            cmd_check(s)
        elif cmd == "prices":
            cmd_prices(s)
        elif cmd == "plan":
            cmd_plan(s)
        elif cmd == "run":
            cmd_run(s, force="--force" in argv)
        elif cmd == "stop":
            cmd_stop(s)
        elif cmd == "resume":
            cmd_resume(s)
        elif cmd == "telegram-setup":
            cmd_telegram_setup(s)
        elif cmd == "app":
            from .app import serve
            files = [x for x in argv[1:] if not x.startswith("--")]
            serve(open_browser="--no-browser" not in argv, robo_path=files[0] if files else None)
        elif cmd == "backtest":
            cmd_backtest(s, argv[1] if len(argv) > 1 else "2022")
        else:
            print(f"Unknown command '{cmd}'.\n{__doc__}")
            return 2
    except SystemExit:
        raise
    except Exception as exc:
        msg = _key_problem(exc) or f"Something went wrong: {type(exc).__name__}: {exc}"
        print(msg)
        if s.telegram and cmd == "run":
            from .telegram import Telegram
            Telegram(s.tg_token, s.tg_chat).send("⚠️ " + msg)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
