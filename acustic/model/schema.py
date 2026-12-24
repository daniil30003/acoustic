# -*- coding: utf-8 -*-
"""Модель данных проекта, версия 2.

Термины:
- ClassNode — группа (нужна для выборки);
- Representative — класс (звуковая метка), может быть без группы;
- выборка строится только по группам, классы без группы в неё не попадают.
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime

SCHEMA_VERSION = 2

MARKING_SOURCES = ("manual", "import", "auto")
MOTION_KINDS = ("static", "linear", "curved")
MOTION_ALIASES = {"walk": "curved", "стоя": "static", "стоячее": "static",
                  "прямолинейное": "linear", "криволинейное": "curved"}


def normalize_motion(value):
    key = str(value or "").strip().lower()
    key = MOTION_ALIASES.get(key, key)
    return key if key in MOTION_KINDS else "static"


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix="id"):
    import uuid
    return prefix + "_" + uuid.uuid4().hex[:8]


@dataclass
class ClassNode:
    """Группа классов. Вложенности нет: только плоский список."""
    id: str
    name: str
    aliases: str = ""

    def alias_list(self):
        return [a.strip() for a in self.aliases.split(";") if a.strip()]


@dataclass
class Representative:
    """Класс (звуковая метка). class_id — группа или "" (без группы)."""
    id: str
    name: str
    class_id: str = ""
    weight: float = 1.0
    gain_db: float = 0.0
    license: str = ""
    note: str = ""


@dataclass
class Collection:
    """Набор: папка со своим комплектом WAV + CSV."""
    id: str
    name: str
    root: str = "."
    recursive: bool = True
    enabled: bool = True
    note: str = ""


@dataclass
class Recording:
    id: str
    file: str
    duration_s: float = 0.0
    sample_rate: int = 44100
    license: str = ""
    note: str = ""
    collection_id: str = ""
    source_path: str = ""


@dataclass
class Marking:
    id: str
    recording_id: str
    representative_id: str
    onset: float
    offset: float
    confidence: float = 1.0
    source: str = "manual"
    note: str = ""
    label: str = ""

    @property
    def length(self):
        return self.offset - self.onset


@dataclass
class RoomSpec:
    reflect_min: float = 0.35
    reflect_max: float = 0.75
    x_min: float = 4.0
    x_max: float = 12.0
    y_min: float = 3.0
    y_max: float = 10.0
    z_min: float = 2.6
    z_max: float = 5.0
    t60_min: float = 0.3
    t60_max: float = 0.9
    motions: list = field(default_factory=lambda: list(MOTION_KINDS))
    bins: int = 2
    replicates: int = 3
    mic_radius: float = 0.05
    per_engine: dict = field(default_factory=dict)
    rooms_count: int = 0
    floor_reflect_min: float = 0.80
    floor_reflect_max: float = 0.95
    ceiling_reflect_min: float = 0.40
    ceiling_reflect_max: float = 0.70
    use_t60: bool = False


@dataclass
class Scenario:
    """Смесь групп. classes — id групп; overlap < 0 — брать общий из выборки."""
    id: str
    classes: list = field(default_factory=list)
    mass: float = 1.0
    overlap: float = -1.0


@dataclass
class SamplingSpec:
    test_new_conditions: bool = True
    test_room_share: float = 0.25
    test_sector_share: float = 0.25
    allow_triples: bool = False
    split_test: float = 0.15
    budget: int = 240
    seed: int = 20260601
    scene_duration: float = 6.0
    max_polyphony: int = 2
    overlap: float = 0.45
    azimuth_sectors: int = 8
    distance_min: float = 1.2
    distance_max: float = 5.5
    elevation_min: float = -25.0
    elevation_max: float = 45.0
    snr_min: float = 6.0
    snr_max: float = 26.0
    split_train: float = 0.7
    split_val: float = 0.15
    fill: float = 0.7
    height_min: float = -0.6
    height_max: float = 0.8
    motion_speed: float = 0.6
    motion_step: float = 0.05
    mic_placement: str = "random"
    mic_anchor: list = field(default_factory=list)


@dataclass
class MicArraySpec:
    id: str
    name: str = "Массив"
    positions: list = field(default_factory=list)
    direction: list = field(default_factory=lambda: [1.0, 0.0, 0.0])
    anchor: list = field(default_factory=list)


@dataclass
class SynthSpec:
    engine: str = "pyroom"
    sample_rate: int = 24000
    ir_duration: float = 1.4
    max_order: int = 2
    motion_segments: int = 3
    mic_radius: float = 0.05
    noise_db: float = -46.0
    gain_db: float = -3.0
    mic_array_id: str = "tetra4"
    mic_scale: float = 1.0
    time_step: float = 0.05
    per_engine: dict = field(default_factory=dict)


@dataclass
class Project:
    name: str = "Новый проект"
    version: int = SCHEMA_VERSION
    created: str = field(default_factory=now_iso)
    modified: str = field(default_factory=now_iso)
    classes: list = field(default_factory=list)
    collections: list = field(default_factory=list)
    representatives: list = field(default_factory=list)
    recordings: list = field(default_factory=list)
    mic_arrays: list = field(default_factory=list)
    markings: list = field(default_factory=list)
    aliases: dict = field(default_factory=dict)
    room: RoomSpec = field(default_factory=RoomSpec)
    scenarios: list = field(default_factory=list)
    sampling: SamplingSpec = field(default_factory=SamplingSpec)
    synth: SynthSpec = field(default_factory=SynthSpec)
    plan: dict = field(default_factory=dict)
    coverage: dict = field(default_factory=dict)

    # ---------- поиск ----------

    def find_class(self, cid):
        for c in self.classes:
            if c.id == cid:
                return c
        return None

    def find_representative(self, rid):
        for r in self.representatives:
            if r.id == rid:
                return r
        return None

    def find_recording(self, rid):
        for r in self.recordings:
            if r.id == rid:
                return r
        return None

    def find_collection(self, cid):
        for c in self.collections:
            if c.id == cid:
                return c
        return None

    def unresolved_markings(self):
        return [m for m in self.markings if not m.representative_id]

    def find_marking(self, mid):
        for m in self.markings:
            if m.id == mid:
                return m
        return None

    def leaf_classes(self):
        """Совместимость со старым именем: все группы плоские."""
        return list(self.classes)

    def class_path(self, cid):
        node = self.find_class(cid)
        return node.name if node is not None else ""

    def representatives_of(self, class_id):
        """Классы (звуки) группы. Без id — только классы без группы."""
        if not class_id:
            return [r for r in self.representatives if not r.class_id]
        return [r for r in self.representatives if r.class_id == class_id]

    def markings_of(self, recording_id):
        items = [m for m in self.markings if m.recording_id == recording_id]
        items.sort(key=lambda m: m.onset)
        return items

    def markings_of_representative(self, representative_id):
        return [m for m in self.markings if m.representative_id == representative_id]

    def representative_ids_with_markings(self):
        return {m.representative_id for m in self.markings if m.representative_id}

    # ---------- сериализация ----------

    def to_dict(self):
        self.modified = now_iso()
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(data or {})
        if "recordings" not in data and "instances" in data:
            data = _migrate_v1(data)
        data = _migrate_flat_groups(data)
        proj = cls()
        proj.name = data.get("name", proj.name)
        proj.version = int(data.get("version", SCHEMA_VERSION))
        proj.created = data.get("created", proj.created)
        proj.modified = data.get("modified", proj.modified)
        proj.classes = [ClassNode(**{k: v for k, v in _pick(c, ClassNode).items()
                                     if k != "parent"})
                        for c in data.get("classes", [])]
        proj.collections = [Collection(**_pick(c, Collection)) for c in data.get("collections", [])]
        proj.representatives = [Representative(**_pick(r, Representative))
                                for r in data.get("representatives", [])]
        proj.recordings = [Recording(**_pick(r, Recording)) for r in data.get("recordings", [])]
        proj.markings = [Marking(**_pick(m, Marking)) for m in data.get("markings", [])]
        proj.aliases = dict(data.get("aliases") or {})
        room_data = dict(data.get("room") or {})
        legacy_t60 = ("t60_min" in room_data and "reflect_min" not in room_data
                      and "reflect_max" not in room_data)
        room_data = _normalize_room_data(room_data, legacy_t60)
        proj.room = RoomSpec(**_pick(room_data, RoomSpec))
        proj.room.use_t60 = bool(legacy_t60 or room_data.get("use_t60"))
        scenario_rows = []
        for s in data.get("scenarios", []):
            payload = _pick(s, Scenario)
            payload["classes"] = [c for c in payload.get("classes", []) if proj.find_class(c)]
            payload["overlap"] = float(payload.get("overlap", -1.0))
            scenario_rows.append(Scenario(**payload))
        proj.scenarios = scenario_rows
        sampling_data = dict(data.get("sampling") or {})
        if "split_test" not in sampling_data:
            sampling_data["split_test"] = max(
                0.0, 1.0 - float(sampling_data.get("split_train", 0.7))
                - float(sampling_data.get("split_val", 0.15)))
        proj.sampling = SamplingSpec(**_pick(sampling_data, SamplingSpec))
        proj.synth = SynthSpec(**_pick(data.get("synth", {}) or {}, SynthSpec))
        if not isinstance(proj.synth.per_engine, dict):
            proj.synth.per_engine = {}
        proj.mic_arrays = [MicArraySpec(**_pick(a, MicArraySpec))
                           for a in data.get("mic_arrays", [])]
        plan = data.get("plan") or {}
        if isinstance(plan, dict):
            for scene in plan.get("scenes", []) or []:
                if isinstance(scene, dict) and isinstance(scene.get("room"), dict):
                    scene["room"]["motion"] = normalize_motion(scene["room"].get("motion"))
        proj.plan = plan if isinstance(plan, dict) else {}
        proj.coverage = data.get("coverage") or {}
        return proj

    def stats(self):
        return {
            "classes": len(self.classes),
            "leaf_classes": len(self.classes),
            "collections": len(self.collections),
            "representatives": len(self.representatives),
            "recordings": len(self.recordings),
            "markings": len(self.markings),
            "unresolved": len(self.unresolved_markings()),
            "audio_seconds": round(sum(r.duration_s for r in self.recordings), 2),
            "marked_seconds": round(sum(m.length for m in self.markings), 2),
        }


def _pick(data, cls_type):
    allowed = set(cls_type.__dataclass_fields__.keys())
    return {k: v for k, v in (data or {}).items() if k in allowed}


def _normalize_room_data(data, legacy_t60):
    row = dict(data)
    motions = [normalize_motion(m) for m in (row.get("motions") or list(MOTION_KINDS))]
    seen = []
    for m in motions:
        if m not in seen:
            seen.append(m)
    row["motions"] = seen or list(MOTION_KINDS)
    return row


def _migrate_flat_groups(data):
    """Миграция старых вложенных групп в плоские + сценарии только по группам."""
    out = dict(data)
    raw_classes = [dict(c) for c in (out.get("classes") or [])]
    by_id = {c.get("id"): c for c in raw_classes if c.get("id")}
    roots = {}
    for cid in by_id:
        cur, seen = cid, set()
        while cur in by_id and cur not in seen:
            seen.add(cur)
            parent = by_id[cur].get("parent")
            if not parent or parent not in by_id:
                break
            cur = parent
        roots[cid] = cur
    for c in raw_classes:
        c.pop("parent", None)
    reps = []
    rep_group = {}
    for rep in out.get("representatives") or []:
        row = dict(rep)
        cid = row.get("class_id") or ""
        if cid in roots:
            row["class_id"] = roots[cid]
        elif cid and cid not in by_id:
            # неизвестная группа — класс остаётся без группы
            row["class_id"] = ""
        rep_group[row.get("id")] = row.get("class_id") or ""
        reps.append(row)
    scenarios = []
    for sc in out.get("scenarios") or []:
        row = dict(sc)
        seen, merged = set(), []
        for cid in row.get("classes") or []:
            gid = roots.get(cid, cid)
            if gid not in by_id and cid in rep_group:
                gid = rep_group[cid]
            if gid and gid in by_id and gid not in seen:
                seen.add(gid)
                merged.append(gid)
        row["classes"] = merged
        if merged:
            scenarios.append(row)
    out["classes"] = raw_classes
    out["representatives"] = reps
    out["scenarios"] = scenarios
    return out


def _migrate_v1(data):
    """Старая схема: instance = файл, annotation = интервал с меткой класса."""
    out = dict(data)
    out["recordings"] = []
    out["representatives"] = []
    out["markings"] = []
    class_names = {c.get("id"): c.get("name", c.get("id")) for c in data.get("classes", [])}
    instance_class = {i.get("id"): i.get("class_id") for i in data.get("instances", [])}
    instance_weight = {i.get("id"): i.get("weight", 1.0) for i in data.get("instances", [])}
    for inst in data.get("instances", []):
        out["recordings"].append({
            "id": inst.get("id"), "file": inst.get("file", ""),
            "duration_s": inst.get("duration_s", 0.0),
            "sample_rate": inst.get("sample_rate", 44100),
            "license": inst.get("license", ""), "note": inst.get("note", ""),
        })
    rep_by_class = {}
    for ann in data.get("annotations", []):
        cls = ann.get("label") or instance_class.get(ann.get("instance_id"), "unassigned")
        if cls not in rep_by_class:
            rep_by_class[cls] = "rep_" + str(cls)
            out["representatives"].append({
                "id": rep_by_class[cls],
                "name": class_names.get(cls, str(cls)),
                "class_id": cls,
                "weight": instance_weight.get(ann.get("instance_id"), 1.0),
                "gain_db": 0.0, "license": "", "note": "создан при миграции v1",
            })
        out["markings"].append({
            "id": ann.get("id") or new_id("mk"),
            "recording_id": ann.get("instance_id"),
            "representative_id": rep_by_class[cls],
            "onset": ann.get("onset", 0.0), "offset": ann.get("offset", 0.0),
            "confidence": ann.get("confidence", 1.0),
            "source": ann.get("source", "manual"), "note": ann.get("note", ""),
        })
    out["version"] = SCHEMA_VERSION
    return out


def demo_project():
    p = Project(name="Демонстрационный проект")
    p.classes = [
        ClassNode("weapon", "Оружие"),
        ClassNode("music", "Музыкальные инструменты"),
        ClassNode("voice", "Голоса"),
    ]
    p.representatives = [
        Representative("ak102", "АК-102", "weapon"),
        Representative("ak105", "АК-105", "weapon"),
        Representative("violin", "Скрипка", "music"),
        Representative("guitar", "Гитара", "music"),
        Representative("voice_m", "Мужской голос", "voice"),
        Representative("voice_f", "Женский голос", "voice"),
    ]
    groups = [c.id for c in p.classes]
    for cid in groups:
        p.scenarios.append(Scenario("s_" + cid, [cid], 1.0))
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            p.scenarios.append(Scenario("s_" + groups[i] + "_" + groups[j],
                                        [groups[i], groups[j]], 2.0, 0.5))
    return p
