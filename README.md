# ds4-telsiz

**English** | [Türkçe](README.tr.md)

A small Windows tool that plays PC game audio through the **DualShock 4 controller speaker** with a walkie-talkie radio effect.

> *Telsiz* is Turkish for "walkie-talkie / two-way radio".

## What it does

On PS4, radio chatter in many games comes out of the controller speaker. On PC it doesn't. This tool:

1. Captures your PC audio (WASAPI loopback via the [`soundcard`](https://github.com/bastibe/SoundCard) library).
2. Isolates speech with a voice gate (or takes the center channel of a 5.1 mix).
3. Applies a radio effect: band-pass filter + saturation + optional static hiss.
4. Plays the result on the controller speaker, with a **beep** when speech starts and a **squelch** ("kssht") when it ends.

Your main audio keeps playing normally on your speakers/headphones.

## Requirements

- Windows 10/11
- Python 3.10+
- A DualShock 4 (or DualSense) controller connected via USB or Bluetooth whose speaker appears in Windows as an audio output device (e.g. "Wireless Controller").

## Installation

```bash
git clone https://github.com/emresosuke/ds4-sound.git
cd ds4-sound
pip install .
```

This installs a global `telsiz` command. Alternatively, run from source without installing:

```bash
pip install -r requirements.txt
python -m telsiz
```

For development and tests:

```bash
pip install -e ".[dev]"
pytest
```

## Usage

```bash
telsiz list                       # list devices, marks the controller
telsiz test                       # beep + test signal + squelch on the controller
telsiz voice                      # default mode (also runs when no subcommand is given)
telsiz voice --source "Speakers" --threshold -40 --hiss 0.3
telsiz center --source "CABLE" --main "Headphones"
telsiz center --source "CABLE" --main "Headphones" --keep-center-on-main
telsiz all                        # whole mix as mono, filtered
telsiz all --no-filter            # unfiltered
```

`python -m telsiz ...` works the same way. Double-clicking `start.bat` launches `voice` mode.

Device names are matched by substring and are case-insensitive, so use whatever `telsiz list` shows on your system (device names depend on your Windows language).

### Common options

| Option | Default | Description |
| --- | --- | --- |
| `--device` | auto | Controller device name (substring) |
| `--low` | `300` | Low cutoff frequency (Hz) |
| `--high` | `3400` | High cutoff frequency (Hz) |
| `--drive` | `2.0` | Saturation amount, `0` = off |
| `--hiss` | `0.0` | Static hiss amount, `0..1` |
| `--threshold` | `-45` | Voice gate threshold (dBFS) |
| `--hold` | `0.25` | Hold time before the gate closes (s) |
| `--volume` | `1.0` | Output volume multiplier |
| `--no-beeps` | off | Disable beep and squelch |
| `--samplerate` | `48000` | Sample rate |
| `--blocksize` | `480` | Block size (samples) |

Run `telsiz <mode> --help` for details.

## Modes

- **voice** – Audio from the default speaker (or the `--source` device) is downmixed to mono, run through the radio filter and sent to the controller only while speech is detected by the voice gate. Beep on open, squelch on close. Main audio is untouched.
- **center** – Only the center channel of a multichannel (5.1/7.1) virtual device goes to the controller. Channel order: FL FR FC LFE BL BR (SL SR). The remaining channels are downmixed to stereo and sent to `--main`. `--keep-center-on-main` also mixes center into the main output. Since games usually put dialogue in the center channel, this mode gives the cleanest separation.
- **all** – The whole mix as mono (optionally filtered) goes to the controller. No gate, no beeps.
- **list** / **test** – Device list and controller speaker test.

## Center mode setup

1. Install [VB-Audio Virtual Cable](https://vb-audio.com/Cable/).
2. Open *Sound settings → Sound Control Panel → Playback*, select **CABLE Input**, click *Configure* and set it to **5.1 Surround**.
3. In *Settings → System → Sound → Volume mixer*, set the game's output device to **CABLE Input**.
4. Run:

```bash
telsiz center --source "CABLE" --main "Headphones"
```

## Tip: Discord on the controller

In Discord, *Settings → Voice & Video → Output Device*, select the controller directly and your friends' voices will come out of the controller speaker only. No tool needed for that.

## Limitations

- Game audio is a single stream, so isolating *only* radio chatter isn't possible; `center` mode is the best approximation.
- `voice` mode copies all dialogue (and anything that sounds like speech) to the controller.
- Expect roughly 20–50 ms of latency.
- If the controller is the default output device you'd get feedback. The tool refuses to use the controller as the source; switch your default output to headphones/speakers.

## Troubleshooting

- **"Controller speaker not found"** – Connect the controller, check its name with `telsiz list`, and pass `--device "name"` if needed. If your Windows language uses a different name, please open an issue or add it to `CONTROLLER_PATTERNS` in `telsiz/devices.py`.
- **No sound** – Make sure the controller's audio device is enabled in Windows and its volume is up; try `telsiz test`.
- **Gate never opens / always open** – Adjust `--threshold` (e.g. `-55` or `-35`).
- **Crackling** – Try `--blocksize 960`.
- **Channel error in center mode** – Make sure CABLE Input is configured as 5.1.
- **`soundcard` not installed** – `pip install -r requirements.txt`.

## Contributing

Issues and pull requests are welcome, especially controller device names for other Windows languages.

## License

[MIT](LICENSE)
