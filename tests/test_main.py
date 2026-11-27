"""Single instance and where settings are kept, on every platform."""

import os
import uuid

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

import gui
import main


def test_second_copy_is_refused():
    app = QApplication.instance() or QApplication([])
    name = f"QAR-test-{uuid.uuid4().hex[:8]}"
    first = main.claim_single_instance(name)
    assert first is not None
    assert main.claim_single_instance(name) is None
    first.close()
    # once the first copy is gone a new one may start
    again = main.claim_single_instance(name)
    assert again is not None
    again.close()


def test_instance_name_is_per_user_and_safe():
    name = main.instance_name()
    assert name.startswith("QuickAudioRecorder-")
    assert "/" not in name and "\\" not in name and " " not in name


def test_config_dir_per_platform(monkeypatch, tmp_path):
    monkeypatch.setattr(gui.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert gui.config_dir() == os.path.join(str(tmp_path / "Roaming"), "QuickAudioRecorder")

    monkeypatch.setattr(gui.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert gui.config_dir() == os.path.join(str(tmp_path / "xdg"), "QuickAudioRecorder")
    monkeypatch.delenv("XDG_CONFIG_HOME")
    assert gui.config_dir() == os.path.join(os.path.expanduser("~"), ".config", "QuickAudioRecorder")


def test_sound_problem_without_server_on_linux():
    msg = main.sound_problem_message(AssertionError(), platform="linux")
    assert "No sound server" in msg
    assert "sudo apt install pipewire-pulse" in msg


def test_sound_problem_without_libpulse_on_linux():
    err = OSError("cannot load library 'libpulse.so.0': no such file")
    msg = main.sound_problem_message(err, platform="linux")
    assert "libpulse" in msg and "not installed" in msg


def test_sound_problem_elsewhere_has_no_linux_advice():
    msg = main.sound_problem_message(RuntimeError("boom"), platform="win32")
    assert "sudo" not in msg and "boom" in msg
