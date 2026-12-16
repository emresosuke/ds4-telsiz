"""Audio device lookup helpers. soundcard is imported only when needed."""

# Localized Windows names of the controller speaker. Add yours if auto-detection fails.
CONTROLLER_PATTERNS = [
    "wireless controller",   # English and most locales
    "kablosuz denetleyici",  # Turkish
    "dualshock",
    "dualsense",
    "ps4",
]

HINT = "Run `python -m telsiz list` to see available devices."


class DeviceError(Exception):
    """Device not found or invalid."""


def _sc():
    try:
        import soundcard
    except ImportError as exc:
        raise DeviceError(
            "The 'soundcard' library is not installed. Run `pip install -r requirements.txt`."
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
        "Controller speaker not found. Make sure the controller is connected via Bluetooth/USB "
        "and shows up as an audio output device in Windows. Use --device for a different name. "
        + HINT
    )


def find_speaker(substr):
    sc = _sc()
    low = substr.lower()
    for s in sc.all_speakers():
        if low in _name(s).lower():
            return s
    raise DeviceError(f"Output device '{substr}' not found. " + HINT)


def find_loopback(substr=None):
    """Loopback of the default speaker if substr is not given."""
    sc = _sc()
    if substr is None:
        substr = _name(sc.default_speaker())
    low = substr.lower()
    loops = [m for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]
    for m in loops:
        if low in _name(m).lower():
            return m
    raise DeviceError(f"Loopback source for '{substr}' not found. " + HINT)


def find_source(substr=None):
    """A capture source: a loopback (preferred) or an ordinary recording device.

    Recording devices such as "Voicemeeter Out B1" or "CABLE Output" are accepted too.
    Without substr, the loopback of the default speaker.
    """
    sc = _sc()
    if substr is None:
        return find_loopback(None)
    low = substr.lower()
    mics = sc.all_microphones(include_loopback=True)
    loops = [m for m in mics if getattr(m, "isloopback", False)]
    recs = [m for m in mics if not getattr(m, "isloopback", False)]
    for group in (loops, recs):
        for m in group:
            if _name(m) == substr:
                return m
        for m in group:
            if low in _name(m).lower():
                return m
    raise DeviceError(f"Source '{substr}' not found (neither loopback nor recording device). " + HINT)


def is_loopback(dev):
    return bool(getattr(dev, "isloopback", False))


def device_channels(dev, default=2):
    """The device's real channel count (its Windows mix format)."""
    try:
        n = int(dev.channels)
        return n if n > 0 else default
    except Exception:
        return default


def check_no_main_feedback(source, main):
    """Reject playing the main output into the device the source is a loopback of."""
    if main is not None and is_loopback(source) and _name(source) == _name(main):
        raise DeviceError(
            f"The main output '{_name(main)}' is the device being captured; this would echo "
            "forever. Capture a virtual device (CABLE / Voicemeeter) instead, or pick another "
            "main output."
        )


def check_no_feedback(loopback, controller):
    """Reject the source if it is the controller itself (would cause feedback)."""
    if _name(loopback) == _name(controller) or _matches_controller(_name(loopback)):
        raise DeviceError(
            "The controller itself was selected as the source (this would cause feedback). If the "
            "controller is the default output device, switch the default to your headphones/"
            "speakers, or pick another source with --source."
        )


def list_devices():
    """Return (output devices, loopback inputs, controller name or None)."""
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


def list_detailed():
    """Return dict with 'outputs', 'loopbacks', 'recorders' as [(name, channels)] and 'controller'."""
    sc = _sc()
    mics = sc.all_microphones(include_loopback=True)
    info = {
        "outputs": [(_name(s), device_channels(s)) for s in sc.all_speakers()],
        "loopbacks": [(_name(m), device_channels(m)) for m in mics if is_loopback(m)],
        "recorders": [(_name(m), device_channels(m)) for m in mics if not is_loopback(m)],
        "controller": None,
    }
    try:
        info["controller"] = _name(find_controller())
    except DeviceError:
        pass
    return info

