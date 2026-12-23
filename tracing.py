"""Sentry Agent Tracing for the Claude Agent SDK (manual instrumentation).

The model runs inside the Claude Code CLI process, so no Python HTTP client is
there for Sentry to patch. The raw stream events carry everything a gen_ai span
needs: when a model call starts and stops, its token usage and its stop reason.
"""
import json, os, pathlib, time
import sentry_sdk, sentry_sdk.ai

AGENT = "Deadline Checker"

def init(release):
    dsn = os.environ.get("SENTRY_DSN")
    f = os.environ.get("SENTRY_DSN_FILE")
    if not dsn and f:
        dsn = pathlib.Path(f).read_text().strip()
    sentry_sdk.init(
        dsn=dsn, release=release, environment="lab", traces_sample_rate=1.0,
        server_name="lab",                 # do not send the machine name
        default_integrations=False,        # no argv, no subprocess spans with local paths
        auto_enabling_integrations=False,
    )
    return bool(dsn)

def _clip(s, n=1200):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f" …[{len(s) - n} more chars]"

class Tracer:
    """One agent run = one trace: invoke_agent > chat / execute_tool."""

    def __init__(self, model, system, tools, prompt, conversation, attrs):
        self.model, self.system, self.tools = model, system, tools
        self.history = [{"role": "user", "parts": [{"type": "text", "content": prompt}]}]
        self.common = {"gen_ai.agent.name": AGENT, "gen_ai.provider.name": "anthropic", **attrs}
        self.totals = dict(calls=0, input=0, cache_read=0, cache_write=0, output=0, tools=0, tool_errors=0, undelivered=0)
        self.log, self.pending, self.asked, self.chat, self.t0 = [], [], {}, None, time.time()
        sentry_sdk.traces.new_trace()
        sentry_sdk.ai.set_conversation_id(conversation)
        self.root = sentry_sdk.start_span(name=f"invoke_agent {AGENT}", parent_span=None, attributes={
            "sentry.op": "gen_ai.invoke_agent", "gen_ai.operation.name": "invoke_agent",
            "gen_ai.request.model": model, "gen_ai.input.messages": json.dumps(self.history, ensure_ascii=False),
            **self.common})
        self.trace_id = self.root.trace_id
        self.ready_at = time.time()        # when the next model call could begin

    def _t(self): return round(time.time() - self.t0, 2)

    # --- model calls, fed with raw stream events -------------------------
    def stream(self, ev):
        k = ev.get("type")
        if k == "message_start":
            m = ev["message"]
            self.chat = sentry_sdk.start_span(name=f"chat {self.model}", parent_span=self.root, active=False,
                start_timestamp=self.ready_at, attributes={
                    "sentry.op": "gen_ai.chat", "gen_ai.operation.name": "chat",
                    "gen_ai.request.model": self.model, "gen_ai.response.streaming": True,
                    "gen_ai.system_instructions": self.system,
                    "gen_ai.tool.definitions": json.dumps(self.tools),
                    "gen_ai.input.messages": json.dumps(self.history, ensure_ascii=False), **self.common})
            self.chat.set_attribute("gen_ai.response.model", m.get("model", self.model))
            self.chat.set_attribute("gen_ai.response.id", m.get("id", ""))
            self.usage, self.blocks, self.stop = dict(m.get("usage") or {}), {}, None
            self.started, self.first = self.ready_at, None
        elif self.chat is None:
            return
        elif k == "content_block_start":
            b = ev["content_block"]; self.blocks[ev["index"]] = dict(type=b["type"], id=b.get("id"), name=b.get("name"), text="")
        elif k == "content_block_delta":
            if self.first is None:
                self.first = time.time() - self.started
                self.chat.set_attribute("gen_ai.response.time_to_first_chunk", self.first)
            d = ev["delta"]
            if ev["index"] in self.blocks:
                self.blocks[ev["index"]]["text"] += d.get("text") or d.get("partial_json") or ""
        elif k == "message_delta":
            self.usage.update({a: b for a, b in (ev.get("usage") or {}).items() if b is not None})
            self.stop = ev["delta"].get("stop_reason")
        elif k == "message_stop":
            self._end_chat()

    def _end_chat(self):
        u = self.usage
        cr, cw = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
        inp, out = (u.get("input_tokens") or 0) + cr + cw, u.get("output_tokens") or 0
        parts = []
        for _, b in sorted(self.blocks.items()):
            if b["type"] == "text" and b["text"]: parts.append({"type": "text", "content": b["text"]})
            if b["type"] == "tool_use":
                try: a = json.loads(b["text"] or "{}")
                except ValueError: a = b["text"]
                self.asked[b["id"]] = (b["name"].split("__")[-1], a)
                parts.append({"type": "tool_call", "id": b["id"], "name": b["name"], "arguments": a})
        msg = {"role": "assistant", "parts": parts}
        for k, v in {"gen_ai.usage.input_tokens": inp, "gen_ai.usage.output_tokens": out,
                     "gen_ai.usage.total_tokens": inp + out,
                     "gen_ai.usage.cache_read.input_tokens": cr, "gen_ai.usage.cache_creation.input_tokens": cw,
                     "gen_ai.output.messages": json.dumps([msg], ensure_ascii=False),
                     "gen_ai.response.finish_reasons": json.dumps([self.stop])}.items():
            self.chat.set_attribute(k, v)
        self.chat.end(); self.chat = None
        self.history.append(msg)
        t = self.totals
        t["calls"] += 1; t["input"] += inp; t["cache_read"] += cr; t["cache_write"] += cw; t["output"] += out
        self.log.append(dict(t=self._t(), kind="chat", secs=round(time.time() - self.started, 2),
                             ttft=round(self.first or 0, 2), input=inp, cache_read=cr, cache_write=cw, output=out, parts=parts))
        self.ready_at = time.time()

    # --- tool calls -------------------------------------------------------
    def tool(self, name, args, fn):
        """Run fn(**args) in an execute_tool span. Returns (text, is_error)."""
        t = time.time()
        span = sentry_sdk.start_span(name=f"execute_tool {name}", parent_span=self.root, active=False, attributes={
            "sentry.op": "gen_ai.execute_tool", "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name,
            "gen_ai.tool.call.arguments": json.dumps(args, ensure_ascii=False), **self.common})
        try:
            text, err = fn(**args), None
        except Exception as e:
            text, err = str(e), type(e).__name__
            span.status = "error"; span.set_attribute("error.type", err); span.set_attribute("sentry.status.message", _clip(text, 300))
        span.set_attribute("gen_ai.tool.call.result", _clip(text)); span.set_attribute("tool.result_chars", len(text))
        rec = dict(t=self._t(), kind="tool", name=name, args=args, secs=round(time.time() - t, 3), chars=len(text), error=err, head=_clip(text, 300))
        self.pending.append((span, text, time.time(), rec))   # ended in delivered(), with the real end time
        self.totals["tools"] += 1; self.totals["tool_errors"] += err is not None
        self.history.append({"role": "tool", "parts": [{"type": "tool_call_response", "name": name, "content": _clip(text)}]})
        self.log.append(rec)
        self.ready_at = time.time()
        return text, err is not None

    def delivered(self, call_id, text):
        """Called with each tool result as the model received it.

        A tool can succeed and still not reach the model: the harness swaps an
        oversized result for a short preview. That is an error, so say so.
        """
        asked = self.asked.get(call_id)
        for i, (span, sent, end, rec) in enumerate(self.pending):
            if (rec["name"], rec["args"]) == asked:
                self.pending.pop(i); rec["delivered"] = len(text)
                span.set_attribute("tool.delivered_chars", len(text))
                if len(text) < 0.9 * len(sent):
                    rec["error"] = "ResultNotDelivered"; self.totals["undelivered"] += 1
                    span.status = "error"; span.set_attribute("error.type", "ResultNotDelivered")
                    span.set_attribute("sentry.status.message", f"tool returned {len(sent)} chars, the model received {len(text)}")
                span.end(end); return

    def finish(self, output, **attrs):
        for span, _, end, _ in self.pending: span.end(end)
        self.root.set_attribute("gen_ai.output.messages", json.dumps(
            [{"role": "assistant", "parts": [{"type": "text", "content": output}]}], ensure_ascii=False))
        for k, v in attrs.items(): self.root.set_attribute(k.replace("__", "."), v)
        if attrs.get("eval__correct") is False: self.root.set_attribute("eval.wrong", 1)
        self.root.end()
