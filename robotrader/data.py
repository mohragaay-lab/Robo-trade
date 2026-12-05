"""Daily price history: download from EFG, keep in prices.csv, turn into the engine's format."""
from __future__ import annotations

import csv
import time
from datetime import date, timedelta
from pathlib import Path


def load_stocks(path: Path) -> list[str]:
    if not path.exists():
        raise SystemExit(f"Missing {path.name}. Put one approved stock code per line in it (for example COMI).")
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.split("#")[0].strip().upper()
        if s and s not in out:
            out.append(s)
    if not out:
        raise SystemExit(f"{path.name} has no stock codes.")
    return out


def _f(x):
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def read_csv(path: Path) -> dict[str, dict[str, tuple]]:
    """{SYM: {date: (close, high, low, volume)}}; older files with only Close give None for the rest."""
    rows: dict[str, dict[str, tuple]] = {}
    if not path.exists():
        return rows
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            c = _f(r.get("Close"))
            if not c or c <= 0 or not r.get("Symbol") or not r.get("Date"):
                continue
            rows.setdefault(r["Symbol"], {})[r["Date"]] = (c, _f(r.get("High")), _f(r.get("Low")), _f(r.get("Volume")))
    return rows


def write_csv(path: Path, rows: dict[str, dict[str, tuple]]) -> None:
    tmp = path.with_suffix(".tmp")
    fmt = lambda x: "" if x is None else (int(x) if float(x).is_integer() else x)
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Symbol", "Close", "High", "Low", "Volume"])
        for sym in sorted(rows):
            for d in sorted(rows[sym]):
                x = rows[sym][d]
                if not isinstance(x, (tuple, list)):
                    x = (x, None, None, None)
                w.writerow([d, sym, x[0], fmt(x[1]), fmt(x[2]), fmt(x[3])])
    tmp.replace(path)


def update_history(client, symbols: list[str], path: Path, years: int, log=print) -> dict:
    """Fetch daily close, high, low and volume for each stock. Only the missing days are fetched after the first time."""
    from younit import ChartPeriod  # imported here so tests can run without the SDK

    rows = read_csv(path)
    today = date.today()
    for n, sym in enumerate(symbols):
        have = rows.get(sym, {})
        complete = bool(have) and all(v[3] is not None for v in have.values())
        start = (max(date.fromisoformat(max(have)) - timedelta(days=10), today - timedelta(days=365 * years))
                 if complete else today - timedelta(days=365 * years))
        try:
            candles = client.historical_prices(sym, period=ChartPeriod.DAY, date_from=str(start), date_to=str(today))
        except Exception as exc:  # one bad symbol should not stop the rest
            log(f"  {sym}: could not download prices ({type(exc).__name__}: {exc})")
            continue
        got = 0
        for c in candles:
            if c.timestamp and c.close and c.close > 0:
                vol = getattr(c, "volume", None)
                rows.setdefault(sym, {})[c.timestamp.date().isoformat()] = (
                    float(c.close), _f(getattr(c, "high", None)), _f(getattr(c, "low", None)), None if vol is None else float(vol))
                got += 1
        log(f"  {sym}: {got} days")
        if n < len(symbols) - 1:
            time.sleep(3.5)  # price history is limited to 20 requests a minute
    write_csv(path, rows)
    return rows


def to_data(rows: dict, symbols: list[str]) -> dict:
    """Same shape as the website engine: aligned dates, prices carried over days without trades."""
    from . import engine
    keep = {s: rows[s] for s in symbols if rows.get(s)}
    if not keep:
        return {"symbols": [], "dates": [], "close": {}, "high": {}, "low": {}, "volume": {}, "hasVol": False}
    return engine.from_rows(keep)
