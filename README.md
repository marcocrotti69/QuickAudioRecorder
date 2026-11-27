# Quick Audio Recorder

**Quick Audio Recorder** is a minimalist, yet powerful tool for Windows (and, experimentally, Linux) to quickly record audio from your microphone, system audio (loopback), or both simultaneously.
It sits quietly in your system tray and is always ready with a single click or global hotkey.

<img src="docs/images/tray-menu.png" width="511" alt="Tray menu with the Microphone submenu open">

> **About this fork.** This is a fork of [lukmay/QuickAudioRecorder](https://github.com/lukmay/QuickAudioRecorder). It adds pause and resume, automatic handling of headsets and speakerphones (USB and Bluetooth), device choice from the tray menu, a silence warning, start at login, smaller mono MP3s, a Linux build and several fixes. Downloads with these features are on [this fork's Releases page](https://github.com/marcocrotti69/QuickAudioRecorder/releases).

## Features

### My favourite use case 💖

Quickly recording audio and pasting it anywhere, e.g. into Anki cards.
*(Files can be set to auto-delete, so nothing stays on disk, the clip just lands in your clipboard.)*

https://github.com/user-attachments/assets/14238816-c1ee-4914-9211-5f0007bfe999

### Recording
-   **Modes:**
    -   🎤 **Microphone:** record your voice.
    -   🔊 **System Audio:** record what you hear (loopback), e.g. the other people in a call.
    -   🎙️+🔊 **Both:** record both at once, mixed into one file.
-   **Pause / Resume** from the tray menu or a hotkey. The paused stretch is left out of the file; in "Both" mode mic and system audio pause together.
-   **Auto-Stop** after a set number of minutes of recording (pauses don't count).
-   **Silence check:** if a source stays completely silent for its first 30 seconds (muted mic, wrong output), the tray warns you while you can still fix it.
-   **Unplug safety:** if a device is lost mid-recording (unplugged mic, headset out of range), the recording stops and everything captured up to that point is saved. The tray shows which device was lost.
-   **Exit while recording** saves the recording first, then quits.

### Headsets, speakerphones and Bluetooth
Pick the devices in the settings or straight from the tray menu (**Microphone** and **System Audio From**). The lists are read again every time the menu opens, so a device plugged in after the app started shows up right away.

| Microphone | What it records |
|---|---|
| **Automatic** (default) | A USB or Bluetooth mic (headset, speakerphone, USB mic) as soon as it is plugged in, even when Windows keeps the laptop mic as its default. With several plugged in, the one of the device you are listening on wins. Without any, the default mic. |
| **Windows default** | Whatever Windows has as default input when you start recording. |
| **Same device as the system audio** | The mic of the device the system audio comes from: headset with headset. |
| A specific device | That one. If it is unplugged it stays selected as *not connected* and the recording tells you, instead of silently using another mic. |

| System audio from | What it records |
|---|---|
| **Same device as the microphone** (default) | The output of the device the mic belongs to: the headset's earphones, the speakerphone's speaker. A mic without an output of its own (USB mic) falls back to the default output, with a warning. |
| **Windows default output** | Whatever Windows plays sound on when you start recording. |
| A specific output | That one. |

### Output and post-processing
-   **MP3, WAV or FLAC**, saved to `Documents\QuickAudioRecorder` unless you choose another folder.
-   **FLAC 16 kHz:** lossless, at the rate speech recognition works at (Whisper and similar tools turn everything into 16 kHz anyway), about a third of a normal FLAC: 26 minutes of mono speech, ~47 MB as FLAC, ~15 MB as FLAC 16 kHz. The recording runs at the device rate and is low-pass filtered and resampled when saved. Right for meetings and transcription, not for music.
-   **Save as mono:** smaller files and plenty for voice. MP3 is encoded at 64 kbps mono instead of 192 kbps stereo, about a third of the size (an hour: ~29 MB instead of ~86 MB); WAV and FLAC are half the size. Microphones and call audio are mono anyway, so meetings lose nothing.
-   **Normalize:** adjusts the volume after recording. In "Both" mode mic and system audio are leveled separately first, so a quiet voice is not buried under loud system audio.
-   **Clipboard:** copies the file to the clipboard, optionally moving it to the temp folder first so your output folder stays clean.

### Tray icon and controls
<img src="docs/images/tray-states.png" width="560" alt="Tray icon states: idle, waiting for audio, recording, paused, saving">

-   **Left-click** the icon to start or stop recording (the mode is set in the settings).
-   **Waiting for audio:** some devices need a second or two to wake up (a speakerphone after a pause, a Bluetooth headset switching to call mode). The icon shows a dark red ring until every device delivers audio, then turns red and tells you to start talking. The elapsed time starts from there.
-   **Hover** the icon to see how long you have been recording; while saving it fills up in orange.
-   **Global hotkeys** for recording mic, system audio or both, stop, and pause/resume (e.g. `Ctrl+Alt+R`). A record hotkey pressed again stops the recording.
-   **Start with Windows** adds the app to Task Manager's startup apps (no admin rights needed); on Linux it adds an entry to `~/.config/autostart`. The checkbox always shows the real state, also if you turn it off from Task Manager or your desktop settings. If you move the exe, the entry follows it the next time you start it.

### Settings
<img src="docs/images/settings.png" width="395" alt="Settings window">

-   Changes apply only after **Save Settings**; closing the window without saving drops them.
-   The window fits the screen it opens on: on a small screen or with high scaling the settings scroll, **Save** and **Close** stay visible at the bottom.
-   Settings are stored in `%APPDATA%\QuickAudioRecorder\settings.json` (Linux: `~/.config/QuickAudioRecorder`). A `settings.json` from an older version, next to where the app was started, is picked up once and moved there.
-   Only one copy of the app runs at a time.

## Recording meetings
The defaults (**Microphone: Automatic**, **System audio from: Same device as the microphone**) follow whatever headset or speakerphone is plugged in, so switching between them needs no clicks.

-   **Online call with a headset:** mode **Both**, so your voice and the other people end up in the same file. Turn on **Normalize** to bring both to the same level.
-   **Meeting around a table with a speakerphone:** mode **Mic**. If people also join remotely through the speakerphone, use **Both**.
-   **Wait for the red icon** before you start talking.
-   **Muting yourself in the call app does not mute the recording**: the app reads the mic directly. Use **Pause** for the parts that should not be recorded.
-   **Bluetooth:** a headset with its own USB dongle behaves like a USB device, with full quality. Connected through the PC's own Bluetooth, the mic works in "hands-free" mode: phone quality (16 kHz) for the voice, and what you hear drops to the same quality while the mic is open. Prefer the dongle for meetings that matter.
-   Let the participants know you are recording.

## Installation

**Windows**
1.  Go to the [Releases](https://github.com/marcocrotti69/QuickAudioRecorder/releases) page.
2.  Download `QuickAudioRecorder.exe`, or `QuickAudioRecorder-arm64.exe` on a Windows ARM device (e.g. a Snapdragon laptop).
3.  Run it! No installation required. For **Start with Windows**, first put the exe in a folder it will stay in, e.g. `%LOCALAPPDATA%\Programs\QuickAudioRecorder`.

**Linux** (experimental, see [below](#linux-experimental)): download `QuickAudioRecorder-linux-x86_64`, then
```bash
chmod +x QuickAudioRecorder-linux-x86_64
./QuickAudioRecorder-linux-x86_64
```
It runs on Ubuntu 22.04 or newer and on distributions of the same age (Debian 12, recent Fedora and Mint). It uses the desktop's own graphics and sound libraries (`libEGL`, `libpulse`) and needs a running PulseAudio or PipeWire sound server, which every desktop install has. If something is missing, see [If it doesn't start](#if-it-doesnt-start).

The binaries are built by [GitHub Actions](.github/workflows/release.yml) straight from the tagged source, and each one has a `.sha256` file to check the download against. Some antivirus scanners flag PyInstaller apps in general. If you would rather not trust a binary, [build it yourself](#build-from-source).

## Usage

1.  **Right-click** the tray icon. Check **Microphone** and **System Audio From** (the defaults suit most setups), then open **Settings** for the output folder, format and hotkeys, and press **Save Settings**.
2.  **Left-click** the tray icon or use a hotkey to start recording; start talking when the icon turns red.
3.  Pause and resume from the menu or the hotkey if needed.
4.  Click again to stop. The file is saved and ready to use!

## Linux (experimental)
Recording, pause, mixing and the tray icon work with PulseAudio or PipeWire, and the tests pass on Linux. Known limits:
-   **Global hotkeys** use the `keyboard` library, which needs root on Linux and does not work on Wayland at all. Use the tray icon instead.
-   The **tray icon** needs a desktop with a system tray: KDE, Xfce and Cinnamon have one, GNOME needs the AppIndicator extension.
-   Copying the file to the clipboard falls back to Qt, so the file stays in the clipboard only while the app runs.

### If it doesn't start
-   **A window says there is no sound server, or that `libpulse` is missing:** the app records through PulseAudio. Install PipeWire's PulseAudio support (or PulseAudio itself), then log out and back in:

    | Distribution | Command |
    |---|---|
    | Ubuntu, Debian, Mint | `sudo apt install pipewire-pulse libpulse0` |
    | Fedora | `sudo dnf install pipewire-pulseaudio pulseaudio-libs` |
    | Arch | `sudo pacman -S pipewire-pulse libpulse` |

    `pactl info` shows whether a server is running.
-   **Nothing appears at all:** start it from a terminal to see the error. A message about the Qt platform plugin `xcb` means some graphics libraries are missing, usually on minimal installs:
    ```bash
    sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libegl1
    ```
-   **Running but no icon:** your desktop has no system tray (see above).

## Development

### Requirements
-   Python 3.12+
-   `pip install PyQt6 soundcard sounddevice soundfile numpy lameenc keyboard`

### Tests
```bash
pip install pytest
python -m pytest
```
The tests use fake audio devices, so they run anywhere, Windows and Linux. If [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) is installed, `tests/test_cable.py` also records a real tone through the cable without touching your default speakers or microphone.

On Linux the tests need a running sound server, since `soundcard` connects to it on import: on a headless machine or in CI install `pulseaudio` and run `pulseaudio --start` first, as the [release workflow](.github/workflows/release.yml) does.

### Build from Source
To create the standalone executable:
```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --noupx --name QuickAudioRecorder main.py
```
On Linux build on the oldest distribution you want to support (the release workflow uses Ubuntu 22.04), with a Python that has its shared library (`libpython3.x.so`): PyInstaller needs it.

## Contributing

*From the original project:*

If you've forked this and built something useful on top, PRs are very welcome. Same goes for bug reports, open an issue, even if it's just "doesn't work on my machine, here's what I tried."

A few things I'd find handy but haven't gotten around to: Linux/macOS support, more export formats, a proper config file instead of the current settings dialog. But honestly, anything you think makes the tool better is fair game. Keep it small and focused so it's easy to review.

Before opening a larger PR, please check [CONTRIBUTING.md](CONTRIBUTING.md) for what's in scope and what to include.

[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/lukmay/QuickAudioRecorder/pulls)
[![Issues](https://img.shields.io/github/issues/lukmay/QuickAudioRecorder)](https://github.com/lukmay/QuickAudioRecorder/issues)

### Contributors

Thanks to everyone who has helped make this tool better!

Code:

<!-- one <td> per person, the avatar comes from github.com/<user>.png -->
<table>
  <tr>
    <td align="center"><a href="https://github.com/lukmay"><img src="https://github.com/lukmay.png?size=100" width="80" alt="lukmay"><br><sub>lukmay</sub></a></td>
    <td align="center"><a href="https://github.com/phoenixray2000"><img src="https://github.com/phoenixray2000.png?size=100" width="80" alt="phoenixray2000"><br><sub>phoenixray2000</sub></a></td>
    <td align="center"><a href="https://github.com/Metaphizik"><img src="https://github.com/Metaphizik.png?size=100" width="80" alt="Metaphizik"><br><sub>Metaphizik</sub></a></td>
    <td align="center"><a href="https://github.com/jadmthw"><img src="https://github.com/jadmthw.png?size=100" width="80" alt="jadmthw"><br><sub>jadmthw</sub></a></td>
  </tr>
</table>

Bug reports and feature ideas:

<table>
  <tr>
    <td align="center"><a href="https://github.com/laboratoriobhost"><img src="https://github.com/laboratoriobhost.png?size=100" width="50" alt="laboratoriobhost"><br><sub>laboratoriobhost</sub></a></td>
    <td align="center"><a href="https://github.com/ant1j"><img src="https://github.com/ant1j.png?size=100" width="50" alt="ant1j"><br><sub>ant1j</sub></a></td>
    <td align="center"><a href="https://github.com/ColaIan"><img src="https://github.com/ColaIan.png?size=100" width="50" alt="ColaIan"><br><sub>ColaIan</sub></a></td>
    <td align="center"><a href="https://github.com/ParanormalBanana"><img src="https://github.com/ParanormalBanana.png?size=100" width="50" alt="ParanormalBanana"><br><sub>ParanormalBanana</sub></a></td>
    <td align="center"><a href="https://github.com/mreekie"><img src="https://github.com/mreekie.png?size=100" width="50" alt="mreekie"><br><sub>mreekie</sub></a></td>
    <td align="center"><a href="https://github.com/rplaughl"><img src="https://github.com/rplaughl.png?size=100" width="50" alt="rplaughl"><br><sub>rplaughl</sub></a></td>
    <td align="center"><a href="https://github.com/tragen2022"><img src="https://github.com/tragen2022.png?size=100" width="50" alt="tragen2022"><br><sub>tragen2022</sub></a></td>
  </tr>
</table>

## License

[MIT](LICENSE)
