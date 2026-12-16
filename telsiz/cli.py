"""Command-line interface."""

import argparse
import sys

from . import __version__

MODES = ("voice", "center", "all")


def _common(p):
    p.add_argument("--device", help="Controller device name (substring); overrides auto-detection")
    p.add_argument("--low", type=float, default=300.0, help="Low cutoff frequency, Hz (default 300)")
    p.add_argument("--high", type=float, default=3400.0, help="High cutoff frequency, Hz (default 3400)")
    p.add_argument("--drive", type=float, default=2.0, help="Saturation (distortion) amount; 0 = off (default 2.0)")
    p.add_argument("--hiss", type=float, default=0.0, help="Static hiss amount, 0..1 (default 0.0)")
    p.add_argument("--threshold", type=float, default=-45.0, help="Voice gate threshold, dBFS (default -45)")
    p.add_argument("--hold", type=float, default=0.25, help="Hold time before the gate closes, s (default 0.25)")
    p.add_argument("--volume", type=float, default=1.0, help="Output volume multiplier (default 1.0)")
    p.add_argument("--no-beeps", action="store_true", help="Disable the beep and squelch sounds")
    p.add_argument("--samplerate", type=int, default=48000, help="Sample rate (default 48000)")
    p.add_argument("--blocksize", type=int, default=480, help="Block size, samples (default 480)")


def build_parser():
    p = argparse.ArgumentParser(
        prog="telsiz",
        description="Route PC game audio to the DualShock 4 controller speaker with a radio effect.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("list", help="List output devices and loopback sources")

    t = sub.add_parser("test", help="Play beep + radio test signal + squelch on the controller")
    _common(t)

    v = sub.add_parser("voice", help="Default: isolate voice, apply radio effect, send to controller")
    v.add_argument("--source", help="Loopback source name (substring); default: default speaker")
    _common(v)

    c = sub.add_parser("center", help="Send the center channel of a 5.1 source to the controller, the rest to the main output")
    c.add_argument("--source", required=True, help="Multichannel loopback source (e.g. CABLE)")
    c.add_argument("--main", required=True, help="Main output device for the remaining channels")
    c.add_argument("--keep-center-on-main", action="store_true",
                   help="Also mix the center channel into the main output (x0.707)")
    _common(c)

    a = sub.add_parser("all", help="Send the whole mix as mono to the controller (no gate)")
    a.add_argument("--source", help="Loopback source name (substring)")
    a.add_argument("--no-filter", action="store_true", help="Disable the radio filter")
    _common(a)
    return p


def _cmd_list():
    from . import devices
    outs, loops, ctrl = devices.list_devices()
    print("Output devices:")
    for n in outs:
        print(f"  {'[CONTROLLER] ' if n == ctrl else ''}{n}")
    print("Loopback sources:")
    for n in loops:
        print(f"  {n}")
    if ctrl is None:
        print("No controller found.")


def main(argv=None):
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
        elif cmd == "test":
            from . import engine
            engine.run_test(args)
        else:
            from . import engine
            engine.run(cmd, args)
    except DeviceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
