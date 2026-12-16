"""Pipeline tests with fake soundcard devices (no audio hardware needed)."""

import threading
import time
import warnings

import numpy as np
import pytest

from telsiz import pipeline as pl
from telsiz.devices import DeviceError
from telsiz.gamebridge import GameState
from telsiz.pipeline import Config, Pipeline, mono_mix, status_line, stereo_mix

SR = 48000
BS = 480


class FakeRecorder:
    def __init__(self, dev):
        self.dev = dev

    def __enter__(self):
        if self.dev.fail_open > 0:
            self.dev.fail_open -= 1
            raise RuntimeError("Error 0x88890004")
        return self

    def __exit__(self, *a):
        return False

    def record(self, numframes=None):
        time.sleep(BS / SR / 4)  # faster than real time; ring trimming bounds latency
        self.dev.calls += 1
        if self.dev.die_after and self.dev.calls == self.dev.die_after:
            raise RuntimeError("Error 0x88890004")
        if self.dev.discontinuity and self.dev.calls % 5 == 0:
            warnings.warn("data discontinuity in recording", RuntimeWarning)
        return self.dev.make_block(BS)


class FakePlayer:
    def __init__(self, dev):
        self.dev = dev

    def __enter__(self):
        if self.dev.fail_open > 0:
            self.dev.fail_open -= 1
            raise RuntimeError("Error 0x88890004")
        return self

    def __exit__(self, *a):
        return False

    def play(self, data):
        assert data.ndim == 2 and data.shape[1] == 2
        with self.dev.lock:
            self.dev.played.append(np.array(data))
        time.sleep(len(data) / SR / self.dev.speed)


class FakeDevice:
    def __init__(self, name, channels=2, signal=None, isloopback=True):
        self.name = name
        self.channels = channels
        self.isloopback = isloopback
        self.signal = signal  # fn(n, channels) -> block
        self.fail_open = 0
        self.die_after = 0
        self.calls = 0
        self.discontinuity = False
        self.speed = 4.0  # playback speed vs real time
        self.played = []
        self.lock = threading.Lock()

    def make_block(self, n):
        if self.signal is None:
            return np.zeros((n, self.channels), dtype=np.float32)
        return self.signal(n, self.channels)

    def recorder(self, samplerate, channels=None, blocksize=None):
        assert channels == self.channels
        return FakeRecorder(self)

    def player(self, samplerate, channels=None, blocksize=None):
        return FakePlayer(self)

    def output(self):
        with self.lock:
            return np.concatenate(self.played) if self.played else np.zeros((0, 2))


class FakeFinder:
    def __init__(self, source, controller, main=None):
        self.devs = {"source": source, "controller": controller, "main": main}
        self.lookups = {"source": 0, "controller": 0, "main": 0}

    def source(self, name):
        self.lookups["source"] += 1
        return self.devs["source"]

    def controller(self, name):
        self.lookups["controller"] += 1
        return self.devs["controller"]

    def speaker(self, name):
        self.lookups["main"] += 1
        if self.devs["main"] is None:
            raise DeviceError("no main")
        return self.devs["main"]


def tone_signal(ch_index=None, amp=0.3, f=700.0):
    state = {"t": 0}

    def sig(n, channels):
        t = (np.arange(n) + state["t"]) / SR
        state["t"] += n
        s = (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)
        out = np.zeros((n, channels), dtype=np.float32)
        if ch_index is None:
            out[:] = s[:, None]
        else:
            out[:, ch_index] = s
        return out
    return sig


def run_for(p, seconds):
    p.start()
    try:
        time.sleep(seconds)
        return p.status()
    finally:
        p.stop()


def test_voice_mode_reaches_controller_and_threads_stop():
    src = FakeDevice("Speakers", 2, tone_signal())
    ctrl = FakeDevice("Wireless Controller")
    p = Pipeline(Config(mode="voice", source="Speakers"), finder=FakeFinder(src, ctrl), log=lambda m: None)
    st = run_for(p, 0.6)
    out = ctrl.output()
    assert len(out) > 0
    assert np.max(np.abs(out)) > 0.05
    assert st["connected"]["source"] and st["connected"]["controller"]
    assert st["gate_open"]
    assert not [t for t in threading.enumerate() if t.name.startswith("telsiz-") and t.is_alive()]


def test_center_mode_splits_channels():
    src = FakeDevice("CABLE Input", 6, tone_signal(ch_index=2))
    ctrl = FakeDevice("Wireless Controller")
    main = FakeDevice("Laptop Speakers")
    p = Pipeline(Config(mode="center", source="CABLE", main="Laptop"),
                 finder=FakeFinder(src, ctrl, main), log=lambda m: None)
    run_for(p, 0.6)
    assert np.max(np.abs(ctrl.output())) > 0.05
    assert np.max(np.abs(main.output())) < 1e-6   # center removed from main


def test_center_mode_rejects_stereo_source():
    src = FakeDevice("CABLE Input", 2)
    p = Pipeline(Config(mode="center", source="CABLE", main="Laptop"),
                 finder=FakeFinder(src, FakeDevice("Wireless Controller"), FakeDevice("Laptop")),
                 log=lambda m: None)
    with pytest.raises(DeviceError, match="5.1"):
        p.start()


