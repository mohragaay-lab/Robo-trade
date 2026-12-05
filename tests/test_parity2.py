"""Both engines (website JavaScript and this program's Python) must make exactly the same trades.
Runs many random systems over made-up OHLCV data with late listings, missing days and thin stocks."""
import json, random, subprocess, sys, pathlib, math
HERE = pathlib.Path(__file__).parent; ROOT = HERE.parent; sys.path.insert(0, str(ROOT))
from robotrader import engine as E
import tempfile
JS = HERE / "engine.js"  # a copy of the website engine (mogreen/engine.js)
TMP = pathlib.Path(tempfile.gettempdir())

def make_data(seed=7, n_sym=24, n_days=700):
    r = random.Random(seed); rows = {}
    import datetime as dt
    d0 = dt.date(2022, 1, 2); days = []
    d = d0
    while len(days) < n_days:
        if d.weekday() not in (4, 5): days.append(d.isoformat())
        d += dt.timedelta(days=1)
    for k in range(n_sym):
        s = f"S{k:02d}"; px = r.uniform(2, 80); start = 0 if k % 5 else r.randint(50, 300)
        liquid = k % 3 != 0; rows[s] = {}
        for i, ds in enumerate(days):
            if i < start: continue
            px *= math.exp(r.gauss(0.0004 * (k % 4 - 1), 0.022))
            if r.random() < (0.03 if liquid else 0.3): continue  # no trade that day
            hi = px * (1 + abs(r.gauss(0, 0.012))); lo = px * (1 - abs(r.gauss(0, 0.012)))
            vol = int((r.uniform(2e5, 2e6) if liquid else r.uniform(1e3, 2e4)) * (40 / px))
            rows[s][ds] = (round(px, 2), round(hi, 2), round(lo, 2), vol)
    return rows

OPS = [{"ind": "price"}, {"ind": "sma", "n": 20}, {"ind": "sma", "n": 50}, {"ind": "ema", "n": 21}, {"ind": "wma", "n": 10},
       {"ind": "bb", "out": "upper"}, {"ind": "bb", "out": "lower"}, {"ind": "keltner", "out": "upper"}, {"ind": "donchian", "out": "upper", "n": 20},
       {"ind": "donchian", "out": "lower"}, {"ind": "highest", "n": 60}, {"ind": "lowest", "n": 60}, {"ind": "psar"}, {"ind": "supertrend"},
       {"ind": "ichimoku", "out": "cloudTop"}, {"ind": "ichimoku", "out": "kijun"}, {"ind": "vwap"}]
OSC = [({"ind": "rsi", "n": 14}, 20, 80), ({"ind": "adx"}, 15, 35), ({"ind": "adx", "out": "pdi"}, 15, 35), ({"ind": "stoch", "out": "k"}, 20, 80),
       ({"ind": "cci"}, -150, 150), ({"ind": "willr"}, -90, -10), ({"ind": "roc", "n": 20}, -10, 10), ({"ind": "mfi"}, 20, 80),
       ({"ind": "aroon", "out": "osc"}, -50, 50), ({"ind": "atrp"}, 1, 4), ({"ind": "bb", "out": "pctb"}, 0, 1), ({"ind": "bb", "out": "width"}, 2, 15),
       ({"ind": "distma", "n": 50}, -10, 10), ({"ind": "macd", "out": "hist"}, -0.5, 0.5), ({"ind": "supertrend", "out": "dir"}, -0.5, 0.5),
       ({"ind": "breadth", "n": 50}, 30, 70), ({"ind": "sma", "n": 50, "of": "market"}, 90, 130)]

def leaf(r, exit_rule=False):
    t = r.random()
    if exit_rule and t < 0.15:
        return {"a": {"ind": r.choice(["pnl", "held_days"])}, "op": ">", "b": r.choice([5, 10, 20])}
    if t < 0.5:
        a, b = r.sample(OPS, 2)
        c = {"a": a, "op": r.choice([">", "<", "crosses_above", "crosses_below", ">="]), "b": b}
    else:
        o, lo, hi = r.choice(OSC)
        c = {"a": o, "op": r.choice([">", "<", "<="]), "b": round(r.uniform(lo, hi), 2)}
        if r.random() < 0.15:
            c = {"a": o, "op": r.choice(["crosses_above", "crosses_below"]), "b": round(r.uniform(lo, hi), 2)}
    if r.random() < 0.2 and not c["op"].startswith("cross"):
        c["for"] = r.choice([2, 3])
    return c

