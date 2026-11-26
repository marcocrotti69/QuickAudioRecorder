"""Pausing a recording leaves the paused stretch out of the file."""

import threading
import time

import numpy as np
import soundfile as sf

import audio_recorder
from conftest import dominant_freq

# the fake devices run 20x faster than real time (see conftest)
SPEED = 20


def run(tmp_path, mode, steps):
    """steps: list of ("rec" | "pause", seconds). Returns (data, samplerate, error)."""
    done = threading.Event()
    result = {}

    def on_finish(path, error):
        result["path"], result["error"] = path, error
        done.set()

    rec = audio_recorder.AudioRecorder(
        mic_id="Fake Mic", source_mode=mode, output_folder=str(tmp_path),
        output_format="wav", on_finish_callback=on_finish)
    rec.start()
    for state, seconds in steps:
        if state == "pause":
            rec.pause()
        else:
            rec.resume()
        time.sleep(seconds)
    rec.stop()
    assert done.wait(30), "recorder did not finish"
    data, sr = sf.read(result["path"], always_2d=True)
    return data, sr, result["error"]


def test_paused_audio_is_left_out(fake_sc, tmp_path):
    data, sr, error = run(tmp_path, "mic", [("rec", 0.5), ("pause", 1.5), ("rec", 0.5)])
    assert not error
    seconds = len(data) / sr
    # ~1 s of wall clock recorded (20 s of fake audio); with the pause it would be 50 s
    assert seconds < 1.4 * SPEED, f"{seconds:.1f}s, the pause was recorded"
    assert seconds > 0.4 * SPEED
    assert abs(dominant_freq(data, sr) - 440) < 5


def test_pause_from_the_start(fake_sc, tmp_path):
    done = threading.Event()
    rec = audio_recorder.AudioRecorder(
        mic_id="Fake Mic", source_mode="mic", output_folder=str(tmp_path),
        output_format="wav", on_finish_callback=lambda p, e: done.set())
    rec.pause()  # before start, still applies once the devices open
    rec.start()
    time.sleep(0.5)
    assert rec.recorders and all(r.frames == 0 for r in rec.recorders)
    rec.resume()
    time.sleep(0.3)
    assert any(r.frames > 0 for r in rec.recorders)
    rec.stop()
    assert done.wait(30)


def test_both_sources_pause_together(fake_sc, tmp_path):
    data, sr, error = run(tmp_path, "both", [("rec", 0.5), ("pause", 1.0), ("rec", 0.5)])
    assert not error
    assert len(data) / sr < 1.4 * SPEED
    spectrum = np.abs(np.fft.rfft(data.mean(axis=1)))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    # Mic and loopback pause at their own next block, up to ~2048 frames apart.
    # The drift correction then stretches the loopback by up to 0.5% to line it
    # up with the mic, which in a test this short moves 1000 Hz by a few Hz.
    for f, tolerance in ((440, 3), (1000, 1000 * 0.006)):
        assert spectrum[np.abs(freqs - f) < tolerance].max() > spectrum.max() * 0.3, f"{f} Hz missing"


def test_pause_after_stop_is_ignored(fake_sc, tmp_path):
    rec = audio_recorder.AudioRecorder(
        mic_id="Fake Mic", source_mode="mic", output_folder=str(tmp_path), output_format="wav")
    rec.stop()
    rec.pause()
    assert not rec.paused


def test_temp_wav_is_float(fake_sc, tmp_path):
    """Quiet input survives normalizing without 16 bit quantization noise."""
    path = str(tmp_path / "raw.wav")
    r = audio_recorder.RawRecorder(fake_sc.mic, path, channels=1)
    r.start()
    time.sleep(0.2)
    r.stop()
    assert sf.info(path).subtype == "FLOAT"
