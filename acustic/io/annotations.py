# -*- coding: utf-8 -*-
"""Рабочая разметка проекта: CSV class,start,end в <проект>/annotations/.

Источник (папка датасета) неприкосновенен: приложение никогда не пишет рядом
с WAV. Рабочий файл лежит в проекте и совпадает по формату с датасетным,
поэтому переносится в другой проект без преобразований. Откат к исходной
разметке — через снимок оригинала (io/originals).
"""

import csv
import io
from pathlib import Path

from ..model.schema import Marking, new_id

WORK_DIR = "annotations"
HEADER = ["class", "start", "end"]


def work_dir(controller):
    path = Path(controller.folder) / WORK_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def annotation_path(controller, recording):
    name = Path(recording.file).stem or recording.id
    return work_dir(controller) / (name + ".csv")


def _unique_path(controller, recording):
    path = annotation_path(controller, recording)
    if not path.exists():
        return path
    stem = path.stem
    index = 2
    while True:
        candidate = path.with_name("{}_{}.csv".format(stem, index))
        if not candidate.exists():
            return candidate
        index += 1


def _resolve(project, label):
    from .sidecar import resolve_label_id
    return resolve_label_id(project, label)


def parse_csv(text):
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        return []
    first = text.splitlines()[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(str(v).strip() for v in r)]
    if len(rows) < 2:
        return []
    header = [str(h).strip().lower() for h in rows[0]]

    def pick(keys):
        for k in keys:
            if k in header:
                return header.index(k)
        return -1

    ci = pick(["class", "label", "name", "representative"])
    si = pick(["start", "onset", "begin"])
    ei = pick(["end", "offset", "stop"])
    if ci < 0 or si < 0 or ei < 0:
        return []

    def num(value):
        try:
            return float(str(value).replace(",", ".").strip())
        except (TypeError, ValueError):
            return None

    out = []
    for row in rows[1:]:
        label = row[ci].strip() if ci < len(row) else ""
        onset = num(row[si]) if si < len(row) else None
        offset = num(row[ei]) if ei < len(row) else None
        if not label or onset is None or offset is None or offset <= onset:
            continue
        out.append({"label": label, "onset": round(onset, 4), "offset": round(offset, 4)})
    return out


def load(controller, recording):
    path = annotation_path(controller, recording)
    if not path.is_file():
        return 0
    rows = parse_csv(path.read_text(encoding="utf-8-sig", errors="replace"))
    project = controller.project
    duration = float(recording.duration_s or 0.0)
    project.markings = [m for m in project.markings if m.recording_id != recording.id]
    added = 0
    for row in rows:
        onset = max(0.0, row["onset"])
        offset = row["offset"]
        if duration > 0:
            offset = min(offset, duration)
        if offset - onset < 0.01:
            continue
        class_id = _resolve(project, row["label"])
        project.markings.append(Marking(new_id("mk"), recording.id, class_id,
                                        onset, offset, 1.0, "import", "", row["label"]))
        added += 1
    return added


def save(controller, recording):
    project = controller.project
    marks = project.markings_of(recording.id)
    path = _unique_path(controller, recording)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_ALL)
    writer.writerow(HEADER)
    for mark in marks:
        rep = project.find_representative(mark.representative_id) if mark.representative_id else None
        label = rep.name if rep else (mark.label or "")
        writer.writerow([label, "{:.3f}".format(mark.onset), "{:.3f}".format(mark.offset)])
    path.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    return path


def save_all(controller):
    if not controller.is_open:
        return 0
    written = 0
    for recording in controller.project.recordings:
        if controller.project.markings_of(recording.id):
            save(controller, recording)
            written += 1
    return written


def load_all(controller):
    if not controller.is_open:
        return 0
    added = 0
    for recording in controller.project.recordings:
        if not controller.project.markings_of(recording.id):
            added += load(controller, recording)
    return added
