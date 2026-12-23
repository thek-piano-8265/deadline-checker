# Deadline Checker

An agent that reads one contest page and reports its submission deadline in Korean time. It is traced with Sentry Agent Tracing, and this repository keeps the version before the traces were read (`v1`) and the version after (`v2`).

| 20 pages, same saved copies | v1 | v2 |
|---|---|---|
| Correct deadlines | 19 | 20 |
| Input tokens | 589,487 | 87,035 |
| Tool calls | 42 | 22 |
| Total time in tools | 176.6 s | 0.9 s |

On 8 pages picked after v2 was written, both versions got every deadline right, with 329,135 and 33,520 input tokens.

## Run it

You need Python 3.11 or later and a signed-in Claude Code (the Agent SDK uses its login). Node.js is optional; `mcp-server-fetch` uses it when it is there.

```
pip install -r requirements.txt
python snapshot.py            # download the pages into corpus/
python grade.py               # check the answer key against the pages
set SENTRY_DSN=...            # optional; without it nothing is sent
python agent.py v2 dev-sentry # one page
python agent.py v2 --all      # the 20 pages
python agent.py v2 --heldout  # the 8 later pages
python report.py v1-b v2-a    # tables from the recorded runs
python build_demo.py          # rebuild docs/index.html
```

Pages change. `corpus_manifest.json` has the size, hash and download time of each copy used here, so you can tell whether yours is the same.

## Files

- `agent.py` runs the agent. `versions/v1.py` and `versions/v2.py` hold the tools and prompts.
- `tracing.py` turns Claude Agent SDK stream events into Sentry `gen_ai` spans. `delivered()` marks a tool call as failed when the model received less than the tool returned.
- `labels.json` and `heldout_labels.json` are the answer key. Each entry quotes the page. `grade.py` compares answers with it; no model is involved.
- `runs/` has one JSON log per page and run. `v1-a` was recorded before a bug in the span timing was fixed, so use `v1-b` for v1 times. `v1-c` and `v1-c2` are repeats of one page. `v1-c2`, `h-v1` and `h-v2` also record how much of each tool result reached the model.
- `probe_large_result.py` shows what the model receives when a tool result is too large.
- `docs/index.html` replays the recorded runs.

## Credits

v1 uses the published code of [mcp-server-fetch and mcp-server-time](https://github.com/modelcontextprotocol/servers). The code, the answer key and the documentation were written with Claude.

MIT License.
