"""Runs the real client against a local fake OpenAI-compatible server."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.config import Settings
from app.services import llm_service

REPLIES = {"good": (200, "<think>hmm</think>Sure:\n```python\nresult = 1\n```"), "limited": (429, "")}


@pytest.fixture
def server(monkeypatch):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            model = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
            calls.append((self.path, model))
            status, text = REPLIES[model]
            body = json.dumps({
                "id": "1", "object": "chat.completion", "created": 1, "model": model,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": text}}],
            } if status == 200 else {"error": {"message": "rate limit"}}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()

    def use(models):
        settings = Settings(_env_file=None, llm_models=models,
                            llm_base_url=f"http://127.0.0.1:{http.server_port}/v1")
        monkeypatch.setattr(llm_service, "get_settings", lambda: settings)
        monkeypatch.setattr(llm_service, "_clients", {})
        return calls

    yield use
    http.shutdown()


async def test_rate_limited_model_falls_through_to_the_next(server):
    calls = server("limited, good")
    assert await llm_service.generate_pandas_code("q", "c") == "result = 1"
    assert calls == [("/v1/chat/completions", "limited"), ("/v1/chat/completions", "good")]


async def test_all_models_limited(server):
    server("limited")
    with pytest.raises(llm_service.LLMUnavailableError):
        await llm_service.generate_pandas_code("q", "c")
    assert await llm_service.phrase_answer("q", 5) == "Here is the computed result."
