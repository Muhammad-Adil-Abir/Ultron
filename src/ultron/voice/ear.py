"""The listening helper: a separate process that holds the microphone while Voice Mode is on.

It has no network access. While it waits for "Hey, ULTRON", nothing leaves it except short status words: sound is compared
and forgotten. Only after it has heard the phrase, or when the main program asks for it, does it pass sound on, and only to
the main program. When the main program ends or closes the pipe, this process ends too, and Windows closes the microphone.

Messages out: one letter, the length, the content. S status, H phrase heard, L level (only during a test), A sound.
Messages in: one JSON object on each line.
"""

import json
import logging
import os
import queue
import struct
import sys
import threading
import time
from array import array
from collections import deque
from typing import Any, BinaryIO

from ultron.core import netguard
from ultron.core.errors import UltronError
from ultron.voice.audio import FRAME, SoundDevices
from ultron.voice.wake import STEP, WakeEngine

BACK = 8  # frames of 20 ms kept from just before the phrase was recognised, so that a quick question keeps its first sound
STALLED = 3.0  # seconds without sound from an open microphone
GAP = 8.0  # a jump of the clock: the PC was asleep
RETRY = (1, 2, 4, 8, 15)


class Ear:
    def __init__(self, out: BinaryIO, card: Any, engine: Any) -> None:
        self.out, self.card, self.engine = out, card, engine
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=400)
        self.orders: queue.Queue[dict[str, Any]] = queue.Queue()
        self.job = "closed"  # closed | wait | pass | test
        self.device = ""
        self.open = False
        self.told = False  # the main program knows that sound is arriving
        self.step = bytearray()
        self.recent: deque[bytes] = deque(maxlen=BACK)
        self.last_sound = 0.0
        self.tries, self.next_try = 0, 0.0
        self.lock = threading.Lock()

    # Messages ----------------------------------------------------------------------------------------
    def send(self, kind: bytes, content: bytes) -> None:
        with self.lock:
            self.out.write(kind + struct.pack("<I", len(content)) + content)
            self.out.flush()

    def status(self, state: str, detail: str = "") -> None:
        self.send(b"S", json.dumps({"state": state, "detail": detail[:300]}).encode())

    # Microphone --------------------------------------------------------------------------------------
    def _arrived(self, frame: bytes) -> None:
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            pass

    def _forget(self) -> None:
        """Throws away all sound that is still in memory."""
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break
        self.step.clear()
        self.recent.clear()
        self.engine.reset()

    def _open(self, now: float) -> None:
        if self.open or now < self.next_try:
            return
        try:
            if self.tries:
                self.card.refresh()  # after sleep or a changed device the sound system must look again
            self.card.open_microphone(self._arrived, self.device)
        except UltronError as exc:
            self.next_try = now + RETRY[min(self.tries, len(RETRY) - 1)]
            self.tries += 1
            if self.tries == 1:
                self.status("lost", exc.detail)
            return
        self.open, self.told, self.tries, self.next_try, self.last_sound = True, False, 0, 0.0, now

    def _close(self) -> None:
        was, self.open = self.open, False
        if was:
            self.card.close_microphone()
        self._forget()

    # Work --------------------------------------------------------------------------------------------
    def order(self, order: dict[str, Any]) -> bool:
        """Carries out one order. False ends the process."""
        what = order.get("do")
        if "sensitivity" in order:
            self.engine.set_sensitivity(str(order["sensitivity"]))
        if "device" in order and order["device"] != self.device:
            self.device = str(order["device"])
            self._close()
        if what == "stop":
            return False
        if what in ("closed", "wait", "pass", "test"):
            self.job = what
            self._forget()
            self.tries, self.next_try = 0, 0.0
            if what == "closed":
                self._close()
                self.status("closed")
        return True

    def sound(self, frame: bytes) -> None:
        if self.job == "pass":
            self.send(b"A", frame)
            return
        self.recent.append(frame)
        self.step += frame
        if len(self.step) < STEP * 2:
            return
        piece = bytes(self.step[: STEP * 2])
        del self.step[: STEP * 2]
        score = self.engine.feed(piece)
        if self.job == "test":
            loud = max((abs(v) for v in array("h", piece)), default=0) / 32768
            self.send(b"L", json.dumps({"score": round(score, 3), "loud": round(loud, 3), "heard": self.engine.heard(score)}).encode())
            if self.engine.heard(score):
                self.engine.reset()
        elif self.engine.heard(score):
            kept = list(self.recent)
            self._forget()
            self.job = "pass"
            self.send(b"H", json.dumps({"score": round(score, 3)}).encode())
            for old in kept:
                self.send(b"A", old)

    def run(self) -> None:
        self.status("ready")
        wall, steady, beat = time.time(), time.monotonic(), 0.0
        while True:
            try:
                while True:
                    if not self.order(self.orders.get_nowait()):
                        self._close()
                        return
            except queue.Empty:
                pass
            now, now_wall = time.monotonic(), time.time()
            slept = abs((now_wall - wall) - (now - steady)) > GAP or now - steady > GAP
            if slept and self.job != "closed":  # forget the old sound, open the microphone again, wait for the phrase
                self._close()
                self.job = "wait" if self.job == "pass" else self.job
                self.tries, self.next_try = 1, now + 1
                self.status("slept")
            wall, steady = now_wall, now
            if self.job != "closed":
                self._open(now)
                if self.open and now - self.last_sound > STALLED:
                    self._close()
                    self.tries, self.next_try = 1, now + 1
                    self.status("lost", "no sound arrived")
            if now - beat > 1:
                beat = now
                self.status("alive")
            try:
                frame = self.frames.get(timeout=0.05 if self.open else 0.2)
            except queue.Empty:
                continue
            self.last_sound = now
            if self.open and not self.told:
                self.told = True
                self.status("open")  # said only when sound really arrives
            if self.open and self.job != "closed" and len(frame) == FRAME * 2:
                self.sound(frame)


def main() -> int:
    netguard.install(loopback=False)  # nothing in this process may use a network, not even this PC's own addresses
    logging.disable(logging.CRITICAL)
    out = sys.stdout.buffer
    try:
        ear = Ear(out, SoundDevices(), WakeEngine())
    except UltronError as exc:
        content = json.dumps({"state": "failed", "detail": f"{exc.user_message} {exc.detail}"[:400]}).encode()
        out.write(b"S" + struct.pack("<I", len(content)) + content)
        out.flush()
        return 1

    def read() -> None:
        for line in sys.stdin.buffer:
            try:
                ear.orders.put(dict(json.loads(line)))
            except ValueError:
                continue
        ear.orders.put({"do": "stop"})

    threading.Thread(target=read, daemon=True).start()
    try:
        ear.run()
    except OSError:  # the main program is gone
        ear._close()
    os._exit(0)  # the reading thread still waits for orders; there is nothing left to tidy up


if __name__ == "__main__":
    sys.exit(main())
