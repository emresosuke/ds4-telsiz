"""Thread-safe ring buffer for passing audio frames between threads."""

import threading

import numpy as np


class RingBuffer:
    """Fixed-capacity frame FIFO. Oldest frames are dropped on overflow.

    `capacity` bounds the latency this buffer can add. Overflows (frames dropped
    because the reader is too slow) and underruns (reads that had to be padded
    with silence) are counted.
    """

    def __init__(self, channels, capacity):
        self.channels = int(channels)
        self.capacity = int(capacity)
        if self.capacity <= 0 or self.channels <= 0:
            raise ValueError("channels and capacity must be positive")
        self._buf = np.zeros((self.capacity, self.channels), dtype=np.float32)
        self._start = 0
        self._size = 0
        self._cond = threading.Condition()
        self.overflows = 0       # number of writes that dropped frames
        self.dropped_frames = 0
        self.underruns = 0       # number of reads padded with silence
        self.closed = False

    def __len__(self):
        with self._cond:
            return self._size

    def _shape(self, frames):
        a = np.asarray(frames, dtype=np.float32)
        if a.ndim == 1:
            a = a[:, None]
        if a.shape[1] != self.channels:
            if a.shape[1] == 1:
                a = np.repeat(a, self.channels, axis=1)
            else:
                raise ValueError(f"expected {self.channels} channels, got {a.shape[1]}")
        return a

    def write(self, frames):
        a = self._shape(frames)
        n = len(a)
        if n == 0:
            return
        with self._cond:
            if n >= self.capacity:
                self.dropped_frames += self._size + n - self.capacity
                self.overflows += 1
                a = a[-self.capacity:]
                n = self.capacity
                self._start = 0
                self._size = 0
            elif self._size + n > self.capacity:
                drop = self._size + n - self.capacity
                self._start = (self._start + drop) % self.capacity
                self._size -= drop
                self.dropped_frames += drop
                self.overflows += 1
            end = (self._start + self._size) % self.capacity
            first = min(n, self.capacity - end)
            self._buf[end:end + first] = a[:first]
            if first < n:
                self._buf[:n - first] = a[first:]
            self._size += n
            self._cond.notify_all()

    def _take(self, n):
        n = min(n, self._size)
        out = np.empty((n, self.channels), dtype=np.float32)
        first = min(n, self.capacity - self._start)
        out[:first] = self._buf[self._start:self._start + first]
        if first < n:
            out[first:] = self._buf[:n - first]
        self._start = (self._start + n) % self.capacity
        self._size -= n
        return out

    def read(self, n, pad=True):
        """Return up to n frames; with pad=True always n frames (silence-padded)."""
        with self._cond:
            out = self._take(n)
        if pad and len(out) < n:
            self.underruns += 1
            out = np.vstack([out, np.zeros((n - len(out), self.channels), dtype=np.float32)])
        return out

    def read_wait(self, n, timeout=None):
        """Block until n frames are available (or timeout/close); returns n frames or None."""
        with self._cond:
            ok = self._cond.wait_for(lambda: self._size >= n or self.closed, timeout)
            if not ok or self._size < n:
                return None
            return self._take(n)

    def trim(self, max_frames):
        """Drop oldest frames so that at most max_frames remain (bounds latency)."""
        with self._cond:
            if self._size > max_frames:
                drop = self._size - max_frames
                self._start = (self._start + drop) % self.capacity
                self._size = max_frames
                self.dropped_frames += drop
                self.overflows += 1

    def clear(self):
        with self._cond:
            self._start = 0
            self._size = 0

    def close(self):
        with self._cond:
            self.closed = True
            self._cond.notify_all()
