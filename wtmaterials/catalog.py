"""Validate the entire editable library before passing numbers to the renderer."""
import copy
import json
import math
from pathlib import Path
import re
import numpy as np

from . import InputError
from .native import ROOT

KINDS = ["materials", "paints", "environments", "conditions"]
TYPES = ["paint", "alloy", "rubber", "glass", "cloth", "plastic", "wood", "grip", "cable", "screen"]
FEATURES = ["plain", "skirt", "top", "roadwheel", "track", "exhaust", "weld", "lens", "wrap", "connector", "leading", "rotor", "waterline"]
PATTERNS = ["solid", "organic", "digital", "angular", "stripe"]
COMMON = "id version label note source confidence".split()
FIELDS = {
    "materials": "family finish color under primer rough metal grain variation wear soil wet rust under_metal alpha".split(),
    "paints": "operator branch era scheme colors mode motif softness finish_offset aging primer".split(),
    "environments": "dust_color mud_color rust_color salt_color dust mud rain snow salt abrasive humid settling wind splash_height grain_size".split(),
    "conditions": "exposure damage dirt oxidation grease fade".split(),
}
LIMITS = {
    "rough": (.045, 1), "grain": (0, 4), "variation": (0, 3), "wear": (0, 3),
    "soil": (0, 3), "wet": (0, 2), "motif": (.02, 32), "softness": (0, .2),
    "finish_offset": (-.45, .45), "aging": (0, 2), "settling": (0, 3),
    "splash_height": (.005, 12), "grain_size": (.1, 12),
    **{k: (0, 3) for k in FIELDS["conditions"]},
    **{k: (0, 2) for k in ("mud", "dust", "salt", "rain", "snow")},
}


def read_json(path):
    def pairs(items):
        result = {}
        for k, val in items:
            if k in result:
                raise InputError(f"{Path(path).name} 中配置键出现重复 · {k}")
            result[k] = val
        return result
    with Path(path).open(encoding="utf-8-sig") as f:
        return json.load(f, object_pairs_hook=pairs)


def save_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)+"\n", encoding="utf-8")


def keys(record, fields, where, required=()):
    if not isinstance(record, dict):
        raise InputError(f"{where} 应为 JSON 对象")
    surplus = sorted(record.keys() - set(fields))
    missing = sorted(set(required) - record.keys())
    if surplus or missing:
        raise InputError(f"{where} 字段问题 · 多余 {surplus} · 缺少 {missing}")


def identifier(item):
    if not isinstance(item, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,62}", item):
        raise InputError(f"编号无效 · {item!r}")
    return item


def number(x, low, high, name, integer=False):
    if type(x) not in ((int,) if integer else (float, int)) or not low <= x <= high:
        raise InputError(f"{name} 需要介于 {low} 至 {high} 之间的{'整数' if integer else '数值'}")
    return x


def rgb(text):
    if not isinstance(text, str) or not re.fullmatch("#[a-fA-F0-9]{6}", text):
        raise InputError(f"颜色须使用 #RRGGBB · {text!r}")
    return list(bytes.fromhex(text[1:]))


def validate(kind, v):
    spec = COMMON + FIELDS[kind]
    keys(v, spec, kind, spec)
    identifier(v["id"])
    number(v["version"], 1, 999, "version", True)
    for field in ("label", "note", "source", "confidence"):
        if not isinstance(v[field], str) or not v[field].strip():
            raise InputError(f"{v['id']} 需要 {field}")
    if kind == "materials":
        if v["family"] not in TYPES or v["finish"] not in ("fixed", "steel", "aluminium", "composite"):
            raise InputError("未定义的材质类别或涂层")
        if v["finish"] != "fixed" and v["family"] not in ("paint", "grip"):
            raise InputError("只允许漆层和防滑层接受换漆")
        if v["rust"] != 0 and (v["family"] in ("rubber", "cloth", "glass", "plastic", "wood")
                                or v["finish"] in ("aluminium", "composite")):
            raise InputError("非铁基表面禁止铁锈")
    if kind == "paints":
        for field in ("operator", "era", "branch", "scheme"):
            identifier(v[field])
        if v["mode"] not in PATTERNS or not isinstance(v["colors"], list) or not 1 <= len(v["colors"]) <= 4:
            raise InputError("不支持的迷彩图案或色数")
        if (v["mode"] == "solid") != (len(v["colors"]) == 1):
            raise InputError("纯色需要一种色，迷彩需要两至四种色")
        for col in v["colors"]:
            rgb(col)
    if kind == "environments":
        w = v["wind"]
        if not isinstance(w, list) or len(w) != 2:
            raise InputError("风向需要两个水平分量")
        for item in w:
            number(item, -1, 1, "wind")
        if math.hypot(*w) > 1.001:
            raise InputError("水平风向向量的长度应小于等于 1")
    for f in FIELDS[kind]:
        if f in ("family", "finish", "operator", "era", "branch", "scheme", "mode", "colors", "wind"):
            continue
        if f in ("color", "primer", "under") or f.endswith("_color"):
            rgb(v[f])
        else:
            number(v[f], *LIMITS.get(f, (0, 1)), f)


