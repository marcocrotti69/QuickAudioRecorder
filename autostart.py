"""Start the app when the user logs in.

Windows: a value in HKCU\\...\\CurrentVersion\\Run, the list shown in Task Manager
> Startup apps (no admin rights needed). Turning it off there sets a flag in
StartupApproved\\Run, which is read too, so the setting shows the real state.

Linux: an XDG autostart entry, ~/.config/autostart/QuickAudioRecorder.desktop,
honoured by GNOME, KDE, Xfce, Cinnamon and the others.

The system is the only place the state is kept, never settings.json, so the
checkbox can't disagree with what will actually happen at the next login.
"""

import os
import subprocess
import sys

APP_NAME = "QuickAudioRecorder"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def supported():
    return sys.platform == "win32" or sys.platform.startswith("linux")


def launch_command():
    """The argv that starts this app the way it is running now."""
    if getattr(sys, "frozen", False):  # the PyInstaller exe
        return [os.path.abspath(sys.executable)]
    python = sys.executable
    if sys.platform == "win32":
        # pythonw has no console window
        windowed = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.exists(windowed):
            python = windowed
    main_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    return [python, main_py]


# --- Windows ----------------------------------------------------------------

def _win_is_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
    except FileNotFoundError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as key:
            flags, _ = winreg.QueryValueEx(key, APP_NAME)
        # first byte: even = enabled (2), odd = turned off in Task Manager (3)
        return not (flags and flags[0] & 1)
    except FileNotFoundError:
        return True


def _win_delete(key_path):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
    except FileNotFoundError:
        pass


def _win_set_enabled(on):
    import winreg
    # a "turned off in Task Manager" flag would keep it off, drop it either way
    _win_delete(APPROVED_KEY)
    if on:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ,
                              subprocess.list2cmdline(launch_command()))
    else:
        _win_delete(RUN_KEY)


# --- Linux ------------------------------------------------------------------

def desktop_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart", APP_NAME + ".desktop")


def _desktop_quote(arg):
    """Quoting of the Exec key, Desktop Entry spec."""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    for c in '\\"`$':
        arg = arg.replace(c, "\\" + c)
    return f'"{arg}"'


def desktop_entry():
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Quick Audio Recorder\n"
        "Comment=Audio recorder in the system tray\n"
        f"Exec={' '.join(_desktop_quote(a) for a in launch_command())}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def _linux_is_enabled():
    path = desktop_file()
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    # desktops write these when the user turns it off in their own settings
    return "Hidden=true" not in text and "X-GNOME-Autostart-enabled=false" not in text


def _linux_set_enabled(on):
    path = desktop_file()
    if on:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(desktop_entry())
    elif os.path.exists(path):
        os.remove(path)


# --- public -----------------------------------------------------------------

def is_enabled():
    if sys.platform == "win32":
        return _win_is_enabled()
    if sys.platform.startswith("linux"):
        return _linux_is_enabled()
    return False


def set_enabled(on):
    if sys.platform == "win32":
        _win_set_enabled(on)
    elif sys.platform.startswith("linux"):
        _linux_set_enabled(on)
    else:
        raise NotImplementedError(f"Start at login is not supported on {sys.platform}")


def refresh():
    """The exe was moved or updated since autostart was turned on: point the
    entry at this copy. Only for the exe, a run from source must not take it over."""
    if getattr(sys, "frozen", False) and is_enabled():
        set_enabled(True)
