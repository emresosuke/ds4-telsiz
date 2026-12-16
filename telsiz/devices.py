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

