"""Voice activity detection, used alongside the level gate.

SpectralVAD is pure numpy: a block counts as speech when most of its energy is
in the speech band and the band is not noise-flat. It was tuned on synthetic
signals only; real game audio may need --vad-sensitivity adjusted.
WebRtcVAD wraps the optional `webrtcvad` package.
"""

import numpy as np
from scipy import signal


class SpectralVAD:
    def __init__(self, samplerate, sensitivity=0.5, hangover=0.3,
                 band=(300.0, 3400.0), min_db=-55.0):
        self.samplerate = samplerate
        s = min(1.0, max(0.0, float(sensitivity)))
        # Higher sensitivity -> lower ratio needed, more flatness allowed.
        self.ratio_needed = 0.75 - 0.35 * s
        self.flatness_max = 0.25 + 0.35 * s
        self.band = band
        self.min_level = 10 ** (min_db / 20.0)
        self.hangover = hangover
        self._hang = 0.0
        self.is_speech = False

    def _frame_is_speech(self, x):
        if len(x) < 32:
            return False
        if float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) < self.min_level:
            return False
        win = np.hanning(len(x))
        spec = np.abs(np.fft.rfft(x * win)) ** 2
        freqs = np.fft.rfftfreq(len(x), 1.0 / self.samplerate)
        total = float(np.sum(spec[freqs >= 80.0])) + 1e-20
        in_band = (freqs >= self.band[0]) & (freqs <= self.band[1])
        band_spec = spec[in_band] + 1e-20
        ratio = float(np.sum(band_spec)) / total
        flatness = float(np.exp(np.mean(np.log(band_spec))) / np.mean(band_spec))
        return ratio >= self.ratio_needed and flatness <= self.flatness_max

    def process(self, block):
        x = np.asarray(block, dtype=np.float64)
        dur = len(x) / self.samplerate
        if self._frame_is_speech(x):
            self._hang = self.hangover
            self.is_speech = True
        else:
            self._hang -= dur
            if self._hang <= 0:
                self._hang = 0.0
                self.is_speech = False
        return self.is_speech


class WebRtcVAD:
    """Optional wrapper around the `webrtcvad` package (pip install webrtcvad)."""

    RATE = 16000
    FRAME = 160  # 10 ms at 16 kHz

    def __init__(self, samplerate, sensitivity=0.5, hangover=0.3):
        import webrtcvad  # noqa: F401  (ImportError is reported by the caller)
        aggressiveness = int(round(3 - 3 * min(1.0, max(0.0, sensitivity))))
        self._vad = webrtcvad.Vad(aggressiveness)
        self.samplerate = samplerate
        self.hangover = hangover
        self._hang = 0.0
        self._pending = np.zeros(0, dtype=np.float64)
        self.is_speech = False

    def process(self, block):
        x = np.asarray(block, dtype=np.float64)
        dur = len(x) / self.samplerate
        y = signal.resample_poly(x, self.RATE, self.samplerate) if self.samplerate != self.RATE else x
        self._pending = np.concatenate([self._pending, y])
        speech = False
        while len(self._pending) >= self.FRAME:
            frame, self._pending = self._pending[:self.FRAME], self._pending[self.FRAME:]
            pcm = (np.clip(frame, -1, 1) * 32767).astype("<i2").tobytes()
            speech = speech or self._vad.is_speech(pcm, self.RATE)
        if speech:
            self._hang = self.hangover
            self.is_speech = True
        else:
            self._hang -= dur
            if self._hang <= 0:
                self._hang = 0.0
                self.is_speech = False
        return self.is_speech


def make_vad(kind, samplerate, sensitivity=0.5):
    """kind: 'off' | 'spectral' | 'webrtc'. Returns a VAD object or None."""
    if not kind or kind == "off":
        return None
    if kind == "spectral":
        return SpectralVAD(samplerate, sensitivity)
    if kind == "webrtc":
        try:
            return WebRtcVAD(samplerate, sensitivity)
        except ImportError as exc:
            raise ImportError("--vad webrtc needs `pip install webrtcvad`") from exc
    raise ValueError(f"unknown VAD: {kind}")
