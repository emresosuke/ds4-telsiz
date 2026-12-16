"""Komut satiri arayuzu."""

import argparse
import sys

MODES = ("voice", "center", "all")


def _common(p):
    p.add_argument("--device", help="Kol aygit adi (alt dize); otomatik bulmayi ezer")
    p.add_argument("--low", type=float, default=300.0, help="Alt kesim frekansi, Hz (varsayilan 300)")
    p.add_argument("--high", type=float, default=3400.0, help="Ust kesim frekansi, Hz (varsayilan 3400)")
    p.add_argument("--drive", type=float, default=2.0, help="Doyurma (distorsiyon) miktari; 0 = kapali (varsayilan 2.0)")
    p.add_argument("--hiss", type=float, default=0.0, help="Hisirti miktari, 0..1 (varsayilan 0.0)")
    p.add_argument("--threshold", type=float, default=-45.0, help="Ses kapisi esigi, dBFS (varsayilan -45)")
    p.add_argument("--hold", type=float, default=0.25, help="Kapi kapanmadan once bekleme, sn (varsayilan 0.25)")
    p.add_argument("--volume", type=float, default=1.0, help="Cikis ses seviyesi carpani (varsayilan 1.0)")
    p.add_argument("--no-beeps", action="store_true", help="Bip ve kssst seslerini kapat")
    p.add_argument("--samplerate", type=int, default=48000, help="Ornekleme hizi (varsayilan 48000)")
    p.add_argument("--blocksize", type=int, default=480, help="Blok boyutu, ornek (varsayilan 480)")


def build_parser():
    p = argparse.ArgumentParser(
        prog="telsiz",
        description="PC sesini DualShock 4 kol hoparlorune telsiz efektiyle gonderir.",
    )
    sub = p.add_subparsers(dest="command")

    sub.add_parser("list", help="Cikis aygitlarini ve loopback kaynaklarini listele")

    t = sub.add_parser("test", help="Kolda bip + telsiz test sinyali + kssst cal")
    _common(t)

    v = sub.add_parser("voice", help="Varsayilan: sesi ayikla, telsiz efekti uygula, kola gonder")
    v.add_argument("--source", help="Loopback kaynak adi (alt dize); varsayilan: varsayilan hoparlor")
    _common(v)

    c = sub.add_parser("center", help="5.1 kaynaktan center kanalini kola, kalani ana cikisa gonder")
    c.add_argument("--source", required=True, help="Cok kanalli loopback kaynagi (ornek: CABLE)")
    c.add_argument("--main", required=True, help="Diger kanallarin gidecegi ana cikis aygiti")
    c.add_argument("--keep-center-on-main", action="store_true",
                   help="Center kanalini ana cikisa da ekle (x0.707)")
    _common(c)

    a = sub.add_parser("all", help="Tum mix'i mono yapip kola gonder (kapi yok)")
    a.add_argument("--source", help="Loopback kaynak adi (alt dize)")
    a.add_argument("--no-filter", action="store_true", help="Telsiz filtresini devre disi birak")
    _common(a)
    return p


def _cmd_list():
    from . import devices
    outs, loops, ctrl = devices.list_devices()
    print("Cikis aygitlari:")
    for n in outs:
        print(f"  {'[KOL] ' if n == ctrl else ''}{n}")
    print("Loopback kaynaklari:")
    for n in loops:
        print(f"  {n}")
    if ctrl is None:
        print("Kol bulunamadi.")


def main(argv=None):
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help")):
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
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
