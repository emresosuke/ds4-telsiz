"""Per-channel level metering and "game outputs stereo" detection."""

import threading

import numpy as np

FLOOR_DB = -90.0

_LABELS = {
    1: ["M"],
    2: ["FL", "FR"],
    3: ["FL", "FR", "FC"],
    4: ["FL", "FR", "BL", "BR"],
    6: ["FL", "FR", "FC", "LFE", "BL", "BR"],
    8: ["FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"],
}


def channel_labels(n):
    """Speaker labels in WASAPI channel order for n channels."""
    if n in _LABELS:
        return list(_LABELS[n])
    if n > 8:
        return _LABELS[8] + [f"CH{i + 1}" for i in range(8, n)]
    base = _LABELS[6] if n > 6 else _LABELS[3] if n > 3 else _LABELS[2]
    return [base[i] if i < len(base) else f"CH{i + 1}" for i in range(n)]


def to_db(x):
    return float(20.0 * np.log10(max(float(x), 1e-12))) if x > 0 else FLOOR_DB


class LevelMeter:
    """Smoothed per-channel RMS level in dBFS (thread-safe snapshot)."""

    def __init__(self, channels, samplerate, release=0.3):
        self.channels = int(channels)
        self.samplerate = samplerate
        self.release = release
        self._rms = np.zeros(self.channels)
        self._peak = np.zeros(self.channels)
        self._lock = threading.Lock()

    def update(self, block):
        b = np.asarray(block, dtype=np.float32)
        if b.ndim == 1:
            b = b[:, None]
        if len(b) == 0:
            return
        rms = np.sqrt(np.mean(np.square(b[:, :self.channels], dtype=np.float64), axis=0))
        peak = np.max(np.abs(b[:, :self.channels]), axis=0)
        k = np.exp(-len(b) / (self.release * self.samplerate))
        with self._lock:
            self._rms = np.maximum(rms, self._rms * k)
            self._peak = np.maximum(peak, self._peak * k)

    def levels_db(self):
        with self._lock:
            return [to_db(v) for v in self._rms]

    def peaks_db(self):
        with self._lock:
            return [to_db(v) for v in self._peak]


class StereoDetector:
    """Flags a multichannel source whose center channel stays silent while FL/FR play.

    That usually means the game is outputting stereo (dialogue mixed into FL/FR),
    so the center-channel modes have nothing to send to the controller.
    """

    def __init__(self, samplerate, active_db=-50.0, silent_db=-75.0, after=4.0):
        self.samplerate = samplerate
        self.active = 10 ** (active_db / 20.0)
        self.silent = 10 ** (silent_db / 20.0)
        self.after = after
        self._quiet_center_time = 0.0
        self.stereo_suspected = False

    def update(self, block):
        b = np.asarray(block, dtype=np.float32)
        if b.ndim != 2 or b.shape[1] < 3 or len(b) == 0:
            return self.stereo_suspected
        dur = len(b) / self.samplerate
        front = float(np.sqrt(np.mean(np.square(b[:, :2], dtype=np.float64))))
        center = float(np.sqrt(np.mean(np.square(b[:, 2], dtype=np.float64))))
        if center > self.silent:
            self._quiet_center_time = 0.0
            self.stereo_suspected = False
        elif front > self.active:
            self._quiet_center_time += dur
            if self._quiet_center_time >= self.after:
                self.stereo_suspected = True
        return self.stereo_suspected


def bar(db, width=30, floor=-60.0):
    """Text bar for a dBFS value."""
    frac = 0.0 if db <= floor else min(1.0, (db - floor) / -floor)
    n = int(round(frac * width))
    return "#" * n + "-" * (width - n)
