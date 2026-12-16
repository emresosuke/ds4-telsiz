"""Ana dongu. soundcard yalnizca calisma aninda import edilir."""

import numpy as np

from . import devices
from .dsp import (RadioFilter, SoundQueue, VoiceGate, downmix_without_center,
                  extract_center, make_beep, make_squelch, to_mono)


def _name(d):
    return str(getattr(d, "name", d))


def _finish(mono, volume):
    out = np.clip(np.asarray(mono, dtype=np.float32) * volume, -1.0, 1.0)
    return np.column_stack([out, out])


def make_radio(args):
    return RadioFilter(args.samplerate, args.low, args.high, args.drive, args.hiss)


def test_signal(samplerate, dur=1.5):
    """Birkac harmonik + hafif chirp."""
    t = np.arange(int(samplerate * dur)) / samplerate
    sig = sum(np.sin(2 * np.pi * f * t) / k for k, f in enumerate([220, 440, 880, 1760], 1))
    chirp = np.sin(2 * np.pi * (200 * t + (3000 - 200) / (2 * dur) * t ** 2))
    s = 0.5 * sig / 2 + 0.3 * chirp
    return s.astype(np.float32)


def run_test(args):
    ctrl = devices.find_controller(args.device)
    print(f"Test: {_name(ctrl)} uzerinde caliniyor...")
    sr = args.samplerate
    radio = make_radio(args)
    parts = []
    if not args.no_beeps:
        parts.append(make_beep(sr))
    parts.append(radio.process(test_signal(sr)) * 0.6)
    if not args.no_beeps:
        parts.append(make_squelch(sr))
    mono = np.concatenate(parts)
    with ctrl.player(sr, channels=2) as pl:
        pl.play(_finish(mono, args.volume))
    print("Bitti.")


def run(mode, args):
    ctrl = devices.find_controller(args.device)
    sr, bs = args.samplerate, args.blocksize
    main_dev = None
    if mode == "center":
        if not args.source:
            raise devices.DeviceError("center modu icin --source gerekli (ornek: --source \"CABLE\").")
        if not args.main:
            raise devices.DeviceError("center modu icin --main gerekli (ornek: --main \"Kulaklik\").")
        main_dev = devices.find_speaker(args.main)
        if _name(main_dev) == _name(ctrl):
            raise devices.DeviceError("--main aygiti kolun kendisi olamaz.")
    src = devices.find_loopback(args.source)
    devices.check_no_feedback(src, ctrl)

    radio = make_radio(args)
    gate = VoiceGate(sr, args.threshold, hold=args.hold)
    queue = SoundQueue()
    beep = make_beep(sr) if not args.no_beeps else None
    squelch = make_squelch(sr) if not args.no_beeps else None

    channels = None
    if mode == "center":
        channels = 6
        try:
            channels = max(6, min(8, src.channels))
        except Exception:
            pass
    print(f"Kaynak: {_name(src)} | Hedef: {_name(ctrl)} | Mod: {mode}"
          + (f" | Ana cikis: {_name(main_dev)}" if main_dev else ""))
    print("Calisiyor. Durdurmak icin Ctrl+C.")

    try:
        rec_cm = src.recorder(sr, channels=channels, blocksize=bs)
        with rec_cm as rec, ctrl.player(sr, channels=2, blocksize=bs) as pl:
            if main_dev is not None:
                with main_dev.player(sr, channels=2, blocksize=bs) as mpl:
                    _loop(mode, args, rec, pl, mpl, radio, gate, queue, beep, squelch)
            else:
                _loop(mode, args, rec, pl, None, radio, gate, queue, beep, squelch)
    except KeyboardInterrupt:
        print("\nDurduruldu.")


def _loop(mode, args, rec, pl, mpl, radio, gate, queue, beep, squelch):
    bs = args.blocksize
    while True:
        data = rec.record(numframes=bs)
        if mode == "voice":
            mono = radio.process(to_mono(data))
            gain, ev = gate.process(mono)
            mono = mono * gain
            if ev == "open" and beep is not None:
                queue.push(beep)
            elif ev == "close" and squelch is not None:
                queue.push(squelch)
        elif mode == "center":
            mono = radio.process(extract_center(data))
            gain, ev = gate.process(mono)
            mono = mono * gain
            if ev == "open" and beep is not None:
                queue.push(beep)
            elif ev == "close" and squelch is not None:
                queue.push(squelch)
            mpl.play(np.clip(downmix_without_center(data, args.keep_center_on_main)
                             * args.volume, -1.0, 1.0))
        else:  # all
            mono = to_mono(data)
            if not args.no_filter:
                mono = radio.process(mono)
        mono = queue.mix_into(mono)
        pl.play(_finish(mono, args.volume))