class Library:
    def __init__(self, folder=None):
        self.root = Path(folder) if folder else ROOT / "catalog"
        self.sources = read_json(self.root / "sources.json")
        self.entries = {k: {} for k in KINDS}
        for kind in KINDS:
            for file in sorted((self.root / kind).rglob("*.json")):
                entry = read_json(file)
                try:
                    validate(kind, entry)
                    code = entry["id"]
                    if code in self.entries[kind]:
                        raise InputError(f"重复编号 {code}")
                    if entry["source"] not in self.sources:
                        raise InputError(f"未定义资料来源 {entry['source']}")
                except InputError as e:
                    raise InputError(f"{file.name} · {e}") from e
                self.entries[kind][code] = entry
            if not self.entries[kind]:
                raise InputError(f"材质库缺少 {kind}")

    def get(self, kind, name, changes=None):
        if not isinstance(name, str) or name not in self.entries[kind]:
            raise InputError(f"{kind} 不包含预设 {name!r}")
        v = copy.deepcopy(self.entries[kind][name])
        if changes is not None:
            keys(changes, FIELDS[kind], name)
            v.update(changes)
            validate(kind, v)
        return v

    def settings(self, job):
        adjustments = job.get("adjust", {})
        keys(adjustments, ("paint", "environment", "condition"), "adjust")
        p, e, c = [self.get(k+"s", job[k], adjustments.get(k)) for k in ("paint", "environment", "condition")]
        colors = p["colors"] + p["colors"][:1]*(4-len(p["colors"]))
        colors += [e[name+"_color"] for name in ("dust", "mud", "rust", "salt")]
        values = [v for color in colors for v in rgb(color)] + [
            len(p["colors"]), PATTERNS.index(p["mode"]), p["motif"], p["softness"], p["finish_offset"], p["aging"]]
        values += [e[k] for k in "dust mud rain snow salt abrasive humid settling".split()]
        values += [c[k] for k in FIELDS["conditions"]]
        values += [*e["wind"], e["splash_height"], e["grain_size"], number(job.get("waterline_m",0),0,1500,"waterline_m"), 0.]
        buf = np.asarray(values, "<f4")
        buf.view("<u4")[-1] = number(job.get("seed", 1042), 0, 0xffffffff, "seed", True)
        return buf, {"paint": p, "environment": e, "condition": c}

    def rule(self, spec, paint, lo, hi):
        m = self.get("materials", spec["material"], spec.get("adjust"))
        feat, axis = spec.get("feature", "plain"), spec.get("axis", "Y")
        if feat not in FEATURES or axis not in ("X", "Y", "Z"):
            raise InputError(f"未定义的部件特征或轴向 · {feat} {axis}")
        if feat == "roadwheel" and m["finish"] == "fixed":
            raise InputError("一体式负重轮需要使用可上漆的轮芯材质")
        if feat == "lens" and m["family"] != "glass":
            raise InputError("透镜特征需要玻璃材质")
        primer = paint["primer"] if m["finish"] == "steel" else m["primer"]
        if "primer" in spec.get("adjust", {}):
            primer = m["primer"]
        row = [*rgb(m["color"]), *rgb(m["under"]), *rgb(primer), *((hi+lo)*.5), *((hi-lo)*.5),
               TYPES.index(m["family"]), float(m["finish"] != "fixed")]
        row += [m[k] for k in "rough metal grain variation wear soil wet rust under_metal".split()]
        row += [FEATURES.index(feat), ["X","Y","Z"].index(axis),
                number(spec.get("tire", .786), .1, 1., "tire"),
                number(spec.get("scale", 1.), .1, 20., "scale"),
                number(spec.get("rough_offset", 0.), -.6, .6, "rough_offset"), m["alpha"]]
        return row
