"""Threaded audio pipeline.

    capture thread  --in_ring-->  process thread  --ctrl_ring-->  controller output thread
                                                  --main_ring-->  main (laptop) output thread

Every device thread reconnects on its own with increasing back-off when its
device disappears (e.g. 0x88890004 AUDCLNT_E_DEVICE_INVALIDATED, or the
controller's Bluetooth link dropping), so the app keeps running.
"""

import sys
import threading
import time
import warnings
from dataclasses import dataclass, field

import numpy as np

from . import devices
from .dsp import (RadioFilter, SoundQueue, VoiceGate, downmix_without_center,
                  extract_center, make_beep, make_squelch)
from .meter import LevelMeter, StereoDetector, channel_labels
from .ringbuffer import RingBuffer
from .vad import make_vad

MODES = ("voice", "center", "all", "game", "meter")
CENTER_MODES = ("center", "game")
AUDIBLE = 1e-4


@dataclass
class Config:
    mode: str = "voice"
    source: str = None
    device: str = None             # controller name override
    main: str = None               # main / laptop output (required for center & game)
    samplerate: int = 48000
    blocksize: int = 480
    latency: float = 0.1           # max buffered audio per ring, seconds
    low: float = 300.0
    high: float = 3400.0
    drive: float = 2.0
    hiss: float = 0.0
    threshold: float = -45.0
    hold: float = 0.25
    controller_volume: float = 1.0
    main_volume: float = 1.0
    beeps: bool = True
    radio_filter: bool = True      # 'all' mode only
    keep_center_on_main: bool = False
    vad: str = "off"               # off | spectral | webrtc
    vad_sensitivity: float = 0.5
    game_port: int = 47800


@dataclass
class Stats:
    discontinuities: int = 0
    underruns: dict = field(default_factory=lambda: {"controller": 0, "main": 0})
    reconnects: dict = field(default_factory=lambda: {"source": 0, "controller": 0, "main": 0})
    connected: dict = field(default_factory=lambda: {"source": False, "controller": False, "main": False})


# --- warnings hook: count soundcard's "data discontinuity" instead of printing it ---

_hook_lock = threading.Lock()
_hook_users = []
_orig_showwarning = None


def _showwarning(message, category, filename, lineno, file=None, line=None):
    if "data discontinuity" in str(message):
        for p in list(_hook_users):
            p.stats.discontinuities += 1
        return
    _orig_showwarning(message, category, filename, lineno, file, line)


def _install_hook(p):
    global _orig_showwarning
    with _hook_lock:
        if not _hook_users:
            _orig_showwarning = warnings.showwarning
            warnings.showwarning = _showwarning
        _hook_users.append(p)


def _remove_hook(p):
    with _hook_lock:
        if p in _hook_users:
            _hook_users.remove(p)
        if not _hook_users and _orig_showwarning is not None:
            warnings.showwarning = _orig_showwarning


def _com_init():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
        except Exception:
            pass


def describe_error(exc):
    text = str(exc)
    if "88890004" in text.lower():
        return "device disconnected (0x88890004 AUDCLNT_E_DEVICE_INVALIDATED)"
    return f"{type(exc).__name__}: {text}"


def mono_mix(block):
    """Mono of any channel layout; keeps the center channel of 5.1/7.1."""
    b = np.asarray(block, dtype=np.float32)
    if b.ndim == 1:
        return b
    if b.shape[1] == 1:
        return b[:, 0].copy()
    if b.shape[1] == 2:
        return b.mean(axis=1)
    return downmix_without_center(b, keep_center=True).mean(axis=1)


def stereo_mix(block):
    b = np.asarray(block, dtype=np.float32)
    if b.ndim == 1:
        b = b[:, None]
    if b.shape[1] == 1:
        return np.repeat(b, 2, axis=1)
    if b.shape[1] == 2:
        return b.copy()
    return downmix_without_center(b, keep_center=True)


