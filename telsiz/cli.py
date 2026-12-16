"""Command-line interface."""

import argparse
import sys

from . import __version__

MODES = ("voice", "center", "all", "game")


def _audio(p):
    p.add_argument("--samplerate", type=int, default=48000, help="Sample rate (default 48000)")
    p.add_argument("--blocksize", type=int, default=480, help="Block size, samples (default 480)")


def _common(p):
    p.add_argument("--device", help="Controller device name (substring); overrides auto-detection")
    p.add_argument("--low", type=float, default=300.0, help="Low cutoff frequency, Hz (default 300)")
    p.add_argument("--high", type=float, default=3400.0, help="High cutoff frequency, Hz (default 3400)")
    p.add_argument("--drive", type=float, default=2.0, help="Saturation (distortion) amount; 0 = off (default 2.0)")
    p.add_argument("--hiss", type=float, default=0.0, help="Static hiss amount, 0..1 (default 0.0)")
    p.add_argument("--threshold", type=float, default=-45.0, help="Voice gate threshold, dBFS (default -45)")
    p.add_argument("--hold", type=float, default=0.25, help="Hold time before the gate closes, s (default 0.25)")
    p.add_argument("--volume", type=float, default=1.0, help="Controller volume (same as --controller-volume)")
    p.add_argument("--controller-volume", type=float, default=None,
                   help="Controller output volume multiplier (default 1.0)")
    p.add_argument("--no-beeps", action="store_true", help="Disable the beep and squelch sounds")
    _audio(p)


def _stream(p):
    p.add_argument("--main-volume", type=float, default=1.0,
                   help="Main (laptop) output volume multiplier (default 1.0)")
    p.add_argument("--latency", type=float, default=0.1,
                   help="Max audio buffered between threads, s (default 0.1)")
    p.add_argument("--vad", choices=("off", "spectral", "webrtc"), default="off",
                   help="Speech detector next to the level gate (default off)")
    p.add_argument("--vad-sensitivity", type=float, default=0.5,
                   help="Speech detector sensitivity 0..1 (default 0.5)")


def build_parser():
    p = argparse.ArgumentParser(
        prog="telsiz",
        description="Route PC game audio to the DualShock 4 controller speaker with a radio effect.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("list", help="List output devices, loopback sources and recording devices")

    m = sub.add_parser("meter", help="Show per-channel levels of a source (find the dialogue channel)")
    m.add_argument("--source", help="Source name (substring); default: default speaker loopback")
    m.add_argument("--seconds", type=float, default=0, help="Stop after N seconds (default: run until Ctrl+C)")
    _audio(m)

    sub.add_parser("gui", help="Open the Turkish desktop interface")

    t = sub.add_parser("test", help="Play beep + radio test signal + squelch on the controller")
    _common(t)

    v = sub.add_parser("voice", help="Default: isolate voice, apply radio effect, send to controller")
    v.add_argument("--source", help="Source name (substring): loopback or recording device")
    v.add_argument("--main", help="Optional main output that also plays the source (for virtual sources)")
    _common(v)
    _stream(v)

    c = sub.add_parser("center", help="Send the center channel of a 5.1 source to the controller, the rest to the main output")
    c.add_argument("--source", required=True, help="Multichannel source (e.g. CABLE, Voicemeeter Out B1)")
    c.add_argument("--main", required=True, help="Main output device for the remaining channels")
    c.add_argument("--keep-center-on-main", action="store_true",
                   help="Also mix the center channel into the main output (x0.707)")
    _common(c)
    _stream(c)

    g = sub.add_parser("game", help="Experimental: center to controller only during GTA V phone calls / "
                                    "scripted conversations (needs extras/gta5/TelsizBridge.cs)")
    g.add_argument("--source", required=True, help="Multichannel source (e.g. CABLE)")
    g.add_argument("--main", required=True, help="Main output device")
    g.add_argument("--port", type=int, default=47800, help="UDP port the bridge script sends to (default 47800)")
    _common(g)
    _stream(g)

    a = sub.add_parser("all", help="Send the whole mix as mono to the controller (no gate)")
    a.add_argument("--source", help="Source name (substring)")
    a.add_argument("--main", help="Optional main output that also plays the source (for virtual sources)")
    a.add_argument("--no-filter", action="store_true", help="Disable the radio filter")
    _common(a)
    _stream(a)
    return p


def _cmd_list():
    from . import devices
    info = devices.list_detailed()
    ctrl = info["controller"]
    print("Output devices:")
    for n, ch in info["outputs"]:
        print(f"  {'[CONTROLLER] ' if n == ctrl else ''}{n}  ({ch} ch)")
    print("Loopback sources:")
    for n, ch in info["loopbacks"]:
        print(f"  {n}  ({ch} ch)")
    print("Recording devices (also usable as --source, e.g. Voicemeeter Out B1):")
    for n, ch in info["recorders"]:
        print(f"  {n}  ({ch} ch)")
    if ctrl is None:
        print("No controller found.")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version")):
        argv = ["voice"] + argv
    args = parser.parse_args(argv)
    cmd = args.command
    if cmd is None:
        parser.print_help()
        return 0
    from .devices import DeviceError
    try:
        if cmd == "list":
            _cmd_list()
        elif cmd == "gui":
            from . import gui
            gui.main()
        elif cmd == "meter":
            from . import engine
            engine.run_meter(args)
        elif cmd == "test":
            from . import engine
            engine.run_test(args)
        else:
            from . import engine
            engine.run(cmd, args)
    except DeviceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
