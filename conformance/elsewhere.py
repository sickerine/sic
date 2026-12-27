"""Stands in for the services that tests name, so that nothing leaves the machine."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Answers(BaseHTTPRequestHandler):
    """Streams an answer to a chat, as OpenAI does, and takes anything else that's posted."""

    def do_POST(self):
        self.asked = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        chat = self.path.endswith("/chat/completions")
        answer = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in self.chunks()) + "data: [DONE]\n\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if chat else "text/plain")
        self.end_headers()
        self.wfile.write(answer.encode() if chat else b"")

    def chunks(self):
        for delta, reason in [({"role": "assistant", "content": ""}, None), ({"content": "Fine."}, None), ({}, "stop")]:
            choice = {"index": 0, "delta": delta, "logprobs": None, "finish_reason": reason}
            yield {"id": "chat", "object": "chat.completion.chunk", "created": 0, "model": "any", "choices": [choice]}

    def log_message(self, *_):
        pass


class Elsewhere:
    def __init__(self, answers=Answers):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), answers)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
