import soundcard as sc
import soundfile as sf
import contextlib
import queue
import types
import threading
import time
import os
import lameenc
import numpy as np
import re
import sys
import tempfile

# device choices besides a device id
DEFAULT = "default"  # Windows default, looked up when recording starts
# Same device as the other side: for the loopback, the output of the mic's
# device; for the mic, the mic of the output's device (a Bluetooth headset
# becomes the default output when it connects, its mic often doesn't).
MATCH = "match"
# mic only: a USB or Bluetooth mic when one is plugged in, else the default
AUTO = "auto"

# MP3 kbps by channel count. A fixed 192 made a mono file as big as a stereo
# one; 64 kbps mono is plenty for speech (meetings, notes) and a third of the size.
MP3_BITRATE = {1: 64, 2: 192}

# "FLAC 16 kHz": lossless at the rate speech recognition works at (Whisper
# turns everything into 16 kHz mono), about a third of a 44.1/48 kHz FLAC.
# Recording still runs at the device rate, the file is resampled when saved.
SPEECH_FORMAT = "flac 16 khz"
SPEECH_RATE = 16000


class Downsampler:
    """Streaming resampler to a lower rate, numpy only (no scipy in the build).

    Low-pass first (windowed sinc at 0.45 x the output rate, FFT convolution so
    long recordings stay fast), then linear interpolation at the output times:
    after the filter the signal sits far below the input Nyquist, so the
    interpolation adds little error. Feed blocks to process(), then finish().
    """

    def __init__(self, in_rate, out_rate, channels, transition_hz=1000):
        self.ratio = in_rate / out_rate
        cutoff = 0.45 * out_rate / in_rate  # cycles per input sample
        taps = int(5.5 * in_rate / transition_hz) | 1  # Blackman window: transition ~5.5/taps
        m = np.arange(taps) - (taps - 1) / 2
        h = 2 * cutoff * np.sinc(2 * cutoff * m) * np.blackman(taps)
        self.h = h / h.sum()
        self.taps = taps
        self.delay = (taps - 1) // 2  # linear phase: output lags input by this much
        self.channels = channels
        self.hist = np.zeros((taps - 1, channels))  # input tail for the next block
        self.to_drop = self.delay
        self.buf = np.zeros((0, channels))  # filtered samples not interpolated yet
        self.buf_start = 0  # input index of buf[0]
        self.next_out = 0  # index of the next output sample
        self._spectra = {}

    def _filter(self, x):
        full = np.concatenate((self.hist, x))
        self.hist = full[-(self.taps - 1):]
        nfft = 1 << (len(full) - 1).bit_length()
        if nfft not in self._spectra:
            self._spectra[nfft] = np.fft.rfft(self.h, nfft)
        # circular convolution: only the first taps-1 outputs wrap, and those are dropped
        y = np.fft.irfft(np.fft.rfft(full, nfft, axis=0) * self._spectra[nfft][:, None], nfft, axis=0)
        y = y[self.taps - 1:len(full)]
        if self.to_drop:
            k = min(self.to_drop, len(y))
            y, self.to_drop = y[k:], self.to_drop - k
        self.buf = np.concatenate((self.buf, y))

    def _emit(self, limit=None):
        end = self.buf_start + len(self.buf)  # input index after the last filtered sample
        last = int(np.floor((end - 1) / self.ratio)) if end else -1
        if limit is not None:
            last = min(last, limit - 1)
        if last < self.next_out:
            return np.zeros((0, self.channels), dtype='float32')
        pos = np.arange(self.next_out, last + 1) * self.ratio - self.buf_start
        idx = np.arange(len(self.buf))
        out = np.column_stack([np.interp(pos, idx, self.buf[:, c]) for c in range(self.channels)])
        self.next_out = last + 1
        keep_from = min(max(int(np.floor(self.next_out * self.ratio)) - self.buf_start, 0), len(self.buf))
        self.buf = self.buf[keep_from:]
        self.buf_start += keep_from
        return out.astype('float32')

    def process(self, block):
        self._filter(np.asarray(block, dtype=np.float64).reshape(-1, self.channels))
        return self._emit()

    def finish(self, in_frames):
        """The last samples, `in_frames` being the total input length."""
        self._filter(np.zeros((self.delay, self.channels)))
        return self._emit(limit=int(round(in_frames / self.ratio)))

