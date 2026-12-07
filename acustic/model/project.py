# -*- coding: utf-8 -*-
"""Контроллер проекта: данные, сохранение, CSV, CRUD, отмена."""

import re
import shutil
from pathlib import Path

from . import json_store
from .schema import (Project, demo_project, ClassNode, Representative, Recording,
                     Marking, new_id, MARKING_SOURCES)
from ..io import csvio, validate
from ..audio.wavinfo import read_wav_info

UNDO_LIMIT = 60


class ProjectController:
    def __init__(self):
        self.project = None
        self.folder = None
        self.last_saved = None
        self._undo = []
        self._redo = []

    @property
    def is_open(self):
        return self.project is not None and self.folder is not None

    def title(self):
        return "acustic" if not self.is_open else "acustic — " + self.project.name

    def stats(self):
        return {} if self.project is None else self.project.stats()

    def _require_open(self):
        if not self.is_open:
            raise RuntimeError("Проект не открыт")

    def touch(self, clear_plan=True):
        self._require_open()
        if clear_plan:
            self.project.plan = {}
            self.project.coverage = {}
        self.save()

    # ---------- отмена ----------

    def clear_history(self):
        self._undo = []
        self._redo = []

    def _snapshot(self):
        return {
            "classes": self.project.to_dict()["classes"],
            "representatives": self.project.to_dict()["representatives"],
            "recordings": self.project.to_dict()["recordings"],
            "markings": self.project.to_dict()["markings"],
            "scenarios": self.project.to_dict()["scenarios"],
        }

    def _push(self, label):
        if not self.is_open:
            return
        self._undo.append((label, self._snapshot()))
        if len(self._undo) > UNDO_LIMIT:
            self._undo.pop(0)
        self._redo = []

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def undo_label(self):
        return self._undo[-1][0] if self._undo else ""

    def redo_label(self):
        return self._redo[-1][0] if self._redo else ""

    def _restore(self, snap):
        self.project.classes = [ClassNode(**c) for c in snap["classes"]]
        self.project.representatives = [Representative(**r) for r in snap["representatives"]]
        self.project.recordings = [Recording(**r) for r in snap["recordings"]]
        self.project.markings = [Marking(**m) for m in snap["markings"]]
        self.project.scenarios = [Scenario_restore(s) for s in snap["scenarios"]]

    def undo(self):
        if not self._undo:
            return None
        label, snap = self._undo.pop()
        self._redo.append((label, self._snapshot()))
        self._restore(snap)
        self.save()
        return label

    def redo(self):
        if not self._redo:
            return None
        label, snap = self._redo.pop()
        self._undo.append((label, self._snapshot()))
        self._restore(snap)
        self.save()
        return label

    # ---------- проект ----------

    def create(self, folder, name=None, demo=False):
        folder = Path(folder)
        json_store.init_folder(folder)
        if json_store.is_project_folder(folder):
            raise json_store.StoreError("В папке уже есть проект. Откройте его.")
        proj = demo_project() if demo else Project(name=name or folder.name)
        if name:
            proj.name = name
        self.project = proj
        self.folder = folder
        self.clear_history()
        self.save()
        return proj

    def open(self, folder):
        folder = Path(folder)
        self.project = json_store.load(folder)
        self.folder = folder
        self.last_saved = self.project.modified
        self.clear_history()
        return self.project

    def save(self):
        if not self.is_open:
            return None
        path = json_store.save(self.folder, self.project)
        self.last_saved = self.project.modified
        return path

    def close(self):
        if self.is_open:
            self.save()
        self.project = None
        self.folder = None
        self.clear_history()

    # ---------- пути ----------

    def resolve_recording_path(self, recording):
        self._require_open()
        path = Path(recording.file)
        if not path.is_absolute():
            path = self.folder / path
        return path

    def recording_signature(self, recording):
        path = self.resolve_recording_path(recording)
        try:
            stat = path.stat()
            return (str(path), int(stat.st_mtime), int(stat.st_size))
        except OSError:
            return (str(path), 0, 0)

    # ---------- классы ----------

    def class_items(self):
        self._require_open()
        return [(c.id, self.project.class_path(c.id)) for c in self.project.classes]

    def leaf_class_items(self):
        self._require_open()
        return [(c.id, self.project.class_path(c.id)) for c in self.project.leaf_classes()]

    def ensure_class(self, class_id, name=None):
        self._require_open()
        class_id = class_id or "unassigned"
        node = self.project.find_class(class_id)
        if node is None:
            node = ClassNode(class_id, name or class_id)
            self.project.classes.append(node)
        return node

    def add_class(self, class_id, name, parent="", aliases=""):
        self._require_open()
        class_id = class_id.strip()
        name = name.strip()
        if not class_id or not name:
            raise ValueError("ID и название класса не могут быть пустыми")
        if self.project.find_class(class_id) is not None:
            raise ValueError("Класс с таким ID уже существует: " + class_id)
        if parent and self.project.find_class(parent) is None:
            raise ValueError("Родительский класс не найден: " + parent)
        self._push("Добавление класса")
        self.project.classes.append(ClassNode(class_id, name, parent, aliases))
        self.touch()
        return class_id

    def update_class(self, class_id, name=None, parent=None, aliases=None):
        self._require_open()
        node = self.project.find_class(class_id)
        if node is None:
            raise ValueError("Класс не найден: " + class_id)
        self._push("Изменение класса")
        if name is not None:
            if not name.strip():
                raise ValueError("Название класса не может быть пустым")
            node.name = name.strip()
        if aliases is not None:
            node.aliases = aliases.strip()
        if parent is not None:
            if parent == class_id:
                raise ValueError("Класс не может быть родителем самому себе")
            if parent and parent in self.project.descendants(class_id):
                raise ValueError("Нельзя переместить класс внутрь собственного поддерева")
            if parent and self.project.find_class(parent) is None:
                raise ValueError("Родительский класс не найден: " + parent)
            node.parent = parent
        self.touch()

    def delete_class(self, class_id):
        self._require_open()
        if self.project.find_class(class_id) is None:
            return {"removed": 0}
        self._push("Удаление класса")
        removed = set(self.project.descendants(class_id))
        self.ensure_class("unassigned", "Без класса")
        rep_ids = {r.id for r in self.project.representatives if r.class_id in removed}
        for rep in self.project.representatives:
            if rep.class_id in removed:
                rep.class_id = "unassigned"
        self.project.markings = [m for m in self.project.markings
                                 if m.representative_id not in rep_ids or True]
        self.project.classes = [c for c in self.project.classes if c.id not in removed]
        self.project.scenarios = [s for s in self.project.scenarios
                                  if not any(cid in removed for cid in s.classes)]
        self.touch()
        return {"removed": len(removed)}

    # ---------- представители ----------

    def _slug(self, text, existing):
        base = re.sub(r"[^a-zA-Z0-9_\-]+", "_", text).strip("_").lower() or "rep"
        candidate, index = base, 2
        while candidate in existing:
            candidate = "{}_{}".format(base, index)
            index += 1
        return candidate

    def add_representative(self, name, class_id, weight=1.0, gain_db=0.0, license="", note=""):
        self._require_open()
        name = name.strip()
        if not name:
            raise ValueError("Название представителя не может быть пустым")
        self.ensure_class(class_id or "unassigned")
        self._push("Добавление представителя")
        existing = {r.id for r in self.project.representatives}
        rep = Representative(self._slug(name, existing), name, class_id or "unassigned",
                             float(weight), float(gain_db), license, note)
        self.project.representatives.append(rep)
        self.touch()
        return rep

    def update_representative(self, rep_id, **fields):
        self._require_open()
        rep = self.project.find_representative(rep_id)
        if rep is None:
            raise ValueError("Представитель не найден: " + rep_id)
        self._push("Изменение представителя")
        if "name" in fields and fields["name"].strip():
            rep.name = fields["name"].strip()
        if "class_id" in fields:
            self.ensure_class(fields["class_id"] or "unassigned")
            rep.class_id = fields["class_id"] or "unassigned"
        if "weight" in fields:
            rep.weight = max(0.0, float(fields["weight"]))
        if "gain_db" in fields:
            rep.gain_db = float(fields["gain_db"])
        if "license" in fields:
            rep.license = str(fields["license"])
        if "note" in fields:
            rep.note = str(fields["note"])
        self.touch()
        return rep

    def delete_representatives(self, rep_ids):
        self._require_open()
        ids = set(rep_ids)
        if not ids:
            return 0
        self._push("Удаление представителей")
        before = len(self.project.representatives)
        self.project.representatives = [r for r in self.project.representatives if r.id not in ids]
        self.project.markings = [m for m in self.project.markings if m.representative_id not in ids]
        self.touch()
        return before - len(self.project.representatives)

    # ---------- записи ----------

    def add_recording_from_file(self, source, copy=True):
        self._require_open()
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError("Файл не найден: " + str(source))
        self._push("Добавление записи")
        assets = self.folder / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        target = assets / source.name
        if target.exists():
            try:
                same = target.resolve() == source.resolve()
            except OSError:
                same = False
            if not same:
                index = 2
                while target.exists():
                    target = assets / "{}_{}{}".format(source.stem, index, source.suffix)
                    index += 1
        if copy:
            try:
                same = target.resolve() == source.resolve()
            except OSError:
                same = False
            if not same:
                shutil.copy2(source, target)
        info = read_wav_info(target)
        note = source.name
        if info["error"]:
            note += " | не удалось прочитать WAV: " + info["error"]
        existing = {r.id for r in self.project.recordings}
        rec = Recording(self._slug(source.stem, existing), "assets/" + target.name,
                        info["duration_s"], info["sample_rate"] or 44100, "", note)
        self.project.recordings.append(rec)
        self.touch()
        return rec

    def delete_recordings(self, rec_ids):
        self._require_open()
        ids = set(rec_ids)
        if not ids:
            return 0
        self._push("Удаление записей")
        before = len(self.project.recordings)
        self.project.recordings = [r for r in self.project.recordings if r.id not in ids]
        self.project.markings = [m for m in self.project.markings if m.recording_id not in ids]
        self.touch()
        return before - len(self.project.recordings)

    # ---------- разметка ----------

    def _check_times(self, recording, onset, offset):
        onset = float(onset)
        offset = float(offset)
        if onset < 0:
            raise ValueError("Начало не может быть отрицательным")
        if offset <= onset:
            raise ValueError("Конец должен быть больше начала")
        duration = float(recording.duration_s or 0.0)
        if duration > 0 and offset > duration:
            offset = duration
            if offset <= onset:
                raise ValueError("Интервал выходит за длительность записи")
        return round(onset, 4), round(offset, 4)

    def add_marking(self, recording_id, representative_id, onset, offset,
                    confidence=1.0, source="manual", note=""):
        self._require_open()
        rec = self.project.find_recording(recording_id)
        if rec is None:
            raise ValueError("Запись не найдена: " + str(recording_id))
        rep = self.project.find_representative(representative_id)
        if rep is None:
            raise ValueError("Представитель не найден: " + str(representative_id))
        onset, offset = self._check_times(rec, onset, offset)
        self._push("Добавление разметки")
        mark = Marking(new_id("mk"), recording_id, representative_id, onset, offset,
                       float(confidence), source if source in MARKING_SOURCES else "manual", note)
        self.project.markings.append(mark)
        self.touch()
        return mark

    def add_markings_bulk(self, recording_id, representative_id, intervals,
                          confidence=0.75, source="auto", note="auto"):
        self._require_open()
        rec = self.project.find_recording(recording_id)
        rep = self.project.find_representative(representative_id)
        if rec is None or rep is None:
            raise ValueError("Запись или представитель не найдены")
        prepared = []
        for onset, offset in intervals:
            try:
                prepared.append(self._check_times(rec, onset, offset))
            except ValueError:
                continue
        if not prepared:
            return 0
        self._push("Авто-разметка")
        for a, b in prepared:
            self.project.markings.append(
                Marking(new_id("mk"), recording_id, representative_id, a, b,
                        float(confidence), source, note))
        self.touch()
        return len(prepared)

    def replace_markings(self, recording_id, representative_id, intervals,
                         confidence=0.75, source="auto", note="auto"):
        self._require_open()
        rec = self.project.find_recording(recording_id)
        rep = self.project.find_representative(representative_id)
        if rec is None or rep is None:
            raise ValueError("Запись или представитель не найдены")
        prepared = []
        for onset, offset in intervals:
            try:
                prepared.append(self._check_times(rec, onset, offset))
            except ValueError:
                continue
        self._push("Замена разметки")
        self.project.markings = [m for m in self.project.markings
                                 if not (m.recording_id == recording_id
                                         and m.representative_id == representative_id)]
        for a, b in prepared:
            self.project.markings.append(
                Marking(new_id("mk"), recording_id, representative_id, a, b,
                        float(confidence), source, note))
        self.touch()
        return len(prepared)

    def update_marking(self, marking_id, **fields):
        self._require_open()
        mark = self.project.find_marking(marking_id)
        if mark is None:
            raise ValueError("Разметка не найдена")
        rec = self.project.find_recording(mark.recording_id)
        onset = fields.get("onset", mark.onset)
        offset = fields.get("offset", mark.offset)
        onset, offset = self._check_times(rec, onset, offset)
        self._push("Изменение разметки")
        mark.onset = onset
        mark.offset = offset
        if "representative_id" in fields:
            if self.project.find_representative(fields["representative_id"]) is None:
                raise ValueError("Представитель не найден")
            mark.representative_id = fields["representative_id"]
        if "confidence" in fields:
            mark.confidence = max(0.0, min(1.0, float(fields["confidence"])))
        if "note" in fields:
            mark.note = str(fields["note"])
        if "source" in fields and fields["source"] in MARKING_SOURCES:
            mark.source = fields["source"]
        self.touch()
        return mark

    def delete_markings(self, marking_ids):
        self._require_open()
        ids = set(marking_ids)
        if not ids:
            return 0
        self._push("Удаление разметки")
        before = len(self.project.markings)
        self.project.markings = [m for m in self.project.markings if m.id not in ids]
        self.touch()
        return before - len(self.project.markings)

    def clear_markings(self, recording_id):
        self._require_open()
        self._push("Очистка разметки записи")
        before = len(self.project.markings)
        self.project.markings = [m for m in self.project.markings
                                 if m.recording_id != recording_id]
        self.touch()
        return before - len(self.project.markings)

    # ---------- CSV ----------

    def export_csv(self, folder):
        self._require_open()
        return csvio.write_all(self.project, folder)

    def check_csv(self, kind, path):
        table = csvio.read_table(path)
        handler = {
            "taxonomy": validate.validate_taxonomy,
            "representatives": validate.validate_representatives,
            "recordings": validate.validate_recordings,
            "markings": validate.validate_markings,
        }.get(kind)
        if handler is None:
            raise ValueError("Неизвестный тип CSV: " + str(kind))
        return handler(table, self.project)

    def apply_csv(self, kind, report):
        if not self.is_open or report is None or not report.ok:
            return None
        self._push("Импорт CSV")
        handler = {
            "taxonomy": validate.apply_taxonomy,
            "representatives": validate.apply_representatives,
            "recordings": validate.apply_recordings,
            "markings": validate.apply_markings,
        }[kind]
        result = handler(self.project, report.rows)
        self.touch()
        return result


def Scenario_restore(data):
    from .schema import Scenario
    return Scenario(**{k: v for k, v in data.items() if k in ("id", "classes", "mass")})
