"""Receives game state from extras/gta5/TelsizBridge.cs over local UDP.

The script sends one JSON object per tick, e.g.
    {"phone": true, "scripted": false, "wanted": 2}
to 127.0.0.1:<port>. If nothing arrives for `stale_after` seconds the state
falls back to inactive, so the center channel goes back to the main output.
"""

import json
import socket
import threading
import time

DEFAULT_PORT = 47800


def parse_message(data):
    """Parse a datagram into a state dict; returns None if it is not valid."""
    try:
        obj = json.loads(data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(obj, dict):
        return None
    try:
        wanted = int(obj.get("wanted", 0))
    except (TypeError, ValueError):
        wanted = 0
    return {"phone": bool(obj.get("phone", False)),
            "scripted": bool(obj.get("scripted", False)),
            "wanted": wanted}


class GameState:
    def __init__(self, stale_after=2.0, clock=time.monotonic):
        self._clock = clock
        self.stale_after = stale_after
        self._lock = threading.Lock()
        self._state = {"phone": False, "scripted": False, "wanted": 0}
        self._last = None

    def update(self, state):
        with self._lock:
            self._state = dict(state)
            self._last = self._clock()

    def connected(self):
        with self._lock:
            return self._last is not None and self._clock() - self._last <= self.stale_after

    def snapshot(self):
        with self._lock:
            fresh = self._last is not None and self._clock() - self._last <= self.stale_after
            s = dict(self._state) if fresh else {"phone": False, "scripted": False, "wanted": 0}
        s["connected"] = fresh
        return s

    def radio_active(self):
        """True while dialogue should go to the controller (phone call or scripted talk)."""
        s = self.snapshot()
        return s["phone"] or s["scripted"]


class GameBridge:
    """Background UDP listener that feeds a GameState."""

    def __init__(self, port=DEFAULT_PORT, host="127.0.0.1", state=None):
        self.port = port
        self.host = host
        self.state = state or GameState()
        self._sock = None
        self._thread = None
        self._stop = threading.Event()

    def start(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.host, self.port))
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._run, name="telsiz-game", daemon=True)
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            msg = parse_message(data)
            if msg is not None:
                self.state.update(msg)

    def stop(self):
        self._stop.set()
        if self._sock is not None:
            self._sock.close()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