# a source quieter than this (peak) is muted or the wrong device, not just quiet
SILENCE_PEAK = 1e-4  # -80 dBFS
SILENCE_CHECK_SECONDS = 30

def device_family(name, device_id=None):
    """The part that mic and output of the same headset share, None if unknown.

    Windows: the text in brackets of the endpoint name,
      'Cuffia auricolare con microfono (Yealink BH70 Headset)' -> 'yealink bh70 headset'.
    Linux (PulseAudio / PipeWire): the card in the device id, without direction and profile,
      'alsa_input.usb-Yealink_BH70-00.mono-fallback' -> 'usb-yealink_bh70-00',
      'bluez_output.00_1B_66_AA_BB_CC.1' -> '00_1b_66_aa_bb_cc'.
    """
    m = re.search(r"\((.*)\)\s*$", name or "")
    if m:
        return m.group(1).strip().lower()
    m = re.match(r"^(?:alsa|bluez)_(?:input|output|card)\.(.+)\.[^.]+$",
                 loopback_output_id(device_id or ""))
    return m.group(1).lower() if m else None

_MMDEVICES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
_PKEY_DEVICE_INSTANCE = "{b3f8fa53-0004-438e-9003-51a46e139bfc},2"

def is_external(device, capture=True):
    """True for a USB or Bluetooth device (headset, speakerphone, USB mic),
    False for the laptop's own audio, virtual cables, or when unsure.

    Windows: the endpoint's hardware path in the registry, e.g.
      '{1}.USB\\VID_0B0E&PID_AE6D...' (Jabra) vs '{1}.INTELAUDIO\\FUNC_01...' (built in).
    Linux: the PulseAudio id, 'alsa_input.usb-...' or 'bluez_input....'.
    """
    device_id = str(getattr(device, "id", "") or "")
    if sys.platform == "win32":
        m = re.search(r"\.\{([0-9a-fA-F-]{36})\}$", device_id)
        if not m:
            return False
        try:
            import winreg
            kind = "Capture" if capture else "Render"
            path = rf"{_MMDEVICES}\{kind}\{{{m.group(1)}}}\Properties"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                instance, _ = winreg.QueryValueEx(key, _PKEY_DEVICE_INSTANCE)
        except OSError:
            return False
        instance = str(instance).upper()
        return "USB\\" in instance or "BTH" in instance
    return bool(re.match(r"^(alsa_(input|output)\.usb-|bluez_)", device_id))

def loopback_output_id(device_id):
    """The output a loopback device records. On Windows they share the id,
    on Linux the loopback is the output's monitor: '<output id>.monitor'."""
    return device_id[:-len(".monitor")] if device_id.endswith(".monitor") else device_id

