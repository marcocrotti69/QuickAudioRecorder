import os
import time
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

import gui


@pytest.fixture
def tray(fake_sc, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # a legacy settings.json would be looked for here
    monkeypatch.setattr(gui, "CONFIG_FILE", str(tmp_path / "appdata" / "settings.json"))
    monkeypatch.setattr(gui, "sc", fake_sc)
    monkeypatch.setattr(gui.keyboard, "add_hotkey", lambda *a, **k: None)
    # never touch the real registry / ~/.config/autostart from the GUI tests
    state = {"on": False}
    monkeypatch.setattr(gui, "autostart", types.SimpleNamespace(
        supported=lambda: True,
        is_enabled=lambda: state["on"],
        set_enabled=lambda on: state.update(on=on),
        refresh=lambda: None,
        state=state,
    ))
    app = QApplication.instance() or QApplication([])
    t = gui.TrayApplication(app)
    monkeypatch.setattr(t, "quit_app", lambda: setattr(t, "quit_called", True))
    t.settings_window.lbl_folder.setText(str(tmp_path / "out"))
    t.settings_window.combo_fmt.setCurrentText("WAV")
    t.settings_window.apply_settings()
    yield t
    if t.recorder:
        t.recorder.stop()
        t.recorder.join(10)


def wait_for(cond, timeout=15):
    app = QApplication.instance()
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def start_and_wait_for_audio(tray, mode="mic"):
    """The clock starts when the devices deliver audio, not when record is pressed."""
    tray.start_recording(mode)
    assert wait_for(lambda: tray.audio_flowing)


def test_record_and_stop_from_tray(tray, tmp_path):
    tray.start_recording("mic")
    assert tray.action_stop.isEnabled()
    time.sleep(0.3)
    tray.stop_recording()
    assert wait_for(lambda: tray.recorder is None)
    assert not tray.action_stop.isEnabled()
    assert len(os.listdir(tmp_path / "out")) == 1


def test_stop_twice_is_harmless(tray):
    tray.start_recording("mic")
    time.sleep(0.2)
    tray.stop_recording()
    tray.stop_recording()
    assert wait_for(lambda: tray.recorder is None)


def test_hotkey_from_other_thread_toggles_recording(tray):
    import threading
    # keyboard fires hotkeys on its own thread
    threading.Thread(target=lambda: tray.signals.hotkey.emit("mic")).start()
    assert wait_for(lambda: tray.recorder is not None and tray.recorder.is_alive())
    time.sleep(0.2)
    threading.Thread(target=lambda: tray.signals.hotkey.emit("mic")).start()
    assert wait_for(lambda: tray.recorder is None)


def test_hotkey_field_captures_alt_shift_letter(tray):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    edit = tray.settings_window.hk_mic
    tray.settings_window.show()
    edit.setFocus()
    QTest.keyClick(edit, Qt.Key.Key_R, Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier)
    assert edit.text() == "shift+alt+r"


def test_notifications_can_be_turned_off_but_errors_still_show(tray, monkeypatch):
    shown = []
    monkeypatch.setattr(tray.tray_icon, "showMessage", lambda title, *a: shown.append(title))
    tray.settings_window.chk_notifications.setChecked(False)
    tray.settings_window.apply_settings()
    tray.start_recording("mic")
    time.sleep(0.2)
    tray.stop_recording()
    assert wait_for(lambda: tray.recorder is None)
    tray.on_recording_finished("", "boom")
    assert shown == ["Error"]


def test_tooltip_shows_elapsed_time(tray):
    start_and_wait_for_audio(tray)
    tray.rec_started -= 75
    tray.on_recording_tick()
    assert tray.tray_icon.toolTip() == "Recording (mic) 01:15"


def test_auto_stop(tray):
    tray.settings_window.spin_auto_stop.setValue(1)
    tray.settings_window.apply_settings()
    start_and_wait_for_audio(tray)
    time.sleep(0.2)
    tray.rec_started -= 59
    tray.on_recording_tick()
    assert tray.recorder.is_alive()
    tray.rec_started -= 1
    tray.on_recording_tick()
    assert wait_for(lambda: tray.recorder is None)


def test_tray_shows_saving_progress(tray):
    tray.start_recording("mic")
    time.sleep(0.2)
    tray.stop_recording()
    QApplication.instance().processEvents()
    assert tray.tray_icon.toolTip().startswith("Saving recording...")
    assert wait_for(lambda: tray.recorder is None)
    assert tray.tray_icon.toolTip() == "Simple Audio Recorder (Idle)"
    assert tray.action_stop.text() == "Stop Recording"


def test_saving_progress_updates_tooltip_and_menu(tray):
    tray.on_save_progress(0.42)
    assert tray.tray_icon.toolTip() == "Saving recording... 42%"
    assert tray.action_stop.text() == "Saving... 42%"


# --- settings ---------------------------------------------------------------

def test_settings_are_saved_in_the_config_file_not_the_working_folder(tray, tmp_path):
    import json
    with open(gui.CONFIG_FILE) as f:
        assert json.load(f)["format"] == "WAV"
    assert not (tmp_path / "settings.json").exists()


def test_legacy_settings_are_read_and_moved(tray, tmp_path):
    import json
    (tmp_path / "settings.json").write_text(json.dumps({"format": "FLAC", "hk_pause": "ctrl+alt+p"}))
    os.remove(gui.CONFIG_FILE)
    window = gui.SettingsWindow()
    assert window.saved["format"] == "FLAC"
    assert window.saved["hk_pause"] == "ctrl+alt+p"
    with open(gui.CONFIG_FILE) as f:
        assert json.load(f)["format"] == "FLAC"


def test_unsaved_edits_are_not_used(tray):
    tray.settings_window.combo_fmt.setCurrentText("MP3")
    assert tray.settings["format"] == "WAV"
    tray.open_settings()  # reopening shows what is really in use
    assert tray.settings_window.combo_fmt.currentText() == "WAV"


# --- exit -------------------------------------------------------------------

def test_exit_while_recording_saves_first(tray, tmp_path):
    tray.start_recording("mic")
    time.sleep(0.3)
    tray.exit_app()
    assert not getattr(tray, "quit_called", False), "quit before the file was written"
    assert wait_for(lambda: getattr(tray, "quit_called", False))
    assert len(os.listdir(tmp_path / "out")) == 1


def test_exit_when_idle_quits_at_once(tray):
    tray.exit_app()
    assert tray.quit_called


# --- pause and resume -------------------------------------------------------

def test_pause_and_resume_from_menu(tray):
    start_and_wait_for_audio(tray)
    assert tray.action_pause.isEnabled()
    tray.toggle_pause()
    assert tray.recorder.paused
    assert tray.action_pause.text() == "Resume Recording"
    assert tray.tray_icon.toolTip().startswith("Paused (mic)")
    tray.toggle_pause()
    assert not tray.recorder.paused
    assert tray.action_pause.text() == "Pause Recording"
    assert tray.tray_icon.toolTip().startswith("Recording (mic)")


def test_paused_time_is_not_counted(tray):
    start_and_wait_for_audio(tray)
    tray.rec_started -= 30
    tray.toggle_pause()
    tray.rec_started -= 600  # ten minutes in pause
    tray.on_recording_tick()
    assert tray.tray_icon.toolTip() == "Paused (mic) 00:30"
    tray.toggle_pause()
    tray.rec_started -= 15
    tray.on_recording_tick()
    assert tray.tray_icon.toolTip() == "Recording (mic) 00:45"


def test_pause_does_not_use_up_auto_stop(tray):
    tray.settings_window.spin_auto_stop.setValue(1)
    tray.settings_window.apply_settings()
    start_and_wait_for_audio(tray)
    tray.rec_started -= 50
    tray.toggle_pause()
    tray.rec_started -= 600
    tray.on_recording_tick()
    assert tray.recorder.is_alive() and not tray.recorder.stop_event.is_set()
    tray.toggle_pause()
    tray.rec_started -= 10
    tray.on_recording_tick()
    assert wait_for(lambda: tray.recorder is None)


def test_pause_hotkey_from_other_thread(tray):
    import threading
    tray.start_recording("mic")
    threading.Thread(target=lambda: tray.signals.hotkey.emit("pause")).start()
    assert wait_for(lambda: tray.recorder.paused)
    threading.Thread(target=lambda: tray.signals.hotkey.emit("pause")).start()
    assert wait_for(lambda: not tray.recorder.paused)


def test_stop_while_paused_saves(tray, tmp_path):
    tray.start_recording("mic")
    time.sleep(0.3)
    tray.toggle_pause()
    tray.stop_recording()
    assert not tray.action_pause.isEnabled()
    assert wait_for(lambda: tray.recorder is None)
    assert tray.action_pause.text() == "Pause Recording"
    assert len(os.listdir(tmp_path / "out")) == 1


def test_new_install_defaults(tray, tmp_path):
    os.remove(gui.CONFIG_FILE)
    window = gui.SettingsWindow()
    # follow whatever headset or speakerphone is plugged in
    assert window.saved["device_id"] == "auto"
    assert window.saved["loopback_id"] == "match"
    assert window.saved["output_folder"] == gui.default_output_folder()
    assert window.saved["output_folder"].endswith("QuickAudioRecorder")
    assert os.getcwd() not in window.saved["output_folder"]


def menu_items(menu):
    return [(a.text(), a.isChecked()) for a in menu.actions()]


def test_tray_menu_lists_and_chooses_devices(tray):
    import json
    tray.refresh_device_menus()
    mic_items = menu_items(tray.menu_mic)
    assert mic_items[0] == ("Automatic (headset, USB or Bluetooth mic if connected)", True)
    assert mic_items[1] == ("Windows default (Fake Mic)", False)
    assert mic_items[2] == ("Same device as the system audio", False)
    assert ("Fake Mic", False) in mic_items
    loop_labels = [t for t, _ in menu_items(tray.menu_loop)]
    assert loop_labels[:2] == ["Windows default output (Fake Speakers)", "Same device as the microphone"]

    assert tray.settings["loopback_id"] == "match"  # new install
    next(a for a in tray.menu_loop.actions() if a.text().startswith("Windows default output")).trigger()
    assert tray.settings["loopback_id"] == "default"
    with open(gui.CONFIG_FILE) as f:
        assert json.load(f)["loopback_id"] == "default"
    assert tray.settings_window.combo_loop.currentData() == "default"

    tray.start_recording("mic")
    assert tray.recorder.loopback_id == "default"


def test_device_plugged_in_later_shows_up(tray, fake_sc):
    from conftest import FakeDevice
    fake_sc.mics.append(FakeDevice("Microfono (Jabra SPEAK 510)"))
    tray.refresh_device_menus()  # what opening the menu does
    assert "Microfono (Jabra SPEAK 510)" in [t for t, _ in menu_items(tray.menu_mic)]
    tray.open_settings()
    combo = tray.settings_window.combo_mic
    assert "Microfono (Jabra SPEAK 510)" in [combo.itemText(i) for i in range(combo.count())]


def test_unplugged_saved_device_is_kept(tray):
    tray.choose_device("device_id", "Jabra id")
    tray.refresh_device_menus()
    assert (gui.NOT_CONNECTED, True) in menu_items(tray.menu_mic)
    tray.open_settings()
    assert tray.settings_window.combo_mic.currentData() == "Jabra id"
    assert tray.settings_window.get_settings()["device_id"] == "Jabra id"


def test_warning_shown_even_with_notifications_off(tray, monkeypatch):
    shown = []
    monkeypatch.setattr(tray.tray_icon, "showMessage", lambda title, *a: shown.append(title))
    tray.settings_window.chk_notifications.setChecked(False)
    tray.settings_window.apply_settings()
    tray.signals.recording_warning.emit("No sound from 'Fake Mic'")
    QApplication.instance().processEvents()
    assert shown == ["Check the recording"]


def save_button_visible(window):
    from PyQt6.QtCore import QPoint
    top = window.btn_save.mapTo(window, QPoint(0, 0)).y()
    return window.btn_save.isVisible() and 0 <= top and top + window.btn_save.height() <= window.height()


@pytest.mark.parametrize("width, height", [(1366, 420), (800, 360), (1920, 1040)])
def test_settings_fit_the_screen(tray, width, height):
    """A laptop with a short screen (or big scaling) and a large monitor."""
    from PyQt6.QtCore import QRect
    window = tray.settings_window
    tray.open_settings()
    avail = QRect(0, 0, width, height)
    window.fit_to_screen(avail)
    QApplication.instance().processEvents()
    frame = 40  # title bar the window leaves room for
    assert window.height() + frame <= height
    assert window.width() <= width
    assert avail.contains(window.geometry())
    assert save_button_visible(window)
    content = window.form.sizeHint().height() + window.button_bar.sizeHint().height()
    if content + frame > height:
        assert window.scroll.verticalScrollBar().maximum() > 0  # the rest scrolls
    else:
        assert window.scroll.verticalScrollBar().maximum() == 0  # all visible, no scrolling


def test_save_stays_visible_when_the_window_is_shrunk(tray):
    window = tray.settings_window
    tray.open_settings()
    window.resize(window.minimumWidth(), window.minimumHeight())
    QApplication.instance().processEvents()
    assert save_button_visible(window)


def test_post_processing_title_shows_the_ampersand(tray):
    from PyQt6.QtWidgets import QGroupBox
    titles = [g.title() for g in tray.settings_window.findChildren(QGroupBox)]
    assert "Post-Processing && Clipboard" in titles  # rendered as "Post-Processing & Clipboard"


def test_waits_for_the_device_before_turning_red(tray, fake_sc):
    fake_sc.mic.start_delay = 1.0  # a speakerphone waking up
    tray.start_recording("mic")
    QApplication.instance().processEvents()
    assert tray.tray_icon.icon().cacheKey() == tray.icon_waiting.cacheKey()
    assert tray.tray_icon.toolTip() == "Starting (mic)... waiting for the device"
    assert tray.elapsed_seconds() == 0
    assert wait_for(lambda: tray.audio_flowing)
    assert tray.tray_icon.icon().cacheKey() == tray.icon_rec.cacheKey()
    tray.on_recording_tick()
    assert tray.tray_icon.toolTip() == "Recording (mic) 00:00"  # the clock starts with the audio


def test_pause_while_waiting_for_the_device(tray, fake_sc):
    fake_sc.mic.start_delay = 1.0
    tray.start_recording("mic")
    tray.toggle_pause()
    assert tray.tray_icon.icon().cacheKey() == tray.icon_paused.cacheKey()
    assert wait_for(lambda: tray.audio_flowing)
    # audio arrived while paused: stays paused, clock at zero
    assert tray.tray_icon.icon().cacheKey() == tray.icon_paused.cacheKey()
    assert tray.elapsed_seconds() == 0
    tray.toggle_pause()
    assert tray.tray_icon.icon().cacheKey() == tray.icon_rec.cacheKey()


def test_autostart_checkbox_follows_the_system(tray):
    window = tray.settings_window
    assert not window.chk_autostart.isChecked()
    window.chk_autostart.setChecked(True)
    window.apply_autostart()
    assert gui.autostart.state["on"]
    # turned off outside the app (Task Manager): reopening shows the real state
    gui.autostart.state["on"] = False
    tray.open_settings()
    assert not window.chk_autostart.isChecked()
    assert "autostart" not in window.get_settings(), "kept by the system, not in settings.json"


def test_pause_ignored_while_saving(tray):
    tray.start_recording("mic")
    time.sleep(0.2)
    rec = tray.recorder
    tray.stop_recording()
    tray.toggle_pause()
    assert not rec.paused
    assert wait_for(lambda: tray.recorder is None)
