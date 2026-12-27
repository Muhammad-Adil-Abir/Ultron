"""A simulated cloud provider on this PC. It speaks the documented formats and can be told to misbehave."""

import base64
import contextlib
import io
import json
import socket
import threading
import time
import wave
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def tone(rate=24000, seconds=0.2):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x10\x00" * int(rate * seconds))
    return out.getvalue()


class MockProvider:
    def __init__(self):
        self.reset()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.serve(self, b"")

            def do_POST(self):
                outer.serve(self, self.rfile.read(int(self.headers.get("content-length", 0))))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reset(self):
        self.requests = []
        self.script = []  # one entry per request, such as "ok", 401, 429, "hang", "cut", "garbage", "drop", "slow"
        self.answer = "The answer is forty-two. I hope that helps."
        self.transcript = "what is the ram usage"
        self.models = ["model-one", "whisper-large", "some-tts"]
        self.file = b""
        self.usage = (100, 20)

    def close(self):
        self.server.shutdown()

    def chats(self):
        return [r for r in self.requests if r["path"].endswith(("/chat/completions", "/messages"))]

    def serve(self, h, body):
        kind = h.headers.get("content-type", "")
        data = json.loads(body) if kind.startswith("application/json") and body else body
        self.requests.append({"path": h.path, "headers": {k.lower(): v for k, v in h.headers.items()}, "body": data, "time": time.monotonic()})
        step = self.script.pop(0) if self.script else "ok"
        if isinstance(step, int):
            return self.error(h, step)
        if step == "hang":
            time.sleep(8)
            return None
        if step == "drop":
            self.hang_up(h)
            return None
        if h.path.endswith("/models"):
            return self.reply(h, {"data": [{"id": m} for m in self.models]})
        if h.path.endswith("/audio/transcriptions"):
            head = b"Content-Type: " + kind.encode() + b"\r\n\r\n"
            parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in BytesParser().parsebytes(head + body).get_payload()}
            self.requests[-1]["form"] = parts
            return self.reply(h, {"text": self.transcript})
        if h.path.endswith("/audio/speech"):
            return self.reply(h, tone(), "audio/wav")
        if h.path.endswith("/interactions"):
            audio = base64.b64encode(tone()).decode()
            return self.reply(h, {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": audio}]}]})
        if h.path.endswith("/chat/completions"):
            return self.stream(h, step, anthropic=False)
        if h.path.endswith("/messages"):
            return self.stream(h, step, anthropic=True)
        if h.path.startswith("/files/"):
            return self.send_file(h, step)
        return self.error(h, 404)

    @staticmethod
    def hang_up(h):
        h.close_connection = True
        with contextlib.suppress(OSError):
            h.connection.shutdown(socket.SHUT_RDWR)

    def error(self, h, status):
        text = {401: "invalid api key", 429: "rate limit reached", 400: "maximum context length exceeded", 404: "model not found", 402: "no credit"}.get(status, "server trouble")
        return self.reply(h, {"error": {"message": text}}, status=status, extra={"retry-after": "0"} if status == 429 else {})

    @staticmethod
    def reply(h, data, kind="application/json", status=200, extra=None):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        h.send_response(status)
        h.send_header("content-type", kind)
        h.send_header("content-length", str(len(raw)))
        for k, v in (extra or {}).items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(raw)

    def stream(self, h, step, anthropic):
        h.send_response(200)
        h.send_header("content-type", "text/event-stream")
        h.send_header("connection", "close")
        h.end_headers()
        h.close_connection = True

        def event(d):
            h.wfile.write(b"data: " + (d if isinstance(d, bytes) else json.dumps(d).encode()) + b"\n\n")
            h.wfile.flush()

        words, outer_usage = self.answer.split(" "), self.usage
        try:
            if step == "garbage":
                event(b"{not json")
                return
            if anthropic:
                event({"type": "message_start", "message": {"usage": {"input_tokens": outer_usage[0]}}})
            for i, word in enumerate(words):
                if step == "cut" and i == 3:
                    return
                if step == "slow":
                    time.sleep(0.15)
                piece = word if i == 0 else " " + word
                event({"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}} if anthropic else {"choices": [{"delta": {"content": piece}}]})
            if anthropic:
                event({"type": "message_delta", "usage": {"output_tokens": outer_usage[1]}})
                event({"type": "message_stop"})
            else:
                event({"choices": [{"delta": {}, "finish_reason": "stop"}]})
                event({"choices": [], "usage": {"prompt_tokens": outer_usage[0], "completion_tokens": outer_usage[1]}})
                event(b"[DONE]")
        except OSError:
            self.requests[-1]["client_left"] = True

    def send_file(self, h, step):
        start = 0
        if "range" in h.headers:
            start = int(h.headers["range"].split("=")[1].split("-")[0])
        data = self.file[start:]
        h.send_response(206 if start else 200)
        h.send_header("content-length", str(len(data)))
        h.end_headers()
        if step == "cut":
            h.wfile.write(data[: len(data) // 2])
            h.wfile.flush()
            self.hang_up(h)
            return
        h.wfile.write(data)
