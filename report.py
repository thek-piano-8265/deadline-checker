"""Tables for the post, computed from runs/<run>/*.json. Usage: python report.py v1-b v2-a"""
import json, pathlib, statistics as st, sys
ROOT = pathlib.Path(__file__).parent / "runs"
def load(run): return {f.stem: json.loads(f.read_text("utf-8")) for f in sorted((ROOT / run).glob("*.json"))}
def summary(rs):
    v = list(rs.values()); chat = [l for r in v for l in r["log"] if l["kind"] == "chat"]; tool = [l for r in v for l in r["log"] if l["kind"] == "tool"]
    secs = sorted(r["seconds"] for r in v); s = lambda k: sum(r[k] for r in v)
    return {"pages": len(v), "correct": sum(r["correct"] for r in v), "model calls": s("calls"), "tool calls": s("tools"), "tool errors": s("tool_errors"),
            "input tokens": s("input"), "cached input": s("cache_read"), "output tokens": s("output"),
            "median input/page": int(st.median(r["input"] for r in v)), "max input/page": max(r["input"] for r in v),
            "median s/page": round(st.median(secs), 1), "slowest page s": secs[-1],
            "time in model s": round(sum(l["secs"] for l in chat), 1), "time in tools s": round(sum(l["secs"] for l in tool), 1),
            "SDK cost estimate $": round(sum(r["sdk_cost_usd"] or 0 for r in v), 4)}
if __name__ == "__main__":
    runs = {r: load(r) for r in sys.argv[1:]}; sums = {r: summary(x) for r, x in runs.items()}
    print(f"{'':22}" + "".join(f"{r:>14}" for r in runs))
    for k in next(iter(sums.values())): print(f"{k:22}" + "".join(f"{sums[r][k]:>14}" for r in runs))
    print()
    for p in next(iter(runs.values())):
        print(f"{p:20}" + "  ".join(f"{'ok ' if x[p]['correct'] else 'BAD'}{x[p]['input']:>8} tok{x[p]['seconds']:>6}s {x[p]['tools']}t" for x in runs.values() if p in x))
