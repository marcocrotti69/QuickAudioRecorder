"""Start at login: registry Run key on Windows, XDG autostart entry on Linux."""

import os
import subprocess
import sys
import uuid

import pytest

import autostart


def test_launch_command_of_the_exe(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", os.path.join("C:\\", "Tools", "Quick Audio", "QuickAudioRecorder.exe"))
    assert autostart.launch_command() == [os.path.abspath(sys.executable)]


def test_launch_command_from_source():
    cmd = autostart.launch_command()
    assert cmd[-1].endswith("main.py") and os.path.exists(cmd[-1])


# --- Linux ------------------------------------------------------------------

@pytest.fixture
def linux(monkeypatch, tmp_path):
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(autostart, "launch_command",
                        lambda: ["/opt/Quick Audio/QuickAudioRecorder"])
    return tmp_path / "config" / "autostart" / "QuickAudioRecorder.desktop"


def test_linux_enable_and_disable(linux):
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    text = linux.read_text()
    assert "[Desktop Entry]" in text and "Type=Application" in text
    assert 'Exec="/opt/Quick Audio/QuickAudioRecorder"' in text  # space in the path is quoted
    autostart.set_enabled(False)
    assert not linux.exists()
    assert not autostart.is_enabled()


def test_linux_turned_off_in_desktop_settings(linux):
    autostart.set_enabled(True)
    linux.write_text(linux.read_text() + "Hidden=true\n")
    assert not autostart.is_enabled()
    autostart.set_enabled(True)  # turning it on again rewrites the entry
    assert autostart.is_enabled()


def test_desktop_exec_quoting():
    assert autostart._desktop_quote("/usr/bin/python3") == "/usr/bin/python3"
    assert autostart._desktop_quote('/a b/$x"y') == '"/a b/\\$x\\"y"'


def test_unsupported_platform(monkeypatch):
    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    assert not autostart.supported()
    assert not autostart.is_enabled()
    with pytest.raises(NotImplementedError):
        autostart.set_enabled(True)


# --- Windows ----------------------------------------------------------------

@pytest.fixture
def win_keys(monkeypatch):
    """A throwaway key under HKCU instead of the real Run key."""
    if sys.platform != "win32":
        pytest.skip("Windows registry")
    import winreg
    base = rf"Software\QuickAudioRecorderTest-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(autostart, "RUN_KEY", base + r"\Run")
    monkeypatch.setattr(autostart, "APPROVED_KEY", base + r"\StartupApproved\Run")
    yield winreg
    for sub in (r"\StartupApproved\Run", r"\StartupApproved", r"\Run", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base + sub)
        except FileNotFoundError:
            pass


def test_windows_enable_and_disable(win_keys):
    winreg = win_keys
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY) as key:
        value, _ = winreg.QueryValueEx(key, "QuickAudioRecorder")
    assert value == subprocess.list2cmdline(autostart.launch_command())
    autostart.set_enabled(False)
    assert not autostart.is_enabled()


def test_windows_turned_off_in_task_manager(win_keys):
    winreg = win_keys
    autostart.set_enabled(True)
    # what Task Manager writes when you disable a startup app
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, autostart.APPROVED_KEY) as key:
        winreg.SetValueEx(key, "QuickAudioRecorder", 0, winreg.REG_BINARY, bytes([3] + [0] * 11))
    assert not autostart.is_enabled()
    autostart.set_enabled(True)  # turning it on in the app wins again
    assert autostart.is_enabled()
