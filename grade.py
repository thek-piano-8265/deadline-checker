"""Compare an agent answer with the answer key. No model is involved here."""
import json, pathlib, re, sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).parent
KST = timezone(timedelta(hours=9))
LABELS = {l["id"]: l for l in [x for f in ("labels.json", "heldout_labels.json") for x in json.loads((ROOT / f).read_text("utf-8"))]}

def accepted_kst(label):
    offs = [label["offset"]] + ([label["also_offset"]] if "also_offset" in label else [])
    return [datetime.fromisoformat(label["local"] + o).astimezone(KST) for o in offs]

def grade(page_id, answer):
    """(correct, detail). Exact times may be off by at most 60 seconds, so that
    'before midnight' may be reported as 23:59 or 00:00."""
    label = LABELS[page_id]
    if not answer:
        return False, "no parsable answer"
    if answer.get("status") != label["status"]:
        return False, f"status {answer.get('status')} != {label['status']}"
    if label["status"] == "date_only":
        ok = label["date"] in json.dumps(answer)
        return ok, "date ok" if ok else "date missing"
    if label["status"] != "exact":
        return True, "status ok"
    try:
        got = datetime.fromisoformat(answer["deadline_kst"])
        if got.tzinfo is None: got = got.replace(tzinfo=KST)
    except Exception as e:
        return False, f"bad deadline_kst: {type(e).__name__}"
    off = min((abs((got - w).total_seconds()) for w in accepted_kst(label)))
    return off <= 60, f"off by {int(off)} s"

def check_labels():
    """Every quote in the key must really be on the snapshot it came from."""
    from bs4 import BeautifulSoup
    bad = 0
    for l in LABELS.values():
        s = BeautifulSoup((ROOT / "corpus" / f"{l['id']}.html").read_bytes(), "html.parser")
        for t in s(["script", "style"]): t.decompose()
        text = re.sub(r"\s+", " ", s.get_text(" "))
        ok = l["quote"].lower() in text.lower(); bad += not ok
        kst = accepted_kst(l)[0].isoformat() if l["status"] == "exact" else l["status"]
        print("ok " if ok else "BAD", l["id"], kst)
    return bad

if __name__ == "__main__":
    sys.exit(check_labels())
