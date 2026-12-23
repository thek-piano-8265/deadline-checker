"""Take one snapshot of every public page in pages.json.

Both agent versions read from these snapshots, so a before/after comparison is
never an artefact of a page being edited between runs. HTTP status codes are
stored too: a page that answered 403 answers 403 on every replay.
"""
import hashlib, json, pathlib, sys, time
import httpx

ROOT = pathlib.Path(__file__).parent
UA = "deadline-checker/0.1 (personal deadline reader)"

def main():
    pages = [p for f in ("pages.json", "heldout_pages.json") for p in json.loads((ROOT / f).read_text("utf-8"))]
    out = ROOT / "corpus"; out.mkdir(exist_ok=True)
    manifest = []
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=30) as c:
        for p in pages:
            f = out / f"{p['id']}.html"
            if f.exists() and "--force" not in sys.argv:
                manifest.append(json.loads((out / f"{p['id']}.json").read_text())); continue
            r = c.get(p["url"])
            f.write_bytes(r.content)
            m = dict(id=p["id"], url=p["url"], status=r.status_code, bytes=len(r.content),
                     sha256=hashlib.sha256(r.content).hexdigest(),
                     fetched_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            (out / f"{p['id']}.json").write_text(json.dumps(m)); manifest.append(m)
            print(m["status"], m["bytes"], p["id"]); time.sleep(1)
    (ROOT / "corpus_manifest.json").write_text(json.dumps(manifest, indent=1))

if __name__ == "__main__":
    main()
