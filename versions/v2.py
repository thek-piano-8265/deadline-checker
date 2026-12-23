"""v2: what the v1 traces asked for.

- One extraction per page, plain text only: no base64 images, no link targets,
  and no article detection, which had thrown away a page's deadline.
- `find_dates` returns the lines that talk about dates before anything else is read.
- Two deadline fields, because some contests have a sign-up cutoff as well.
- The model copies the time and the zone. Code does the arithmetic and checks
  that the quoted words are really on the page.
"""
import re
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from .v1 import S, page_html

PAGE = 6000
DROP = ["script", "style", "noscript", "svg", "template", "iframe", "head"]
INLINE = ["a", "b", "strong", "em", "i", "span", "code", "time", "small", "u", "mark", "sup", "sub", "font", "abbr", "label"]

@lru_cache(maxsize=64)
def page_lines(url):
    s = BeautifulSoup(page_html(url), "html.parser")
    for t in s(DROP): t.decompose()
    for t in s(INLINE): t.unwrap()
    s.smooth()
    out = []
    for raw in s.get_text("\n").split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if line and (not out or out[-1] != line): out.append(line)
    return out

MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(rf"\b{MON}\s+\d{{1,2}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{MON}\b|\b20\d\d[-./]\d{{1,2}}[-./]\d{{1,2}}|\d{{1,2}}\s*월\s*\d{{1,2}}\s*일", re.I)
TIME = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*[ap]\.?m\b|\bmidnight\b|\bnoon\b|\d{1,2}\s*시", re.I)
ZONE = re.compile(r"\b(?:UTC|GMT|[PMCE][SD]?T|CES?T|BST|IST|JST|KST|AEST|AEDT)\b|\b(?:Pacific|Eastern|Beijing|Korean?) (?:Standard |Daylight )?Time\b|time ?zone")
WORD = re.compile(r"deadline|\bdue\b|clos(?:e|es|ing)\b|submi|\bends?\b|\buntil\b|\bbefore\b|no later than|eligible|regist|접수|마감|제출|까지", re.I)

def find_dates(url, limit=24):
    lines = page_lines(url)
    score = {}
    for i, l in enumerate(lines):
        d, t, z, w = (bool(r.search(l)) for r in (DATE, TIME, ZONE, WORD))
        if d or z or (t and w): score[i] = 3 * d + 2 * t + 3 * z + 2 * w
    top = sorted(sorted(score, key=lambda i: -score[i])[:limit])
    keep = sorted({j for i in top for j in (i - 1, i) if j >= 0})
    out = [f"{len(lines)} lines on the page, {len(score)} mention a date or a zone, {len(top)} shown with the line before each:"]
    for j in keep:
        l = lines[j]
        if len(l) > 320:
            m = DATE.search(l) or ZONE.search(l)
            a = max(0, (m.start() if m else 0) - 140); l = "…" + l[a:a + 300] + "…"
        out.append(f"{j}: {l}")
    return "\n".join(out)

def read_page(url, part=1):
    text = "\n".join(page_lines(url)); n = max(1, -(-len(text) // PAGE))
    if not 1 <= part <= n: raise ValueError(f"part must be between 1 and {n}")
    return f"Part {part} of {n}\n" + text[(part - 1) * PAGE: part * PAGE]

TOOLS = [
 dict(name="find_dates", fn=find_dates, description="Returns the lines of a page that mention dates, times, time zones or deadlines, with line numbers. Start here.",
  input_schema={"type": "object", "required": ["url"], "properties": {"url": S("Page URL")}}),
 dict(name="read_page", fn=read_page, description="Returns the plain text of a page in parts of 6,000 characters. Use it only when find_dates does not settle the answer.",
  input_schema={"type": "object", "required": ["url"], "properties": {"url": S("Page URL"), "part": {"type": "integer", "default": 1, "minimum": 1}}}),
]
TOOL_DEFS = [{k: t[k] for k in ("name", "description")} for t in TOOLS]

SYSTEM = """You read contest announcement pages and report the submission deadline.

Call find_dates first. Read the page itself only if those lines do not settle the answer.
Copy times and zones as the page states them. Do not convert anything; code does that.

Reply with one JSON object and nothing else:
{"status": "exact" | "date_only" | "zone_missing" | "unreadable",
 "submit_by": "YYYY-MM-DDTHH:MM:SS" or "YYYY-MM-DD" or null,
 "zone": "the zone as the page writes it" or null,
 "utc_offset": "+HH:MM or -HH:MM meant by that zone label" or null,
 "register_by": "same format as submit_by, only if the page sets a separate, earlier sign-up cutoff" or null,
 "source_text": "the words on the page that state submit_by, verbatim, one line",
 "note": "one short sentence"}

submit_by is the last moment to submit an entry for the main prizes, never the sign-up cutoff.
Midnight or 24:00 at the end of a day is 00:00:00 on the next day.
exact: the page gives a date, a clock time and a zone.
date_only: a date but no clock time.
zone_missing: a clock time but no zone.
unreadable: the page could not be read or has no deadline.
Never guess a time or a zone that the page does not state."""

def prompt(url): return f"What is the submission deadline of this contest? {url}"

KST = ZoneInfo("Asia/Seoul")
REGION = {"PST": "America/Los_Angeles", "PDT": "America/Los_Angeles", "EST": "America/New_York", "EDT": "America/New_York",
          "CST": "America/Chicago", "CDT": "America/Chicago", "CET": "Europe/Paris", "CEST": "Europe/Paris"}
squash = lambda s: re.sub(r"\W+", "", s or "").lower()

def to_kst(local, off):
    return datetime.fromisoformat(local + off).astimezone(KST)

def finalize(ans, url):
    """Deterministic part: check the quote, convert, and flag impossible zone labels."""
    if not ans: return ans
    ans = dict(ans); ans["quote_on_page"] = squash(ans.get("source_text")) in squash(" ".join(page_lines(url)))
    ans["deadline_kst"] = None; ans["warnings"] = []
    if not ans["quote_on_page"]: ans["warnings"].append("the quoted words were not found on the page")
    if ans.get("status") != "exact": return ans
    try:
        local = ans["submit_by"]; kst = to_kst(local, ans["utc_offset"])
        region = REGION.get((ans.get("zone") or "").strip().upper())
        if region:
            real = datetime.fromisoformat(local).replace(tzinfo=ZoneInfo(region)).utcoffset()
            said = datetime.fromisoformat(local + ans["utc_offset"]).utcoffset()
            if real != said:
                other = datetime.fromisoformat(local).replace(tzinfo=timezone(real)).astimezone(KST)
                ans["warnings"].append(f"{ans['zone']} is not in force in {region} on that date; the earlier of {kst:%m-%d %H:%M} and {other:%m-%d %H:%M} KST is reported")
                kst = min(kst, other)
        ans["deadline_kst"] = kst.isoformat()
    except (TypeError, ValueError) as e:
        ans["warnings"].append(f"could not convert: {type(e).__name__}")
    return ans
