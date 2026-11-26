"""Choosing the microphone and the system audio source, and the silent source warning."""

import threading
import time
import types

import numpy as np
import pytest
import soundfile as sf

import audio_recorder
from audio_recorder import AUTO, DEFAULT, MATCH, device_family
from conftest import FakeDevice


def run(tmp_path, mode="both", seconds=0.5, **kwargs):
    """Records and returns (data, samplerate, error, warnings)."""
    done = threading.Event()
    result = {}
    warnings = []

    def on_finish(path, error):
        result["path"], result["error"] = path, error
        done.set()

    kwargs.setdefault("mic_id", DEFAULT)
    rec = audio_recorder.AudioRecorder(
        source_mode=mode, output_folder=str(tmp_path), output_format="wav",
        on_finish_callback=on_finish, on_warning=warnings.append, **kwargs)
    rec.start()
    time.sleep(seconds)
    rec.stop()
    assert done.wait(30), "recorder did not finish"
    data, sr = (sf.read(result["path"], always_2d=True) if result["path"] else (None, None))
    return data, sr, result["error"], warnings


def has_tone(data, sr, freq):
    spectrum = np.abs(np.fft.rfft(data.mean(axis=1)))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    return spectrum[np.abs(freqs - freq) < 3].max() > spectrum.max() * 0.3


@pytest.fixture
def headset(fake_sc):
    """A headset plugged in and made the Windows default mic, laptop speakers still default output."""
    mic = FakeDevice("Cuffia auricolare con microfono (Yealink BH70 Headset)", freq=300.0, channels=1)
    loop = FakeDevice("Auricolare e microtelefono (Yealink BH70 Headset)", freq=700.0, isloopback=True)
    fake_sc.mics.insert(0, mic)
    fake_sc.loops.append(loop)
    return mic, loop


def test_device_family():
    assert device_family("Cuffia auricolare con microfono (Yealink BH70 Headset)") == "yealink bh70 headset"
    assert device_family("Auricolare e microtelefono (Yealink BH70 Headset)") == "yealink bh70 headset"
    # nested brackets, as Realtek names have
    assert device_family("Gruppo microfoni (Realtek(R) Audio)") == "realtek(r) audio"
    assert device_family("Altoparlanti (Realtek(R) Audio)") == "realtek(r) audio"
    assert device_family("No brackets") is None


def test_device_family_linux_ids():
    """PulseAudio / PipeWire names have no brackets, the id names the card."""
    usb_in = device_family("Yealink BH70 Mono", "alsa_input.usb-Yealink_BH70-00.mono-fallback")
    usb_out = device_family("Yealink BH70 Analog Stereo", "alsa_output.usb-Yealink_BH70-00.analog-stereo")
    usb_mon = device_family("Monitor of Yealink BH70 Analog Stereo",
                            "alsa_output.usb-Yealink_BH70-00.analog-stereo.monitor")
    assert usb_in == usb_out == usb_mon == "usb-yealink_bh70-00"
    assert device_family("Jabra", "bluez_input.00_1B_66_AA_BB_CC.0") == \
           device_family("Jabra", "bluez_output.00_1B_66_AA_BB_CC.1.monitor")
    assert device_family("RDP Source", "RDPSource") is None


@pytest.fixture
def linux_devices(fake_sc):
    """Devices as PulseAudio names them: the loopback is '<output id>.monitor'."""
    mic = FakeDevice("Yealink BH70 Mono", freq=300.0, channels=1)
    mic.id = "alsa_input.usb-Yealink_BH70-00.mono-fallback"
    loop = FakeDevice("Monitor of Yealink BH70 Analog Stereo", freq=700.0, isloopback=True)
    loop.id = "alsa_output.usb-Yealink_BH70-00.analog-stereo.monitor"
    laptop = FakeDevice("Monitor of Built-in Audio Analog Stereo", freq=1000.0, isloopback=True)
    laptop.id = "alsa_output.pci-0000_00_1f.3.analog-stereo.monitor"
    speaker = types.SimpleNamespace(name="Built-in Audio Analog Stereo",
                                    id="alsa_output.pci-0000_00_1f.3.analog-stereo")
    fake_sc.mics.insert(0, mic)
    fake_sc.loops[:] = [laptop, loop]
    fake_sc.default_speaker = lambda: speaker
    return mic, loop


def test_linux_loopback_chosen_by_output_id(linux_devices, tmp_path):
    # the menu lists outputs, their monitor is what gets recorded
    data, sr, error, _ = run(tmp_path, mode="loopback",
                             loopback_id="alsa_output.usb-Yealink_BH70-00.analog-stereo")
    assert not error
    assert has_tone(data, sr, 700)


def test_linux_loopback_same_device_as_mic(linux_devices, tmp_path):
    data, sr, error, warnings = run(tmp_path, loopback_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 700) and not has_tone(data, sr, 1000)


