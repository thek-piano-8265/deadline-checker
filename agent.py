"""Deadline Checker: read one contest page, report its deadline in Korean time.

    python agent.py v1 fly-hackmas dev-sentry     # some pages
    python agent.py v1 --all                      # every page in pages.json
    python agent.py v2 --heldout                  # pages picked after v2 was written
"""
import asyncio, json, os, pathlib, re, sys, tempfile, time
from claude_agent_sdk import (ClaudeAgentOptions, ResultMessage, StreamEvent, ToolResultBlock, UserMessage, create_sdk_mcp_server, query, tool)
import sentry_sdk
import tracing
from grade import grade
from versions import VERSIONS

ROOT = pathlib.Path(__file__).parent
MODEL = "claude-opus-5-6"
SETS = {s: {p["id"]: p["url"] for p in json.loads((ROOT / f).read_text("utf-8"))}
        for s, f in (("--all", "pages.json"), ("--heldout", "heldout_pages.json"))}
PAGES = SETS["--all"] | SETS["--heldout"]

def parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0)) if m else None
    except ValueError: return None

async def run_page(version, run_id, pid):
    v = VERSIONS[version]
    url = PAGES[pid]
    prompt = v.prompt(url)
    tr = tracing.Tracer(MODEL, v.SYSTEM, v.TOOL_DEFS, prompt, f"{run_id}-{pid}",
                        {"app.version": version, "app.run": run_id, "page.id": pid})
    def wrap(d):
        async def handler(args):
            text, err = await asyncio.to_thread(tr.tool, d["name"], args, d["fn"])
            return {"content": [{"type": "text", "text": text}], "is_error": err}
        return tool(d["name"], d["description"], d["input_schema"])(handler)
    server = create_sdk_mcp_server("web", tools=[wrap(d) for d in v.TOOLS])
    opts = ClaudeAgentOptions(
        model=MODEL, effort="low", system_prompt=v.SYSTEM, tools=[], mcp_servers={"web": server},
        strict_mcp_config=True, setting_sources=[], allowed_tools=[f"mcp__web__{d['name']}" for d in v.TOOLS],
        max_turns=40, include_partial_messages=True, cwd=tempfile.mkdtemp(prefix="deadline-"))
    out, res, t0 = "", None, time.time()
    try:
        async for m in query(prompt=prompt, options=opts):
            if isinstance(m, StreamEvent): tr.stream(m.event)
            elif isinstance(m, UserMessage) and isinstance(m.content, list):
                for b in m.content:
                    if isinstance(b, ToolResultBlock):
                        tr.delivered(b.tool_use_id, b.content if isinstance(b.content, str) else "".join(c.get("text", "") for c in b.content or []))
            elif isinstance(m, ResultMessage): res, out = m, m.result or ""
    except Exception as e:
        out = f"run failed: {type(e).__name__}"
        print(out, str(e)[:200])
    secs = round(time.time() - t0, 1)
    ans = parse(out)
    if hasattr(v, 'finalize'): ans = v.finalize(ans, url)
    ok, detail = grade(pid, ans)
    cost = getattr(res, "total_cost_usd", None)
    tr.finish(out, eval__correct=ok, eval__detail=detail, answer__warnings='; '.join((ans or {}).get('warnings') or []), run__model_calls=tr.totals["calls"],
              run__tool_calls=tr.totals["tools"], run__sdk_cost_usd=cost or 0.0)
    sentry_sdk.flush(5)
    rec = dict(page=pid, url=url, version=version, run=run_id, trace_id=tr.trace_id, correct=ok, detail=detail,
               seconds=secs, sdk_cost_usd=cost, sdk_error=getattr(res, "is_error", True), **tr.totals, answer=ans, reply=out, log=tr.log)
    d = ROOT / "runs" / run_id; d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), "utf-8")
    print(f"{'OK ' if ok else 'BAD'} {pid:18} {secs:6}s calls={rec['calls']:2} tools={rec['tools']:2} err={rec['tool_errors']} lost={rec['undelivered']} "
          f"in={rec['input']:7} (cached {rec['cache_read']}) out={rec['output']:5} ${cost or 0:.4f} {detail}", flush=True)
    return rec

async def main():
    version, args = sys.argv[1], sys.argv[2:]
    run_id = os.environ.get("RUN_ID") or f"{version}-{time.strftime('%m%d%H%M')}"
    print("run", run_id, "| sentry:", tracing.init(f"deadline-checker@{version}"))
    for pid in (list(SETS[args[0]]) if args[0] in SETS else args):
        await run_page(version, run_id, pid)

if __name__ == "__main__":
    asyncio.run(main())
