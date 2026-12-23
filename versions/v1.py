"""v1: the tools exactly as the MCP reference servers define them.

`fetch` and `convert_time` call the published code of mcp-server-fetch and
mcp-server-time, with their descriptions, argument names and defaults. The only
change is that the HTML comes from the local snapshot instead of the network.
"""
import json, pathlib
from mcp_server_fetch.server import extract_content_from_html
from mcp_server_time.server import TimeServer

CORPUS = pathlib.Path(__file__).parent.parent / "corpus"
URLS = {}
for f in CORPUS.glob("*.json"):
    m = json.loads(f.read_text()); URLS[m["url"].rstrip("/")] = m

def page_html(url):
    m = URLS.get(url.rstrip("/"))
    if m is None: raise LookupError(f"Failed to fetch {url}: not in the snapshot set")
    if m["status"] >= 400: raise RuntimeError(f"Failed to fetch {url} - status code {m['status']}")
    return (CORPUS / f"{m['id']}.html").read_bytes().decode("utf-8", "replace")

def fetch(url, max_length=5000, start_index=0, raw=False):
    html = page_html(url)
    content = html if raw else extract_content_from_html(html)
    if start_index >= len(content): return "<error>No more content available.</error>"
    part = content[start_index:start_index + max_length]
    nxt = start_index + len(part)
    if len(part) == max_length and nxt < len(content):
        part += f"\n\n<error>Content truncated. Call the fetch tool with a start_index of {nxt} to get more content.</error>"
    return f"Contents of {url}:\n{part}"

def convert_time(time, source_timezone="Asia/Seoul", target_timezone="Asia/Seoul", date=None):
    return TimeServer().convert_time(source_timezone, time, target_timezone, date).model_dump_json(exclude_none=True)

S = lambda d: {"type": "string", "description": d}
TOOLS = [
 dict(name="fetch", fn=fetch,
  description="Fetches a URL from the internet and optionally extracts its contents as markdown.",
  input_schema={"type": "object", "required": ["url"], "properties": {
    "url": S("URL to fetch"),
    "max_length": {"type": "integer", "default": 5000, "exclusiveMinimum": 0, "description": "Maximum number of characters to return."},
    "start_index": {"type": "integer", "default": 0, "minimum": 0, "description": "On return output starting at this character index, useful if a previous fetch was truncated and more context is required."},
    "raw": {"type": "boolean", "default": False, "description": "Return the HTTP response body without HTML simplification."}}}),
 dict(name="convert_time", fn=convert_time, description="Convert time between timezones",
  input_schema={"type": "object", "required": ["time"], "properties": {
    "source_timezone": S("Source IANA timezone name (e.g., 'America/New_York', 'Europe/London')."),
    "time": S("Time to convert in 24-hour format: HH:MM, HH:MM:SS or HH:MM:SS.ffffff"),
    "target_timezone": S("Target IANA timezone name (e.g., 'Asia/Tokyo', 'America/San_Francisco')."),
    "date": S("Calendar date of the time in the source timezone, as YYYY-MM-DD. Optional: defaults to the current date in the source timezone when omitted.")}}),
]
TOOL_DEFS = [{k: t[k] for k in ("name", "description")} for t in TOOLS]

SYSTEM = """You read contest announcement pages and report the submission deadline in Korean time (Asia/Seoul).

Read the page with the tools and convert the time. If a page lists several dates, report the one a new entrant must meet to be eligible for the main prizes.

Reply with one JSON object and nothing else:
{"status": "exact" | "date_only" | "zone_missing" | "unreadable",
 "deadline_kst": "YYYY-MM-DDTHH:MM:SS+09:00" or null,
 "source_text": "the words on the page you relied on, verbatim",
 "note": "one short sentence"}

exact: the page gives a date, a clock time and a time zone.
date_only: the page gives a date but no clock time. Put the date in note as YYYY-MM-DD.
zone_missing: the page gives a clock time but names no time zone.
unreadable: the page could not be read or has no deadline.
Never guess a time or a zone that the page does not state."""

def prompt(url): return f"What is the submission deadline of this contest? {url}"
