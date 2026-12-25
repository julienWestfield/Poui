"""A small client for Ollama's local HTTP API (standard library only)."""
import json
import urllib.error
import urllib.request


class OllamaError(Exception):
    """Something went wrong, worded for the person to read."""


class Ollama:
    def __init__(self, url: str):
        self.url = url
        # Never send local AI traffic through a system proxy.
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _request(self, path, body=None, timeout=600):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"})
        try:
            return self._open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            try:
                msg = json.load(e).get("error", str(e))
            except ValueError:
                msg = str(e)
            raise OllamaError(msg) from e
        except (urllib.error.URLError, OSError) as e:
            raise OllamaError("The AI service isn't running. Start it with: "
                              "sudo systemctl start ollama") from e

    def _lines(self, path, body):
        with self._request(path, body) as resp:
            try:
                for line in resp:
                    if line.strip():
                        item = json.loads(line)
                        if "error" in item:
                            raise OllamaError(item["error"])
                        yield item
            except (OSError, ValueError) as e:
                raise OllamaError("The connection to the AI service was lost.") from e

    def models(self) -> list[str]:
        with self._request("/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r).get("models", [])]

    def has(self, model: str) -> bool:
        want = model if ":" in model else model + ":latest"
        return want in self.models()

    def capabilities(self, model: str) -> list[str]:
        with self._request("/api/show", {"model": model}, timeout=15) as r:
            return json.load(r).get("capabilities", [])

    def pull(self, model: str):
        """Yield (status text, fraction or None) while downloading."""
        for item in self._lines("/api/pull", {"model": model, "stream": True}):
            total = item.get("total")
            yield item.get("status", ""), (item.get("completed", 0) / total if total else None)

    def chat(self, model, messages, tools, context, think=None):
        body = {"model": model, "messages": messages, "tools": tools, "stream": True,
                "options": {"num_ctx": context, "temperature": 0.3}}
        if think is not None:
            body["think"] = think
        yield from self._lines("/api/chat", body)
