"""The Python engine must make exactly the same trades as the website's engine."""
import json, subprocess, sys, pathlib
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from robotrader import engine

def main(site):
    out = json.loads(subprocess.check_output(["node", str(HERE / "js_reference.js"), site, str(HERE / "robos.json")]))
    data = out["data"]; robos = json.load(open(HERE / "robos.json"))
    ok = True
    for t, ref in zip(robos, out["results"]):
        D = data["dates"]; s0 = next(i for i, d in enumerate(D) if d[:4] == t["from"]); e0 = len(D) - 1
        if t.get("to"):
            e0 = max(i for i, d in enumerate(D) if d[:4] == t["to"])
        rules = engine.to_rules(t["robo"], data, s0)
        same_rules = {k: rules[k] for k in rules} == {k: ref["rules"][k] for k in rules}
        book, series = engine.backtest(rules, data, s0, e0, t["initial"], t["monthly"])
        py = [(x["date"], x["sym"], x["side"], x["why"], round(x["value"], 6)) for x in book.trades]
        js = [(x["date"], x["sym"], x["side"], x["why"], round(x["value"], 6)) for x in ref["trades"]]
        match = py == js and abs(series[-1]["v"] - ref["final"]) < 1e-6 and abs(book.fees - ref["fees"]) < 1e-6
        ok &= match and same_rules
        print(f"{t['name']:<14} rules {'same' if same_rules else 'DIFFERENT'} | trades py {len(py)} js {len(js)} | final py {series[-1]['v']:.4f} js {ref['final']:.4f} | {'MATCH' if match else 'MISMATCH'}")
        if not match:
            for a, b in zip(py, js):
                if a != b:
                    print("  first difference:", a, b); break
    print("ALL MATCH" if ok else "PARITY FAILED"); return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "website_engine.html")))
