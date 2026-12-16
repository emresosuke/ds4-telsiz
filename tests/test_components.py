import json
import socket
import threading
import time

import numpy as np
import pytest

from telsiz.cli import build_parser
from telsiz.dsp import VoiceGate
from telsiz.engine import config_from_args
from telsiz.gamebridge import GameBridge, GameState, parse_message
from telsiz.meter import LevelMeter, StereoDetector, bar, channel_labels
from telsiz.ringbuffer import RingBuffer
from telsiz.vad import SpectralVAD, make_vad

SR = 48000


# ---------- ring buffer ----------

def test_ring_fifo_and_wraparound():
    r = RingBuffer(1, 8)
    r.write(np.arange(6, dtype=np.float32))
    assert r.read(4)[:, 0].tolist() == [0, 1, 2, 3]
    r.write(np.arange(6, 12, dtype=np.float32))
    assert len(r) == 8
    assert r.read(8)[:, 0].tolist() == [4, 5, 6, 7, 8, 9, 10, 11]


def test_ring_overflow_drops_oldest():
    r = RingBuffer(1, 4)
    r.write(np.arange(3, dtype=np.float32))
    r.write(np.arange(3, 6, dtype=np.float32))
    assert r.overflows == 1 and r.dropped_frames == 2
    assert r.read(4)[:, 0].tolist() == [2, 3, 4, 5]
    r.write(np.arange(10, dtype=np.float32))
    assert r.read(4)[:, 0].tolist() == [6, 7, 8, 9]


def test_ring_underrun_pads():
    r = RingBuffer(2, 8)
    r.write(np.ones((3, 2), dtype=np.float32))
    out = r.read(5)
    assert out.shape == (5, 2) and r.underruns == 1
    assert out[:3].sum() == 6 and out[3:].sum() == 0
    assert len(r.read(5, pad=False)) == 0


def test_ring_mono_broadcast_and_channel_check():
    r = RingBuffer(2, 8)
    r.write(np.ones(3, dtype=np.float32))
    assert r.read(3).shape == (3, 2)
    with pytest.raises(ValueError):
        r.write(np.ones((3, 3), dtype=np.float32))


def test_ring_trim_and_wait():
    r = RingBuffer(1, 100)
    r.write(np.arange(50, dtype=np.float32))
    r.trim(10)
    assert len(r) == 10 and r.read(1)[0, 0] == 40
    assert r.read_wait(100, timeout=0.05) is None

    def later():
        time.sleep(0.05)
        r.write(np.zeros(20, dtype=np.float32))
    threading.Thread(target=later).start()
    assert r.read_wait(20, timeout=1.0) is not None


def test_ring_close_wakes_reader():
    r = RingBuffer(1, 10)
    threading.Timer(0.05, r.close).start()
    assert r.read_wait(5, timeout=2.0) is None


# ---------- meter ----------

def test_channel_labels():
    assert channel_labels(2) == ["FL", "FR"]
    assert channel_labels(6)[2] == "FC"
    assert channel_labels(8)[-2:] == ["SL", "SR"]
    assert len(channel_labels(5)) == 5 and len(channel_labels(10)) == 10


def test_level_meter():
    m = LevelMeter(2, SR)
    b = np.zeros((480, 2), dtype=np.float32)
    b[:, 0] = 0.5
    m.update(b)
    lv = m.levels_db()
    assert -7 < lv[0] < -5 and lv[1] <= -89


def test_stereo_detector():
    d = StereoDetector(SR, after=1.0)
    blk = np.zeros((4800, 6), dtype=np.float32)
    blk[:, :2] = 0.2
    for _ in range(12):
        d.update(blk)
    assert d.stereo_suspected
    blk[:, 2] = 0.2
    d.update(blk)
    assert not d.stereo_suspected
    assert not StereoDetector(SR).update(np.ones((10, 2), dtype=np.float32))


def test_bar():
    assert bar(0.0, 10) == "#" * 10
    assert bar(-90.0, 10) == "-" * 10


# ---------- VAD ----------

def _speechlike(dur=0.5, f0=150.0):
    t = np.arange(int(SR * dur)) / SR
    s = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(2, 20) if f0 * k < 3400)
    return (0.2 * s).astype(np.float32)


