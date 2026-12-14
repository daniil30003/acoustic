# -*- coding: utf-8 -*-
"""Проверка CSV перед записью в проект."""

from . import csvio
from ..model.schema import ClassNode, Representative, Recording, Marking, new_id, MARKING_SOURCES


class Report:
    def __init__(self, kind, rows=None, header=None):
        self.kind = kind
        self.rows = rows or []
        self.header = header or []
        self.errors = []
        self.warnings = []
        self.info = []

    @property
    def ok(self):
        return not self.errors

    def error(self, line, text):
        self.errors.append("Строка {}: {}".format(line, text))

    def warn(self, line, text):
        self.warnings.append("Строка {}: {}".format(line, text))

    def summary(self):
        state = "проверка пройдена" if self.ok else "есть ошибки"
        return "{}: {} строк, {}".format(self.kind, len(self.rows), state)

    def text(self):
        parts = [self.summary(), ""]
        if self.errors:
            parts.append("ОШИБКИ (импорт заблокирован):")
            parts.extend("  " + e for e in self.errors)
            parts.append("")
        if self.warnings:
            parts.append("ПРЕДУПРЕЖДЕНИЯ:")
            parts.extend("  " + w for w in self.warnings)
            parts.append("")
        if self.info:
            parts.append("ПРИМЕЧАНИЯ:")
            parts.extend("  " + i for i in self.info)
        if self.ok and not self.warnings:
            parts.append("Замечаний нет.")
        return "\n".join(parts)


def _require_columns(report, required):
    for name in required:
        if name not in report.header:
            report.errors.append("Нет обязательной колонки: " + name)


