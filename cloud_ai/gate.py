"""The network gate: a separate process and the only part of ULTRON that may use the internet.

It reads one JSON request per line from its parent and writes one JSON event per line back. Before it does
anything else it limits itself to the provider addresses it was given. Keys arrive with each request, stay
in memory only for that request and are never written anywhere.
"""

import base64
import json
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from ultron.core import netguard
from ultron.core.redact import redact

RETRY = {408, 409, 429, 500, 502, 503, 504, 529}


class Failure(Exception):
    def __init__(self, kind: str, detail: str = "", *, retry: bool = False, wait: float = 0.0) -> None:
        super().__init__(detail)
        self.kind, self.detail, self.retry, self.wait = kind, detail, retry, wait


class Stopped(Exception):
    pass


def failure_from(response: httpx.Response) -> Failure:
    status = response.status_code
    try:
        body = response.read().decode("utf-8", "replace")
        data = json.loads(body)
        data = data[0] if isinstance(data, list) and data else data
        inner = data.get("error", data) if isinstance(data, dict) else body
        detail = str(inner.get("message", inner) if isinstance(inner, dict) else inner)[:300]
    except ValueError, httpx.HTTPError:
        detail = ""
    try:
        wait = float(response.headers.get("retry-after", "0"))
    except ValueError:
        wait = 0.0
    kind = {401: "key", 403: "key", 404: "model", 413: "too_long", 429: "limit", 402: "billing"}.get(status)
    if kind is None:
        kind = (
            "too_long"
            if status == 400 and ("context" in detail.lower() or "too long" in detail.lower())
            else ("server" if status >= 500 else "request")
        )
    return Failure(kind, f"{status}: {detail}", retry=status in RETRY, wait=wait)


def auth(req: dict[str, Any]) -> dict[str, str]:
    if req.get("style") == "anthropic":
        return {"x-api-key": req["key"], "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {req['key']}"}


def openai_body(req: dict[str, Any]) -> dict[str, Any]:
    messages = []
    for m in req["messages"]:
        if m.get("images"):
            content: Any = [{"type": "text", "text": m["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['data']}"}} for i in m["images"]
            ]
        else:
            content = m["content"]
        messages.append({"role": m["role"], "content": content})
    body = {
        "model": req["model"],
        "messages": messages,
        "stream": True,
        "max_completion_tokens": req["max_tokens"],
        "stream_options": {"include_usage": True},
    }
    if req["provider"] in ("groq", "openai"):
        body["reasoning_effort"] = "low"
    if req.get("json"):
        body["response_format"] = {"type": "json_object"}
    return body


