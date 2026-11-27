import getpass
import re
import sys
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

LINUX_SOUND_HELP = (
    "Install it and log out and back in:\n"
    "  Ubuntu, Debian, Mint:  sudo apt install pipewire-pulse libpulse0\n"
    "  Fedora:  sudo dnf install pipewire-pulseaudio pulseaudio-libs\n"
    "  Arch:  sudo pacman -S pipewire-pulse libpulse")

def sound_problem_message(error, platform=None):
    """What to tell the user when the audio library can't load. On Linux
    soundcard needs libpulse and a running PulseAudio (or PipeWire) server."""
    platform = platform or sys.platform
    if not platform.startswith("linux"):
        return f"Quick Audio Recorder can't use the audio system:\n{error!r}"
    if "libpulse" in str(error):
        what = "The PulseAudio client library (libpulse) is not installed."
    else:
        what = ("No sound server is running: Quick Audio Recorder needs "
                "PulseAudio, or PipeWire with its PulseAudio support (pipewire-pulse).")
    return f"{what}\n\n{LINUX_SOUND_HELP}\n\nError: {error!r}"

def instance_name():
    """One name per user: a named pipe on Windows, a local socket on Linux/macOS."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "QuickAudioRecorder-" + re.sub(r"[^A-Za-z0-9_.-]", "_", user)

def claim_single_instance(name=None):
    """Returns the server that marks this copy as running, or None if
    another copy already runs: two copies would both grab the hotkeys."""
    name = name or instance_name()
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(500):
        probe.disconnectFromServer()
        return None
    # nobody answered: a socket file left by a crashed copy (Linux) is stale
    QLocalServer.removeServer(name)
    server = QLocalServer()
    if not server.listen(name):
        # can't tell, better run than refuse to start
        print(f"Single instance check unavailable: {server.errorString()}")
    return server

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    instance = claim_single_instance()
    if instance is None:
        QMessageBox.information(None, "Quick Audio Recorder",
                                "Quick Audio Recorder is already running, look for it in the system tray.")
        return

    try:
        # soundcard connects to the sound server on import, so a missing one
        # shows up here, after Qt is up and can tell the user what to install
        import soundcard  # noqa: F401
    except Exception as e:
        message = sound_problem_message(e)
        print(message, file=sys.stderr)
        QMessageBox.critical(None, "Quick Audio Recorder", message)
        sys.exit(1)
    from gui import TrayApplication

    tray = TrayApplication(app)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