def _to_float(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def validate_taxonomy(table, project=None):
    report = Report("taxonomy", table.rows, table.header)
    _require_columns(report, ["class_id", "name"])
    if report.errors:
        return report
    seen = {}
    for n, row in enumerate(table.rows, start=2):
        cid = row.get("class_id", "")
        if not cid:
            report.error(n, "пустой class_id")
            continue
        if cid in seen:
            report.error(n, "повторяющийся class_id: " + cid)
        seen[cid] = n
        if not row.get("name"):
            report.error(n, "пустое название класса")
    known = set(seen)
    if project is not None:
        known |= {c.id for c in project.classes}
    for n, row in enumerate(table.rows, start=2):
        parent = row.get("parent_id", "")
        if parent and parent not in known:
            report.error(n, "родитель не найден: " + parent)
        if parent and parent == row.get("class_id"):
            report.error(n, "класс не может быть родителем самому себе")
    return report


def validate_representatives(table, project=None):
    report = Report("representatives", table.rows, table.header)
    _require_columns(report, ["representative_id", "name", "class_id"])
    if report.errors:
        return report
    known = {c.id for c in project.classes} if project else set()
    seen = set()
    for n, row in enumerate(table.rows, start=2):
        rid = row.get("representative_id", "")
        if not rid:
            report.error(n, "пустой representative_id")
        elif rid in seen:
            report.error(n, "повторяющийся representative_id: " + rid)
        seen.add(rid)
        if not row.get("name"):
            report.error(n, "пустое название")
        cid = row.get("class_id", "")
        if not cid:
            report.error(n, "не указан класс")
        elif cid not in known:
            report.warn(n, "класс {} отсутствует, будет создан".format(cid))
        for field in ("weight", "gain_db"):
            value = row.get(field, "")
            if value not in ("", None) and _to_float(value) is None:
                report.error(n, "{} не число".format(field))
    return report


def validate_recordings(table, project=None):
    report = Report("recordings", table.rows, table.header)
    _require_columns(report, ["recording_id", "file"])
    if report.errors:
        return report
    seen = set()
    for n, row in enumerate(table.rows, start=2):
        rid = row.get("recording_id", "")
        if not rid:
            report.error(n, "пустой recording_id")
        elif rid in seen:
            report.error(n, "повторяющийся recording_id: " + rid)
        seen.add(rid)
        if not row.get("file"):
            report.error(n, "не указан файл")
        duration = _to_float(row.get("duration_s", ""))
        if duration is not None and duration <= 0:
            report.warn(n, "нулевая или отрицательная длительность")
    return report


def validate_markings(table, project=None):
    report = Report("markings", table.rows, table.header)
    _require_columns(report, ["recording_id", "representative_id", "onset", "offset"])
    if report.errors:
        return report
    recordings = {r.id: r for r in project.recordings} if project is not None else None
    reps = {r.id for r in project.representatives} if project is not None else None
    aliases = {}
    if project:
        for c in project.classes:
            for alias in c.alias_list():
                aliases[alias.lower()] = c.id
        for r in project.representatives:
            aliases[r.name.lower()] = r.id
    biggest = 0.0
    for n, row in enumerate(table.rows, start=2):
        rec_id = row.get("recording_id", "")
        if not rec_id:
            report.error(n, "пустой recording_id")
        elif recordings is not None and rec_id not in recordings:
            report.error(n, "неизвестная запись: " + rec_id)
        rep_id = row.get("representative_id", "")
        if not rep_id:
            report.error(n, "пустой representative_id")
        elif reps is not None and rep_id not in reps:
            if rep_id.lower() in aliases:
                report.warn(n, "представитель {!r} распознан как {}".format(rep_id, aliases[rep_id.lower()]))
            else:
                report.error(n, "неизвестный представитель: " + rep_id)
        onset = _to_float(row.get("onset"))
        offset = _to_float(row.get("offset"))
        if onset is None:
            report.error(n, "onset не число")
        if offset is None:
            report.error(n, "offset не число")
        if onset is not None and offset is not None:
            if onset < 0:
                report.error(n, "onset меньше нуля")
            if offset <= onset:
                report.error(n, "offset должен быть больше onset")
            biggest = max(biggest, offset)
            rec = (recordings or {}).get(rec_id)
            if rec is not None and rec.duration_s > 0 and offset > rec.duration_s + 0.02:
                report.warn(n, "offset {:.3f} выходит за длительность записи {:.3f}".format(
                    offset, rec.duration_s))
        source = row.get("source", "")
        if source and source not in MARKING_SOURCES:
            report.warn(n, "неизвестный source {!r}".format(source))
    if biggest > 3600:
        report.warn(0, "максимальное время {:.1f} — похоже, единицы не секунды".format(biggest))
    return report


# ---------- применение ----------

def apply_taxonomy(project, rows):
    added = updated = 0
    for row in rows:
        cid = row.get("class_id", "")
        if not cid:
            continue
        node = project.find_class(cid)
        if node is None:
            project.classes.append(ClassNode(cid, row.get("name", cid),
                                             row.get("parent_id", ""), row.get("aliases", "")))
            added += 1
        else:
            node.name = row.get("name", node.name)
            node.parent = row.get("parent_id", node.parent)
            node.aliases = row.get("aliases", node.aliases)
            updated += 1
    return {"added": added, "updated": updated}


def apply_representatives(project, rows):
    added = updated = 0
    for row in rows:
        rid = row.get("representative_id", "")
        if not rid:
            continue
        cid = row.get("class_id", "")
        if cid and project.find_class(cid) is None:
            project.classes.append(ClassNode(cid, cid))
        rep = project.find_representative(rid)
        values = {
            "name": row.get("name", rid),
            "class_id": cid or "unassigned",
            "weight": float(str(row.get("weight") or 1).replace(",", ".")),
            "gain_db": float(str(row.get("gain_db") or 0).replace(",", ".")),
            "license": row.get("license", ""),
            "note": row.get("note", ""),
        }
        if rep is None:
            project.representatives.append(Representative(id=rid, **values))
            added += 1
        else:
            for key, value in values.items():
                setattr(rep, key, value)
            updated += 1
    return {"added": added, "updated": updated}


def apply_recordings(project, rows):
    added = updated = 0
    for row in rows:
        rid = row.get("recording_id", "")
        if not rid:
            continue
        rec = project.find_recording(rid)
        values = {
            "file": row.get("file", ""),
            "duration_s": float(str(row.get("duration_s") or 0).replace(",", ".")),
            "sample_rate": int(float(row.get("sample_rate") or 44100)),
            "license": row.get("license", ""),
            "note": row.get("note", ""),
        }
        if rec is None:
            project.recordings.append(Recording(id=rid, **values))
            added += 1
        else:
            for key, value in values.items():
                setattr(rec, key, value)
            updated += 1
    return {"added": added, "updated": updated}


def apply_markings(project, rows):
    """Незнакомые метки становятся неразобранными и ждут сопоставления."""
    from .sidecar import resolve_label_id
    aliases = {r.name.lower(): r.id for r in project.representatives}
    added = pending = 0
    for row in rows:
        rec_id = row.get("recording_id", "")
        onset = _to_float(row.get("onset"))
        offset = _to_float(row.get("offset"))
        if not rec_id or onset is None or offset is None or offset <= onset:
            continue
        raw = row.get("representative_id", "")
        label = row.get("label", "") or raw
        rep_id = ""
        if raw and project.find_representative(raw) is not None:
            rep_id = raw
            label = label or project.find_representative(raw).name
        else:
            label = label or raw
            rep_id = resolve_label_id(project, label) or aliases.get(str(label).lower(), "")
        source = row.get("source", "")
        if source not in MARKING_SOURCES:
            source = "import"
        project.markings.append(Marking(
            id=new_id("mk"),
            recording_id=rec_id,
            representative_id=rep_id,
            onset=onset,
            offset=offset,
            confidence=_to_float(row.get("confidence")) or 1.0,
            source=source,
            note=row.get("note", ""),
            label=str(label),
        ))
        added += 1
        if not rep_id:
            pending += 1
    return {"added": added, "pending": pending}
