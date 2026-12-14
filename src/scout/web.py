"""A minimal web UI for the pause/resume flow (good-to-have).

No web framework: Python's stdlib http.server is enough for a demo that must
(1) take a request, (2) show clarifying questions when the graph pauses, and
(3) resume on the same thread and render the brief. One compiled graph lives in
the process so its in-memory checkpointer survives across the two HTTP calls.

    python -m scout.web          # then open http://localhost:8080

ponytail: stdlib over FastAPI — one file, zero new deps for a 5% good-to-have.
Swap in FastAPI+uvicorn if this ever needs concurrency or auth.
"""

from __future__ import annotations

import json
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from langgraph.types import Command

from .graph import build_graph
from .render import brief_to_markdown

# One graph for the whole process: the MemorySaver checkpointer keeps paused
# runs alive between the /api/run and /api/resume requests.
_GRAPH = None


def _graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


def _result_payload(result: dict, thread_id: str) -> dict:
    """Shape a graph result into what the page needs: paused (questions) or done."""
    if "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        return {
            "status": "paused",
            "thread_id": thread_id,
            "questions": payload.get("questions", []),
        }
    brief = result["brief"]
    return {
        "status": "done",
        "thread_id": thread_id,
        "markdown": brief_to_markdown(brief),
        "brief": brief.model_dump(mode="json"),
    }


def start_run(request: str, user_id: str) -> dict:
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    initial = {
        "raw_request": request,
        "postings": [],
        "retries": 0,
        "notes": [],
        "user_id": user_id,
    }
    result = _graph().invoke(initial, config=config)
    return _result_payload(result, thread_id)


def resume_run(thread_id: str, answers: str) -> dict:
    config = {"configurable": {"thread_id": thread_id}}
    result = _graph().invoke(Command(resume=answers), config=config)
    return _result_payload(result, thread_id)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Talent Market Scout</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/12.0.0/marked.min.js"></script>
<style>
  :root { color-scheme: light; }
  body { font: 15px/1.5 system-ui, sans-serif; max-width: 760px; margin: 0 auto;
         padding: 24px 16px; color: #1a1a2e; background: #f7f7fb; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  p.sub { color: #666; margin: 0 0 20px; }
  label { display: block; font-weight: 600; margin: 12px 0 4px; }
  input, button { font: inherit; }
  input[type=text] { width: 100%; padding: 9px 11px; border: 1px solid #ccd;
                     border-radius: 8px; box-sizing: border-box; }
  button { margin-top: 14px; padding: 9px 18px; border: 0; border-radius: 8px;
           background: #4b3fcf; color: #fff; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
  .card { background: #fff; border: 1px solid #e6e6f0; border-radius: 12px;
          padding: 18px; margin-top: 18px; }
  .q { border-left: 3px solid #e0a500; padding: 4px 0 4px 12px; margin: 10px 0; }
  .brief { white-space: normal; }
  .brief pre { white-space: pre-wrap; }
  .status { color: #666; font-size: 13px; margin-top: 10px; }
  .err { color: #c0392b; }
</style></head>
<body>
  <h1>Talent Market Scout</h1>
  <p class="sub">A hiring request in; an evidence-backed market brief out.</p>

  <div class="card">
    <label for="req">Hiring request</label>
    <input id="req" type="text" placeholder="e.g. Data Analyst, Bangalore" autofocus>
    <label for="user">User id (optional, remembers currency)</label>
    <input id="user" type="text" placeholder="e.g. pawan">
    <button id="go" onclick="startRun()">Run</button>
    <div id="status" class="status"></div>
  </div>

  <div id="clarify" class="card" hidden>
    <strong>The agent needs a bit more detail:</strong>
    <div id="questions"></div>
    <button id="resume" onclick="resumeRun()">Submit answers</button>
  </div>

  <div id="output" class="card" hidden>
    <div id="brief" class="brief"></div>
  </div>

<script>
let threadId = null;

function setStatus(msg, isErr) {
  const s = document.getElementById('status');
  s.textContent = msg; s.className = 'status' + (isErr ? ' err' : '');
}

async function post(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type':'application/json'},
                               body: JSON.stringify(body)});
  return r.json();
}

function render(data) {
  document.getElementById('go').disabled = false;
  if (data.status === 'error') { setStatus(data.message || 'Something went wrong', true); return; }
  if (data.status === 'paused') {
    threadId = data.thread_id;
    const box = document.getElementById('questions');
    box.innerHTML = '';
    data.questions.forEach((q, i) => {
      const wrap = document.createElement('div'); wrap.className = 'q';
      const labelEl = document.createElement('div');
      labelEl.textContent = q;
      wrap.appendChild(labelEl);
      const inp = document.createElement('input');
      inp.type = 'text'; inp.id = 'ans' + i; inp.dataset.q = q;
      wrap.appendChild(inp); box.appendChild(wrap);
    });
    document.getElementById('clarify').hidden = false;
    document.getElementById('output').hidden = true;
    setStatus('Paused for clarification.');
    return;
  }
  // done
  document.getElementById('clarify').hidden = true;
  const out = document.getElementById('output'); out.hidden = false;
  const md = data.markdown || '';
  const el = document.getElementById('brief');
  if (window.marked) { el.innerHTML = marked.parse(md); }
  else { el.innerHTML = '<pre>' + md.replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])) + '</pre>'; }
  setStatus('Done.');
}

async function startRun() {
  const req = document.getElementById('req').value.trim();
  if (!req) { setStatus('Enter a hiring request first.', true); return; }
  document.getElementById('go').disabled = true;
  document.getElementById('clarify').hidden = true;
  document.getElementById('output').hidden = true;
  setStatus('Running… fetching postings and analysing (can take ~30s).');
  render(await post('/api/run', {request: req, user: document.getElementById('user').value.trim()}));
}

async function resumeRun() {
  const inputs = [...document.querySelectorAll('#questions input')];
  const answers = inputs.map(i => i.dataset.q + ' -> ' + i.value.trim()).join(' | ');
  document.getElementById('resume').disabled = true;
  setStatus('Resuming with your answers…');
  const data = await post('/api/resume', {thread_id: threadId, answers});
  document.getElementById('resume').disabled = false;
  render(data);
}
</script>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(400, {"status": "error", "message": "bad JSON"})
            return

        try:
            if self.path == "/api/run":
                self._json(200, start_run(body.get("request", ""), body.get("user", "")))
            elif self.path == "/api/resume":
                self._json(200, resume_run(body.get("thread_id", ""), body.get("answers", "")))
            else:
                self._json(404, {"status": "error", "message": "unknown endpoint"})
        except Exception as err:  # keep the server up; report to the page
            self._json(200, {"status": "error", "message": f"{type(err).__name__}: {err}"})

    def log_message(self, *_args) -> None:  # quieter console during the demo
        pass


class QuietServer(ThreadingHTTPServer):
    """A browser that drops a slow or stale request raises a connection-reset
    on Windows (WinError 10053/10054). It is harmless — the server stays up —
    so swallow it instead of dumping a traceback during the demo."""

    def handle_error(self, request, client_address) -> None:
        import sys

        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def main(host: str = "127.0.0.1", port: int = 8080) -> None:
    server = QuietServer((host, port), Handler)
    print(f"Talent Market Scout UI -> http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()


if __name__ == "__main__":
    main()
