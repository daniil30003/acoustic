# -*- coding: utf-8 -*-
"""Проверка CSV перед записью в проект и применение проверенных строк."""

import math

from ..model.schema import (ClassNode, Collection, Representative, Recording,
                            Marking, new_id, MARKING_SOURCES)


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
    if value is None:
        return None
    text = str(value).replace(",", ".").strip()
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _rep_alias_map(project):
    aliases = {r.name.strip().lower(): r.id for r in project.representatives if r.name.strip()}
    for key, value in (getattr(project, "aliases", {}) or {}).items():
        if project.find_representative(value) is not None:
            aliases[str(key).strip().lower()] = value
    return aliases


def validate_taxonomy(table, project=None):
    report = Report("taxonomy", table.rows, table.header)
    _require_columns(report, ["class_id", "name"])
    if report.errors:
        return report
    seen = set()
    for n, row in enumerate(table.rows, start=2):
        cid = row.get("class_id", "")
        if not cid:
            report.error(n, "пустой class_id")
            continue
        if cid in seen:
            report.error(n, "повторяющийся class_id: " + cid)
        seen.add(cid)
        if not row.get("name"):
            report.error(n, "пустое название группы")
        if row.get("parent_id"):
            report.warn(n, "вложенные группы не поддерживаются: parent_id игнорируется")
    return report


def validate_representatives(table, project=None):
    report = Report("representatives", table.rows, table.header)
    _require_columns(report, ["representative_id", "name"])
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
        if cid and project is not None and cid not in known:
            report.warn(n, "группа {} отсутствует, будет создана".format(cid))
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
    collections = {c.id for c in project.collections} if project is not None else set()
    for n, row in enumerate(table.rows, start=2):
        rid = row.get("recording_id", "")
        if not rid:
            report.error(n, "пустой recording_id")
        elif rid in seen:
            report.error(n, "повторяющийся recording_id: " + rid)
        seen.add(rid)
        if not row.get("file"):
            report.error(n, "не указан файл")
        raw_duration = row.get("duration_s", "")
        if str(raw_duration).strip():
            duration = _to_float(raw_duration)
            if duration is None:
                report.error(n, "duration_s не число")
            elif duration <= 0:
                report.warn(n, "нулевая или отрицательная длительность")
        raw_rate = row.get("sample_rate", "")
        if str(raw_rate).strip():
            rate = _to_float(raw_rate)
            if rate is None or rate <= 0 or abs(rate - round(rate)) > 1e-9:
                report.error(n, "sample_rate должен быть положительным целым числом")
        cid = row.get("collection_id", "")
        if cid and project is not None and cid not in collections:
            report.warn(n, "набор {} отсутствует, запись попадёт в набор по умолчанию".format(cid))
    return report


def validate_markings(table, project=None):
    report = Report("markings", table.rows, table.header)
    _require_columns(report, ["recording_id", "onset", "offset"])
    if report.errors:
        return report
    recordings = {r.id: r for r in project.recordings} if project is not None else None
    reps = {r.id for r in project.representatives} if project is not None else None
    aliases = _rep_alias_map(project) if project is not None else {}
    biggest = 0.0
    for n, row in enumerate(table.rows, start=2):
        rec_id = row.get("recording_id", "")
        if not rec_id:
            report.error(n, "пустой recording_id")
        elif recordings is not None and rec_id not in recordings:
            report.error(n, "неизвестная запись: " + rec_id)
        rep_id = row.get("representative_id", "")
        label = row.get("label", "")
        if not rep_id and not label:
            report.error(n, "пустой representative_id (и нет label)")
        elif rep_id and reps is not None and rep_id not in reps:
            if rep_id.strip().lower() in aliases:
                report.warn(n, "представитель {!r} распознан как {}".format(
                    rep_id, aliases[rep_id.strip().lower()]))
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
        raw_conf = row.get("confidence", "")
        if str(raw_conf).strip():
            conf = _to_float(raw_conf)
            if conf is None or conf < 0.0 or conf > 1.0:
                report.error(n, "confidence должно быть числом от 0 до 1")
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
                                             row.get("aliases", "")))
            added += 1
        else:
            node.name = row.get("name") or node.name
            if "aliases" in row:
                node.aliases = row.get("aliases", "")
            updated += 1
    return {"added": added, "updated": updated}


def apply_representatives(project, rows):
    added = updated = 0
    for row in rows:
        rid = row.get("representative_id", "")
        if not rid:
            continue
        cid = row.get("class_id", "") or ""
        if cid and project.find_class(cid) is None:
            project.classes.append(ClassNode(cid, cid))
        rep = project.find_representative(rid)
        values = {
            "name": row.get("name") or rid,
            "class_id": cid,
            "weight": _to_float(row.get("weight")) if str(row.get("weight", "")).strip() else 1.0,
            "gain_db": _to_float(row.get("gain_db")) if str(row.get("gain_db", "")).strip() else 0.0,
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
    if not project.collections:
        project.collections.append(Collection("main", "Проект", "."))
    default_id = project.collections[0].id
    known_collections = {c.id for c in project.collections}
    for row in rows:
        rid = row.get("recording_id", "")
        if not rid:
            continue
        cid = row.get("collection_id", "") or ""
        if cid not in known_collections:
            cid = default_id
        duration = _to_float(row.get("duration_s"))
        rate = _to_float(row.get("sample_rate"))
        rec = project.find_recording(rid)
        values = {
            "file": row.get("file", ""),
            "duration_s": duration if duration is not None else 0.0,
            "sample_rate": int(round(rate)) if rate is not None else 44100,
            "license": row.get("license", ""),
            "note": row.get("note", ""),
            "collection_id": cid,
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
    aliases = _rep_alias_map(project)
    added = pending = 0
    for row in rows:
        rec_id = row.get("recording_id", "")
        rec = project.find_recording(rec_id)
        onset = _to_float(row.get("onset"))
        offset = _to_float(row.get("offset"))
        if rec is None or onset is None or offset is None or offset <= onset:
            continue
        duration = float(rec.duration_s or 0.0)
        onset = round(max(0.0, onset), 4)
        offset = round(offset, 4)
        if duration > 0:
            offset = min(offset, round(duration, 4))
        if offset <= onset:
            continue
        raw = row.get("representative_id", "")
        given_label = row.get("label", "")
        rep_id = ""
        label = given_label
        rep = project.find_representative(raw) if raw else None
        if rep is not None:
            rep_id = raw
            if not label:
                label = rep.name
        else:
            lookup = given_label or raw
            rep_id = resolve_label_id(project, lookup) or aliases.get(str(lookup).strip().lower(), "")
            if rep_id:
                rep = project.find_representative(rep_id)
                if not label and rep is not None:
                    label = rep.name
            elif not label:
                label = raw
        source = row.get("source", "")
        if source not in MARKING_SOURCES:
            source = "import"
        conf = _to_float(row.get("confidence"))
        conf = 1.0 if conf is None else max(0.0, min(1.0, conf))
        project.markings.append(Marking(
            id=new_id("mk"),
            recording_id=rec_id,
            representative_id=rep_id,
            onset=onset,
            offset=offset,
            confidence=conf,
            source=source,
            note=row.get("note", ""),
            label=str(label),
        ))
        added += 1
        if not rep_id:
            pending += 1
    return {"added": added, "pending": pending}
