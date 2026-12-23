"""What did the model really receive for a large tool result? (no Sentry, one call)"""
import asyncio, tempfile, sys
from claude_agent_sdk import *
from versions import v1
@tool("fetch", v1.TOOLS[0]["description"], v1.TOOLS[0]["input_schema"])
async def fetch(a): 
    t = await asyncio.to_thread(v1.fetch, **a); print("TOOL RETURNED", len(t), "chars", a); return {"content": [{"type": "text", "text": t}]}
async def main():
    url = "https://dev.to/challenges/hacktoberfest-week4-2026-10-26"
    o = ClaudeAgentOptions(model="claude-opus-5-6", effort="low", tools=[], mcp_servers={"web": create_sdk_mcp_server("web", tools=[fetch])}, strict_mcp_config=True, setting_sources=[],
        allowed_tools=["mcp__web__fetch"], max_turns=2, cwd=tempfile.mkdtemp())
    async for m in query(prompt=f"Call fetch once with url={url}, start_index=5000, max_length=60000. Then reply done.", options=o):
        if isinstance(m, UserMessage) and isinstance(m.content, list):
            for b in m.content:
                if isinstance(b, ToolResultBlock):
                    s = b.content if isinstance(b.content, str) else "".join(x.get("text", "") for x in b.content or [])
                    print("MODEL RECEIVED", len(s), "chars is_error", b.is_error); print(s[:700].replace(tempfile.gettempdir(), "<tmp>"))
asyncio.run(main())
