"""Build docs/index.html: a replay of recorded runs, v1 next to v2. No model, no network."""
import json, pathlib
ROOT = pathlib.Path(__file__).parent
PAIRS = [("v1-b", "v2-a", "pages.json"), ("h-v1", "h-v2", "heldout_pages.json")]
OVERRIDE = {"dev-hacktober-w4": "v1-c2"}   # the run that also records what reached the model

def slim(run, pid):
    r = json.loads((ROOT / "runs" / run / f"{pid}.json").read_text("utf-8"))
    log, prev = [], 0
    for l in r["log"]:
        if l["kind"] == "chat":
            log.append(dict(k="chat", at=round(l["t"] - l["secs"], 2), s=l["secs"], tin=l["input"], out=l["output"]))
        else:
            a = {k: v for k, v in l["args"].items() if k != "url"}
            log.append(dict(k="tool", at=round(l["t"] - l["secs"], 2), s=l["secs"], n=l["name"], a=a, c=l["chars"], d=l.get("delivered"), e=l.get("error")))
    log.sort(key=lambda x: x["at"])
    a = r["answer"] or {}
    return dict(run=run, trace=r["trace_id"], ok=r["correct"], s=r["seconds"], tin=r["input"], log=log,
                ans={k: a.get(k) for k in ("status", "deadline_kst", "register_by", "source_text", "note", "warnings") if a.get(k)})

data = [dict(id=p["id"], url=p["url"], held=f != "pages.json", v1=slim(OVERRIDE.get(p["id"], a), p["id"]), v2=slim(b, p["id"]))
        for a, b, f in PAIRS for p in json.loads((ROOT / f).read_text("utf-8"))]
html = (ROOT / "demo_template.html").read_text("utf-8").replace("/*DATA*/[]", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
(ROOT / "docs").mkdir(exist_ok=True); (ROOT / "docs" / "index.html").write_text(html, "utf-8", newline="\n")
print(len(data), "pages,", len(html), "bytes")
