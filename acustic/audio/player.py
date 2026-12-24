# -*- coding: utf-8 -*-
"""
Воспроизведение с цепочкой бэкендов и честным концом.

QtMultimedia -> sounddevice -> системный плеер.
Громкость и мьют применяются в реальном времени; системный бэкенд при мьюте
останавливает звук, потому что управлять громкостью чужого плеера нельзя.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from ..qt import QtCore, Signal, BACKEND
from ..audio.wavio import read_wav, WavReadError

_HAVE_QT = False
_QT_ERROR = ""
try:
    if BACKEND == "PySide6":
        from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
    elif BACKEND == "PySide2":
        from PySide2.QtMultimedia import QMediaPlayer, QMediaContent
    else:
        from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
    _HAVE_QT = True
except Exception as exc:
    _QT_ERROR = str(exc)

_HAVE_SD = False
_SD_ERROR = ""
try:
    import sounddevice as _sd
    _HAVE_SD = True
except Exception as exc:
    _SD_ERROR = str(exc)


def _system_command():
    if sys.platform.startswith("win"):
        try:
            import winsound  # noqa: F401
            return ["winsound"]
        except Exception:
            return []
    for name in ("paplay", "aplay", "ffplay", "afplay"):
        found = shutil.which(name)
        if found:
            if name == "ffplay":
                return [found, "-nodisp", "-autoexit", "-loglevel", "quiet"]
            return [found]
    return []


def probe_backends():
    return [
        ("QtMultimedia", _HAVE_QT, _QT_ERROR),
        ("sounddevice", _HAVE_SD, _SD_ERROR),
        ("system", bool(_system_command()), "" if _system_command() else "нет системного плеера"),
    ]


def file_duration(path):
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            if rate > 0:
                return wf.getnframes() / float(rate)
    except Exception:
        pass
    try:
        return float(read_wav(path).duration) or None
    except Exception:
        return None


def _enum_value(cls, group, name):
    holder = getattr(cls, group, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    if hasattr(cls, name):
        return getattr(cls, name)
    return None


class AudioPlayer(QtCore.QObject):
    positionChanged = Signal(float)
    playingChanged = Signal(bool)
    errorOccurred = Signal(str)
    volumeChanged = Signal(float)
    mutedChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._backend = None
        self._reason = ""
        self._volume = 0.8
        self._muted = False
        self._playing = False
        self._stopping = False
        self._start = 0.0
        self._end = None
        self._loop = False
        self._path = None
        self._tmp = None
        self._proc = None
        self._sd_stream = None
        self._sd_data = None
        self._sd_index = [0]
        self._sd_sr = 0
        self._qt_player = None
        self._qt_out = None
        self._qt_pending = None
        self._clock = QtCore.QElapsedTimer()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._init_backend()

    # ---------- бэкенд ----------

    def _init_backend(self):
        if _HAVE_QT:
            try:
                self._qt_player = QMediaPlayer(self)
                if BACKEND == "PySide6":
                    self._qt_out = QAudioOutput(self)
                    self._qt_player.setAudioOutput(self._qt_out)
                self._qt_loaded = _enum_value(QMediaPlayer, "MediaStatus", "LoadedMedia")
                self._qt_buffered = _enum_value(QMediaPlayer, "MediaStatus", "BufferedMedia")
                self._qt_end = _enum_value(QMediaPlayer, "MediaStatus", "EndOfMedia")
                self._qt_stopped = _enum_value(QMediaPlayer, "PlaybackState", "StoppedState")
                self._qt_player.mediaStatusChanged.connect(self._on_qt_status)
                if hasattr(self._qt_player, "playbackStateChanged"):
                    self._qt_player.playbackStateChanged.connect(self._on_qt_state)
                if hasattr(self._qt_player, "errorOccurred"):
                    self._qt_player.errorOccurred.connect(self._on_qt_error)
                elif hasattr(self._qt_player, "error"):
                    self._qt_player.error.connect(self._on_qt_error)
                self._backend = "qt"
                self._apply_volume()
                return
            except Exception as exc:
                self._reason = "QtMultimedia: " + str(exc)
                self._qt_player = None
        if _HAVE_SD:
            self._backend = "sounddevice"
            return
        if _system_command():
            self._backend = "system"
            return
        self._backend = None
        self._reason = self._reason or "нет ни одного аудио-бэкенда"

    @property
    def backend_name(self):
        return self._backend or "нет"

    @property
    def supports_volume(self):
        return self._backend in ("qt", "sounddevice")

    @property
    def available(self):
        return self._backend is not None

    @property
    def error_text(self):
        return self._reason

    @property
    def playing(self):
        return self._playing

    # ---------- громкость и мьют ----------

    def volume(self):
        return self._volume

    def muted(self):
        return self._muted

    def set_volume(self, value):
        self._volume = max(0.0, min(1.0, float(value)))
        self._apply_volume()
        self.volumeChanged.emit(self._volume)

    def set_muted(self, muted):
        self._muted = bool(muted)
        self._apply_volume()
        self.mutedChanged.emit(self._muted)
        if self._muted and self._backend == "system" and self._playing:
            self.stop()

    def _apply_volume(self):
        if self._backend == "qt" and self._qt_player is not None:
            value = 0.0 if self._muted else self._volume
            try:
                if self._qt_out is not None:
                    self._qt_out.setVolume(value)
                else:
                    self._qt_player.setVolume(int(round(value * 100)))
            except Exception:
                pass

    # ---------- воспроизведение ----------

    def play(self, path, start=0.0, end=None, loop=False):
        if self._backend is None:
            self.errorOccurred.emit("Звук недоступен: " + (self._reason or "нет бэкенда"))
            return False
        path = Path(path)
        if not path.is_file():
            self.errorOccurred.emit("Файл не найден: " + str(path))
            return False

        self.stop()
        total = file_duration(path)
        self._path = path
        self._start = max(0.0, float(start))
        if total:
            self._start = min(self._start, max(0.0, total - 0.02))
        wanted = float(end) if end is not None else total
        if wanted is not None and total:
            wanted = min(wanted, total)
        self._end = wanted
        self._loop = bool(loop)

        if self._backend == "system" and self._end is None:
            self.errorOccurred.emit("Не удалось определить длительность файла — "
                                    "системный плеер не остановится сам")
            return False
        if self._end is not None and self._end - self._start < 0.005:
            self.errorOccurred.emit("Слишком короткий интервал для воспроизведения")
            return False

        if self._backend == "qt":
            ok = self._qt_play(path)
        elif self._backend == "sounddevice":
            ok = self._sd_play(path)
        else:
            ok = self._system_play(path)
        if not ok:
            return False

        self._playing = True
        self._timer.start()
        self.playingChanged.emit(True)
        self.positionChanged.emit(self._start)
        return True

    def stop(self):
        if self._stopping:
            return
        was = self._playing
        # Сначала снимаем флаг: синхронный playbackStateChanged(StoppedState)
        # не должен принимать остановку за конец цикла и перезапускать звук.
        self._playing = False
        self._stopping = True
        self._timer.stop()
        self._qt_pending = None
        try:
            if self._qt_player is not None:
                try:
                    self._qt_player.stop()
                except Exception:
                    pass
            if self._sd_stream is not None:
                try:
                    self._sd_stream.stop()
                    self._sd_stream.close()
                except Exception:
                    pass
                self._sd_stream = None
            if self._backend == "system":
                self._system_stop()
            self._sd_index = [0]
            self._sd_data = None
        finally:
            self._stopping = False
        if was:
            self.playingChanged.emit(False)

    def position(self):
        if self._backend == "qt" and self._qt_player is not None:
            try:
                value = self._qt_player.position() / 1000.0
            except Exception:
                value = self._start
        elif self._backend == "sounddevice":
            value = self._start + self._sd_index[0] / float(max(1, self._sd_sr))
        elif self._backend == "system":
            value = self._start + (self._clock.elapsed() / 1000.0
                                   if self._clock.isValid() else 0.0)
        else:
            value = 0.0
        if self._end is not None:
            value = min(value, self._end)
        return max(0.0, value)

    # ---------- бэкенды ----------

    def _qt_play(self, path):
        url = QtCore.QUrl.fromLocalFile(str(path.resolve()))
        try:
            if BACKEND == "PySide6":
                self._qt_player.setSource(url)
            else:
                self._qt_player.setMedia(QMediaContent(url))
            self._qt_player.play()
            self._qt_pending = int(round(self._start * 1000))
            if self._qt_pending:
                self._qt_player.setPosition(self._qt_pending)
        except Exception as exc:
            self.errorOccurred.emit(str(exc))
            return False
        return True

    def _on_qt_status(self, status):
        if self._stopping or not self._playing:
            return
        if self._qt_pending is not None and (status == self._qt_loaded or status == self._qt_buffered):
            try:
                self._qt_player.setPosition(self._qt_pending)
            except Exception:
                pass
            self._qt_pending = None
        if status == self._qt_end:
            if self._loop:
                self._restart()
            else:
                self.stop()

    def _on_qt_state(self, state):
        # Завершение цикла обрабатывается в _on_qt_status (EndOfMedia), чтобы
        # не перезапускать воспроизведение дважды и не путать stop() с концом.
        return

    def _on_qt_error(self, *args):
        text = ""
        for value in args:
            if isinstance(value, str) and value:
                text = value
        self._playing = False
        self._timer.stop()
        if self._qt_player is not None and not self._stopping:
            try:
                self._qt_player.stop()
            except Exception:
                pass
        self._qt_pending = None
        self.errorOccurred.emit(text or "Ошибка QtMultimedia")

    def _sd_play(self, path):
        try:
            audio = read_wav(path)
        except WavReadError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        sr = audio.sample_rate
        a = int(self._start * sr)
        b = int(self._end * sr) if self._end is not None else audio.data.size
        b = min(b, audio.data.size)
        if b <= a:
            return False
        self._sd_data = np.ascontiguousarray(audio.data[a:b], dtype=np.float32)
        self._sd_index = [0]
        self._sd_sr = sr

        def callback(outdata, frames, time_info, status):
            idx = self._sd_index[0]
            chunk = self._sd_data[idx:idx + frames]
            n = len(chunk)
            vol = 0.0 if self._muted else self._volume
            outdata[:n, 0] = chunk * vol
            if n < frames:
                outdata[n:, 0] = 0.0
            self._sd_index[0] = idx + frames

        try:
            self._sd_stream = _sd.OutputStream(samplerate=sr, channels=1, callback=callback)
            self._sd_stream.start()
        except Exception as exc:
            self._sd_stream = None
            self.errorOccurred.emit("sounddevice: " + str(exc))
            return False
        return True

    def _system_play(self, path):
        try:
            audio = read_wav(path)
        except WavReadError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        end = self._end if self._end is not None else audio.duration
        slice_data = audio.slice(self._start, end)
        if slice_data.size == 0:
            return False
        from ..synth.wavwrite import write_wav
        handle = tempfile.NamedTemporaryFile(prefix="acustic_preview_{}_".format(os.getpid()),
                                             suffix=".wav", delete=False)
        self._tmp = Path(handle.name)
        handle.close()
        try:
            write_wav(self._tmp, [slice_data], audio.sample_rate)
        except Exception as exc:
            self.errorOccurred.emit("не удалось записать временный WAV: " + str(exc))
            return False
        cmd = _system_command()
        try:
            if cmd and cmd[0] == "winsound":
                import winsound
                winsound.PlaySound(str(self._tmp), winsound.SND_ASYNC | winsound.SND_FILENAME)
            elif cmd:
                self._proc = subprocess.Popen(cmd + [str(self._tmp)],
                                              stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)
            else:
                return False
        except Exception as exc:
            self.errorOccurred.emit("системный плеер: " + str(exc))
            return False
        self._clock.restart()
        return True

    def _system_stop(self):
        cmd = _system_command()
        try:
            if cmd and cmd[0] == "winsound":
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            elif self._proc is not None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=1.0)
                except Exception:
                    pass
        except Exception:
            pass
        self._proc = None
        if self._tmp is not None:
            try:
                self._tmp.unlink()
            except OSError:
                pass
            self._tmp = None

    # ---------- тик ----------

    def _restart(self):
        path, start, end = self._path, self._start, self._end
        self.play(path, start=start, end=end, loop=True)

    def _tick(self):
        pos = self.position()
        self.positionChanged.emit(pos)
        if self._backend == "sounddevice" and self._sd_data is not None:
            if self._sd_index[0] >= len(self._sd_data):
                if self._loop:
                    self._restart()
                else:
                    self.stop()
                return
        if self._backend == "system" and self._proc is not None:
            if self._proc.poll() is not None:
                if self._loop:
                    self._restart()
                else:
                    self.stop()
                return
        if self._end is not None and pos >= self._end - 0.012:
            if self._loop:
                self._restart()
            else:
                self.stop()