def test_center_mode_requires_main():
    src = FakeDevice("CABLE Input", 6)
    p = Pipeline(Config(mode="center", source="CABLE"),
                 finder=FakeFinder(src, FakeDevice("Wireless Controller")), log=lambda m: None)
    with pytest.raises(DeviceError):
        p.start()


def test_main_feedback_rejected():
    src = FakeDevice("Laptop Speakers", 2)
    main = FakeDevice("Laptop Speakers")
    p = Pipeline(Config(mode="voice", source="Laptop", main="Laptop"),
                 finder=FakeFinder(src, FakeDevice("Wireless Controller"), main), log=lambda m: None)
    with pytest.raises(DeviceError, match="echo"):
        p.start()


def test_controller_as_source_rejected():
    ctrl = FakeDevice("Wireless Controller")
    p = Pipeline(Config(mode="voice"), finder=FakeFinder(ctrl, ctrl), log=lambda m: None)
    with pytest.raises(DeviceError):
        p.start()


def test_reconnects_after_device_invalidated():
    src = FakeDevice("Speakers", 2, tone_signal())
    src.die_after = 20
    ctrl = FakeDevice("Wireless Controller")
    ctrl.fail_open = 2
    logs = []
    finder = FakeFinder(src, ctrl)
    p = Pipeline(Config(mode="voice"), finder=finder, log=logs.append)
    st = run_for(p, 4.5)
    assert st["reconnects"]["source"] >= 1
    assert st["reconnects"]["controller"] >= 2
    assert st["connected"]["source"] and st["connected"]["controller"]
    assert any("0x88890004" in m for m in logs)
    assert len(ctrl.output()) > 0


def test_discontinuities_counted_not_printed(recwarn):
    src = FakeDevice("Speakers", 2, tone_signal())
    src.discontinuity = True
    p = Pipeline(Config(mode="meter"), finder=FakeFinder(src, None), log=lambda m: None)
    st = run_for(p, 0.4)
    assert st["discontinuities"] > 0
    assert warnings.showwarning is not pl._showwarning  # hook removed after stop


def test_runtime_volume_change():
    src = FakeDevice("Speakers", 2, tone_signal())
    ctrl = FakeDevice("Wireless Controller")
    p = Pipeline(Config(mode="all", radio_filter=False), finder=FakeFinder(src, ctrl), log=lambda m: None)
    p.start()
    try:
        time.sleep(0.4)
        p.controller_volume = 0.0
        time.sleep(0.2)
        with ctrl.lock:
            ctrl.played.clear()
        time.sleep(0.3)
    finally:
        p.stop()
    assert len(ctrl.output()) > 0
    assert np.max(np.abs(ctrl.output())) == 0.0


def test_latency_is_bounded():
    src = FakeDevice("Speakers", 2, tone_signal())   # produces ~4x real time
    ctrl = FakeDevice("Wireless Controller")
    ctrl.speed = 1.0                                   # consumes in real time
    p = Pipeline(Config(mode="all", latency=0.05), finder=FakeFinder(src, ctrl), log=lambda m: None)
    st = run_for(p, 0.8)
    assert st["overflows"] > 0
    for ms in st["buffered_ms"].values():
        assert ms <= 50 + 1000.0 * 4 * BS / SR  # ring capacity is at least 4 blocks


def test_meter_mode_labels_and_levels():
    src = FakeDevice("CABLE Input", 6, tone_signal(ch_index=2))
    p = Pipeline(Config(mode="meter"), finder=FakeFinder(src, None), log=lambda m: None)
    st = run_for(p, 0.4)
    assert st["labels"] == ["FL", "FR", "FC", "LFE", "BL", "BR"]
    lv = st["levels_db"]
    assert lv[2] > -20 and max(lv[0], lv[1], lv[3]) < -80
    assert "src ok" in status_line(st)


def test_game_mode_routes_center_only_when_active():
    src = FakeDevice("CABLE Input", 6, tone_signal(ch_index=2))
    ctrl = FakeDevice("Wireless Controller")
    main = FakeDevice("Laptop")
    gs = GameState()
    p = Pipeline(Config(mode="game", source="CABLE", main="Laptop", beeps=False),
                 finder=FakeFinder(src, ctrl, main), game_state=gs, log=lambda m: None)
    p.start()
    try:
        time.sleep(0.5)
        quiet_ctrl = np.max(np.abs(ctrl.output()))
        loud_main = np.max(np.abs(main.output()))
        gs.update({"phone": True, "scripted": False, "wanted": 0})
        time.sleep(0.3)
        with ctrl.lock, main.lock:
            ctrl.played.clear()
            main.played.clear()
        time.sleep(0.4)
        active_ctrl = np.max(np.abs(ctrl.output()))
        active_main = np.max(np.abs(main.output()))
    finally:
        p.stop()
    assert quiet_ctrl < 1e-6 and loud_main > 0.05
    assert active_ctrl > 0.05 and active_main < 1e-6


def test_mono_and_stereo_mix_keep_center():
    b = np.zeros((10, 6), dtype=np.float32)
    b[:, 2] = 0.5
    assert np.max(np.abs(mono_mix(b))) > 0.1
    assert stereo_mix(b).shape == (10, 2) and np.max(np.abs(stereo_mix(b))) > 0.1
    assert stereo_mix(np.ones(5, dtype=np.float32)).shape == (5, 2)


def test_describe_error():
    assert "disconnected" in pl.describe_error(RuntimeError("Error 0x88890004"))
    assert "boom" in pl.describe_error(ValueError("boom"))
