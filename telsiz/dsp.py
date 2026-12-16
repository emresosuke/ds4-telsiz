"""Pure numpy/scipy DSP code (does not require soundcard)."""

import numpy as np
from scipy import signal


def _bandpass_sos(samplerate, low, high, order=4):
    nyq = samplerate / 2.0
    high = min(high, nyq * 0.98)
    low = max(low, 1.0)
    if low >= high:
        raise ValueError("low must be < high")
    return signal.butter(order, [low / nyq, high / nyq], btype="bandpass", output="sos")


class RadioFilter:
    """Stateful (across blocks) radio filter: bandpass + saturation + optional hiss."""

    def __init__(self, samplerate, low=300.0, high=3400.0, drive=2.0, hiss=0.0, seed=None):
        self.samplerate = samplerate
        self.drive = float(drive)
        self.hiss = float(hiss)
        self.sos = _bandpass_sos(samplerate, low, high)
        self._zi = np.zeros((self.sos.shape[0], 2))
        self._zi_noise = np.zeros((self.sos.shape[0], 2))
        self._rng = np.random.default_rng(seed)

    def process(self, block):
        x = np.asarray(block, dtype=np.float64)
        y, self._zi = signal.sosfilt(self.sos, x, zi=self._zi)
        if self.drive > 0:
            y = np.tanh(self.drive * y) / np.tanh(self.drive)
            y = np.clip(y, -1.0, 1.0)
        if self.hiss > 0:
            noise = self._rng.standard_normal(len(x)) * self.hiss * 0.05
            noise, self._zi_noise = signal.sosfilt(self.sos, noise, zi=self._zi_noise)
            y = y + noise
        return y.astype(np.float32)


class VoiceGate:
    """Voice gate with threshold + hysteresis + hold.

    process(block) -> (gain, event); gain is a float32 array of block length (0..1),
    event is None / "open" / "close".
    """

    HYSTERESIS_DB = 6.0

    def __init__(self, samplerate, threshold_db=-45.0, attack=0.005, release=0.15,
                 hold=0.25, fade=0.005):
        self.samplerate = samplerate
        self.threshold = 10 ** (threshold_db / 20.0)
        self.close_threshold = 10 ** ((threshold_db - self.HYSTERESIS_DB) / 20.0)
        self.hold = hold
        self.release = release
        self.fade_samples = max(1, int(fade * samplerate))
        self._att = np.exp(-1.0 / max(1.0, attack * samplerate))
        self._rel = np.exp(-1.0 / max(1.0, release * samplerate))
        self.env = 0.0
        self.is_open = False
        self._below = 0.0  # time spent below the close threshold (s)
        self._gain = 0.0

    def _update_envelope(self, x):
        # Per-block tracking: block peak smoothed with attack/release.
        peak = float(np.max(np.abs(x))) if len(x) else 0.0
        n = len(x)
        coef = self._att if peak > self.env else self._rel
        c = coef ** n
        self.env = peak + (self.env - peak) * c
        return peak

    def process(self, block, allow_open=True):
        """allow_open=False keeps a closed gate closed (e.g. VAD says no speech)."""
        x = np.asarray(block, dtype=np.float32)
        n = len(x)
        peak = self._update_envelope(x)
        dur = n / self.samplerate
        event = None
        level = max(peak, 0.0)
        if not self.is_open:
            if level > self.threshold and allow_open:
                self.is_open = True
                self._below = 0.0
                event = "open"
        else:
            if level < self.close_threshold:
                self._below += dur
                if self._below > self.hold:
                    self.is_open = False
                    event = "close"
            else:
                self._below = 0.0
        target = 1.0 if self.is_open else 0.0
        if target == self._gain:
            gain = np.full(n, target, dtype=np.float32)
        else:
            m = min(n, self.fade_samples)
            ramp = np.linspace(self._gain, target, m, dtype=np.float32)
            gain = np.full(n, target, dtype=np.float32)
            gain[:m] = ramp
        self._gain = target
        return gain, event


