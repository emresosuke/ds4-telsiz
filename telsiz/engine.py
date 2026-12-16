"""Command runners. soundcard is imported only at runtime."""

import os
import sys
import time

import numpy as np

from . import devices
from .dsp import RadioFilter, make_beep, make_squelch
from .meter import bar
from .pipeline import Config, Pipeline, status_line


def _name(d):
    return str(getattr(d, "name", d))


def _finish(mono, volume):
    out = np.clip(np.asarray(mono, dtype=np.float32) * volume, -1.0, 1.0)
    return np.column_stack([out, out])


def make_radio(args):
    return RadioFilter(args.samplerate, args.low, args.high, args.drive, args.hiss)


def test_signal(samplerate, dur=1.5):
    """A few harmonics + a light chirp."""
    t = np.arange(int(samplerate * dur)) / samplerate
    sig = sum(np.sin(2 * np.pi * f * t) / k for k, f in enumerate([220, 440, 880, 1760], 1))
    chirp = np.sin(2 * np.pi * (200 * t + (3000 - 200) / (2 * dur) * t ** 2))
    s = 0.5 * sig / 2 + 0.3 * chirp
    return s.astype(np.float32)


def controller_volume(args):
    v = getattr(args, "controller_volume", None)
    return args.volume if v is None else v


def run_test(args):
    ctrl = devices.find_controller(args.device)
    print(f"Test: playing on {_name(ctrl)}...")
    sr = args.samplerate
    radio = make_radio(args)
    parts = []
    if not args.no_beeps:
        parts.append(make_beep(sr))
    parts.append(radio.process(test_signal(sr)) * 0.6)
    if not args.no_beeps:
        parts.append(make_squelch(sr))
    mono = np.concatenate(parts)
    with ctrl.player(samplerate=sr, channels=2) as pl:
        pl.play(_finish(mono, controller_volume(args)))
    print("Done.")


def config_from_args(mode, args):
    g = lambda k, d=None: getattr(args, k, d)  # noqa: E731
    return Config(
        mode=mode, source=g("source"), device=g("device"), main=g("main"),
        samplerate=args.samplerate, blocksize=args.blocksize, latency=g("latency", 0.1),
        low=g("low", 300.0), high=g("high", 3400.0), drive=g("drive", 2.0), hiss=g("hiss", 0.0),
        threshold=g("threshold", -45.0), hold=g("hold", 0.25),
        controller_volume=controller_volume(args) if hasattr(args, "volume") else 1.0,
        main_volume=g("main_volume", 1.0) or 1.0,
        beeps=not g("no_beeps", False), radio_filter=not g("no_filter", False),
        keep_center_on_main=g("keep_center_on_main", False),
        vad=g("vad", "off") or "off", vad_sensitivity=g("vad_sensitivity", 0.5),
        game_port=g("port", 47800),
    )


def run(mode, args):
    cfg = config_from_args(mode, args)
    bridge = None
    game_state = None
    if mode == "game":
        from .gamebridge import GameBridge
        bridge = GameBridge(cfg.game_port).start()
        game_state = bridge.state
    pipe = Pipeline(cfg, game_state=game_state, log=lambda m: print("\n" + m, file=sys.stderr))
    try:
        pipe.start()
    except Exception:
        if bridge:
            bridge.stop()
        raise
    n = pipe.names
    print(f"Source: {n['source']} ({pipe.in_channels} ch) | Controller: {n['controller']} | "
          f"Mode: {mode}" + (f" | Main: {n['main']}" if "main" in n else ""))
    if bridge:
        print(f"Waiting for TelsizBridge on udp://127.0.0.1:{cfg.game_port}")
    print("Running. Press Ctrl+C to stop.")
    try:
        while True:
            line = status_line(pipe.status())
            sys.stdout.write("\r" + line[:150].ljust(150))
            sys.stdout.flush()
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        pipe.stop()
        if bridge:
            bridge.stop()


def run_meter(args):
    cfg = Config(mode="meter", source=args.source, samplerate=args.samplerate,
                 blocksize=args.blocksize)
    if sys.platform == "win32":
        os.system("")  # enable ANSI cursor movement in the Windows console
    pipe = Pipeline(cfg, log=lambda m: print("\n" + m, file=sys.stderr)).start()
    print(f"Source: {pipe.names['source']} ({pipe.in_channels} channels). Ctrl+C to stop.")
    print("Play some game dialogue and watch which channel moves.\n")
    lines = 0
    t_end = time.monotonic() + args.seconds if args.seconds else None
    try:
        while t_end is None or time.monotonic() < t_end:
            st = pipe.status()
            out = []
            for lab, db in zip(st["labels"], st["levels_db"]):
                out.append(f"{lab:>4} {bar(db)} {db:6.1f} dB")
            out.append(status_line(st))
            if lines:
                sys.stdout.write(f"\x1b[{lines}F")
            sys.stdout.write("\n".join(s.ljust(100) for s in out) + "\n")
            sys.stdout.flush()
            lines = len(out)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        pipe.stop()
    print("Stopped.")
