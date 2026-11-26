import getpass
import re
import sys
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from gui import TrayApplication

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

    tray = TrayApplication(app)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
