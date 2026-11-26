# Quick Audio Recorder

**Quick Audio Recorder** is a minimalist, yet powerful tool for Windows to quickly record audio from your microphone, system audio (loopback), or both simultaneously.  
It sits quietly in your system tray and is always ready with a single click or global hotkey.

<img width="393" height="156" alt="image" src="https://github.com/user-attachments/assets/7e3bfcaf-6f58-4404-b85a-4ba0b6fea085" />

## Contributing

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

## Features

### My favourite use case 💖

Quickly recording audio and pasting it anywhere, e.g. into Anki cards.  
*(Files can be set to auto-delete, so nothing stays on disk, the clip just lands in your clipboard.)*

https://github.com/user-attachments/assets/14238816-c1ee-4914-9211-5f0007bfe999



### Settings Showcase

<img width="575" height="724" alt="image" src="https://github.com/user-attachments/assets/b35131bc-1ff8-41e1-87b5-1e472f9da981" />


-   **Modes:**
    -   🎤 **Microphone:** Record your voice.
    -   🔊 **System Audio:** Record what you hear (Loopback).
    -   🎙️+🔊 **Both:** Record both tracks simultaneously (mixed).
-   **Output:** MP3, WAV or FLAC, optionally saved as mono for smaller voice clips (MP3 at 64 kbps mono instead of 192 kbps stereo, about a third of the size; WAV and FLAC half the size).
-   **Post-Processing:**
    -   **Auto-Normalize:** Automatically adjusts volume to optimal levels after recording. In "Both" mode, mic and system audio are leveled separately first, so a quiet voice is not buried under loud system audio.
    -   **Clipboard Integration:** Automatically copies the file (or file path) to your clipboard.
    -   **Clean Workflow:** Option to move the file to a temp folder and copy it, keeping your desktop clean.
-   **Control:**
    -   **Global Hotkeys:** Start/Stop recording from anywhere (e.g., `Ctrl+Alt+R`).
    -   **Tray Icon:** Left-click to toggle recording immediately.
    -   **Pause / Resume:** From the tray menu or a hotkey. The paused stretch is left out of the file, and in "Both" mode mic and system audio pause together.
    -   **Visual Feedback:** Tray icon shows a dark red ring until the devices actually deliver audio (a speakerphone can take a second to wake up), then turns red while recording (hover it to see how long), yellow with two bars while paused, and orange while saving, filling up as the file gets written.
    -   **Start at login:** "Start with Windows" in the settings adds the app to Task Manager's startup apps (no admin rights needed); on Linux it adds an entry to `~/.config/autostart`. The checkbox always shows the real state, also if you turn it off from Task Manager or your desktop settings.
    -   **Auto-Stop:** Optionally stop and save after a set number of minutes of recording (pauses don't count).
-   **Devices:**
    -   **Automatic microphone** (the default): a USB or Bluetooth mic (headset, speakerphone, USB mic) is used as soon as it is plugged in, even when Windows keeps the laptop mic as its default. With several plugged in, the one of the device you are listening on wins.
    -   **Windows default** microphone and output, looked up when you start recording, so a headset plugged in after the app started is used right away.
    -   **System audio from the same device as the microphone:** headset with headset, speakerphone with speakerphone, whatever the Windows default output is.
    -   **Microphone from the same device as the system audio:** when a Bluetooth headset connects, Windows makes it the default output but often leaves the laptop mic as the default input; this picks the headset's own mic. With the system audio on "Windows default output", mic and system audio both follow the headset you plug in.
    -   Switch microphone and system audio source straight from the tray menu. The lists are read again every time the menu opens.
    -   **Silence check:** if a source stays completely silent for its first 30 seconds (muted mic, wrong output), the tray warns you while you can still fix it.
-   **Unplug Safety:** If a device is lost mid-recording (unplugged mic, headset out of range), the recording stops and everything captured up to that point is saved. The tray shows which device was lost.

## Installation

1.  Go to the [Releases](https://github.com/lukmay/QuickAudioRecorder/releases) page.
2.  Download `QuickAudioRecorder.exe`, or `QuickAudioRecorder-arm64.exe` on a Windows ARM device (e.g. a Snapdragon laptop).
3.  Run it! (No installation required).

**Linux** (experimental, see [below](#linux-experimental)): download `QuickAudioRecorder-linux-x86_64`, then
```bash
chmod +x QuickAudioRecorder-linux-x86_64
./QuickAudioRecorder-linux-x86_64
```
It runs on Ubuntu 22.04 or newer and on distributions of the same age (Debian 12, recent Fedora and Mint). It uses the desktop's own graphics and sound libraries (`libEGL`, `libpulse`), which every desktop install has.

The exe is built by [GitHub Actions](.github/workflows/release.yml) straight from the tagged source, and each release has a `.sha256` file to check the download against. Some antivirus scanners flag PyInstaller apps in general. If you would rather not trust a binary, [build it yourself](#build-from-source).

## Usage

1.  **Right-click** the tray icon to open **Settings**.
2.  Select your **Microphone**, where **System audio** comes from and the **Output Folder** (default: `Documents\QuickAudioRecorder`).
3.  Set your **Hotkeys** (optional).
4.  **Left-click** the tray icon or use a hotkey to start recording.
5.  Click again to stop. The file is saved and ready to use!

Settings are stored in `%APPDATA%\QuickAudioRecorder\settings.json`. A `settings.json` from an older version, next to where the app was started, is picked up once and moved there. Changes in the Settings window apply only after **Save Settings**. Choosing **Exit** while recording saves the recording first, then quits.

## Development

### Requirements
-   Python 3.12+
-   `pip install PyQt6 soundcard sounddevice soundfile numpy lameenc keyboard`

### Tests
```bash
pip install pytest
python -m pytest
```
The tests use fake audio devices, so they run anywhere. If [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) is installed, `tests/test_cable.py` also records a real tone through the cable without touching your default speakers or microphone.

### Linux (experimental)
Recording, pause, mixing and the tray icon work with PulseAudio or PipeWire, and the tests pass on Linux. Known limits:
-   **Global hotkeys** use the `keyboard` library, which needs root on Linux and does not work on Wayland at all.
-   The **tray icon** needs a desktop with a system tray: KDE, Xfce and Cinnamon have one, GNOME needs the AppIndicator extension.
-   Copying the file to the clipboard falls back to Qt, so the file stays in the clipboard only while the app runs.
-   Settings are kept in `~/.config/QuickAudioRecorder`.

### Build from Source
To create the standalone executable:
```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --noupx --name QuickAudioRecorder main.py
```
On Linux build on the oldest distribution you want to support (the release workflow uses Ubuntu 22.04), with a Python that has its shared library (`libpython3.x.so`): PyInstaller needs it.

## License

[MIT](LICENSE)
