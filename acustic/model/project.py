# -*- coding: utf-8 -*-
"""Контроллер проекта: данные, сохранение, CSV, CRUD, отмена."""

import copy
import math
import shutil
from pathlib import Path

from . import json_store
from .schema import (Project, demo_project, ClassNode, Representative, Recording,
                     Marking, Collection, Scenario, new_id, MARKING_SOURCES)
from ..io import csvio, validate, sidecar, originals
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
            "collections": self.project.to_dict()["collections"],
            "aliases": dict(self.project.to_dict()["aliases"]),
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
        self.project.collections = [Collection(**c) for c in snap.get("collections", [])]
        self.project.aliases = dict(snap.get("aliases", {}))

    def undo(self):
        if not self._undo:
            return None
        label, snap = self._undo.pop()
        self._redo.append((label, self._snapshot()))
        self._restore(snap)
        self.project.plan = {}
        self.project.coverage = {}
        self.save()
        return label

    def redo(self):
        if not self._redo:
            return None
        label, snap = self._redo.pop()
        self._undo.append((label, self._snapshot()))
        self._restore(snap)
        self.project.plan = {}
        self.project.coverage = {}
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
        self.ensure_collections()
        self.save()
        return proj

    def open(self, folder):
        folder = Path(folder)
        self.project = json_store.load(folder)
        self.folder = folder
        self.last_saved = self.project.modified
        self.clear_history()
        self.ensure_collections()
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

    def collection_root(self, collection):
        root = Path(collection.root or ".")
        return root if root.is_absolute() else (self.folder / root)

    def resolve_recording_path(self, recording):
        self._require_open()
        path = Path(recording.file)
        if path.is_absolute():
            return path
        collection = self.project.find_collection(getattr(recording, "collection_id", ""))
        if collection is not None:
            candidate = self.collection_root(collection) / path
            if candidate.exists():
                return candidate
        return self.folder / path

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

    def add_class(self, class_id, name, *, aliases=""):
        self._require_open()
        class_id = class_id.strip()
        name = name.strip()
        if not class_id or not name:
            raise ValueError("ID и название группы не могут быть пустыми")
        if self.project.find_class(class_id) is not None:
            raise ValueError("Группа с таким ID уже существует: " + class_id)
        self._push("Добавление группы")
        self.project.classes.append(ClassNode(class_id, name, aliases))
        self.touch()
        return class_id

    def update_class(self, class_id, name=None, aliases=None):
        self._require_open()
        node = self.project.find_class(class_id)
        if node is None:
            raise ValueError("Группа не найдена: " + class_id)
        new_name = node.name
        new_aliases = node.aliases
        if name is not None:
            if not str(name).strip():
                raise ValueError("Название группы не может быть пустым")
            new_name = str(name).strip()
        if aliases is not None:
            new_aliases = str(aliases).strip()
        self._push("Изменение группы")
        node.name = new_name
        node.aliases = new_aliases
        self.touch()
        return node

    def delete_class(self, class_id):
        self._require_open()
        if self.project.find_class(class_id) is None:
            return {"removed": 0}
        self._push("Удаление группы")
        for rep in self.project.representatives:
            if rep.class_id == class_id:
                rep.class_id = ""
        self.project.classes = [c for c in self.project.classes if c.id != class_id]
        scenarios = []
        for scenario in self.project.scenarios:
            scenario.classes = [cid for cid in scenario.classes if cid != class_id]
            if scenario.classes:
                scenarios.append(scenario)
        self.project.scenarios = scenarios
        self.touch()
        return {"removed": 1}

    # ---------- представители ----------

    def _slug(self, text, existing):
        from .naming import slugify
        return slugify(text, existing, fallback="rep")

    def add_representative(self, name, class_id, weight=1.0, gain_db=0.0, license="", note=""):
        self._require_open()
        name = str(name).strip()
        if not name:
            raise ValueError("Название класса не может быть пустым")
        class_id = (class_id or "").strip()
        weight = float(weight)
        gain_db = float(gain_db)
        self._push("Добавление класса")
        if class_id:
            self.ensure_class(class_id)
        existing = {r.id for r in self.project.representatives}
        rep = Representative(self._slug(name, existing), name, class_id,
                             weight, gain_db, license, note)
        self.project.representatives.append(rep)
        self.touch()
        return rep

    def update_representative(self, rep_id, **fields):
        self._require_open()
        rep = self.project.find_representative(rep_id)
        if rep is None:
            raise ValueError("Класс не найден: " + rep_id)
        updates = {}
        if "name" in fields:
            name = str(fields["name"]).strip()
            if not name:
                raise ValueError("Название класса не может быть пустым")
            updates["name"] = name
        if "class_id" in fields:
            target_class = fields["class_id"] or ""
            target_class = str(target_class).strip()
            if target_class and self.project.find_class(target_class) is None:
                raise ValueError("Группа не найдена: " + target_class)
            updates["class_id"] = target_class
        if "weight" in fields:
            value = float(fields["weight"])
            if not math.isfinite(value):
                raise ValueError("Вес должен быть числом")
            updates["weight"] = max(0.0, value)
        if "gain_db" in fields:
            value = float(fields["gain_db"])
            if not math.isfinite(value):
                raise ValueError("Усиление должно быть числом")
            updates["gain_db"] = value
        if "license" in fields:
            updates["license"] = str(fields["license"])
        if "note" in fields:
            updates["note"] = str(fields["note"])
        self._push("Изменение класса")
        for key, value in updates.items():
            setattr(rep, key, value)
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

    # ---------- наборы ----------

    def ensure_collections(self):
        """Набор по умолчанию + привязка записей, оставшихся без набора."""
        if not self.is_open:
            return
        changed = False
        if not self.project.collections:
            self.project.collections.append(Collection("main", "Проект", "."))
            changed = True
        default_id = self.project.collections[0].id
        for rec in self.project.recordings:
            if not rec.collection_id or self.project.find_collection(rec.collection_id) is None:
                rec.collection_id = default_id
                changed = True
        if changed:
            self.save()

    def default_collection(self):
        self.ensure_collections()
        return self.project.collections[0]

    def collection_for_folder(self, folder):
        self._require_open()
        folder = Path(folder)
        try:
            target = folder.resolve()
        except OSError:
            target = folder
        for collection in self.project.collections:
            try:
                if self.collection_root(collection).resolve() == target:
                    return collection
            except OSError:
                continue
        return self.add_collection(folder.name or "Набор", folder)

    def _stored_root(self, root):
        root = Path(root)
        try:
            inside = root.resolve().is_relative_to(self.folder.resolve())
        except (AttributeError, OSError, ValueError):
            inside = False
        if inside:
            try:
                return str(root.resolve().relative_to(self.folder.resolve())) or "."
            except (ValueError, OSError):
                pass
        return str(root)

    def add_collection(self, name, root, recursive=True):
        self._require_open()
        root = Path(root)
        stored = self._stored_root(root)
        self._push("Добавление набора")
        existing = {c.id for c in self.project.collections}
        collection = Collection(self._slug(name, existing), name.strip() or "Набор",
                                stored, bool(recursive))
        self.project.collections.append(collection)
        self.touch()
        return collection

    def relink_collection(self, collection_id, new_root):
        self._require_open()
        collection = self.project.find_collection(collection_id)
        if collection is None:
            raise ValueError("Набор не найден")
        self._push("Перепривязка набора")
        collection.root = self._stored_root(new_root)
        self.touch(clear_plan=False)
        missing = 0
        for rec in self.project.recordings:
            if rec.collection_id == collection_id:
                if not self.resolve_recording_path(rec).is_file():
                    missing += 1
        return {"missing": missing}

    def rename_collection(self, collection_id, name):
        self._require_open()
        collection = self.project.find_collection(collection_id)
        if collection is None:
            raise ValueError("Набор не найден")
        name = str(name).strip()
        if not name:
            raise ValueError("Название не может быть пустым")
        self._push("Переименование набора")
        collection.name = name
        self.touch(clear_plan=False)
        return collection

    def remove_collection(self, collection_id, with_recordings=False):
        self._require_open()
        collection = self.project.find_collection(collection_id)
        if collection is None:
            return 0
        self._push("Удаление набора")
        ids = [r.id for r in self.project.recordings if r.collection_id == collection_id]
        if with_recordings:
            self.project.recordings = [r for r in self.project.recordings if r.id not in set(ids)]
            self.project.markings = [m for m in self.project.markings
                                     if m.recording_id not in set(ids)]
        else:
            remaining = [c for c in self.project.collections if c.id != collection_id]
            if not remaining:
                existing = {c.id for c in self.project.collections}
                new_id_value = self._slug("main", existing)
                remaining = [Collection(new_id_value, "Проект", ".")]
            target = remaining[0]
            old_root = self.collection_root(collection)
            target_root = Path(target.root or ".")
            if not target_root.is_absolute():
                target_root = self.folder / target_root
            for rec in self.project.recordings:
                if rec.collection_id != collection_id:
                    continue
                old_path = Path(rec.file)
                if not old_path.is_absolute():
                    old_path = old_root / old_path
                try:
                    rec.file = str(old_path.resolve().relative_to(target_root.resolve()))
                except (ValueError, OSError):
                    rec.file = str(old_path.resolve()) if old_path.exists() else str(old_path)
                rec.collection_id = target.id
            self.project.collections = remaining
            self.touch()
            return len(ids)
        self.project.collections = [c for c in self.project.collections
                                    if c.id != collection_id]
        self.touch()
        return len(ids)

    def recordings_of_collection(self, collection_id):
        if not self.is_open:
            return []
        if not collection_id:
            return list(self.project.recordings)
        return [r for r in self.project.recordings if r.collection_id == collection_id]

    # ---------- записи ----------

    def add_recording_from_file(self, source, copy=True, collection_id=None):
        """copy=True — кладём в assets проекта, copy=False — ссылка на исходный файл."""
        self._require_open()
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError("Файл не найден: " + str(source))
        try:
            resolved = str(source.resolve())
        except OSError:
            resolved = str(source)
        for existing_rec in self.project.recordings:
            try:
                stored_source = getattr(existing_rec, "source_path", "") or ""
                if stored_source and str(Path(stored_source).resolve()) == resolved:
                    return None
                if str(self.resolve_recording_path(existing_rec).resolve()) == resolved:
                    return None
            except OSError:
                continue

        if copy:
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
            try:
                same = target.resolve() == source.resolve()
            except OSError:
                same = False
            if not same:
                shutil.copy2(source, target)
            stored = "assets/" + target.name
            probe = target
            # Переносим датасетный CSV рядом с копией, чтобы автоимпорт разметки работал.
            for suffix in (".csv", ".txt"):
                sidecar_src = source.with_suffix(suffix)
                sidecar_dst = target.with_suffix(suffix)
                if sidecar_src.is_file() and not sidecar_dst.exists():
                    try:
                        shutil.copy2(sidecar_src, sidecar_dst)
                    except OSError:
                        pass
        else:
            collection = (self.project.find_collection(collection_id) if collection_id
                          else self.collection_for_folder(source.parent))
            collection_id = collection.id
            root = self.collection_root(collection)
            try:
                stored = str(source.resolve().relative_to(root.resolve()))
            except (ValueError, OSError):
                stored = resolved
            probe = source

        self._push("Добавление записи")
        info = read_wav_info(probe)
        note = source.name
        if info["error"]:
            note += " | не удалось прочитать WAV: " + info["error"]
        existing = {r.id for r in self.project.recordings}
        if not collection_id or self.project.find_collection(collection_id) is None:
            collection_id = self.default_collection().id
        rec = Recording(self._slug(source.stem, existing), stored,
                        info["duration_s"], info["sample_rate"] or 44100, "", note,
                        collection_id, resolved)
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
        if not (math.isfinite(onset) and math.isfinite(offset)):
            raise ValueError("Время должно быть конечным числом")
        duration = float(recording.duration_s or 0.0)
        onset = round(onset, 4)
        offset = round(offset, 4)
        if onset < 0:
            raise ValueError("Начало не может быть отрицательным")
        if offset <= onset:
            raise ValueError("Конец должен быть больше начала")
        if duration > 0 and offset > duration:
            offset = round(duration, 4)
            if offset <= onset:
                raise ValueError("Интервал выходит за длительность записи")
        return onset, offset

    def add_marking(self, recording_id, representative_id, onset, offset,
                    confidence=1.0, source="manual", note="", merge=True):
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
        if merge:
            self._merge_overlaps(recording_id, representative_id, mark.id)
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
        self._merge_overlaps(recording_id, representative_id)
        self.touch()
        return len([m for m in self.project.markings
                    if m.recording_id == recording_id
                    and m.representative_id == representative_id])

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
        self._merge_overlaps(recording_id, representative_id)
        self.touch()
        return len([m for m in self.project.markings
                    if m.recording_id == recording_id
                    and m.representative_id == representative_id])

    def update_marking(self, marking_id, merge=True, **fields):
        self._require_open()
        mark = self.project.find_marking(marking_id)
        if mark is None:
            raise ValueError("Разметка не найдена")
        rec = self.project.find_recording(mark.recording_id)
        if rec is None:
            raise ValueError("Запись метки не найдена")
        onset = fields.get("onset", mark.onset)
        offset = fields.get("offset", mark.offset)
        onset, offset = self._check_times(rec, onset, offset)
        new_rep = mark.representative_id
        if "representative_id" in fields:
            new_rep = fields["representative_id"]
            if self.project.find_representative(new_rep) is None:
                raise ValueError("Класс не найден")
        new_conf = mark.confidence
        if "confidence" in fields:
            new_conf = max(0.0, min(1.0, float(fields["confidence"])))
        new_note = str(fields["note"]) if "note" in fields else mark.note
        new_source = mark.source
        if "source" in fields and fields["source"] in MARKING_SOURCES:
            new_source = fields["source"]
        previous_rep = mark.representative_id
        self._push("Изменение разметки")
        mark.onset = onset
        mark.offset = offset
        mark.representative_id = new_rep
        mark.confidence = new_conf
        mark.note = new_note
        mark.source = new_source
        if merge:
            self._merge_overlaps(mark.recording_id, mark.representative_id, mark.id)
            if previous_rep != mark.representative_id:
                self._merge_overlaps(mark.recording_id, previous_rep)
        self.touch()
        return mark

    def _merge_overlaps(self, recording_id, representative_id, keep_id=None, tolerance=0.001):
        """Внутри одного источника пересекающиеся и соприкасающиеся отметки срастаются."""
        items = [m for m in self.project.markings
                 if m.recording_id == recording_id and m.representative_id == representative_id]
        if len(items) < 2:
            return 0
        items.sort(key=lambda m: (m.onset, m.offset))
        clusters = []
        for mark in items:
            if clusters and mark.onset <= clusters[-1]["end"] + tolerance:
                clusters[-1]["items"].append(mark)
                clusters[-1]["end"] = max(clusters[-1]["end"], mark.offset)
            else:
                clusters.append({"items": [mark], "end": mark.offset})
        removed = set()
        for cluster in clusters:
            group = cluster["items"]
            if len(group) < 2:
                continue
            keeper = next((m for m in group if m.id == keep_id), group[0])
            keeper.onset = round(min(m.onset for m in group), 4)
            keeper.offset = round(max(m.offset for m in group), 4)
            keeper.confidence = round(min(m.confidence for m in group), 3)
            if any(m.source == "manual" for m in group):
                keeper.source = "manual"
            for mark in group:
                if mark.id != keeper.id:
                    removed.add(mark.id)
        if removed:
            self.project.markings = [m for m in self.project.markings if m.id not in removed]
        return len(removed)

    def settle_markings(self, recording_id, representative_id=None):
        """Склейка отложенных пересечений: вызывается, когда фокус ушёл с фрагмента."""
        self._require_open()
        before = self._snapshot()
        if representative_id:
            targets = [representative_id]
        else:
            targets = sorted({m.representative_id for m in self.project.markings
                              if m.recording_id == recording_id})
        removed = 0
        for rep_id in targets:
            removed += self._merge_overlaps(recording_id, rep_id)
        if removed:
            self._undo.append(("Склейка фрагментов", before))
            if len(self._undo) > UNDO_LIMIT:
                self._undo.pop(0)
            self._redo = []
            self.touch()
        return removed

    def delete_markings(self, marking_ids):
        self._require_open()
        ids = set(marking_ids)
        before = len(self.project.markings)
        kept = [m for m in self.project.markings if m.id not in ids]
        if len(kept) == before:
            return 0
        self._push("Удаление разметки")
        self.project.markings = kept
        self.touch()
        return before - len(kept)

    def clear_markings(self, recording_id):
        self._require_open()
        self._push("Очистка разметки записи")
        before = len(self.project.markings)
        self.project.markings = [m for m in self.project.markings
                                 if m.recording_id != recording_id]
        self.touch()
        return before - len(self.project.markings)

    # ---------- метки и исходная разметка ----------

    def pending_labels(self):
        counts = {}
        for mark in self.project.markings if self.is_open else []:
            if mark.representative_id:
                continue
            key = mark.label or "(без метки)"
            counts[key] = counts.get(key, 0) + 1
        result = []
        for label in sorted(counts):
            suggested = ""
            for cls in self.project.classes:
                if cls.name.strip().lower() == label.strip().lower():
                    suggested = cls.id
                    break
            result.append({"label": label, "count": counts[label],
                           "suggested_class": suggested})
        return result

    def resolve_label(self, label, rep_name=None, class_id="", new_class_name="",
                      remember=True):
        """Назначает представителя всем неразобранным отметкам с этой меткой."""
        self._require_open()
        key = sidecar.normalize(label)
        targets = [m for m in self.project.markings
                   if not m.representative_id and sidecar.normalize(m.label) == key]
        if not targets:
            return None
        self._push("Назначение представителя")
        if new_class_name:
            class_id = self._slug(new_class_name, {c.id for c in self.project.classes})
            self.ensure_class(class_id, new_class_name)
        name = (rep_name or label).strip()
        rep = None
        for candidate in self.project.representatives:
            if candidate.name.strip().lower() == name.lower() and candidate.class_id == (class_id or ""):
                rep = candidate
                break
        if rep is None:
            existing = {r.id for r in self.project.representatives}
            rep = Representative(self._slug(name, existing), name, class_id or "")
            self.project.representatives.append(rep)
        for mark in targets:
            mark.representative_id = rep.id
            mark.label = mark.label or label
        if remember:
            self.project.aliases[key] = rep.id
        self.touch()
        return rep

    def revert_to_original(self, recording_id):
        self._require_open()
        rec = self.project.find_recording(recording_id)
        if rec is None:
            raise ValueError("Запись не найдена")
        text = originals.original_text(self, rec)
        if text is None:
            raise ValueError("Исходная разметка для этой записи не сохранялась")
        rows = sidecar.parse_rows(text)
        self._push("Возврат исходной разметки")
        self.project.markings = [m for m in self.project.markings
                                 if m.recording_id != recording_id]
        stats = sidecar.import_rows(self, rec, rows, source="import")
        self.touch()
        return stats

    def reread_sidecar(self, recording_id):
        self._require_open()
        rec = self.project.find_recording(recording_id)
        if rec is None:
            raise ValueError("Запись не найдена")
        path = sidecar.import_source_path(self, rec)
        if path is None or not path.is_file():
            raise ValueError("Для записи нет CSV с разметкой")
        rows = sidecar.parse_rows(csvio.read_text(path))
        if not rows:
            raise ValueError("В CSV не найдено интервалов разметки")
        self._push("Перечтение CSV")
        self.project.markings = [m for m in self.project.markings
                                 if m.recording_id != recording_id]
        stats = sidecar.import_rows(self, rec, rows, source="import")
        self.touch()
        return stats

    def has_original(self, recording_id):
        rec = self.project.find_recording(recording_id) if self.is_open else None
        return originals.has_original(self, rec) if rec is not None else False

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
        handler = {
            "taxonomy": validate.apply_taxonomy,
            "representatives": validate.apply_representatives,
            "recordings": validate.apply_recordings,
            "markings": validate.apply_markings,
        }.get(kind)
        if handler is None:
            raise ValueError("Неизвестный тип CSV: " + str(kind))
        candidate = copy.deepcopy(self.project)
        result = handler(candidate, report.rows)
        self._push("Импорт CSV")
        self.project.classes = candidate.classes
        self.project.representatives = candidate.representatives
        self.project.recordings = candidate.recordings
        self.project.markings = candidate.markings
        self.project.collections = candidate.collections
        self.project.aliases = candidate.aliases
        if kind == "recordings":
            self.ensure_collections()
        self.touch()
        return result


def Scenario_restore(data):
    fields = set(Scenario.__dataclass_fields__.keys())
    return Scenario(**{k: v for k, v in data.items() if k in fields})
