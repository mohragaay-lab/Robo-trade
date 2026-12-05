"""Mo Green: builds nothing here; it runs the trading system you built in the Mo Green builder, on your own broker account.

Commands (for developers; normal users just open the Mo Green program):
  app             Open Mo Green and trade automatically every trading day (the default).
  plan            Show what your system would do right now. Sends nothing.
  stop            Emergency stop: block all trading and cancel today's open orders.
  resume          Allow trading again after a stop.
  backtest YEAR   Test your system on the downloaded prices from January YEAR.
"""
from __future__ import annotations

import sys

from . import config, trader
from .trader import STOP, load_state


def _client():
    from younit import Client
    return Client()


def _key_problem(exc: Exception) -> str | None:
    text = f"{type(exc).__name__}: {exc}"
    if any(w in text for w in ("InvalidCredentials", "Unauthorized", "TokenExpired", "AuthError", "expired", "revoked")):
        return ("Your broker key was refused. Keys expire 7 days after you create them. Create a new key on younit.io "
                "and paste it in Mo Green's Settings, then try again.")
    if "Missing credentials" in text or "TRADING_ID" in text:
        return "Your broker key is missing. Open Mo Green and connect your broker."
    return None


def cmd_plan(s):
    st = load_state()
    with _client() as c:
        plan = trader.build_plan(c, s, st)
    print(trader.describe(plan, s))
    print("\n(This was only a plan. Nothing was sent.)")


def cmd_stop(s):
    from .app import stop_trading
    stop_trading("the command line")
    print("Stopped. Nothing will be traded until you resume.")


def cmd_resume(s):
    STOP.unlink(missing_ok=True)
    print("Trading allowed again.")


def cmd_backtest(s, year):
    from . import engine
    system = trader.load_robo(s.robo_file)
    rows = trader.D.read_csv(trader.PRICES)
    data = trader.D.to_data(rows, trader.universe_of(system, rows))
    s0 = next((i for i, d in enumerate(data["dates"]) if d[:4] == str(year)), None)
    if s0 is None:
        raise SystemExit(f"No prices for {year}. Update prices in Mo Green first.")
    book, series = engine.backtest(system, data, s0, initial=10000)
    print(f"EGP 10,000 from {data['dates'][s0]} -> {series[-1]['v']:,.0f} by {series[-1]['d']} · {len(book.trades)} trades · fees {book.fees:,.0f}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    s = config.load()
    cmd = argv[0] if argv else "app"
    try:
        if cmd == "app":
            from .app import serve
            files = [x for x in argv[1:] if not x.startswith("--")]
            serve(open_browser="--no-browser" not in argv, robo_path=files[0] if files else None)
        elif cmd == "plan":
            cmd_plan(s)
        elif cmd == "stop":
            cmd_stop(s)
        elif cmd == "resume":
            cmd_resume(s)
        elif cmd == "backtest":
            cmd_backtest(s, argv[1] if len(argv) > 1 else "2022")
        else:
            print(f"Unknown command '{cmd}'.\n{__doc__}")
            return 2
    except SystemExit:
        raise
    except Exception as exc:
        print(_key_problem(exc) or f"Something went wrong: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
