# -*- coding: utf-8 -*-
"""Фоновые потоки: рендер сцен и сборка архива."""

import time

from .qt import QtCore, Signal
from .model.schema import new_id
from .synth.render import (SceneRenderer, RenderError, write_events_csv,
                           write_manifest, renders_dir)
from .synth.wavwrite import write_wav
from .io.exporter import build_zip


class RenderWorker(QtCore.QThread):
    progress = Signal(int, int, str)
    log = Signal(str)
    job_added = Signal(dict)
    finished_all = Signal(bool, str)

    def __init__(self, controller, engine, cfg, scenes, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.engine = engine
        self.cfg = cfg
        self.scenes = scenes
        self.cancelled = False

    def request_cancel(self):
        self.cancelled = True

    def run(self):
        renderer = SceneRenderer(self.controller, self.engine, self.cfg)
        done = 0
        for scene in self.scenes:
            if self.cancelled:
                break
            self.log.emit("Сцена {}: подготовка".format(scene["id"]))
            job = {
                "id": new_id("job"),
                "scene_id": scene["id"],
                "engine": self.engine.id,
                "sr": int(self.cfg.get("sample_rate", 24000)),
                "status": "running",
                "bytes": 0,
                "ms": 0,
                "log": [],
                "files": {},
            }
            started = time.time()
            try:
                result = renderer.render(
                    scene,
                    on_progress=lambda a, b, sid=scene["id"]: self.progress.emit(
                        done, len(self.scenes), "{}: источник {}/{}".format(sid, a, b)))
                folder = renders_dir(self.controller)
                wav_path = folder / (scene["id"] + ".wav")
                write_wav(wav_path, result["channels"], result["sample_rate"])
                events_path = folder / (scene["id"] + ".events.csv")
                write_events_csv(events_path, scene)
                manifest_path = folder / (scene["id"] + ".manifest.json")
                files = {"wav": wav_path, "events": events_path, "manifest": manifest_path}
                write_manifest(manifest_path, scene, self.cfg, self.engine.id, files,
                               result["sample_rate"])
                job.update({
                    "status": "done",
                    "bytes": wav_path.stat().st_size,
                    "ms": int((time.time() - started) * 1000),
                    "duration": result["duration"],
                    "files": {k: str(v) for k, v in files.items()},
                })
                job["log"].append("WAV: 4 канала, {} Гц".format(result["sample_rate"]))
                self.log.emit("Сцена {}: готово за {} мс".format(scene["id"], job["ms"]))
            except RenderError as exc:
                job["status"] = "error"
                job["error"] = str(exc)
                job["log"].append("Ошибка: " + str(exc))
                self.log.emit("Сцена {}: ошибка — {}".format(scene["id"], exc))
            except Exception as exc:
                job["status"] = "cancelled" if self.cancelled else "error"
                job["error"] = "Отменено" if self.cancelled else str(exc)
                job["log"].append(job["error"])
                self.log.emit("Сцена {}: {}".format(scene["id"], job["error"]))
            done += 1
            self.controller.project.jobs.append(job)
            self.controller.save()
            self.job_added.emit(job)
            self.progress.emit(done, len(self.scenes),
                               "готово {}/{}".format(done, len(self.scenes)))
        self.finished_all.emit(not self.cancelled,
                               "Отменено" if self.cancelled else "Рендер завершён")


class ZipWorker(QtCore.QThread):
    progress = Signal(int, int, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, controller, selection, target, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.selection = selection
        self.target = target

    def run(self):
        try:
            path = build_zip(
                self.controller, self.selection, self.target,
                on_progress=lambda d, t, name: self.progress.emit(d, t, name))
            self.finished_ok.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))