class DeviceFinder:
    """Device lookup; replaceable in tests."""

    def source(self, name):
        return devices.find_source(name)

    def controller(self, name):
        return devices.find_controller(name)

    def speaker(self, name):
        return devices.find_speaker(name)


def _name(d):
    return str(getattr(d, "name", d))


class Pipeline:
    def __init__(self, cfg, finder=None, game_state=None, log=None):
        if cfg.mode not in MODES:
            raise ValueError(f"unknown mode {cfg.mode}")
        self.cfg = cfg
        self.finder = finder or DeviceFinder()
        self.game_state = game_state
        self.log = log or (lambda msg: print(msg, file=sys.stderr))
        self.stats = Stats()
        self.controller_volume = cfg.controller_volume
        self.main_volume = cfg.main_volume
        self._stop = threading.Event()
        self._threads = []
        self._devs = {}
        self.names = {}
        self.in_ring = self.ctrl_ring = self.main_ring = None
        self.gate_open = False
        self.vad_speech = None
        self.error = None

    # ---------- setup ----------

    def _resolve(self):
        cfg = self.cfg
        src = self.finder.source(cfg.source)
        self._devs["source"] = src
        self.in_channels = devices.device_channels(src)
        if cfg.mode == "meter":
            return
        ctrl = self.finder.controller(cfg.device)
        self._devs["controller"] = ctrl
        devices.check_no_feedback(src, ctrl)
        if cfg.mode in CENTER_MODES:
            if not cfg.main:
                raise devices.DeviceError(f"{cfg.mode} mode needs a main (laptop) output device.")
            if self.in_channels < 3:
                raise devices.DeviceError(
                    f"Source '{_name(src)}' has {self.in_channels} channels; {cfg.mode} mode needs "
                    "5.1 or 7.1. In Windows Sound settings, configure the device as 5.1/7.1 "
                    "(for VB-CABLE: 'CABLE Input' > Configure)."
                )
        if cfg.main:
            main = self.finder.speaker(cfg.main)
            if _name(main) == _name(ctrl):
                raise devices.DeviceError("The main output cannot be the controller itself.")
            devices.check_no_main_feedback(src, main)
            self._devs["main"] = main

    def start(self):
        cfg = self.cfg
        self._resolve()
        self.names = {k: _name(v) for k, v in self._devs.items()}
        sr, bs = cfg.samplerate, cfg.blocksize
        self.max_frames = max(int(cfg.latency * sr), 2 * bs)
        cap = max(self.max_frames, 4 * bs)
        self.labels = channel_labels(self.in_channels)
        self.meter = LevelMeter(self.in_channels, sr)
        self.out_meter = LevelMeter(1, sr)
        self.stereo = StereoDetector(sr)
        if cfg.mode != "meter":
            self.in_ring = RingBuffer(self.in_channels, cap)
            self.ctrl_ring = RingBuffer(1, cap)
            if "main" in self._devs:
                self.main_ring = RingBuffer(2, cap)
            self.radio = RadioFilter(sr, cfg.low, cfg.high, cfg.drive, cfg.hiss)
            self.gate = VoiceGate(sr, cfg.threshold, hold=cfg.hold)
            self.vad = make_vad(cfg.vad, sr, cfg.vad_sensitivity)
            self.queue = SoundQueue()
            self.beep = make_beep(sr) if cfg.beeps else None
            self.squelch = make_squelch(sr) if cfg.beeps else None
        _install_hook(self)
        self._spawn("source", self._capture_body)
        if cfg.mode != "meter":
            self._threads.append(threading.Thread(target=self._process_loop,
                                                  name="telsiz-process", daemon=True))
            self._spawn("controller", lambda d: self._output_body("controller", d, self.ctrl_ring))
            if self.main_ring is not None:
                self._spawn("main", lambda d: self._output_body("main", d, self.main_ring))
        for t in self._threads:
            t.start()
        return self

    def _spawn(self, key, body):
        t = threading.Thread(target=self._device_loop, args=(key, body),
                             name=f"telsiz-{key}", daemon=True)
        self._threads.append(t)

    # ---------- lifecycle ----------

    @property
    def running(self):
        return not self._stop.is_set()

    def stop(self):
        self._stop.set()
        for r in (self.in_ring, self.ctrl_ring, self.main_ring):
            if r is not None:
                r.close()
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2.0)
        _remove_hook(self)

    def wait(self, timeout=None):
        return self._stop.wait(timeout)

    # ---------- device threads ----------

    def _find_again(self, key):
        name = self.names.get(key)
        if key == "source":
            return self.finder.source(name)
        if key == "controller":
            return self.finder.controller(name)
        return self.finder.speaker(name)

    def _device_loop(self, key, body):
        _com_init()
        delay = 0.5
        dev = self._devs.get(key)
        while not self._stop.is_set():
            began = time.monotonic()
            try:
                if dev is None:
                    dev = self._find_again(key)
                body(dev)
            except Exception as exc:  # noqa: BLE001 - any device failure -> reconnect
                if self._stop.is_set():
                    break
                self.log(f"[{key}] {describe_error(exc)}; reconnecting in {delay:.1f}s")
            self.stats.connected[key] = False
            if self._stop.is_set():
                break
            dev = None
            if time.monotonic() - began > 10.0:
                delay = 0.5
            if self._stop.wait(delay):
                break
            self.stats.reconnects[key] += 1
            delay = min(delay * 2, 10.0)

    def _capture_body(self, dev):
        cfg = self.cfg
        with dev.recorder(samplerate=cfg.samplerate, channels=self.in_channels,
                          blocksize=cfg.blocksize) as rec:
            self.stats.connected["source"] = True
            while not self._stop.is_set():
                data = rec.record(numframes=None)
                if data is None or len(data) == 0:
                    continue
                data = np.asarray(data, dtype=np.float32)
                if data.ndim == 1:
                    data = data[:, None]
                if data.shape[1] != self.in_channels:
                    fixed = np.zeros((len(data), self.in_channels), dtype=np.float32)
                    k = min(data.shape[1], self.in_channels)
                    fixed[:, :k] = data[:, :k]
                    data = fixed
                self.meter.update(data)
                self.stereo.update(data)
                if self.in_ring is not None:
                    self.in_ring.write(data)

    def _output_body(self, key, dev, ring):
        cfg = self.cfg
        bs = cfg.blocksize
        wait = 2.0 * bs / cfg.samplerate
        last_audible = False
        with dev.player(samplerate=cfg.samplerate, channels=2, blocksize=bs) as pl:
            self.stats.connected[key] = True
            while not self._stop.is_set():
                block = ring.read_wait(bs, timeout=wait)
                if block is None:
                    part = ring.read(bs, pad=False)
                    if last_audible:
                        self.stats.underruns[key] += 1
                    block = np.zeros((bs, ring.channels), dtype=np.float32)
                    block[:len(part)] = part
                ring.trim(self.max_frames)
                vol = self.controller_volume if key == "controller" else self.main_volume
                out = np.clip(block * float(vol), -1.0, 1.0)
                if out.shape[1] == 1:
                    out = np.repeat(out, 2, axis=1)
                if key == "controller":
                    self.out_meter.update(out[:, :1])
                last_audible = bool(np.max(np.abs(out)) > AUDIBLE) if len(out) else False
                pl.play(out)

    # ---------- processing ----------

    def _process_loop(self):
        bs = self.cfg.blocksize
        while not self._stop.is_set():
            block = self.in_ring.read_wait(bs, timeout=0.2)
            if block is None:
                continue
            self.in_ring.trim(self.max_frames)
            try:
                ctrl, main = self.process_block(block)
            except Exception as exc:  # noqa: BLE001
                self.error = describe_error(exc)
                self.log(f"[process] {self.error}")
                continue
            self.ctrl_ring.write(ctrl)
            if self.main_ring is not None and main is not None:
                self.main_ring.write(main)

    def _radio_gate(self, mono, allow=True):
        x = self.radio.process(mono)
        vad_ok = True
        if self.vad is not None:
            vad_ok = self.vad.process(mono)
            self.vad_speech = vad_ok
        gain, ev = self.gate.process(x, allow_open=allow and vad_ok)
        self.gate_open = self.gate.is_open
        if ev == "open" and self.beep is not None:
            self.queue.push(self.beep)
        elif ev == "close" and self.squelch is not None:
            self.queue.push(self.squelch)
        return x * gain

    def process_block(self, block):
        """One block of source frames -> (controller mono, main stereo or None)."""
        cfg = self.cfg
        mode = cfg.mode
        main = None
        if mode == "voice":
            ctrl = self._radio_gate(mono_mix(block))
            if self.main_ring is not None:
                main = stereo_mix(block)
        elif mode == "all":
            ctrl = mono_mix(block)
            if cfg.radio_filter:
                ctrl = self.radio.process(ctrl)
            if self.main_ring is not None:
                main = stereo_mix(block)
        elif mode == "center":
            ctrl = self._radio_gate(extract_center(block))
            main = downmix_without_center(block, cfg.keep_center_on_main)
        elif mode == "game":
            active = self.game_state.radio_active() if self.game_state is not None else False
            center = extract_center(block) if active else np.zeros(len(block), dtype=np.float32)
            ctrl = self._radio_gate(center, allow=active)
            main = downmix_without_center(block, keep_center=not active)
        else:
            raise ValueError(mode)
        ctrl = self.queue.mix_into(ctrl)
        return ctrl.astype(np.float32), main

    # ---------- status ----------

    def status(self):
        s = self.stats
        rings = {k: r for k, r in (("in", self.in_ring), ("controller", self.ctrl_ring),
                                    ("main", self.main_ring)) if r is not None}
        sr = self.cfg.samplerate
        return {
            "mode": self.cfg.mode,
            "names": dict(self.names),
            "connected": dict(s.connected),
            "labels": list(self.labels),
            "levels_db": self.meter.levels_db(),
            "controller_db": self.out_meter.levels_db()[0] if self.cfg.mode != "meter" else None,
            "gate_open": self.gate_open,
            "vad_speech": self.vad_speech,
            "buffered_ms": {k: 1000.0 * len(r) / sr for k, r in rings.items()},
            "overflows": sum(r.overflows for r in rings.values()),
            "underruns": dict(s.underruns),
            "discontinuities": s.discontinuities,
            "reconnects": dict(s.reconnects),
            "stereo_suspected": self.stereo.stereo_suspected,
            "game": self.game_state.snapshot() if self.game_state is not None else None,
            "error": self.error,
        }


def status_line(st):
    c = st["connected"]
    parts = ["src " + ("ok" if c["source"] else "--")]
    if st["mode"] != "meter":
        parts.append("ctrl " + ("ok" if c["controller"] else "--"))
        if "main" in st["names"]:
            parts.append("main " + ("ok" if c["main"] else "--"))
        parts.append("RADIO ON " if st["gate_open"] else "radio off")
        buf = st["buffered_ms"]
        parts.append(f"buf {buf.get('in', 0):.0f}/{buf.get('controller', 0):.0f}ms")
        parts.append(f"ovf {st['overflows']}")
        parts.append(f"und {sum(st['underruns'].values())}")
    parts.append(f"disc {st['discontinuities']}")
    rc = sum(st["reconnects"].values())
    if rc:
        parts.append(f"reconn {rc}")
    g = st.get("game")
    if g is not None:
        parts.append("game " + ("--" if not g["connected"] else
                                 ("PHONE" if g["phone"] else "TALK" if g["scripted"] else "idle")))
    line = " | ".join(parts)
    if st["stereo_suspected"]:
        line += "  !! center silent: game is outputting stereo (set 5.1/7.1)"
    return line
