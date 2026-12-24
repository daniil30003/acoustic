# -*- coding: utf-8 -*-
"""Чтение и запись CSV обмена."""

import csv
import io
from pathlib import Path

TAXONOMY_COLUMNS = ["class_id", "name", "aliases"]
REPRESENTATIVE_COLUMNS = ["representative_id", "name", "class_id", "weight",
                          "gain_db", "license", "note"]
RECORDING_COLUMNS = ["recording_id", "file", "collection_id", "duration_s",
                     "sample_rate", "license", "note"]
MARKING_COLUMNS = ["recording_id", "representative_id", "label", "onset", "offset",
                   "confidence", "source", "note"]

ENCODINGS = ("utf-8-sig", "utf-8", "cp1251")


class CsvError(Exception):
    pass


class Table:
    def __init__(self, header, rows, delimiter=",", encoding="utf-8", path=None):
        self.header = header
        self.rows = rows
        self.delimiter = delimiter
        self.encoding = encoding
        self.path = path

    def __len__(self):
        return len(self.rows)


def decode_text(raw):
    """Декодирует байты или возвращает строку. utf-8-sig → utf-8 → cp1251."""
    if isinstance(raw, str):
        return raw
    for enc in ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise CsvError("Не удалось определить кодировку файла")


def read_text(path):
    try:
        return decode_text(Path(path).read_bytes())
    except OSError as exc:
        raise CsvError("Не удалось прочитать файл: {}".format(exc)) from exc


def _read_text(path):
    raw = Path(path).read_bytes()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise CsvError("Не удалось определить кодировку файла: " + str(path))


def _sniff_delimiter(sample):
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        return ";" if first.count(";") > first.count(",") else ","


def read_table(path):
    text, enc = _read_text(path)
    if not text.strip():
        raise CsvError("Файл пуст: " + str(path))
    delimiter = _sniff_delimiter(text[:4096])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(str(v).strip() for v in r)]
    if not rows:
        raise CsvError("В файле нет строк: " + str(path))
    header = [h.strip().lower() for h in rows[0]]
    data = []
    for raw in rows[1:]:
        item = {}
        for idx, name in enumerate(header):
            item[name] = raw[idx].strip() if idx < len(raw) else ""
        data.append(item)
    return Table(header, data, delimiter, enc, str(path))


def csv_string(columns, rows, delimiter=","):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, delimiter=delimiter,
                            extrasaction="ignore", quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    for row in rows:
        writer.writerow({c: row.get(c, "") for c in columns})
    return buffer.getvalue()


def write_table(path, columns, rows, delimiter=","):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(csv_string(columns, rows, delimiter), encoding="utf-8-sig", newline="")
    return path


def taxonomy_rows(project):
    return [{"class_id": c.id, "name": c.name, "aliases": c.aliases}
            for c in project.classes]


def representative_rows(project):
    return [{"representative_id": r.id, "name": r.name, "class_id": r.class_id,
             "weight": r.weight, "gain_db": r.gain_db, "license": r.license, "note": r.note}
            for r in project.representatives]


def recording_rows(project):
    return [{"recording_id": r.id, "file": r.file,
             "collection_id": getattr(r, "collection_id", ""),
             "duration_s": r.duration_s, "sample_rate": r.sample_rate,
             "license": r.license, "note": r.note}
            for r in project.recordings]


def marking_rows(project):
    return [{"recording_id": m.recording_id, "representative_id": m.representative_id,
             "label": m.label, "onset": m.onset, "offset": m.offset,
             "confidence": m.confidence, "source": m.source, "note": m.note}
            for m in project.markings]


def write_all(project, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return {
        "taxonomy": write_table(folder / "taxonomy.csv", TAXONOMY_COLUMNS, taxonomy_rows(project)),
        "representatives": write_table(folder / "representatives.csv",
                                       REPRESENTATIVE_COLUMNS, representative_rows(project)),
        "recordings": write_table(folder / "recordings.csv",
                                  RECORDING_COLUMNS, recording_rows(project)),
        "markings": write_table(folder / "markings.csv", MARKING_COLUMNS, marking_rows(project)),
    }