def _blocks(x, n=480):
    for i in range(0, len(x) - n + 1, n):
        yield x[i:i + n]


def test_spectral_vad_speech_vs_noise_vs_rumble():
    rng = np.random.default_rng(0)
    vad = SpectralVAD(SR)
    assert any(vad.process(b) for b in _blocks(_speechlike()))
    vad = SpectralVAD(SR, hangover=0.0)
    noise = (0.2 * rng.standard_normal(SR // 2)).astype(np.float32)
    assert not any(vad.process(b) for b in _blocks(noise))
    t = np.arange(SR // 2) / SR
    rumble = (0.5 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)
    vad = SpectralVAD(SR, hangover=0.0)
    assert not any(vad.process(b) for b in _blocks(rumble))
    vad = SpectralVAD(SR, hangover=0.0)
    assert not any(vad.process(b) for b in _blocks(np.zeros(SR // 2, dtype=np.float32)))


def test_spectral_vad_hangover():
    vad = SpectralVAD(SR, hangover=0.1)
    for b in _blocks(_speechlike(0.2)):
        vad.process(b)
    assert vad.is_speech
    silence = np.zeros(480, dtype=np.float32)
    vad.process(silence)
    assert vad.is_speech
    for _ in range(12):
        vad.process(silence)
    assert not vad.is_speech


def test_make_vad():
    assert make_vad("off", SR) is None
    assert isinstance(make_vad("spectral", SR), SpectralVAD)
    with pytest.raises(ValueError):
        make_vad("nope", SR)


def test_gate_allow_open():
    g = VoiceGate(SR, -40)
    loud = np.full(480, 0.5, dtype=np.float32)
    _, ev = g.process(loud, allow_open=False)
    assert ev is None and not g.is_open
    _, ev = g.process(loud, allow_open=True)
    assert ev == "open"
    _, ev = g.process(loud, allow_open=False)  # already open: stays open
    assert g.is_open


# ---------- game bridge ----------

def test_parse_message():
    assert parse_message(b'{"phone":true,"scripted":false,"wanted":3}') == \
        {"phone": True, "scripted": False, "wanted": 3}
    assert parse_message(b"garbage") is None
    assert parse_message(b"[1,2]") is None
    assert parse_message(b'{"wanted":"x"}')["wanted"] == 0


def test_game_state_goes_stale():
    now = [0.0]
    gs = GameState(stale_after=2.0, clock=lambda: now[0])
    assert not gs.radio_active() and not gs.connected()
    gs.update({"phone": False, "scripted": True, "wanted": 1})
    assert gs.radio_active() and gs.snapshot()["wanted"] == 1
    now[0] = 3.0
    assert not gs.radio_active() and not gs.snapshot()["connected"]


def test_game_bridge_udp_roundtrip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    b = GameBridge(port).start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as c:
            c.sendto(json.dumps({"phone": True, "wanted": 2}).encode(), ("127.0.0.1", port))
        for _ in range(50):
            if b.state.connected():
                break
            time.sleep(0.02)
        assert b.state.radio_active() and b.state.snapshot()["wanted"] == 2
    finally:
        b.stop()


# ---------- CLI ----------

def test_cli_new_options():
    p = build_parser()
    a = p.parse_args(["center", "--source", "CABLE", "--main", "Laptop", "--controller-volume", "0.5",
                      "--main-volume", "0.7", "--latency", "0.2", "--vad", "spectral"])
    cfg = config_from_args("center", a)
    assert cfg.controller_volume == 0.5 and cfg.main_volume == 0.7
    assert cfg.latency == 0.2 and cfg.vad == "spectral" and cfg.main == "Laptop"


def test_cli_volume_alias_and_game():
    p = build_parser()
    cfg = config_from_args("voice", p.parse_args(["voice", "--volume", "0.3"]))
    assert cfg.controller_volume == 0.3
    a = p.parse_args(["game", "--source", "CABLE", "--main", "L", "--port", "50000"])
    assert config_from_args("game", a).game_port == 50000
    m = p.parse_args(["meter", "--source", "CABLE", "--seconds", "2"])
    assert m.seconds == 2 and m.source == "CABLE"
    assert p.parse_args(["gui"]).command == "gui"