def test_linux_default_output_found_by_id(linux_devices, tmp_path):
    data, sr, error, _ = run(tmp_path, mode="loopback")
    assert not error
    assert has_tone(data, sr, 1000)


def test_default_mic_follows_windows_at_record_time(headset, tmp_path):
    data, sr, error, _ = run(tmp_path, mode="mic")
    assert not error
    assert has_tone(data, sr, 300)  # the headset, plugged in after the settings were made


def test_loopback_same_device_as_mic(headset, tmp_path):
    data, sr, error, warnings = run(tmp_path, loopback_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 300) and has_tone(data, sr, 700)
    assert not has_tone(data, sr, 1000), "recorded the default output instead of the headset"


def test_loopback_same_device_falls_back_to_default(fake_sc, tmp_path):
    """A USB mic has no output of its own: record the default output and say so."""
    fake_sc.mics.insert(0, FakeDevice("Microfono (USB Mic Pro)", freq=300.0, channels=1))
    data, sr, error, warnings = run(tmp_path, loopback_id=MATCH)
    assert not error
    assert has_tone(data, sr, 1000)
    assert any("no output of its own" in w for w in warnings)


def test_loopback_chosen_by_id(headset, tmp_path):
    _, loop = headset
    data, sr, error, _ = run(tmp_path, mode="loopback", loopback_id=loop.id)
    assert not error
    assert has_tone(data, sr, 700)


def test_missing_devices_are_reported(fake_sc, tmp_path):
    _, _, error, _ = run(tmp_path, mode="mic", mic_id="Jabra (unplugged)", seconds=0.1)
    assert "plugged in" in error
    _, _, error, _ = run(tmp_path, mode="loopback", loopback_id="Jabra (unplugged)", seconds=0.1)
    assert "plugged in" in error


@pytest.fixture
def bluetooth_headset(fake_sc):
    """What Windows 11 does when the BH70 connects over the PC's Bluetooth:
    the headset becomes the default output, the default mic stays the laptop's."""
    mic = FakeDevice("Cuffia auricolare (Yealink BH70)", freq=300.0, channels=1)
    loop = FakeDevice("Cuffie (Yealink BH70)", freq=700.0, isloopback=True)
    speaker = types.SimpleNamespace(name="Cuffie (Yealink BH70)", id=loop.id)
    fake_sc.mics.append(mic)  # not first: not the default mic
    fake_sc.loops.append(loop)
    fake_sc.speakers.append(speaker)
    fake_sc.default_speaker = lambda: speaker
    return mic, loop


def test_mic_follows_the_output_device(bluetooth_headset, tmp_path):
    data, sr, error, warnings = run(tmp_path, mode="mic", mic_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 300), "recorded the laptop mic instead of the headset"
    assert not has_tone(data, sr, 440)


def test_both_follow_the_default_output(bluetooth_headset, tmp_path):
    """Mic "same device" + system audio "same device": both follow the default output."""
    data, sr, error, warnings = run(tmp_path, mic_id=MATCH, loopback_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 300) and has_tone(data, sr, 700)
    assert not has_tone(data, sr, 440) and not has_tone(data, sr, 1000)


def test_mic_follows_a_chosen_output(bluetooth_headset, fake_sc, tmp_path):
    # default output back to the laptop speakers, headset chosen by hand
    laptop = fake_sc.speakers[0]
    fake_sc.default_speaker = lambda: laptop
    _, loop = bluetooth_headset
    data, sr, error, _ = run(tmp_path, mic_id=MATCH, loopback_id=loop.id)
    assert not error
    assert has_tone(data, sr, 300) and has_tone(data, sr, 700)


def test_mic_fallback_when_the_output_has_no_mic(fake_sc, tmp_path):
    speaker = types.SimpleNamespace(name="LG ULTRAFINE (NVIDIA High Definition Audio)", id="hdmi")
    fake_sc.default_speaker = lambda: speaker
    fake_sc.loops.append(FakeDevice(speaker.name, freq=1000.0, isloopback=True))
    fake_sc.loops[-1].id = "hdmi"
    data, sr, error, warnings = run(tmp_path, mode="mic", mic_id=MATCH)
    assert not error
    assert has_tone(data, sr, 440)  # the default mic
    assert len(warnings) == 1 and "no microphone of its own" in warnings[0]


def test_linux_mic_follows_the_output(fake_sc, tmp_path):
    mic = FakeDevice("Yealink BH70 Mono", freq=300.0, channels=1)
    mic.id = "alsa_input.usb-Yealink_BH70-00.mono-fallback"
    speaker = types.SimpleNamespace(name="Yealink BH70 Analog Stereo",
                                    id="alsa_output.usb-Yealink_BH70-00.analog-stereo")
    fake_sc.mics.append(mic)
    fake_sc.default_speaker = lambda: speaker
    data, sr, error, warnings = run(tmp_path, mode="mic", mic_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 300)


@pytest.fixture
def external(monkeypatch):
    """Which fake devices count as USB / Bluetooth: names put in this set."""
    names = set()
    monkeypatch.setattr(audio_recorder, "is_external", lambda dev, capture=True: dev.name in names)
    return names


