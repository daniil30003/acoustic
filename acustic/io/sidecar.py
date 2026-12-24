# -*- coding: utf-8 -*-
"""Разметка рядом с WAV и импорт датасетных CSV.

Рабочий файл проекта лежит в <проект>/annotations/<id>__<stem>.csv.
Источник импорта: рабочий CSV, затем датасетный .csv/.txt рядом с текущим WAV,
затем рядом с исходным WAV (для скопированных в assets записей).
Незнакомые метки не выдумывают классы: отметка сохраняется неразобранной.
"""

import csv
import io
import math
from pathlib import Path

from ..model.schema import Marking, new_id
from . import originals, csvio

SIDECAR_SUFFIX = ".txt"
LEGACY_SUFFIX = ".csv"

HEADER = ["onset", "offset", "representative", "class"]

LABEL_KEYS = ("representative", "label", "name", "sound", "event", "class", "category")
CLASS_KEYS = ("class", "class_name", "category", "parent")
ONSET_KEYS = ("onset", "start", "begin", "t_start", "start_s", "from")
OFFSET_KEYS = ("offset", "end", "stop", "t_end", "end_s", "to")


def normalize(text):
    return " ".join(str(text or "").split()).strip().lower()


def _base(controller, recording):
    return Path(controller.resolve_recording_path(recording)).with_suffix("")


def sidecar_path(controller, recording):
    return _base(controller, recording).with_suffix(SIDECAR_SUFFIX)


def legacy_path(controller, recording):
    return _base(controller, recording).with_suffix(LEGACY_SUFFIX)


def _source_legacy_path(recording):
    source = Path(getattr(recording, "source_path", "") or "")
    if str(source) and source.is_file():
        return source.with_suffix(LEGACY_SUFFIX)
    return None


def _external_source_path(controller, recording):
    legacy = legacy_path(controller, recording)
    if legacy.is_file():
        return legacy
    source_legacy = _source_legacy_path(recording)
    if source_legacy is not None and source_legacy.is_file():
        return source_legacy
    txt = sidecar_path(controller, recording)
    if txt.is_file():
        return txt
    return None


def import_source_path(controller, recording):
    """Рабочий CSV проекта важнее; затем датасетный .csv/.txt у источника."""
    from . import annotations
    work = annotations.annotation_path(controller, recording)
    if work.is_file():
        return work
    return _external_source_path(controller, recording)


def _pick_key(header, keys):
    for key in keys:
        if key in header:
            return key
    return ""


def _to_float(value):
    try:
        number = float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _sniff(text):
    first = text.splitlines()[0] if text else ""
    counts = {d: first.count(d) for d in ("\t", ",", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def parse_rows(text):
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        return []
    delimiter = _sniff(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(str(v).strip() for v in r)]
    if len(rows) < 2:
        return []
    header = [str(h).strip().lower() for h in rows[0]]

    explicit_label = _pick_key(header, ("representative", "label", "name", "sound", "event"))
    label_key = explicit_label or _pick_key(header, LABEL_KEYS)
    class_key = _pick_key(header, CLASS_KEYS) if explicit_label else ""
    onset_key = _pick_key(header, ONSET_KEYS)
    offset_key = _pick_key(header, OFFSET_KEYS)
    if not label_key or not onset_key or not offset_key:
        return []

    def cell(row, key):
        if not key:
            return ""
        index = header.index(key)
        return row[index].strip() if index < len(row) else ""

    result = []
    for row in rows[1:]:
        label = cell(row, label_key)
        onset = _to_float(cell(row, onset_key))
        offset = _to_float(cell(row, offset_key))
        if not label or onset is None or offset is None or offset <= onset:
            continue
        result.append({"label": label,
                       "class_name": cell(row, class_key),
                       "onset": round(onset, 4),
                       "offset": round(offset, 4)})
    return result


def resolve_label_id(project, label):
    key = normalize(label)
    if not key:
        return ""
    alias = project.aliases.get(key)
    if alias and project.find_representative(alias) is not None:
        return alias
    for rep in project.representatives:
        if normalize(rep.name) == key:
            return rep.id
    return ""


def import_rows(controller, recording, rows, source="import"):
    project = controller.project
    duration = float(recording.duration_s or 0.0)
    added = 0
    pending = {}
    for row in rows:
        onset = float(row["onset"])
        offset = float(row["offset"])
        if not (math.isfinite(onset) and math.isfinite(offset)):
            continue
        onset = max(0.0, onset)
        if duration > 0:
            offset = min(offset, duration)
        if offset - onset < 0.01:
            continue
        rep_id = resolve_label_id(project, row["label"])
        project.markings.append(Marking(new_id("mk"), recording.id, rep_id,
                                        round(onset, 4), round(offset, 4),
                                        1.0, source, "", row["label"]))
        if not rep_id:
            pending[row["label"]] = pending.get(row["label"], 0) + 1
        added += 1
    return {"added": added, "pending": pending}


def import_sidecar(controller, recording, source="import"):
    external = _external_source_path(controller, recording)
    path = import_source_path(controller, recording)
    if external is not None and external.is_file():
        originals.ensure_snapshot(controller, recording, external)
    if path is None:
        return 0
    try:
        text = csvio.read_text(path)
    except (OSError, csvio.CsvError):
        return 0
    rows = parse_rows(text)
    if not rows:
        return 0
    controller._push("Импорт разметки из файла")
    stats = import_rows(controller, recording, rows, source=source)
    controller.touch()
    return stats["added"]


def render_text(controller, recording):
    project = controller.project
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(HEADER)
    for mark in project.markings_of(recording.id):
        rep = project.find_representative(mark.representative_id) if mark.representative_id else None
        cls = project.find_class(rep.class_id) if rep and rep.class_id else None
        writer.writerow([
            "{:.4f}".format(mark.onset),
            "{:.4f}".format(mark.offset),
            rep.name if rep else (mark.label or ""),
            cls.name if cls else "",
        ])
    return buffer.getvalue()


def sync_all(controller):
    from . import annotations
    return annotations.save_all(controller)


def load_missing(controller):
    if not controller.is_open:
        return 0
    added = 0
    for recording in controller.project.recordings:
        if controller.project.markings_of(recording.id):
            continue
        added += import_sidecar(controller, recording)
    return added
