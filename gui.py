import sys
import os
import json
import shutil
import tempfile
import time
from PyQt6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QMainWindow, 
                             QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, 
                             QPushButton, QFileDialog, QMessageBox, QGroupBox, 
                             QLineEdit, QFormLayout, QCheckBox, QSpinBox)
from PyQt6.QtWidgets import QScrollArea, QFrame, QStyle
from PyQt6.QtGui import (QIcon, QAction, QActionGroup, QColor, QPixmap, QPainter, QBrush, QPen, QKeySequence,
                         QGuiApplication, QCursor)
from PyQt6.QtCore import pyqtSignal, QObject, Qt, QUrl, QMimeData, QDir, QEvent, QTimer, QStandardPaths
import soundcard as sc
import keyboard
from audio_recorder import AudioRecorder, get_devices, get_outputs, default_device_names, DEFAULT, MATCH, AUTO
from clipboard_utils import copy_file_to_clipboard
import autostart

def config_dir():
    """Settings live in the user's profile, so they don't depend on the folder
    the app happens to be started from (a shortcut with another "Start in").
    Windows: %APPDATA%\\QuickAudioRecorder. Linux: $XDG_CONFIG_HOME (~/.config)/QuickAudioRecorder.
    macOS: ~/Library/Application Support/QuickAudioRecorder."""
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        base = os.environ["APPDATA"]
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "QuickAudioRecorder")

CONFIG_DIR = config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "settings.json")
# where older versions kept them, read once and moved to CONFIG_FILE
LEGACY_CONFIG_FILE = "settings.json"

NOT_CONNECTED = "Saved device (not connected)"

def default_output_folder():
    """Documents\\QuickAudioRecorder, not the folder the app was started from."""
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return os.path.normpath(os.path.join(docs or os.path.expanduser("~"), "QuickAudioRecorder"))

def device_choices():
    """(label, value) lists for the microphone and the system audio source,
    read fresh each time so a headset plugged in later shows up."""
    mic_name, out_name = default_device_names()
    mics = [("Automatic (headset, USB or Bluetooth mic if connected)", AUTO),
            (f"Windows default ({mic_name})" if mic_name else "Windows default", DEFAULT),
            ("Same device as the system audio", MATCH)]
    mics += [(m["name"], m["id"]) for m in get_devices(include_loopback=False)]
    outputs = [(f"Windows default output ({out_name})" if out_name else "Windows default output", DEFAULT),
               ("Same device as the microphone", MATCH)]
    outputs += [(o["name"], o["id"]) for o in get_outputs()]
    return mics, outputs

class SignalManager(QObject):
    recording_finished = pyqtSignal(str, str)
    saving = pyqtSignal()
    progress = pyqtSignal(float)
    hotkey = pyqtSignal(str)
    recording_notice = pyqtSignal(str)  # device lost while recording
    recording_warning = pyqtSignal(str)  # e.g. a silent source, recording goes on
    audio_started = pyqtSignal()  # every device delivers audio: safe to start talking

