"""Ses aygiti bulma yardimcilari. soundcard yalnizca gerektiginde import edilir."""

CONTROLLER_PATTERNS = ["wireless controller", "dualshock", "kablosuz denetleyici", "ps4", "dualsense"]

HINT = "Aygitlari gormek icin `python -m telsiz list` komutunu calistirin."


class DeviceError(Exception):
    """Aygit bulunamadi ya da gecersiz."""


def _sc():
    try:
        import soundcard
    except ImportError as exc:
        raise DeviceError(
            "'soundcard' kutuphanesi yuklu degil. `pip install -r requirements.txt` calistirin."
        ) from exc
    return soundcard


def _name(dev):
    return str(getattr(dev, "name", dev))


def _matches_controller(name):
    low = name.lower()
    return any(p in low for p in CONTROLLER_PATTERNS)


def find_controller(override=None):
    sc = _sc()
    speakers = sc.all_speakers()
    if override:
        pats = [override.lower()]
    else:
        pats = CONTROLLER_PATTERNS
    for s in speakers:
        low = _name(s).lower()
        if any(p in low for p in pats):
            return s
    raise DeviceError(
        "Kol hoparlörü bulunamadi. Kolun Bluetooth/USB ile bagli oldugundan ve Windows'ta "
        "ses cikis aygiti olarak gorundugunden emin olun. Farkli bir ad icin --device kullanin. "
        + HINT
    )


def find_speaker(substr):
    sc = _sc()
    low = substr.lower()
    for s in sc.all_speakers():
        if low in _name(s).lower():
            return s
    raise DeviceError(f"'{substr}' adli cikis aygiti bulunamadi. " + HINT)


def find_loopback(substr=None):
    """substr verilmezse varsayilan hoparlorun loopback'i."""
    sc = _sc()
    if substr is None:
        substr = _name(sc.default_speaker())
    low = substr.lower()
    loops = [m for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]
    for m in loops:
        if low in _name(m).lower():
            return m
    raise DeviceError(f"'{substr}' icin loopback kaynagi bulunamadi. " + HINT)


def check_no_feedback(loopback, controller):
    """Kaynak kolun kendisiyse geri besleme olur; reddet."""
    if _name(loopback) == _name(controller) or _matches_controller(_name(loopback)):
        raise DeviceError(
            "Kaynak olarak kolun kendisi secilmis (geri besleme olur). Kol varsayilan cikis "
            "aygitiysa varsayilani kulaklik/hoparlore cevirin ya da --source ile baska bir "
            "kaynak belirtin."
        )


def list_devices():
    """(cikis aygitlari, loopback girisleri, kol adi veya None) dondurur."""
    sc = _sc()
    outs = [_name(s) for s in sc.all_speakers()]
    loops = [_name(m) for m in sc.all_microphones(include_loopback=True)
             if getattr(m, "isloopback", False)]
    ctrl = None
    try:
        ctrl = _name(find_controller())
    except DeviceError:
        pass
    return outs, loops, ctrl