class PortAudioDevice:
    """
    Fallback for microphones soundcard can't open. soundcard only handles
    devices whose Windows mix format is float, some USB mics report 16 bit
    PCM and fail with an empty AssertionError (#11, bastibe/SoundCard#93).
    Mirrors the small part of the soundcard device API that RawRecorder uses.
    """
    def __init__(self, name, index, channels):
        self.name = name
        self.index = index
        self.channels = channels

    @classmethod
    def find(cls, name):
        try:
            import sounddevice as sd
        except Exception:
            return None
        wasapi = [i for i, h in enumerate(sd.query_hostapis()) if "WASAPI" in h["name"]]
        for i, d in enumerate(sd.query_devices()):
            if d["hostapi"] in wasapi and d["max_input_channels"] > 0 and d["name"] == name:
                return cls(name, i, d["max_input_channels"])
        return None

    @contextlib.contextmanager
    def recorder(self, samplerate, channels):
        import sounddevice as sd
        # Callback mode: blocking reads of 2048 frames dropped audio over WASAPI
        blocks = queue.Queue()
        stream = sd.InputStream(device=self.index, samplerate=samplerate, channels=channels,
                                dtype="float32", extra_settings=sd.WasapiSettings(auto_convert=True),
                                callback=lambda data, frames, t, status: blocks.put(data.copy()))
        pending = np.zeros((0, channels), dtype="float32")

        def record(numframes):
            nonlocal pending
            while len(pending) < numframes:
                pending = np.concatenate((pending, blocks.get(timeout=2)))
            data, pending = pending[:numframes], pending[numframes:]
            return data

        stream.start()
        try:
            yield types.SimpleNamespace(record=record)
        finally:
            stream.stop()
            stream.close()

class RawRecorder(threading.Thread):
    """
    Helper thread to record a single device to a WAV file.
    """
    def __init__(self, device, filepath, samplerate=44100, channels=2, pause_event=None):
        super().__init__()
        self.device = device
        self.filepath = filepath
        self.samplerate = samplerate
        self.channels = channels
        self.stop_event = threading.Event()
        # shared by all recorders of one recording, so mic and system audio pause together
        self.pause_event = pause_event or threading.Event()
        self.error = None
        self.frames = 0  # written so far, kept if the device is lost midway
        self.peak = 0.0  # loudest sample written, to spot a muted source
        # set when the device delivers its first audio: some (a Jabra Speak2
        # waking up) take over a second after being opened
        self.started = threading.Event()

    def _probe_params(self):
        """Find working (samplerate, channels) for this device."""
        channels = self.channels
        if hasattr(self.device, 'channels'):
            channels = min(self.channels, self.device.channels)

        # requested values first, fallbacks after (dict keeps order, drops dupes)
        rates = dict.fromkeys([self.samplerate, 48000, 44100])
        channel_options = dict.fromkeys([channels, 1])

        failures = []
        for sr in rates:
            for ch in channel_options:
                try:
                    with self.device.recorder(samplerate=sr, channels=ch):
                        return sr, ch
                except Exception as e:
                    # soundcard raises a bare AssertionError for some mics, keep the type visible
                    failures.append(f"  {sr}Hz/{ch}ch: {str(e) or type(e).__name__}")

        if not isinstance(self.device, PortAudioDevice):
            fallback = PortAudioDevice.find(self.device.name)
            if fallback:
                print(f"soundcard can't open '{self.device.name}', trying PortAudio")
                self.device = fallback
                return self._probe_params()

        raise Exception(
            f"Device '{self.device.name}' rejected all parameter combinations:\n"
            + "\n".join(failures)
        )

    def probe(self):
        self.samplerate, self.channels = self._probe_params()

    def run(self):
        try:
            samplerate, channels = self.samplerate, self.channels
            # float, not the 16 bit default: normalizing a quiet mic later
            # would otherwise lift the quantization noise along with the voice
            with sf.SoundFile(self.filepath, mode='w', samplerate=samplerate, channels=channels,
                              subtype='FLOAT') as f_wav:
                with self.device.recorder(samplerate=samplerate, channels=channels) as mic:
                    while not self.stop_event.is_set():
                        data = mic.record(numframes=2048)
                        self.started.set()
                        if self.pause_event.is_set():
                            # keep reading while paused, otherwise the device buffer
                            # fills up and old audio comes out after resuming
                            continue
                        f_wav.write(data)
                        self.frames += len(data)
                        if len(data):
                            self.peak = max(self.peak, float(np.abs(data).max()))
        except Exception as e:
            # an unplugged device ends up here, the WAV keeps what was written
            self.error = str(e) or type(e).__name__

    def stop(self):
        self.stop_event.set()
        self.join()