@pytest.fixture
def speakerphone(fake_sc, external):
    """A Jabra Speak2 plugged in by USB; Windows keeps the laptop as default."""
    mic = FakeDevice("Tel. viva voce annull. eco (Jabra Speak2 40 UC)", freq=300.0, channels=1)
    loop = FakeDevice("Tel. viva voce annull. eco (Jabra Speak2 40 UC)", freq=700.0, isloopback=True)
    loop.id = "jabra-out"
    fake_sc.mics.append(mic)  # not the default
    fake_sc.loops.append(loop)
    fake_sc.speakers.append(types.SimpleNamespace(name=loop.name, id=loop.id))
    external.add(mic.name)
    return mic, loop


def test_auto_prefers_a_plugged_in_mic(speakerphone, tmp_path):
    data, sr, error, warnings = run(tmp_path, mode="mic", mic_id=AUTO)
    assert not error and not warnings
    assert has_tone(data, sr, 300), "recorded the laptop mic, not the speakerphone"
    assert not has_tone(data, sr, 440)


def test_auto_with_system_audio_from_the_same_device(speakerphone, tmp_path):
    """The recommended setup: mic Automatic, system audio Same device as the microphone."""
    data, sr, error, warnings = run(tmp_path, mic_id=AUTO, loopback_id=MATCH)
    assert not error and not warnings
    assert has_tone(data, sr, 300) and has_tone(data, sr, 700)
    assert not has_tone(data, sr, 440) and not has_tone(data, sr, 1000)


def test_auto_without_external_mics_uses_the_default(fake_sc, external, tmp_path):
    data, sr, error, warnings = run(tmp_path, mode="mic", mic_id=AUTO)
    assert not error and not warnings
    assert has_tone(data, sr, 440)


def test_auto_with_two_external_mics_prefers_the_one_you_listen_on(speakerphone, bluetooth_headset,
                                                                    external, tmp_path):
    headset_mic, _ = bluetooth_headset
    external.add(headset_mic.name)
    # the default output is the headset (bluetooth_headset fixture): its mic wins over the Jabra
    data, sr, error, _ = run(tmp_path, mode="mic", mic_id=AUTO)
    assert not error
    assert has_tone(data, sr, 300)
    r = audio_recorder.AudioRecorder(AUTO, "mic", str(tmp_path))
    assert r._get_device(False).name == headset_mic.name


def test_is_external_linux_ids(monkeypatch):
    monkeypatch.setattr(audio_recorder.sys, "platform", "linux")
    dev = lambda i: types.SimpleNamespace(id=i, name="x")
    assert audio_recorder.is_external(dev("alsa_input.usb-Jabra_Speak2_40-00.mono-fallback"))
    assert audio_recorder.is_external(dev("bluez_input.00_1B_66_AA_BB_CC.0"))
    assert not audio_recorder.is_external(dev("alsa_input.pci-0000_00_1f.3.analog-stereo"))
    assert not audio_recorder.is_external(dev("RDPSource"))


def test_is_external_unknown_id_on_windows(monkeypatch):
    monkeypatch.setattr(audio_recorder.sys, "platform", "win32")
    assert not audio_recorder.is_external(types.SimpleNamespace(id="Fake Mic", name="Fake Mic"))


def test_audio_started_is_reported_once_the_device_delivers(fake_sc, tmp_path):
    fake_sc.mic.start_delay = 0.8
    started = []
    done = threading.Event()
    rec = audio_recorder.AudioRecorder(
        "Fake Mic", "mic", str(tmp_path), "wav",
        on_audio_started=lambda: started.append(time.monotonic()),
        on_finish_callback=lambda p, e: done.set())
    t0 = time.monotonic()
    rec.start()
    time.sleep(0.4)
    assert not started, "reported before the device delivered audio"
    time.sleep(1.0)
    assert len(started) == 1 and started[0] - t0 >= 0.8
    rec.stop()
    assert done.wait(30)
    assert len(started) == 1


def test_silent_source_warns_after_30_seconds(fake_sc, tmp_path, monkeypatch):
    monkeypatch.setattr(audio_recorder, "SILENCE_CHECK_SECONDS", 5)
    fake_sc.mic.amplitude = 0.0  # muted mic, the system audio plays on
    _, _, error, warnings = run(tmp_path, seconds=1.5, mic_id="Fake Mic")
    assert not error
    assert len(warnings) == 1
    assert "Fake Mic" in warnings[0] and "Muted" in warnings[0]


def test_no_warning_when_both_sources_have_sound(fake_sc, tmp_path, monkeypatch):
    monkeypatch.setattr(audio_recorder, "SILENCE_CHECK_SECONDS", 5)
    fake_sc.mic.amplitude = 0.01  # quiet is fine, only silence warns
    _, _, error, warnings = run(tmp_path, seconds=1.5, mic_id="Fake Mic")
    assert not error and not warnings
