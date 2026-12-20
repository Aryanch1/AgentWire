"""A tiny HTTP server: POST a prompt, watch typed events stream back.

Standard library only. The root page is a plain demo client that reads
the same stream a real app would read and renders messages, shared state
and the approval question as events arrive.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .agent import build_demo_events
from .codec import encode_sse

PAGE = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>AgentWire demo</title>
<style>
body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;line-height:1.5}
#log{background:#111;color:#d7f9d7;padding:16px;border-radius:12px;white-space:pre-wrap;min-height:180px}
input{width:70%;padding:10px}button{padding:10px 18px}
.card{border:1px solid #ccc;border-radius:12px;padding:12px 16px;margin:12px 0}
</style></head>
<body>
<h1>AgentWire demo</h1>
<p>Send a prompt. The agent answers as a stream of typed events.</p>
<input id="prompt" value="launch a small study app">
<button id="send">Send</button>
<div id="reply" class="card">The streamed reply will appear here.</div>
<div id="state" class="card">Shared state will appear here.</div>
<h2>Event log</h2>
<div id="log"></div>
<script>
const log=document.getElementById('log'),reply=document.getElementById('reply'),state=document.getElementById('state');
document.getElementById('send').onclick=async()=>{
  log.textContent='';reply.textContent='';let shared=null;
  const response=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({prompt:document.getElementById('prompt').value})});
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
  while(true){const{done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});
    const blocks=buffer.split('\\n\\n');buffer=blocks.pop();
    for(const block of blocks){const line=block.split('\\n').find(l=>l.startsWith('data:'));if(!line)continue;
      const event=JSON.parse(line.slice(5));log.textContent+=event.seq+' '+event.type+'\\n';
      if(event.type==='message.delta')reply.textContent+=event.payload.text;
      if(event.type==='state.snapshot')shared=event.payload.state;
      if(event.type==='state.patch'&&shared){for(const op of event.payload.ops){
        const key=op.path.split('/').pop();if(op.op==='remove')delete shared[key];else shared[key]=op.value;}}
      if(shared)state.textContent=JSON.stringify(shared,null,2);
      if(event.type==='approval.requested')state.textContent+='\\n\\n'+event.payload.question;
    }}
};
</script>
</body></html>
"""


def run_payload(body: dict[str, Any]) -> list[dict[str, Any]]:
    prompt = str(body.get("prompt") or "launch a small study app")
    return build_demo_events(prompt, thread_id=body.get("thread_id"), run_id=body.get("run_id"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # keep the terminal quiet
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, b'{"ok": true, "service": "agentwire"}', "application/json")
        elif self.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b'{"error": "not found"}', "application/json")

    def do_POST(self) -> None:
        if self.path != "/run":
            self._send(404, b'{"error": "not found"}', "application/json")
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError("body must be an object")
        except (ValueError, UnicodeDecodeError):
            self._send(400, b'{"error": "send a JSON object with a prompt"}', "application/json")
            return
        events = run_payload(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        for event in events:
            self.wfile.write(encode_sse(event).encode("utf-8"))
            self.wfile.flush()


def serve(port: int = 8765) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"AgentWire demo at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
