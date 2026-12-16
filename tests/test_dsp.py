import numpy as np
import pytest

from telsiz.dsp import (RadioFilter, SoundQueue, VoiceGate, downmix_without_center,
                        extract_center, make_beep, make_squelch, to_mono)

SR = 48000


def tone(f, dur=1.0, amp=0.5):
    t = np.arange(int(SR * dur)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def rms_db(x):
    x = x[len(x) // 4:]  # gecici rejimi atla
    return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)


def linear_filter():
    return RadioFilter(SR, 300, 3400, drive=0, hiss=0)


def test_bandpass_response():
    ref = rms_db(tone(1000))
    y1k = rms_db(linear_filter().process(tone(1000)))
    y50 = rms_db(linear_filter().process(tone(50)))
    y12k = rms_db(linear_filter().process(tone(12000)))
    assert y1k - ref > -3
    assert y50 - rms_db(tone(50)) < -20
    assert y12k - rms_db(tone(12000)) < -20


def test_block_equals_oneshot():
    rng = np.random.default_rng(1)
    x = (rng.standard_normal(SR // 2) * 0.3).astype(np.float32)
    one = RadioFilter(SR, drive=2.0, hiss=0).process(x)
    f = RadioFilter(SR, drive=2.0, hiss=0)
    blocks = np.concatenate([f.process(x[i:i + 480]) for i in range(0, len(x), 480)])
    np.testing.assert_allclose(one, blocks, atol=1e-5)


def test_drive_peak_bounded():
    x = tone(1000, amp=1.0)
    for drive in (0.5, 2.0, 10.0):
        y = RadioFilter(SR, drive=drive).process(x)
        assert np.max(np.abs(y)) <= 1.0 + 1e-6


def test_hiss_adds_noise():
    y = RadioFilter(SR, hiss=1.0, seed=3).process(np.zeros(SR // 4, dtype=np.float32))
    assert np.max(np.abs(y)) > 0


def run_gate(gate, x, bs=480):
    events = []
    for i in range(0, len(x) - bs + 1, bs):
        _, ev = gate.process(x[i:i + bs])
        if ev:
            events.append(ev)
    return events


def test_gate_opens_once_and_closes():
    g = VoiceGate(SR, threshold_db=-45, hold=0.25, release=0.15)
    x = np.concatenate([tone(1000, 0.5), np.zeros(int(SR * (0.25 + 0.15 + 0.2)), np.float32)])
    events = run_gate(g, x)
    assert events == ["open", "close"]
    assert not g.is_open


def test_gate_stays_closed_on_silence_and_quiet_noise():
    g = VoiceGate(SR, threshold_db=-45)
    assert run_gate(g, np.zeros(SR, np.float32)) == []
    rng = np.random.default_rng(0)
    quiet = (rng.standard_normal(SR) * 10 ** (-70 / 20)).astype(np.float32)
    assert run_gate(g, quiet) == []
    gain, _ = g.process(quiet[:480])
    assert np.all(gain == 0)


def test_gate_gain_fades_on_open():
    g = VoiceGate(SR, threshold_db=-45)
    gain, ev = g.process(tone(1000, 0.01))
    assert ev == "open"
    assert gain[0] == 0 and gain[-1] == 1 and np.all(np.diff(gain) >= 0)


def test_gate_hold_keeps_open_on_short_gap():
    g = VoiceGate(SR, threshold_db=-45, hold=0.25)
    x = np.concatenate([tone(1000, 0.3), np.zeros(int(SR * 0.1), np.float32), tone(1000, 0.3)])
    assert run_gate(g, x) == ["open"]


def test_extract_center():
    b = np.zeros((10, 6), np.float32)
    b[:, 2] = np.arange(10)
    np.testing.assert_array_equal(extract_center(b), np.arange(10))
    with pytest.raises(ValueError):
        extract_center(np.zeros((10, 2), np.float32))


def test_to_mono():
    s = np.column_stack([np.ones(4), np.zeros(4)]).astype(np.float32)
    np.testing.assert_allclose(to_mono(s), 0.5)
    np.testing.assert_array_equal(to_mono(np.ones((4, 1), np.float32)), np.ones(4))


@pytest.mark.parametrize("ch", [6, 8])
@pytest.mark.parametrize("keep", [False, True])
def test_downmix_shape_no_clip(ch, keep):
    b = np.ones((100, ch), np.float32)
    out = downmix_without_center(b, keep_center=keep)
    assert out.shape == (100, 2)
    assert np.max(np.abs(out)) <= 1.0 + 1e-6


def test_downmix_excludes_center():
    b = np.zeros((10, 6), np.float32)
    b[:, 2] = 1.0
    assert np.max(np.abs(downmix_without_center(b))) == 0
    assert np.max(np.abs(downmix_without_center(b, keep_center=True))) > 0


def test_beep_and_squelch():
    beep = make_beep(SR, dur=0.07, volume=0.4)
    assert len(beep) == int(SR * 0.07)
    assert 0.3 < np.max(np.abs(beep)) <= 0.4 + 1e-6
    assert abs(beep[0]) < 0.01
    sq = make_squelch(SR, dur=0.18, volume=0.35, seed=1)
    assert len(sq) == int(SR * 0.18)
    assert np.max(np.abs(sq)) <= 0.35 + 1e-6
    assert np.max(np.abs(sq)) > 0.1


def test_sound_queue_across_blocks():
    q = SoundQueue()
    snd = np.arange(1, 11, dtype=np.float32)
    q.push(snd)
    outs = [q.mix_into(np.zeros(4, np.float32)) for _ in range(4)]
    np.testing.assert_array_equal(np.concatenate(outs), np.concatenate([snd, np.zeros(6)]))
    assert not q.active()


def test_sound_queue_mixes_overlap_and_base():
    q = SoundQueue()
    q.push(np.ones(6, np.float32))
    a = q.mix_into(np.full(4, 0.5, np.float32))
    q.push(np.ones(3, np.float32))
    b = q.mix_into(np.zeros(4, np.float32))
    np.testing.assert_allclose(a, 1.5)
    np.testing.assert_allclose(b, [2, 2, 1, 0])
