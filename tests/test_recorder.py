import os

import numpy as np
import pytest
import soundfile as sf

import audio_recorder
from conftest import dominant_freq, record


def test_mic_to_wav(fake_sc, tmp_path):
    path, error = record(tmp_path, "mic", output_format="wav")
    assert not error
    data, sr = sf.read(path)
    assert len(data) > sr  # sped up fake device, should be several seconds
    assert abs(dominant_freq(data, sr) - 440) < 5


def test_loopback_to_mp3(fake_sc, tmp_path):
    path, error = record(tmp_path, "loopback", output_format="mp3")
    assert not error
    assert path.endswith(".mp3")
    data, sr = sf.read(path)
    assert abs(dominant_freq(data, sr) - 1000) < 5


def test_both_contains_mic_and_system_audio(fake_sc, tmp_path):
    path, error = record(tmp_path, "both", output_format="wav")
    assert not error
    data, sr = sf.read(path, always_2d=True)
    spectrum = np.abs(np.fft.rfft(data.mean(axis=1)))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    peak = spectrum.max()
    for f in (440, 1000):
        assert spectrum[np.abs(freqs - f) < 3].max() > peak * 0.3, f"{f} Hz missing"


def test_mono_mp3_is_a_third_of_the_size(fake_sc, tmp_path):
    """192 kbps for stereo, 64 kbps for mono: mono used to be just as big."""
    stereo, error = record(tmp_path / "stereo", "loopback", seconds=1.0, output_format="mp3")
    assert not error
    mono, error = record(tmp_path / "mono", "loopback", seconds=1.0, output_format="mp3", mono=True)
    assert not error
    rate = lambda p: os.path.getsize(p) * 8 / sf.info(p).duration / 1000
    assert sf.info(mono).channels == 1 and sf.info(stereo).channels == 2
    assert 55 < rate(mono) < 75, f"mono {rate(mono):.0f} kbps"
    assert 170 < rate(stereo) < 210, f"stereo {rate(stereo):.0f} kbps"
    data, sr = sf.read(mono)
    assert abs(dominant_freq(data, sr) - 1000) < 5  # still the same sound


def test_flac_16khz_is_resampled_and_keeps_the_sound(fake_sc, tmp_path):
    """The "FLAC 16 kHz" choice: a .flac at 16 kHz, same length, same tone."""
    path, error = record(tmp_path, "both", seconds=1.0, output_format="FLAC 16 kHz", mono=True)
    assert not error
    assert path.endswith(".flac")
    info = sf.info(path)
    assert info.samplerate == 16000 and info.channels == 1
    data, sr = sf.read(path, always_2d=True)
    spectrum = np.abs(np.fft.rfft(data[:, 0]))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    for f in (440, 1000):
        assert spectrum[np.abs(freqs - f) < 3].max() > spectrum.max() * 0.3, f"{f} Hz missing"


@pytest.mark.parametrize("in_rate", [48000, 44100])
def test_downsampler_filters_aliases_and_keeps_timing(in_rate):
    t = np.arange(in_rate * 2) / in_rate

    def resample(x, block):
        d = audio_recorder.Downsampler(in_rate, 16000, 1)
        out = [d.process(x[i:i + block]) for i in range(0, len(x), block)]
        return np.concatenate(out + [d.finish(len(x))])[:, 0]

    def level(y, f):  # amplitude of f in y, away from the edges
        y = y[2000:-2000]
        n = np.arange(len(y)) / 16000
        return 2 * abs(np.mean(y * np.exp(-2j * np.pi * f * n)))

    speech = resample(0.5 * np.sin(2 * np.pi * 1000 * t)[:, None], 65536)
    assert len(speech) == 32000
    assert abs(level(speech, 1000) - 0.5) < 0.01
    # 12 kHz is above the new Nyquist: it must not fold back to 4 kHz
    alias = resample(0.5 * np.sin(2 * np.pi * 12000 * t)[:, None], 65536)
    assert level(alias, 4000) < 0.5 * 1e-3  # below -60 dB
    # a click at 1.0 s stays at 1.0 s, whatever the block size
    click = np.zeros((in_rate * 2, 1))
    click[in_rate] = 1
    a, b = resample(click, 65536), resample(click, 1000)
    assert int(np.argmax(a)) == 16000
    assert np.allclose(a, b)


def test_normalize_lifts_quiet_recording(fake_sc, tmp_path):
    fake_sc.mic.amplitude = 0.05
    path, error = record(tmp_path, "mic", output_format="wav", normalize=True)
    assert not error
    data, _ = sf.read(path)
    assert np.abs(data).max() > 0.9


def test_device_failure_is_reported(fake_sc, tmp_path):
    fake_sc.mic.fail_with = RuntimeError("invalid argument")
    path, error = record(tmp_path, "mic", seconds=0.1, output_format="wav")
    assert error
    assert "invalid argument" in error