class HotkeyEdit(QLineEdit):
    """
    Custom widget to capture hotkeys by pressing them.
    Maps Qt events to 'keyboard' library compatible strings.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Click to set hotkey...")
        self.setReadOnly(True) 
        self.current_sequence = None

    def mousePressEvent(self, event):
        self.setFocus()
        super().mousePressEvent(event)

    def event(self, event):
        # Alt+<key> arrives as a shortcut first and never reaches keyPressEvent
        # unless we claim it here (#3)
        if event.type() == QEvent.Type.ShortcutOverride and self.hasFocus():
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()
        
        if key == Qt.Key.Key_Backspace or key == Qt.Key.Key_Delete:
            self.clear()
            self.current_sequence = None
            return
            
        if key == Qt.Key.Key_Escape:
            self.clearFocus()
            return

        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return

        parts = []
        if modifiers & Qt.KeyboardModifier.ControlModifier: parts.append("ctrl")
        if modifiers & Qt.KeyboardModifier.ShiftModifier:   parts.append("shift")
        if modifiers & Qt.KeyboardModifier.AltModifier:     parts.append("alt")
        if modifiers & Qt.KeyboardModifier.MetaModifier:    parts.append("windows")

        key_text = ""
        if key >= 0x20 and key <= 0x7E:
            key_text = chr(key).lower()
        else:
            key_map = {
                Qt.Key.Key_F1: "f1", Qt.Key.Key_F2: "f2", Qt.Key.Key_F3: "f3", Qt.Key.Key_F4: "f4",
                Qt.Key.Key_F5: "f5", Qt.Key.Key_F6: "f6", Qt.Key.Key_F7: "f7", Qt.Key.Key_F8: "f8",
                Qt.Key.Key_F9: "f9", Qt.Key.Key_F10: "f10", Qt.Key.Key_F11: "f11", Qt.Key.Key_F12: "f12",
                Qt.Key.Key_Left: "left", Qt.Key.Key_Right: "right", Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down",
                Qt.Key.Key_Space: "space", Qt.Key.Key_Tab: "tab", Qt.Key.Key_Return: "enter", Qt.Key.Key_Enter: "enter",
                Qt.Key.Key_Backspace: "backspace", Qt.Key.Key_Delete: "delete", Qt.Key.Key_Insert: "insert",
                Qt.Key.Key_Home: "home", Qt.Key.Key_End: "end", Qt.Key.Key_PageUp: "pageup", Qt.Key.Key_PageDown: "pagedown",
                Qt.Key.Key_CapsLock: "capslock", Qt.Key.Key_NumLock: "numlock", Qt.Key.Key_ScrollLock: "scrolllock",
                Qt.Key.Key_Print: "print_screen", Qt.Key.Key_Pause: "pause"
            }
            key_text = key_map.get(key)
            if not key_text:
                try: key_text = QKeySequence(key).toString().lower()
                except: pass

        if key_text:
            parts.append(key_text)
            
        final_hotkey = "+".join(parts)
        self.setText(final_hotkey)
        self.current_sequence = final_hotkey
        self.clearFocus()

class SettingsWindow(QMainWindow):
    settings_saved = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings - Simple Audio Recorder")

        self.init_ui()
        self.saved = {}  # what the app uses; edits count only once saved
        self.load_settings()
        self.fit_to_screen()

    def init_ui(self):
        # The settings scroll, Save and Close stay at the bottom: on a laptop
        # at 125-250% scaling the window is taller than the screen otherwise
        # and the Save button ends up under the taskbar.
        self.form = QWidget()
        layout = QVBoxLayout(self.form)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.form)

        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        self.outer_layout = outer
        outer.addWidget(self.scroll, 1)
        self.button_bar = QWidget()
        bar = QHBoxLayout(self.button_bar)
        bar.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        self.btn_save = QPushButton("Save Settings")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self.save_settings)
        bar.addWidget(btn_close)
        bar.addWidget(self.btn_save)
        outer.addWidget(self.button_bar)
        self.setCentralWidget(container)

        # Devices
        group_mic = QGroupBox("Devices")
        layout_mic = QFormLayout()
        self.combo_mic = QComboBox()
        self.combo_loop = QComboBox()
        for combo in (self.combo_mic, self.combo_loop):
            # long names ("Windows default (Cuffia auricolare con microfono (...))")
            # must not make the window wider than a small screen
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(24)
        self.combo_loop.setToolTip("Where the system audio (e.g. the people in a call) is recorded from, "
                                   "in Loopback and Both mode.")
        layout_mic.addRow("Microphone:", self.combo_mic)
        layout_mic.addRow("System audio from:", self.combo_loop)
        btn_refresh = QPushButton("Refresh Devices")
        btn_refresh.clicked.connect(self.refresh_devices)
        layout_mic.addRow("", btn_refresh)
        group_mic.setLayout(layout_mic)
        layout.addWidget(group_mic)

        # Output
        group_out = QGroupBox("Output Configuration")
        layout_out = QFormLayout()
        
        layout_folder_inner = QHBoxLayout()
        # read-only field: a long path scrolls inside it instead of widening the window
        self.lbl_folder = QLineEdit(default_output_folder())
        self.lbl_folder.setReadOnly(True)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self.browse_folder)
        layout_folder_inner.addWidget(self.lbl_folder)
        layout_folder_inner.addWidget(btn_browse)
        
        self.combo_fmt = QComboBox()
        self.combo_fmt.addItems(["MP3", "WAV", "FLAC", "FLAC 16 kHz"])
        self.combo_fmt.setToolTip("FLAC 16 kHz: lossless at the rate speech recognition uses "
                                  "(Whisper and the like), about a third of a normal FLAC. "
                                  "Fine for meetings and transcription, not for music.")
        self.chk_mono = QCheckBox("Save as mono (smaller files, plenty for voice)")
        self.chk_mono.setToolTip("MP3: 64 kbps instead of 192, about a third of the size. "
                                 "WAV and FLAC: half the size. Meeting audio loses nothing: "
                                 "microphones and call audio are mono anyway.")
        
        layout_out.addRow("Folder:", layout_folder_inner)
        layout_out.addRow("Format:", self.combo_fmt)
        layout_out.addRow("", self.chk_mono)
        group_out.setLayout(layout_out)
        layout.addWidget(group_out)

        # Tray Interaction
        group_tray = QGroupBox("Tray Icon Behavior")
        layout_tray = QFormLayout()
        self.combo_left_click = QComboBox()
        self.combo_left_click.addItems(["Last Used", "Microphone", "Loopback", "Both"])
        layout_tray.addRow("Left Click Action:", self.combo_left_click)
        self.spin_auto_stop = QSpinBox()
        self.spin_auto_stop.setRange(0, 24 * 60)
        self.spin_auto_stop.setSuffix(" min")
        self.spin_auto_stop.setSpecialValueText("Off")
        layout_tray.addRow("Stop Automatically After:", self.spin_auto_stop)
        self.chk_notifications = QCheckBox("Show notifications (errors are always shown)")
        self.chk_notifications.setChecked(True)
        layout_tray.addRow(self.chk_notifications)
        label = "Start with Windows" if sys.platform == "win32" else "Start when I log in"
        self.chk_autostart = QCheckBox(label)
        self.chk_autostart.setToolTip("Starts Quick Audio Recorder in the tray when you log in.")
        self.chk_autostart.setVisible(autostart.supported())
        layout_tray.addRow(self.chk_autostart)
        group_tray.setLayout(layout_tray)
        layout.addWidget(group_tray)

        # Post-Processing
        group_post = QGroupBox("Post-Processing && Clipboard")  # && shows one &, a single & is a shortcut marker
        layout_post = QVBoxLayout()
        self.chk_normalize = QCheckBox("Normalize Audio (Apply first)")
        self.chk_clipboard = QCheckBox("Copy File to Clipboard")
        self.chk_delete = QCheckBox("Delete after Copy (Move to Temp)")
        self.chk_delete.setToolTip("Moves the file to the system temp folder before copying, keeping your output folder clean.")
        self.chk_delete.setEnabled(False)
        self.chk_clipboard.toggled.connect(lambda c: self.chk_delete.setEnabled(c))
        
        layout_post.addWidget(self.chk_normalize)
        layout_post.addWidget(self.chk_clipboard)
        layout_post.addWidget(self.chk_delete)
        group_post.setLayout(layout_post)
        layout.addWidget(group_post)

        # Hotkeys
        group_hotkeys = QGroupBox("Global Hotkeys")
        layout_hotkeys = QFormLayout()
        self.hk_mic = HotkeyEdit()
        self.hk_loop = HotkeyEdit()
        self.hk_both = HotkeyEdit()
        self.hk_stop = HotkeyEdit()
        self.hk_pause = HotkeyEdit()
        layout_hotkeys.addRow("Record Mic:", self.hk_mic)
        layout_hotkeys.addRow("Record Loopback:", self.hk_loop)
        layout_hotkeys.addRow("Record Both:", self.hk_both)
        layout_hotkeys.addRow("Stop Recording:", self.hk_stop)
        layout_hotkeys.addRow("Pause / Resume:", self.hk_pause)
        group_hotkeys.setLayout(layout_hotkeys)
        layout.addWidget(group_hotkeys)
        layout.addStretch()

        self.refresh_devices()

    def fit_to_screen(self, avail=None):
        """Sizes the window to its content but never past the screen it opens
        on (the one with the mouse, where the tray menu was), and centres it.
        `avail` overrides the screen's free area (tests)."""
        if avail is None:
            screen = QGuiApplication.screenAt(QCursor.pos()) or self.screen() or QGuiApplication.primaryScreen()
            avail = screen.availableGeometry()
        # title bar and borders, known only once shown; a safe guess before
        frame_h = max(self.frameGeometry().height() - self.height(), 40)
        frame_w = max(self.frameGeometry().width() - self.width(), 16)
        scrollbar = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        form = self.form.sizeHint()
        bar = self.button_bar.sizeHint()

        spacing = max(self.outer_layout.spacing(), 0)  # between the scroll area and the buttons
        width = min(max(form.width() + scrollbar, bar.width()), avail.width() - frame_w)
        height = min(form.height() + spacing + bar.height(), avail.height() - frame_h)
        self.setMinimumSize(min(360, width), min(240, height))
        self.resize(width, height)
        self.move(avail.x() + (avail.width() - width - frame_w) // 2,
                  avail.y() + (avail.height() - height - frame_h) // 2)

    def refresh_devices(self):
        """Re-reads the devices, keeping what is selected."""
        # empty only the first time: the choices for a new install, which follow
        # whatever headset or speakerphone is plugged in
        keep_mic = self.combo_mic.currentData() or AUTO
        keep_loop = self.combo_loop.currentData() or MATCH
        try:
            mics, outputs = device_choices()
        except Exception as e:
            print(f"Error refreshing devices: {e}")
            mics, outputs = [("Windows default", DEFAULT)], [("Windows default output", DEFAULT)]
        for combo, items, keep in ((self.combo_mic, mics, keep_mic), (self.combo_loop, outputs, keep_loop)):
            combo.clear()
            for label, value in items:
                combo.addItem(label, value)
            self.select_data(combo, keep)

    @staticmethod
    def select_data(combo, value):
        idx = combo.findData(value)
        if idx < 0:
            # a saved device that isn't plugged in now: keep it rather than switch silently
            combo.addItem(NOT_CONNECTED, value)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)

    def update_saved(self, key, value):
        """Saves one setting chosen outside this window (the tray menu)."""
        data = dict(self.saved, **{key: value})
        self.write_settings(data)
        self.saved = data
        combo = {"device_id": self.combo_mic, "loopback_id": self.combo_loop}.get(key)
        if combo is not None:
            self.select_data(combo, value)

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder", options=QFileDialog.Option.DontUseNativeDialog)
        if folder:
            self.lbl_folder.setText(folder)

    def load_settings(self):
        path = CONFIG_FILE if os.path.exists(CONFIG_FILE) else LEGACY_CONFIG_FILE
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    self.set_widgets(json.load(f))
            except Exception as e:
                print(f"Error loading settings: {e}")
        self.chk_autostart.setChecked(self.autostart_enabled())
        self.saved = self.get_settings()
        if path == LEGACY_CONFIG_FILE and os.path.exists(path):
            try:
                self.write_settings(self.saved)
            except Exception as e:
                print(f"Error moving settings to {CONFIG_FILE}: {e}")

    def set_widgets(self, data):
        self.lbl_folder.setText(data.get("output_folder") or default_output_folder())
        fmt_idx = self.combo_fmt.findText(data.get("format", "MP3"))
        if fmt_idx >= 0: self.combo_fmt.setCurrentIndex(fmt_idx)

        self.select_data(self.combo_mic, data.get("device_id") or AUTO)
        self.select_data(self.combo_loop, data.get("loopback_id") or DEFAULT)

        mode = data.get("tray_click_mode", "Last Used")
        mode_idx = self.combo_left_click.findText(mode)
        if mode_idx >= 0: self.combo_left_click.setCurrentIndex(mode_idx)
        self.spin_auto_stop.setValue(data.get("auto_stop_min", 0))
        self.chk_notifications.setChecked(data.get("notifications", True))

        self.chk_mono.setChecked(data.get("mono", False))
        self.chk_normalize.setChecked(data.get("normalize", False))
        self.chk_clipboard.setChecked(data.get("clipboard", False))
        self.chk_delete.setChecked(data.get("delete_after", False))
        self.chk_delete.setEnabled(self.chk_clipboard.isChecked())

        self.hk_mic.setText(data.get("hk_mic", ""))
        self.hk_loop.setText(data.get("hk_loop", ""))
        self.hk_both.setText(data.get("hk_both", ""))
        self.hk_stop.setText(data.get("hk_stop", ""))
        self.hk_pause.setText(data.get("hk_pause", ""))
        # not in settings.json: the system says whether it starts at login
        self.chk_autostart.setChecked(self.autostart_enabled())

    @staticmethod
    def autostart_enabled():
        try:
            return autostart.supported() and autostart.is_enabled()
        except Exception as e:
            print(f"Error reading start at login: {e}")
            return False

    def apply_autostart(self):
        """Turns start at login on or off to match the checkbox."""
        wanted = self.chk_autostart.isChecked()
        if autostart.supported() and wanted != self.autostart_enabled():
            autostart.set_enabled(wanted)

    def show_saved(self):
        """Drops edits that were never saved, so the window shows what is in use,
        with the devices plugged in right now."""
        self.refresh_devices()
        self.set_widgets(self.saved)

    @staticmethod
    def write_settings(data):
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)

    def apply_settings(self):
        data = self.get_settings()
        self.write_settings(data)
        self.saved = data
        self.settings_saved.emit()

    def save_settings(self):
        try:
            self.apply_settings()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save settings: {e}")
            return
        try:
            self.apply_autostart()
        except Exception as e:
            self.chk_autostart.setChecked(self.autostart_enabled())
            QMessageBox.critical(self, "Error", f"Settings saved, but start at login could not be changed: {e}")
            return
        QMessageBox.information(self, "Settings", "Settings saved successfully.")

    def get_settings(self):
        return {
            "device_id": self.combo_mic.currentData() or DEFAULT,
            "loopback_id": self.combo_loop.currentData() or DEFAULT,
            "output_folder": self.lbl_folder.text(),
            "format": self.combo_fmt.currentText(),
            "mono": self.chk_mono.isChecked(),
            "tray_click_mode": self.combo_left_click.currentText(),
            "auto_stop_min": self.spin_auto_stop.value(),
            "notifications": self.chk_notifications.isChecked(),
            "normalize": self.chk_normalize.isChecked(),
            "clipboard": self.chk_clipboard.isChecked(),
            "delete_after": self.chk_delete.isChecked(),
            "hk_mic": self.hk_mic.text(),
            "hk_loop": self.hk_loop.text(),
            "hk_both": self.hk_both.text(),
            "hk_stop": self.hk_stop.text(),
            "hk_pause": self.hk_pause.text()
        }