def anthropic_body(req: dict[str, Any]) -> dict[str, Any]:
    system = "\n\n".join(m["content"] for m in req["messages"] if m["role"] == "system")
    messages: list[dict[str, Any]] = []
    for m in req["messages"]:
        if m["role"] == "system":
            continue
        blocks: list[dict[str, Any]] = [
            {"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["data"]}} for i in m.get("images", [])
        ]
        blocks.append({"type": "text", "text": m["content"]})
        if messages and messages[-1]["role"] == m["role"]:
            messages[-1]["content"] += blocks
        else:
            messages.append({"role": m["role"], "content": blocks})
    return {"model": req["model"], "system": system, "messages": messages, "max_tokens": req["max_tokens"], "stream": True}


def sse(response: httpx.Response) -> Iterator[dict[str, Any]]:
    for line in response.iter_lines():
        if line.startswith("data:"):
            data = line[5:].strip()
            if data and data != "[DONE]":
                try:
                    yield json.loads(data)
                except ValueError as exc:
                    raise Failure("broken", "unreadable reply") from exc


class Job:
    def __init__(self, gate: Gate, req: dict[str, Any]) -> None:
        self.gate, self.req, self.stopped = gate, req, threading.Event()
        self.response: httpx.Response | None = None
        self.sent_text = False

    def emit(self, event: str, **data: Any) -> None:
        self.gate.write({"id": self.req["id"], "type": event, **data})

    def cancel(self) -> None:
        self.stopped.set()
        if self.response is not None:
            try:
                self.response.close()
            except Exception:  # noqa: S110 - closing a stream from another thread may race with its end
                pass

    def run(self) -> None:
        attempts = int(self.req.get("retries", 0)) + 1
        for attempt in range(attempts):
            try:
                getattr(self, "do_" + self.req["op"])()
                return
            except Stopped:
                self.emit("error", kind="cancelled", detail="")
                return
            except Failure as exc:
                fail = exc
            except netguard.NetworkBlocked as exc:
                fail = Failure("blocked", str(exc))
            except httpx.TimeoutException:
                fail = Failure("timeout", "no answer in time", retry=True)
            except httpx.TransportError as exc:
                blocked = isinstance(exc.__cause__, netguard.NetworkBlocked) or "network use blocked" in str(exc)
                fail = Failure("blocked" if blocked else "offline", type(exc).__name__, retry=not blocked)
            except Exception as exc:
                fail = Failure("broken", type(exc).__name__ + ": " + str(exc)[:200])
            if self.stopped.is_set():
                self.emit("error", kind="cancelled", detail="")
                return
            # Never repeat a request after text has arrived: that could answer, and charge, twice.
            wait = min(fail.wait or 0.8 * 2**attempt, 60)
            if not fail.retry or self.sent_text or attempt == attempts - 1 or wait > 12:
                self.emit("error", kind=fail.kind, detail=redact(fail.detail), wait=fail.wait)
                return
            self.emit("retry", attempt=attempt + 1, wait=wait)
            if self.stopped.wait(wait):
                self.emit("error", kind="cancelled", detail="")
                return

    def timeout(self) -> httpx.Timeout:
        limit = float(self.req.get("timeout", 45))
        return httpx.Timeout(limit, connect=min(limit, 10))

    def do_chat(self) -> None:
        req = self.req
        anthropic = req["style"] == "anthropic"
        url = req["base_url"] + ("/messages" if anthropic else "/chat/completions")
        body = anthropic_body(req) if anthropic else openai_body(req)
        used = {"input": 0, "output": 0}
        with self.gate.client.stream("POST", url, json=body, headers=auth(req), timeout=self.timeout()) as response:
            self.response = response
            if response.status_code != 200:
                raise failure_from(response)
            finished = False
            for event in sse(response):
                if self.stopped.is_set():
                    raise Stopped
                if "error" in event:
                    raise Failure("server", str(event["error"])[:300], retry=True)
                text = ""
                if anthropic:
                    kind = event.get("type")
                    if kind == "message_start":
                        used["input"] = int(event["message"].get("usage", {}).get("input_tokens", 0))
                    elif kind == "content_block_delta":
                        text = event["delta"].get("text", "") if event["delta"].get("type") == "text_delta" else ""
                    elif kind == "message_delta":
                        used["output"] = int(event.get("usage", {}).get("output_tokens", 0))
                    elif kind == "message_stop":
                        finished = True
                else:
                    usage = event.get("usage") or (event.get("x_groq") or {}).get("usage")
                    if usage:
                        used = {"input": int(usage.get("prompt_tokens", 0)), "output": int(usage.get("completion_tokens", 0))}
                    for choice in event.get("choices") or []:
                        text += (choice.get("delta") or {}).get("content") or ""
                        finished = finished or bool(choice.get("finish_reason"))
                if text:
                    self.sent_text = True
                    self.emit("delta", text=text)
        if not finished:
            raise Failure("cut", "the reply ended early", retry=True)
        self.emit("done", input_tokens=used["input"], output_tokens=used["output"])

    def do_models(self) -> None:
        response = self.gate.client.get(self.req["base_url"] + "/models", headers=auth(self.req), timeout=self.timeout())
        if response.status_code != 200:
            raise failure_from(response)
        names = sorted(str(m["id"]).removeprefix("models/") for m in response.json().get("data", []))
        self.emit("done", models=names)

    def do_stt(self) -> None:
        req = self.req
        fields = {"model": req["model"], "response_format": "json"}
        if req.get("language"):
            fields["language"] = req["language"]
        response = self.gate.client.post(
            req["base_url"] + "/audio/transcriptions",
            headers=auth(req),
            data=fields,
            timeout=self.timeout(),
            files={"file": ("speech.wav", base64.b64decode(req["audio"]), "audio/wav")},
        )
        if response.status_code != 200:
            raise failure_from(response)
        self.emit("done", text=str(response.json().get("text", "")).strip())

    def do_tts(self) -> None:
        req = self.req
        if req["tts_style"] == "gemini":
            url = req["base_url"].removesuffix("/openai") + "/interactions"
            content = [{"type": "text", "text": req["text"]}]
            body: dict[str, Any] = {
                "model": req["model"],
                "input": [{"type": "user_input", "content": content}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": req["voice"]}]},
            }
            headers = {"x-goog-api-key": req["key"]}
        else:
            url = req["base_url"] + "/audio/speech"
            body = {"model": req["model"], "input": req["text"], "voice": req["voice"], "response_format": "wav"}
            headers = auth(req)
        response = self.gate.client.post(url, json=body, headers=headers, timeout=self.timeout())
        if response.status_code != 200:
            raise failure_from(response)
        if req["tts_style"] == "gemini":
            audio = next(
                (
                    c["data"]
                    for s in response.json().get("steps", [])
                    if s.get("type") == "model_output"
                    for c in s.get("content", [])
                    if c.get("type") == "audio"
                ),
                None,
            )
            if audio is None:
                raise Failure("broken", "no audio in the reply")
        else:
            audio = base64.b64encode(response.content).decode("ascii")
        self.emit("done", audio=audio)

    def do_download(self) -> None:
        """Model download with resume. Redirects are followed only to addresses on the list."""
        req, target = self.req, Path(self.req["target"])
        have = target.stat().st_size if target.is_file() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        with self.gate.client.stream(
            "GET", req["url"], headers=headers, follow_redirects=True, timeout=httpx.Timeout(60, connect=15)
        ) as response:
            self.response = response
            if response.status_code == 416 and have == req["size"]:
                self.emit("done", bytes=have)
                return
            if response.status_code not in (200, 206):
                raise failure_from(response)
            if response.status_code == 200:
                have = 0
            last = 0.0
            with target.open("ab" if have else "wb") as out:
                for chunk in response.iter_bytes(1024 * 1024):
                    if self.stopped.is_set():
                        raise Stopped
                    have += len(chunk)
                    if have > req["size"]:
                        raise Failure("broken", "file larger than announced")
                    out.write(chunk)
                    if time.monotonic() - last > 0.25:
                        last = time.monotonic()
                        self.emit("progress", bytes=have)
        if have < req["size"]:
            raise Failure("cut", "download ended early", retry=True)
        self.emit("done", bytes=have)


class Gate:
    def __init__(self) -> None:
        self.out = sys.stdout.buffer
        self.lock = threading.Lock()
        self.jobs: dict[str, Job] = {}
        # trust_env off: no proxy or certificate setting from the environment can redirect traffic.
        self.client = httpx.Client(trust_env=False, follow_redirects=False)

    def write(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n"
        with self.lock:
            self.out.write(data)
            self.out.flush()

    def handle(self, req: dict[str, Any]) -> None:
        if req.get("op") == "cancel":
            if job := self.jobs.get(req["target"]):
                job.cancel()
            return
        if req.get("op") not in ("chat", "models", "stt", "tts", "download"):
            self.write({"id": req.get("id", ""), "type": "error", "kind": "request", "detail": "unknown request"})
            return
        job = Job(self, req)
        self.jobs[req["id"]] = job

        def work() -> None:
            try:
                job.run()
            finally:
                self.jobs.pop(req["id"], None)

        threading.Thread(target=work, daemon=True).start()


def main() -> int:
    source = sys.stdin.buffer
    hello = json.loads(source.readline())
    netguard.install(loopback=bool(hello.get("test_loopback")), hosts=hello["hosts"])
    gate = Gate()
    gate.write({"id": "", "type": "ready"})
    for line in source:  # ends when ULTRON closes the pipe, including after a crash
        try:
            gate.handle(json.loads(line))
        except (ValueError, KeyError) as exc:
            gate.write({"id": "", "type": "error", "kind": "request", "detail": type(exc).__name__})
    return 0


if __name__ == "__main__":
    sys.exit(main())