def test_temp_files_are_cleaned_up(fake_sc, tmp_path, monkeypatch):
    import tempfile
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    out = tmp_path / "out"
    path, error = record(out, "both", output_format="mp3")
    assert not error
    assert os.listdir(tmp) == []


def test_loopback_stays_stereo(fake_sc, tmp_path):
    path, error = record(tmp_path, "loopback", output_format="wav")
    assert not error
    assert sf.info(path).channels == 2


def test_both_with_different_device_rates(fake_sc, tmp_path):
    fake_sc.mic.rates = {44100}
    fake_sc.loop.rates = {48000}
    path, error = record(tmp_path, "both", output_format="wav")
    assert not error
    assert sf.info(path).samplerate == 44100


def test_mix_resamples_second_source(tmp_path):
    import audio_recorder
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    sf.write(a, 0.5 * np.sin(2 * np.pi * 440 * np.arange(44100 * 2) / 44100), 44100)
    sf.write(b, 0.5 * np.sin(2 * np.pi * 1000 * np.arange(48000 * 2) / 48000), 48000)

    rec = audio_recorder.AudioRecorder("x", "both", str(tmp_path), output_format="wav")
    out = tmp_path / "out.wav"
    with sf.SoundFile(a) as fa, sf.SoundFile(b) as fb:
        rec._write_output([fa, fb], str(out))
    data, sr = sf.read(out)
    assert sr == 44100
    spectrum = np.abs(np.fft.rfft(data))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    # the 48 kHz source must not come out pitched down
    assert spectrum[np.abs(freqs - 1000) < 3].max() > spectrum.max() * 0.3


def test_mix_stretches_small_clock_drift(tmp_path):
    import audio_recorder
    sr = 8000
    t = np.arange(sr * 60) / sr
    a = tmp_path / "a.wav"
    b = tmp_path / "b.wav"
    sf.write(a, np.sin(2 * np.pi * 100 * t), sr)
    # second device ran 0.2% slow: fewer frames for the same wall time
    sf.write(b, np.sin(2 * np.pi * 100 * t[: int(len(t) * 0.998)]), sr)

    rec = audio_recorder.AudioRecorder("x", "both", str(tmp_path), output_format="wav")
    out = tmp_path / "out.wav"
    with sf.SoundFile(a) as fa, sf.SoundFile(b) as fb:
        rec._write_output([fa, fb], str(out))
    data, _ = sf.read(out)
    assert len(data) == len(t)
    # without stretching, b would end 0.12 s early and leave a silent tail
    assert np.abs(data[-sr // 10:]).max() > 0.5


def test_flac_output(fake_sc, tmp_path):
    path, error = record(tmp_path, "loopback", output_format="flac")
    assert not error
    info = sf.info(path)
    assert path.endswith(".flac") and info.format == "FLAC"
    data, sr = sf.read(path)
    assert abs(dominant_freq(data, sr) - 1000) < 5


@pytest.mark.parametrize("fmt", ["mp3", "wav", "flac"])
def test_mono_output(fake_sc, tmp_path, fmt):
    path, error = record(tmp_path, "both", output_format=fmt, mono=True)
    assert not error
    assert sf.info(path).channels == 1


def test_empty_device_errors_still_say_something(fake_sc, tmp_path, monkeypatch):
    import audio_recorder
    monkeypatch.setattr(audio_recorder.PortAudioDevice, "find", classmethod(lambda cls, name: None))
    fake_sc.mic.fail_with = AssertionError()
    path, error = record(tmp_path, "mic", seconds=0.1, output_format="wav")
    assert "AssertionError" in error


def test_normalize_levels_quiet_mic_against_loud_system_audio(fake_sc, tmp_path):
    fake_sc.mic.amplitude = 0.02
    fake_sc.loop.amplitude = 0.8
    path, error = record(tmp_path, "both", output_format="wav", normalize=True)
    assert not error
    data, sr = sf.read(path, always_2d=True)
    spectrum = np.abs(np.fft.rfft(data.mean(axis=1)))
    freqs = np.fft.rfftfreq(len(data), 1 / sr)
    mic = spectrum[np.abs(freqs - 440) < 3].max()
    system = spectrum[np.abs(freqs - 1000) < 3].max()
    assert 0.5 < mic / system < 2


@pytest.mark.parametrize("normalize", [False, True])
def test_saving_reports_progress_up_to_done(fake_sc, tmp_path, normalize):
    steps = []
    path, error = record(tmp_path, "both", output_format="mp3", normalize=normalize,
                         on_progress=steps.append)
    assert not error
    assert steps == sorted(steps)
    assert steps[-1] == 1.0
