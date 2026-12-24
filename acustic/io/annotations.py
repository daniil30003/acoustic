# -*- coding: utf-8 -*-
"""Рабочая разметка проекта: CSV class,start,end в <проект>/annotations/.

Имя файла включает id записи и stem WAV, поэтому две записи с одинаковым
именем WAV из разных наборов не перезаписывают и не подменяют разметку друг
друга. Файл перезаписывается атомарно, без плодящихся копий *_2.csv.
"""

import csv
import io
import re
from pathlib import Path

from ..model.schema import Marking, new_id

WORK_DIR = "annotations"
HEADER = ["class", "start", "end"]


def _safe(text):
    value = re.sub(r"[^\w.-]+", "_", str(text or ""), flags=re.UNICODE).strip("._")
    return value or "rec"


def work_dir(controller):
    path = Path(controller.folder) / WORK_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def annotation_path(controller, recording):
    stem = Path(recording.file).stem or recording.id or "rec"
    name = "{}__{}.csv".format(_safe(recording.id), _safe(stem))
    return work_dir(controller) / name


def _resolve(project, label):
    from .sidecar import resolve_label_id
    return resolve_label_id(project, label)


def parse_csv(text):
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        return []
    first = text.splitlines()[0]
    counts = {d: first.count(d) for d in (",", ";", "\t")}
    delimiter = max(counts, key=lambda d: counts[d]) if any(counts.values()) else ","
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
    from . import csvio
    path = annotation_path(controller, recording)
    if not path.is_file():
        return 0
    try:
        text = csvio.read_text(path)
    except csvio.CsvError:
        return 0
    rows = parse_csv(text)
    if not rows:
        # пустой/битый файл не должен молча стирать существующую разметку
        return 0
    project = controller.project
    duration = float(recording.duration_s or 0.0)
    controller._push("Загрузка рабочей разметки")
    project.markings = [m for m in project.markings if m.recording_id != recording.id]
    added = 0
    for row in rows:
        onset = max(0.0, row["onset"])
        offset = row["offset"]
        if duration > 0:
            offset = min(offset, duration)
        if offset - onset < 0.01:
            continue
        rep_id = _resolve(project, row["label"])
        project.markings.append(Marking(new_id("mk"), recording.id, rep_id,
                                        round(onset, 4), round(offset, 4),
                                        1.0, "import", "", row["label"]))
        added += 1
    controller.touch()
    return added


def save(controller, recording):
    project = controller.project
    marks = project.markings_of(recording.id)
    path = annotation_path(controller, recording)
    if not marks:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
        return path
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_ALL)
    writer.writerow(HEADER)
    for mark in marks:
        rep = project.find_representative(mark.representative_id) if mark.representative_id else None
        label = rep.name if rep else (mark.label or "")
        writer.writerow([label, "{:.4f}".format(mark.onset), "{:.4f}".format(mark.offset)])
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    tmp.replace(path)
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