class TrayApplication(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.recorder = None
        self.last_mode = "mic"
        self.quit_after_save = False

        self.signals = SignalManager()
        self.signals.recording_finished.connect(self.on_recording_finished)
        self.signals.saving.connect(self.on_saving)
        self.signals.progress.connect(self.on_save_progress)
        self.save_percent = -1
        self.signals.hotkey.connect(self.on_hotkey)
        self.signals.recording_notice.connect(self.on_recording_notice)
        self.signals.recording_warning.connect(self.on_recording_warning)
        self.signals.audio_started.connect(self.on_audio_started)

        # ticks while recording: elapsed time in the tooltip, auto stop
        self.rec_timer = QTimer(self)
        self.rec_timer.setInterval(1000)
        self.rec_timer.timeout.connect(self.on_recording_tick)
        # time recorded = rec_elapsed (before the last pause) + time since rec_started
        self.rec_started = 0
        self.rec_elapsed = 0

        self.icon_idle = self.disc_icon(QColor(80, 80, 80))
        self.icon_rec = self.disc_icon(QColor(220, 0, 0), "dot")
        self.icon_paused = self.disc_icon(QColor(230, 170, 0), "bars")
        self.icon_waiting = self.disc_icon(QColor(140, 40, 40), "ring")
        self.audio_flowing = False  # the devices deliver audio, the clock runs

        self.tray_icon = QSystemTrayIcon(self.icon_idle, self.app)
        self.tray_icon.setToolTip("Simple Audio Recorder (Idle)")
        self.tray_icon.activated.connect(self.on_tray_activated)

        self.build_menu()
        self.tray_icon.show()

        self.settings_window = SettingsWindow()
        self.settings_window.settings_saved.connect(self.register_hotkeys)
        self.refresh_device_menus()
        try:
            autostart.refresh()  # the exe may have moved since start at login was turned on
        except Exception as e:
            print(f"Error updating start at login: {e}")

        self.notify("Ready", "Left-click to toggle recording.", QSystemTrayIcon.MessageIcon.Information, 2000)
        self.register_hotkeys()

    @property
    def settings(self):
        return self.settings_window.saved

    @staticmethod
    def disc_icon(color, mark=None):
        """Coloured disc, with a white dot (recording), two bars (paused)
        or a hollow ring (waiting for the device to deliver audio)."""
        pix = QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawEllipse(4, 4, 56, 56)
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        if mark == "dot":
            painter.drawEllipse(22, 22, 20, 20)
        elif mark == "bars":
            painter.drawRect(21, 18, 8, 28)
            painter.drawRect(35, 18, 8, 28)
        elif mark == "ring":
            pen = QPen(QColor(255, 255, 255))
            pen.setWidth(5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(21, 21, 22, 22)
        painter.end()
        return QIcon(pix)

    def build_menu(self):
        self.menu = QMenu()
        self.action_record_mic = QAction("Start Recording (Mic)", self)
        self.action_record_mic.triggered.connect(lambda: self.start_recording("mic"))
        self.action_record_loop = QAction("Start Recording (Loopback)", self)
        self.action_record_loop.triggered.connect(lambda: self.start_recording("loopback"))
        self.action_record_both = QAction("Start Recording (Both)", self)
        self.action_record_both.triggered.connect(lambda: self.start_recording("both"))
        self.action_pause = QAction("Pause Recording", self)
        self.action_pause.triggered.connect(self.toggle_pause)
        self.action_pause.setEnabled(False)
        self.action_stop = QAction("Stop Recording", self)
        self.action_stop.triggered.connect(self.stop_recording)
        self.action_stop.setEnabled(False)
        self.action_settings = QAction("Settings", self)
        self.action_settings.triggered.connect(self.open_settings)
        self.action_exit = QAction("Exit", self)
        self.action_exit.triggered.connect(self.exit_app)

        self.menu.addAction(self.action_record_mic)
        self.menu.addAction(self.action_record_loop)
        self.menu.addAction(self.action_record_both)
        self.menu.addAction(self.action_pause)
        self.menu.addAction(self.action_stop)
        self.menu.addSeparator()
        # filled each time the menu opens, so a headset plugged in later is listed
        self.menu_mic = self.menu.addMenu("Microphone")
        self.menu_loop = self.menu.addMenu("System Audio From")
        self.menu.aboutToShow.connect(self.refresh_device_menus)
        self.menu.addSeparator()
        self.menu.addAction(self.action_settings)
        self.menu.addAction(self.action_exit)
        self.tray_icon.setContextMenu(self.menu)

    def refresh_device_menus(self):
        try:
            mics, outputs = device_choices()
        except Exception as e:
            print(f"Error listing devices: {e}")
            return
        for menu, items, key in ((self.menu_mic, mics, "device_id"), (self.menu_loop, outputs, "loopback_id")):
            menu.clear()
            current = self.settings.get(key) or DEFAULT
            if current not in [value for _, value in items]:
                items = items + [(NOT_CONNECTED, current)]
            group = QActionGroup(menu)
            for label, value in items:
                action = menu.addAction(label)
                action.setCheckable(True)
                action.setChecked(value == current)
                group.addAction(action)
                action.triggered.connect(lambda _=False, k=key, v=value: self.choose_device(k, v))

    def choose_device(self, key, value):
        try:
            self.settings_window.update_saved(key, value)
        except Exception as e:
            self.tray_icon.showMessage("Error", f"Could not save the device: {e}",
                                       QSystemTrayIcon.MessageIcon.Critical, 4000)

    def register_hotkeys(self):
        try: keyboard.unhook_all_hotkeys() # Ensure no old hotkeys are active
        except: pass
        settings = self.settings
        hotkeys = {
            "mic": settings.get("hk_mic"),
            "loopback": settings.get("hk_loop"),
            "both": settings.get("hk_both"),
            "stop": settings.get("hk_stop"),
            "pause": settings.get("hk_pause"),
        }
        for mode, hk in hotkeys.items():
            if not hk:
                continue
            try:
                # keyboard runs callbacks on its own thread, hand them to the Qt thread
                keyboard.add_hotkey(hk, lambda m=mode: self.signals.hotkey.emit(m))
            except Exception as e:
                print(f"Failed to register hotkey '{hk}': {e}")

    def on_hotkey(self, mode):
        if mode == "pause":
            self.toggle_pause()
        # a record hotkey pressed again stops the recording
        elif mode == "stop" or (self.recorder and self.recorder.is_alive()):
            self.stop_recording()
        else:
            self.start_recording(mode)

    def notify(self, title, msg, icon=QSystemTrayIcon.MessageIcon.Information, ms=2000):
        if self.settings.get("notifications", True):
            self.tray_icon.showMessage(title, msg, icon, ms)

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.recorder and self.recorder.is_alive():
                self.stop_recording()
            else:
                click_mode = self.settings.get("tray_click_mode", "Last Used")
                target_mode = self.last_mode
                if click_mode == "Microphone": target_mode = "mic"
                elif click_mode == "Loopback": target_mode = "loopback"
                elif click_mode == "Both": target_mode = "both"
                self.start_recording(target_mode)

    def open_settings(self):
        if not self.settings_window.isVisible():
            self.settings_window.show_saved()
            # the screen may have changed since last time (laptop on or off the dock)
            self.settings_window.fit_to_screen()
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def start_recording(self, mode="mic"):
        if self.recorder and self.recorder.is_alive(): return
        if self.quit_after_save: return
        self.last_mode = mode
        settings = self.settings

        def finish_callback(path, error):
            self.signals.recording_finished.emit(path if path else "", error if error else "")

        self.recorder = AudioRecorder(
            mic_id=settings.get('device_id') or AUTO,
            loopback_id=settings.get('loopback_id') or DEFAULT,
            on_warning=self.signals.recording_warning.emit,
            on_audio_started=self.signals.audio_started.emit,
            source_mode=mode,
            output_folder=settings['output_folder'],
            output_format=settings['format'],
            normalize=settings['normalize'],
            mono=settings['mono'],
            on_finish_callback=finish_callback,
            on_progress=self.signals.progress.emit,
            on_notice=self.signals.recording_notice.emit
        )
        self.recorder.start()
        self.action_record_mic.setEnabled(False)
        self.action_record_loop.setEnabled(False)
        self.action_record_both.setEnabled(False)
        self.action_pause.setEnabled(True)
        self.action_stop.setEnabled(True)
        # red only once audio arrives: some devices take a second or two to wake up
        self.audio_flowing = False
        self.rec_started = time.monotonic()
        self.rec_elapsed = 0
        self.tray_icon.setIcon(self.icon_waiting)
        self.update_recording_tooltip()
        self.rec_timer.start()

    def on_audio_started(self):
        rec = self.recorder
        if not rec or rec.stop_event.is_set() or self.audio_flowing:
            return
        self.audio_flowing = True
        self.rec_started = time.monotonic()  # the clock starts with the audio
        self.rec_elapsed = 0
        self.tray_icon.setIcon(self.icon_paused if rec.paused else self.icon_rec)
        self.update_recording_tooltip()
        self.notify("Recording", f"Recording {self.last_mode}, you can start talking",
                    QSystemTrayIcon.MessageIcon.NoIcon, 1500)

    def is_paused(self):
        return bool(self.recorder and self.recorder.paused)

    def elapsed_seconds(self):
        """Time actually recorded, pauses and the device start-up left out."""
        if not self.audio_flowing:
            return 0
        if self.is_paused():
            return self.rec_elapsed
        return self.rec_elapsed + time.monotonic() - self.rec_started

    def toggle_pause(self):
        rec = self.recorder
        # nothing to pause once stop was pressed and the file is being saved
        if not rec or not rec.is_alive() or rec.stop_event.is_set():
            return
        if rec.paused:
            self.rec_started = time.monotonic()
            rec.resume()
            self.action_pause.setText("Pause Recording")
            self.tray_icon.setIcon(self.icon_rec if self.audio_flowing else self.icon_waiting)
            self.notify("Resumed", f"Recording {self.last_mode}", QSystemTrayIcon.MessageIcon.NoIcon, 1000)
        else:
            self.rec_elapsed = self.elapsed_seconds()
            rec.pause()
            self.action_pause.setText("Resume Recording")
            self.tray_icon.setIcon(self.icon_paused)
            self.notify("Paused", "Recording paused", QSystemTrayIcon.MessageIcon.NoIcon, 1000)
        self.update_recording_tooltip()

    def update_recording_tooltip(self):
        if not self.audio_flowing and not self.is_paused():
            self.tray_icon.setToolTip(f"Starting ({self.last_mode})... waiting for the device")
            return
        minutes, seconds = divmod(int(self.elapsed_seconds()), 60)
        state = "Paused" if self.is_paused() else "Recording"
        self.tray_icon.setToolTip(f"{state} ({self.last_mode}) {minutes:02d}:{seconds:02d}")

    def on_recording_tick(self):
        self.update_recording_tooltip()
        limit = self.settings.get("auto_stop_min", 0)
        # counts recorded time only, a long pause doesn't use up the limit
        if limit and self.elapsed_seconds() >= limit * 60:
            self.stop_recording()

    def stop_recording(self):
        if self.recorder and not self.recorder.stop_event.is_set():
            self.recorder.stop()
            # hotkeys call this from the keyboard thread, so update the UI via a signal
            self.signals.saving.emit()

    def on_saving(self):
        self.rec_timer.stop()
        # Encoding a long recording takes a while, show right away that the click worked
        self.action_stop.setEnabled(False)
        self.action_pause.setEnabled(False)
        self.save_percent = -1
        self.on_save_progress(0.0)

    def on_save_progress(self, fraction):
        percent = int(fraction * 100)
        if percent == self.save_percent:
            return
        self.save_percent = percent
        self.tray_icon.setIcon(self.saving_icon(percent))
        self.tray_icon.setToolTip(f"Saving recording... {percent}%")
        self.action_stop.setText(f"Saving... {percent}%")

    @staticmethod
    def saving_icon(percent):
        # dim orange disc that fills up bright orange clockwise from the top,
        # orange from the start so it never looks like the idle icon
        pix = QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(120, 70, 10)))
        painter.drawEllipse(4, 4, 56, 56)
        painter.setBrush(QBrush(QColor(255, 150, 0)))
        painter.drawPie(4, 4, 56, 56, 90 * 16, -int(360 * 16 * percent / 100))
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        painter.drawEllipse(24, 24, 16, 16)
        painter.end()
        return QIcon(pix)

    def on_recording_warning(self, message):
        # recording goes on, but this is worth knowing now: shown even with notifications off
        self.tray_icon.showMessage("Check the recording", message, QSystemTrayIcon.MessageIcon.Warning, 6000)

    def on_recording_notice(self, message):
        # the recorder stopped itself, shown even with notifications off
        self.tray_icon.showMessage("Recording", message, QSystemTrayIcon.MessageIcon.Warning, 3000)
        self.on_saving()

    def on_recording_finished(self, path, error):
        self.rec_timer.stop()
        self.action_record_mic.setEnabled(True)
        self.action_record_loop.setEnabled(True)
        self.action_record_both.setEnabled(True)
        self.action_pause.setEnabled(False)
        self.action_pause.setText("Pause Recording")
        self.action_stop.setEnabled(False)
        self.action_stop.setText("Stop Recording")
        self.tray_icon.setIcon(self.icon_idle)
        self.tray_icon.setToolTip("Simple Audio Recorder (Idle)")
        self.recorder = None
        self.audio_flowing = False

        try:
            self.deliver_recording(path, error)
        finally:
            # Exit was chosen while recording: quit now that the file is written
            if self.quit_after_save:
                self.quit_app()

    def deliver_recording(self, path, error):
        """Reports the result and handles the clipboard options."""
        # a partial recording comes back with a path and an error, keep it and warn
        if error and not (path and os.path.exists(path)):
            self.tray_icon.showMessage("Error", f"Recording failed: {error}", QSystemTrayIcon.MessageIcon.Critical, 4000)
            return

        settings = self.settings
        final_path = path
        msg = f"Saved to {os.path.basename(path)}"
        if error:
            msg += f"\nWarning: {error}"

        if settings['clipboard'] and os.path.exists(path):
            try:
                if settings['delete_after']:
                    temp_dir = tempfile.gettempdir()
                    new_path = os.path.join(temp_dir, os.path.basename(path))
                    if os.path.exists(new_path):
                        base, ext = os.path.splitext(new_path)
                        new_path = f"{base}_{int(time.time())}{ext}"
                    shutil.move(path, new_path)
                    final_path = new_path
                    msg = "Moved to Temp & Copied to Clipboard."
                else:
                    msg += "\nCopied to clipboard."

                success, status = copy_file_to_clipboard(final_path)
                if not success:
                    msg += f"\nClipboard Error: {status}"

            except Exception as e:
                msg += f"\nClipboard/Move error: {e}"

        self.notify("Finished", msg, QSystemTrayIcon.MessageIcon.Information, 2000)

    def exit_app(self):
        if self.recorder and self.recorder.is_alive():
            # quitting now would drop the file being written: stop, save, then quit
            self.quit_after_save = True
            self.action_exit.setEnabled(False)
            self.stop_recording()
            self.tray_icon.showMessage("Exiting", "Saving the recording first...",
                                       QSystemTrayIcon.MessageIcon.Information, 2000)
            return
        self.quit_app()

    def quit_app(self):
        try: keyboard.unhook_all_hotkeys()
        except: pass
        self.tray_icon.hide()
        self.app.quit()