def _fade_envelope(n, fade):
    env = np.ones(n, dtype=np.float64)
    f = min(fade, n // 2)
    if f > 0:
        ramp = np.linspace(0.0, 1.0, f)
        env[:f] = ramp
        env[-f:] = ramp[::-1]
    return env


def make_beep(samplerate, freq=1200.0, dur=0.07, volume=0.4):
    n = int(samplerate * dur)
    t = np.arange(n) / samplerate
    s = np.sin(2 * np.pi * freq * t) * _fade_envelope(n, int(0.005 * samplerate))
    return (s * volume).astype(np.float32)


def make_squelch(samplerate, dur=0.18, volume=0.35, seed=None):
    n = int(samplerate * dur)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    sos = _bandpass_sos(samplerate, 800.0, 5000.0, order=2)
    noise = signal.sosfilt(sos, noise)
    t = np.arange(n) / samplerate
    noise = noise * np.exp(-t / (dur / 4.0))
    noise = noise * _fade_envelope(n, int(0.002 * samplerate))
    peak = np.max(np.abs(noise))
    if peak > 0:
        noise = noise / peak
    return (noise * volume).astype(np.float32)


def to_mono(block):
    b = np.asarray(block, dtype=np.float32)
    if b.ndim == 1:
        return b
    if b.shape[1] == 1:
        return b[:, 0]
    return b[:, :2].mean(axis=1)


def extract_center(block):
    b = np.asarray(block, dtype=np.float32)
    if b.ndim != 2 or b.shape[1] < 3:
        raise ValueError("At least 3 channels are required to extract center")
    return b[:, 2].copy()


def _downmix(b, center_gain, with_center_scale):
    """Shared downmix. center_gain: None, scalar or (N,) array (gain applied to center)."""
    if b.ndim != 2 or b.shape[1] < 3:
        raise ValueError("At least 3 channels are required")
    ch = b.shape[1]
    left = b[:, 0].copy()
    right = b[:, 1].copy()
    pairs = 0
    if ch > 3:  # LFE
        left += 0.5 * b[:, 3]
        right += 0.5 * b[:, 3]
    if ch > 5:  # BL BR
        left += 0.707 * b[:, 4]
        right += 0.707 * b[:, 5]
        pairs += 1
    if ch > 7:  # SL SR
        left += 0.707 * b[:, 6]
        right += 0.707 * b[:, 7]
        pairs += 1
    if center_gain is not None:
        c = 0.707 * b[:, 2] * center_gain
        left += c
        right += c
    # Worst-case sum: 1 + 0.5 (LFE) + 0.707*pairs + 0.707 (center)
    worst = 1.0 + (0.5 if ch > 3 else 0.0) + 0.707 * pairs + (0.707 if with_center_scale else 0.0)
    return (np.column_stack([left, right]) / worst).astype(np.float32)


def downmix_without_center(block, keep_center=False):
    """FL FR FC LFE BL BR (SL SR) -> stereo (N,2), scaled to avoid clipping."""
    b = np.asarray(block, dtype=np.float32)
    return _downmix(b, 1.0 if keep_center else None, keep_center)


class SoundQueue:
    """Mixes one-shot sounds (beep/squelch) into consecutive output blocks."""

    def __init__(self):
        self._pending = []  # [array, position]

    def push(self, sound):
        self._pending.append([np.asarray(sound, dtype=np.float32), 0])

    def active(self):
        return bool(self._pending)

    def mix_into(self, block):
        out = np.array(block, dtype=np.float32, copy=True)
        n = len(out)
        keep = []
        for item in self._pending:
            snd, pos = item
            chunk = snd[pos:pos + n]
            out[:len(chunk)] += chunk
            pos += len(chunk)
            if pos < len(snd):
                item[1] = pos
                keep.append(item)
        self._pending = keep
        return out