def cond(r, depth=0, exit_rule=False):
    if depth < 2 and r.random() < 0.45:
        k = r.choice(["all", "any"]); return {k: [cond(r, depth + 1, exit_rule) for _ in range(r.randint(2, 3))]}
    if depth < 2 and r.random() < 0.08:
        return {"not": cond(r, depth + 1, exit_rule)}
    return leaf(r, exit_rule)

def system(r, syms):
    s = {"entry": cond(r), "check": r.choice(["daily", "weekly", "monthly"]), "maxPositions": r.randint(1, 8)}
    if r.random() < 0.7: s["exit"] = cond(r, exit_rule=True)
    if r.random() < 0.2: s["marketExit"] = {"a": {"ind": "price", "of": "market"}, "op": "<", "b": {"ind": "sma", "n": 100, "of": "market"}}
    if r.random() < 0.5: s["rank"] = {"by": r.choice([o for o, _, _ in OSC if "of" not in o and o["ind"] != "breadth"]), "dir": r.choice(["asc", "desc"])}
    for k, v in (("stopLoss", [5, 8, 12]), ("takeProfit", [15, 30]), ("trailingStop", [10, 15]), ("maxHoldDays", [20, 60]), ("cashReserve", [10, 25])):
        if r.random() < 0.3: s[k] = r.choice(v)
    if r.random() < 0.3: s["topUp"] = False
    if r.random() < 0.3: s["universe"] = {"mode": "list", "symbols": r.sample(syms, 8)}
    if r.random() < 0.3: s["liquidity"] = {"minValue": 8e6, "minDays": 19, "maxOrderPct": 1}
    return s

def main(n=60):
    r = random.Random(int(__import__("os").environ.get("SEED", 11))); rows = make_data(); data = E.from_rows(rows)
    systems = [system(r, data["symbols"]) for _ in range(n)]
    tmp = TMP / "parity2.json"
    tmp.write_text(json.dumps({"rows": {s: {d: list(v) for d, v in x.items()} for s, x in rows.items()}, "systems": systems}))
    js = f"""const MG=require({json.dumps(str(JS))}),fs=require('fs');const inp=JSON.parse(fs.readFileSync({json.dumps(str(TMP / "parity2.json"))},'utf8'));
const data=MG.fromRows(inp.rows);const out=inp.systems.map(s=>{{try{{const r=MG.backtest(s,data,60,null,100000,5000);return{{t:r.book.trades,v:r.series.map(x=>x.v)}}}}catch(e){{return{{err:String(e)}}}}}});
fs.writeFileSync({json.dumps(str(TMP / "parity2_js.json"))},JSON.stringify(out));"""
    subprocess.run(["node", "-e", js], check=True)
    jsout = json.loads((TMP / "parity2_js.json").read_text())
    bad = 0; total_trades = 0
    for k, s in enumerate(systems):
        b, series = E.backtest(s, data, 60, None, 100000, 5000)
        J = jsout[k]
        if "err" in J: print("JS error", k, J["err"]); bad += 1; continue
        pt = b.trades; total_trades += len(pt)
        same = len(pt) == len(J["t"]) and all(a["sym"] == c["sym"] and a["side"] == c["side"] and a["date"] == c["date"] and abs(a["value"] - c["value"]) < 1e-6 * max(1, abs(a["value"])) for a, c in zip(pt, J["t"]))
        same = same and all(abs(x["v"] - y) < 1e-6 * max(1, abs(y)) for x, y in zip(series, J["v"]))
        if not same:
            bad += 1
            for j, (a, c) in enumerate(zip(pt, J["t"])):
                if (a["sym"], a["side"], a["date"]) != (c["sym"], c["side"], c["date"]) or abs(a["value"] - c["value"]) > 1e-6 * max(1, abs(a["value"])):
                    print(f"system {k}: first difference at trade {j}: py {a['date']} {a['side']} {a['sym']} {a['value']:.4f} | js {c['date']} {c['side']} {c['sym']} {c['value']:.4f}")
                    print(json.dumps(s)[:600]); break
            else:
                print(f"system {k}: trade counts {len(pt)} vs {len(J['t'])}")
    print(f"{n - bad}/{n} systems identical, {total_trades} trades compared")
    print("ALL MATCH" if not bad else "MISMATCH"); return 0 if not bad else 1

if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 60))
