"""A stand-in for Ollama, so the assistant can be tested without a model."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Mock(ThreadingHTTPServer):
    """script: list of replies; each is a string or [(tool, args), ...]."""

    def __init__(self, script, port=0, models=("qwen3:4b",)):
        self.script, self.seen, self.model_names = list(script), [], list(models)
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, *items):
        self.send_response(200)
        self.end_headers()
        for i in items:
            self.wfile.write(json.dumps(i).encode() + b"\n")

    def do_GET(self):
        self.reply({"models": [{"name": m} for m in self.server.model_names]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s = self.server
        if self.path == "/api/show":
            return self.reply({"capabilities": ["completion", "tools", "thinking"]})
        if self.path == "/api/pull":
            s.model_names.append(body["model"])
            return self.reply({"status": "pulling", "total": 10, "completed": 5}, {"status": "success"})
        s.seen.append(body)
        step = s.script.pop(0) if s.script else "OK."
        if isinstance(step, str):
            words = step.split(" ")
            out = [{"message": {"role": "assistant", "content": w + (" " if i < len(words) - 1 else "")}} for i, w in enumerate(words)]
            return self.reply(*out, {"message": {"content": ""}, "done": True})
        self.reply({"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": n, "arguments": a}} for n, a in step]}}, {"message": {"content": ""}, "done": True})
