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
git clone https://github.com/emresosuke/ds4-telsiz.git
cd ds4-telsiz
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

The easiest way is to double-click **`start.bat`**: it opens the (Turkish) desktop interface (`telsiz gui`). Pick the input, controller and laptop devices there. The controller and the laptop have separate volume sliders that also work while running, and every input channel has a level bar.

From the command line:

```bash
telsiz list                       # outputs, loopbacks and recording devices (with channel counts)
telsiz meter --source "CABLE"     # per-channel levels: which channel carries the dialogue?
telsiz test                       # beep + test signal + squelch on the controller
telsiz voice                      # default mode (also runs if no subcommand is given)
telsiz voice --source "Speakers" --threshold -40 --hiss 0.3 --vad spectral
telsiz center --source "CABLE" --main "Laptop" --controller-volume 1.5 --main-volume 0.8
telsiz center --source "Voicemeeter Out B1" --main "Laptop"
telsiz game --source "CABLE" --main "Laptop"   # experimental, see below
telsiz all                        # whole mix as mono, filtered
telsiz gui                        # desktop interface
```

`python -m telsiz ...` works the same way.

Device names are matched as case-insensitive substrings; use whatever `telsiz list` shows on your system. `--source` can be a loopback (what a speaker plays) or an ordinary recording device ("Voicemeeter Out B1", "CABLE Output").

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
| `--controller-volume` | `1.0` | Controller volume multiplier (same as `--volume`) |
| `--main-volume` | `1.0` | Laptop (main output) volume multiplier |
| `--latency` | `0.1` | Max audio buffered between threads (s) |
| `--vad` | `off` | Speech detector: `off`, `spectral`, `webrtc` |
| `--vad-sensitivity` | `0.5` | Speech detector sensitivity, `0..1` |
| `--no-beeps` | off | Disable the beep and squelch sounds |
| `--samplerate` | `48000` | Sample rate |
| `--blocksize` | `480` | Block size (samples) |

See `telsiz <mode> --help` for details.

## Modes

- **voice** – Audio from the default speaker (or the `--source` device) is mixed to mono, run through the radio filter, and sent to the controller only while someone is speaking (voice gate). A beep plays when the gate opens and a squelch when it closes. If the source is a virtual device, `--main` also plays it on the laptop.
- **center** – Only the center channel of a multichannel (5.1/7.1) source goes to the controller. Channel order: FL FR FC LFE BL BR (SL SR). The remaining channels are downmixed to stereo and sent to `--main`. `--keep-center-on-main` also mixes the center into the main output. The channel count is read from the device; a stereo source is an error.
- **game** – Experimental. The center channel goes to the controller only during GTA V phone calls or scripted conversations; otherwise it plays on the laptop.
- **all** – The whole mix as mono (optionally filtered) goes to the controller. No gate, no beeps.
- **meter** – Only shows the source's channel levels; plays nothing.
- **list** / **test** / **gui** – Device list, controller speaker test, desktop interface.

### How it works (0.2.0)

Capture, processing, controller output and laptop output run on 4 separate threads with ring buffers between them. Capture no longer waits for a slow controller, which was the cause of the old "data discontinuity" warnings. Those warnings are no longer printed; they are counted and shown as `disc` in the status line. Buffer overflows (`ovf`) and underruns (`und`) are counted too, and latency is bounded by `--latency`.

If a device disappears (error `0x88890004`, or the controller's Bluetooth link dropping), the app keeps running and reconnects to that device with increasing back-off (0.5 s → 10 s).

If the center channel stays silent while the front channels play, a "game is outputting stereo" warning appears: set the game's and Windows' audio output to 5.1/7.1.

## Center mode setup

1. Install [VB-Audio Virtual Cable](https://vb-audio.com/Cable/).
2. Open *Sound settings → Sound Control Panel → Playback*, select **CABLE Input**, click *Configure* and set it to **5.1 Surround**.
3. In *Settings → System → Sound → Volume mixer*, set the game's output device to **CABLE Input**.
4. Run:

```bash
telsiz center --source "CABLE" --main "Headphones"
```

## Voicemeeter Banana setup

1. Install [Voicemeeter Banana](https://vb-audio.com/Voicemeeter/banana.htm).
2. Set the game's output to **Voicemeeter Input** (VAIO). Keep that input as 5.1/7.1 in Voicemeeter's own settings.
3. In Voicemeeter, turn on the **B1** button of the virtual input.
4. Find **Voicemeeter Out B1** among the recording devices in `telsiz list`, and check the channels with `telsiz meter --source "Voicemeeter Out B1"`.
5. Run:

```bash
telsiz center --source "Voicemeeter Out B1" --main "Laptop"
```

Note: Windows exposes most recording devices as 2 channels. If `telsiz list` shows 2 channels for "Voicemeeter Out B1", center mode will not work; use the VB-CABLE method instead.

## Game mode (GTA V, experimental)

`extras/gta5/TelsizBridge.cs` uses ScriptHookVDotNet to send phone-call, scripted-conversation and wanted-level state from the game to UDP `127.0.0.1:47800`. `telsiz game` sends the center channel to the controller only at those moments.

- It does not really categorize audio; face-to-face mission dialogue can go to the controller too.
- **Story mode only.** Never use it in GTA Online (the script sends nothing while an online session is active).
- ScriptHookV must support your game version; ScriptHookVDotNet v3 is required.
- The script has not been compiled or run in game yet.

Setup: copy the file into `<GTA V>\scripts\`, do the center mode setup, then run `telsiz game --source "CABLE" --main "Laptop"`.

## Speech detection (VAD)

`--vad spectral` adds a spectral speech detector next to the level gate: the gate does not open unless most energy is in the speech band and the sound is not noise-flat. It was tuned on synthetic test signals only; real game audio may need `--vad-sensitivity` tweaks. `--vad webrtc` needs `pip install webrtcvad` (untested).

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