class AudioRecorder(threading.Thread):
    """
    Orchestrates recording from Microphone, Loopback, or Both.
    """
    def __init__(self, mic_id, source_mode, output_folder, output_format="mp3",
                 normalize=False, mono=False, on_finish_callback=None, on_progress=None,
                 on_notice=None, loopback_id=DEFAULT, on_warning=None, on_audio_started=None):
        super().__init__()
        self.mic_id = mic_id or DEFAULT
        self.loopback_id = loopback_id or DEFAULT
        self.source_mode = source_mode # "mic", "loopback", "both"
        self.output_folder = output_folder
        self.output_format = output_format.lower()
        self.target_rate = None  # None: keep the device rate
        if self.output_format == SPEECH_FORMAT:
            self.output_format, self.target_rate = "flac", SPEECH_RATE
        self.normalize = normalize
        self.mono = mono
        self.callback = on_finish_callback
        self.on_progress = on_progress  # called with 0..1 while saving
        self.on_notice = on_notice  # called with a message if a device is lost
        self.on_warning = on_warning  # called with a message, the recording goes on
        self.on_audio_started = on_audio_started  # called once, when every source delivers audio

        self.recording = False
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.error_message = None
        self.final_filepath = None
        
        # Temp files
        self.temp_files = []
        self.recorders = []

    def _get_device(self, is_loopback):
        if is_loopback:
            return self._get_loopback()
        # looked up once per recording: "both" with the loopback following
        # the mic asks again, and a fallback should warn only once
        if getattr(self, "_mic", None) is None:
            self._mic = self._find_mic()
        return self._mic

    def _output_for_mic(self):
        """The output the mic should match: the chosen one, else the Windows default."""
        if self.loopback_id not in (DEFAULT, MATCH):
            wanted = loopback_output_id(self.loopback_id)
            found = next((s for s in sc.all_speakers() if str(s.id) == wanted), None)
            if found:
                return found
        return sc.default_speaker()

    def _find_auto_mic(self):
        """A plugged-in USB / Bluetooth mic beats the laptop's, whatever Windows
        made the default. With several: the one of the device you listen on,
        then the Windows default, then the first one found."""
        external = [m for m in sc.all_microphones() if is_external(m, capture=True)]
        if not external:
            return sc.default_microphone()
        output = self._output_for_mic()
        family = device_family(output.name, getattr(output, "id", None))
        found = next((m for m in external
                      if family and device_family(m.name, getattr(m, "id", None)) == family), None)
        if found:
            return found
        default = sc.default_microphone()
        found = next((m for m in external if m.id == default.id), None)
        return found or external[0]

    def _find_mic(self):
        if self.mic_id == AUTO:
            return self._find_auto_mic()
        if self.mic_id == MATCH:
            output = self._output_for_mic()
            family = device_family(output.name, getattr(output, "id", None))
            found = next((m for m in sc.all_microphones()
                          if family and device_family(m.name, getattr(m, "id", None)) == family), None)
            if found:
                return found
            # speakers or an HDMI monitor: no mic of their own
            if self.on_warning:
                self.on_warning(f"'{output.name}' has no microphone of its own, "
                                "recording the default microphone instead.")
            return sc.default_microphone()
        if self.mic_id == DEFAULT:
            return sc.default_microphone()
        try:
            return sc.get_microphone(self.mic_id, include_loopback=False)
        except Exception as e:
            available = [m.name for m in sc.all_microphones()]
            raise Exception(
                f"Microphone '{self.mic_id}' not found, is it plugged in? ({e}) "
                f"Available: {available}"
            ) from e

    def _get_loopback(self):
        mics = sc.all_microphones(include_loopback=True)
        loopbacks = [m for m in mics if getattr(m, 'isloopback', True)]

        if self.loopback_id == MATCH:
            mic = self._get_device(is_loopback=False)
            family = device_family(mic.name, getattr(mic, "id", None))
            found = next((m for m in loopbacks
                          if family and device_family(m.name, getattr(m, "id", None)) == family), None)
            if found:
                return found
            # e.g. a USB mic with speakers: no output of its own, record the default one
            if self.on_warning:
                self.on_warning("The microphone has no output of its own, "
                                "recording the default output instead.")
        elif self.loopback_id != DEFAULT:
            found = next((m for m in loopbacks
                          if loopback_output_id(str(m.id)) == loopback_output_id(self.loopback_id)), None)
            if found:
                return found
            raise Exception(
                f"Output device '{self.loopback_id}' not found, is it plugged in? "
                f"Available: {[m.name for m in loopbacks]}"
            )

        default_speaker = sc.default_speaker()
        speaker_id = getattr(default_speaker, "id", None)
        loopback_mic = next((m for m in loopbacks
                             if speaker_id and loopback_output_id(str(m.id)) == speaker_id), None)
        if not loopback_mic:
            loopback_mic = next((m for m in mics if m.name == default_speaker.name), None)
        if not loopback_mic:
            loopback_mic = next((m for m in mics if default_speaker.name in m.name), None)
        if not loopback_mic:
            raise Exception(
                f"No loopback device found for speaker '{default_speaker.name}'. "
                f"Available loopback devices: {[m.name for m in loopbacks]}"
            )
        return loopback_mic

    def _check_silence(self, warned):
        """Warns once per source that stays silent for its first 30 s of
        recording: a muted mic or the wrong output, better known now than at the end."""
        for r in self.recorders:
            if r in warned or r.frames < SILENCE_CHECK_SECONDS * r.samplerate:
                continue
            warned.add(r)
            if r.peak < SILENCE_PEAK and self.on_warning:
                self.on_warning(f"No sound from '{r.device.name}' in the first "
                                f"{SILENCE_CHECK_SECONDS} s. Muted, or the wrong device?")

    def run(self):
        self.recording = True
        self.error_message = None
        self.temp_files = []
        self.recorders = []
        
        try:
            # 1. Setup Recorders
            if self.source_mode == "both":
                # Need two recorders
                dev_mic = self._get_device(is_loopback=False)
                dev_loop = self._get_device(is_loopback=True)
                
                t1 = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
                t2 = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
                self.temp_files = [t1, t2]
                
                self.recorders.append(RawRecorder(dev_mic, t1, pause_event=self.pause_event))
                self.recorders.append(RawRecorder(dev_loop, t2, pause_event=self.pause_event))

            elif self.source_mode == "loopback":
                dev = self._get_device(is_loopback=True)
                t1 = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
                self.temp_files = [t1]
                self.recorders.append(RawRecorder(dev, t1, pause_event=self.pause_event))

            else: # mic
                dev = self._get_device(is_loopback=False)
                t1 = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
                self.temp_files = [t1]
                self.recorders.append(RawRecorder(dev, t1, pause_event=self.pause_event))

            # Probe before starting so both sources start close together.
            # The loopback gets asked for the mic's rate first, so mixing
            # rarely has to resample.
            for r in self.recorders:
                if r is not self.recorders[0]:
                    r.samplerate = self.recorders[0].samplerate
                try:
                    r.probe()
                except Exception as e:
                    raise Exception(f"Recording failed on '{r.device.name}': {e}") from e

            print(f"Starting recording mode: {self.source_mode}")

            # 2. Start Recording
            for r in self.recorders:
                r.start()
            
            # 3. Wait for the stop signal. A recorder only ends on its own when
            # its device is lost, then stop and save what was captured so far.
            warned = set()
            announced = False
            while not self.stop_event.wait(0.1):
                if not announced and all(r.started.is_set() for r in self.recorders):
                    announced = True
                    if self.on_audio_started:
                        self.on_audio_started()
                self._check_silence(warned)
                lost = next((r for r in self.recorders if not r.is_alive()), None)
                if lost:
                    if self.on_notice:
                        self.on_notice(f"Lost '{lost.device.name}', saving recording...")
                    self.stop_event.set()

            # 4. Stop Recording. Fails only if nothing was captured at all.
            for r in self.recorders:
                r.stop()
            failed = next((r for r in self.recorders if r.error), None)
            if failed and not any(r.frames for r in self.recorders):
                raise Exception(f"Recording failed on '{failed.device.name}': {failed.error}")

            # 5. Mix, normalize and encode block by block. Loading a long
            # recording at once needs several GB of RAM (see #7).
            if not os.path.exists(self.output_folder):
                os.makedirs(self.output_folder)

            timestamp = time.strftime("%Y%m%d_%H%M%S")
            filename = f"Recording_{timestamp}.{self.output_format}"
            self.final_filepath = os.path.join(self.output_folder, filename)

            sources = [sf.SoundFile(t) for t in self.temp_files]
            try:
                self._write_output(sources, self.final_filepath)
            finally:
                for s in sources:
                    s.close()

            # saved, but shorter than asked for: the GUI keeps the file and warns
            if failed:
                self.error_message = f"Recording on '{failed.device.name}' stopped early: {failed.error}"

        except Exception as e:
            self.error_message = str(e)
            print(f"Error during recording process: {e}")
        finally:
            self.recording = False
            # Clean up all temp files
            for t in self.temp_files:
                if os.path.exists(t):
                    try:
                        os.remove(t)
                    except: pass
                
            if self.callback:
                self.callback(self.final_filepath, self.error_message)

    def stop(self):
        self.stop_event.set()

    def pause(self):
        """Stops writing audio until resume(). Devices stay open, so resuming is instant."""
        if not self.stop_event.is_set():
            self.pause_event.set()

    def resume(self):
        self.pause_event.clear()

    @property
    def paused(self):
        return self.pause_event.is_set()

    def _plan_mix(self, sources):
        """Output rate, channels and length, plus a read ratio per source.

        The first source (the mic in "both" mode) sets the rate. A source
        that is off by less than 0.5% gets stretched to the full length,
        which fixes clock drift between devices on long recordings instead
        of letting mic and system audio slowly drift apart.
        """
        samplerate = sources[0].samplerate
        channels = max(s.channels for s in sources)
        lengths = [s.frames * samplerate / s.samplerate for s in sources]
        length = int(round(max(lengths)))

        ratios = []
        for s, n in zip(sources, lengths):
            if length and abs(n - length) / length < 0.005:
                ratios.append(s.frames / length)
            else:
                ratios.append(s.samplerate / samplerate)
        return samplerate, channels, length, ratios

    @staticmethod
    def _read_block(source, start, count, ratio):
        """Reads `count` output frames starting at output frame `start`."""
        if ratio == 1:
            source.seek(min(start, source.frames))
            data = source.read(count, dtype='float32', always_2d=True)
        else:
            pos = (start + np.arange(count)) * ratio
            lo = min(int(pos[0]), source.frames)
            hi = min(int(pos[-1]) + 2, source.frames)
            source.seek(lo)
            chunk = source.read(hi - lo, dtype='float32', always_2d=True)
            data = np.zeros((count, source.channels), dtype='float32')
            inside = pos <= hi - 1
            if len(chunk) and inside.any():
                idx = np.arange(lo, hi)
                for c in range(source.channels):
                    data[inside, c] = np.interp(pos[inside], idx, chunk[:, c])
            return data

        if len(data) < count:
            data = np.concatenate((data, np.zeros((count - len(data), data.shape[1]), dtype='float32')))
        return data

    def _mixed_blocks(self, sources, gains=None, block=65536):
        samplerate, channels, length, ratios = self._plan_mix(sources)
        gains = gains or [1.0] * len(sources)
        for start in range(0, length, block):
            count = min(block, length - start)
            mixed = np.zeros((count, channels), dtype='float32')
            for s, ratio, g in zip(sources, ratios, gains):
                # mono into stereo: same signal on both sides
                mixed += g * self._read_block(s, start, count, ratio)
            yield np.clip(mixed, -1.0, 1.0)

    def _write_output(self, sources, path):
        samplerate, channels, length, _ = self._plan_mix(sources)
        per_source = self.normalize and len(sources) > 1

        # progress over all passes: per-source peaks, mix peak, final write.
        # Encoding is far slower than scanning for peaks, so it counts more
        # (measured on a 30 min recording: mp3 ~25x, wav/flac ~3x a scan)
        # (resampling to 16 kHz makes a FLAC write ~3.4x slower: ~10x a scan)
        write_cost = 25 if self.output_format == "mp3" else 10 if self.target_rate else 3
        total = length * write_cost
        if self.normalize:
            total += length
        if per_source:
            total += sum(s.frames for s in sources)
        done = 0

        def tick(b, cost=1):
            nonlocal done
            done += len(b) * cost
            if self.on_progress and total:
                self.on_progress(min(done / total, 1.0))
            return b

        source_gains = None
        if per_source:
            # Level mic and system audio first, otherwise loud system audio
            # sets the peak and a quiet mic stays quiet in the mix
            source_gains = []
            for s in sources:
                s.seek(0)
                peak = max((np.abs(tick(b)).max() for b in s.blocks(65536, dtype='float32')), default=0)
                source_gains.append(1.0 / peak if peak > 0 else 1.0)

        blocks = lambda: self._mixed_blocks(sources, source_gains)
        if self.mono and channels > 1:
            channels = 1
            blocks = lambda: (b.mean(axis=1, keepdims=True) for b in self._mixed_blocks(sources, source_gains))

        gain = 1.0
        if self.normalize:
            peak = max((np.abs(tick(b)).max() for b in blocks()), default=0)
            if peak > 0:
                gain = 0.99 / peak

        if self.output_format == "mp3":
            encoder = lameenc.Encoder()
            encoder.set_bit_rate(MP3_BITRATE[min(channels, 2)])
            encoder.set_in_sample_rate(samplerate)
            encoder.set_channels(channels)
            encoder.set_quality(2)
            with open(path, "wb") as f_mp3:
                for b in blocks():
                    tick(b, write_cost)
                    pcm = (b * gain * 32767).clip(-32768, 32767).astype(np.int16)
                    f_mp3.write(encoder.encode(pcm.tobytes()))
                f_mp3.write(encoder.flush())
        else:
            # WAV or FLAC, soundfile picks the container from the extension
            out_rate = samplerate
            if self.target_rate and samplerate > self.target_rate:
                out_rate = self.target_rate
            down = Downsampler(samplerate, out_rate, channels) if out_rate != samplerate else None
            with sf.SoundFile(path, 'w', samplerate=out_rate, channels=channels) as f_out:
                for b in blocks():
                    b = tick(b, write_cost) * gain
                    if down:
                        # the filter can overshoot a normalized peak a little: clip,
                        # libsndfile would wrap around when converting to 16 bit
                        b = np.clip(down.process(b), -1.0, 1.0)
                    if len(b):
                        f_out.write(b)
                if down:
                    tail = np.clip(down.finish(length), -1.0, 1.0)
                    if len(tail):
                        f_out.write(tail)

def get_devices(include_loopback=False):
    try:
        devices = sc.all_microphones(include_loopback=include_loopback)
        return [{"id": d.id, "name": d.name} for d in devices]
    except Exception as e:
        print(f"Error fetching devices: {e}")
        return []

def get_outputs():
    """Output devices that can be recorded through loopback."""
    try:
        return [{"id": d.id, "name": d.name} for d in sc.all_speakers()]
    except Exception as e:
        print(f"Error fetching output devices: {e}")
        return []

def default_device_names():
    """(default mic, default output) names for the menus, None if unknown."""
    names = []
    for get in (sc.default_microphone, sc.default_speaker):
        try:
            names.append(get().name)
        except Exception:
            names.append(None)
    return tuple(names)
