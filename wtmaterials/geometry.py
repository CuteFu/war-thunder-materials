"""Load static OBJ/GLB without opening any referenced texture or material file."""
import json
import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path
import numpy as np

from . import InputError

UNITS = {"m": 1., "cm": .01, "mm": .001, "in": .0254, "ft": .3048}


def digest(*items):
    h = hashlib.sha256()
    for item in items:
        if isinstance(item, np.ndarray):
            h.update(memoryview(np.ascontiguousarray(item)).cast("B"))
        else:
            h.update(json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        h.update(b"\x00")
    return h.hexdigest()


@dataclass
class Geometry:
    names: list
    faces: np.ndarray    # contiguous [triangle, vertex, XYZUV], Z up, metres, V upwards
    parts: np.ndarray    # per triangle, zero based

    def __post_init__(self):
        self.faces = np.asarray(self.faces, dtype="<f4", order="C")
        self.parts = np.asarray(self.parts, dtype="<i4", order="C")
        if (self.faces.ndim != 3 or self.faces.shape[1:] != (3, 5) or
                not 0 < len(self.faces) <= 20_000_000 or self.parts.shape != (len(self.faces),)):
            raise InputError("需要包含三角形、顶点和 UV 的静态网格")
        if not np.isfinite(self.faces).all() or np.abs(self.faces[..., :3]).max() > 1500:
            raise InputError("几何值异常或超出单台载具的尺度范围，请核对单位")
        if np.abs(self.faces[..., 3:]).max() > 10000:
            raise InputError("UV 超出合理范围，请检查导出")
        if (len(self.names) == 0 or len(set(self.names)) != len(self.names) or
                any(not isinstance(n, str) or not n.strip() for n in self.names) or
                self.parts.max() >= len(self.names) or self.parts.min() < 0 or
                not np.bincount(self.parts, minlength=len(self.names)).all()):
            raise InputError("部件名或三角形部件索引无效")
        self.key = digest(self.names, self.faces, self.parts)
        self.lo = np.full((len(self.names), 3), np.inf, np.float32)
        self.hi = -self.lo
        p = self.faces[..., :3]
        np.minimum.at(self.lo, self.parts, p.min(axis=1))
        np.maximum.at(self.hi, self.parts, p.max(axis=1))
        xyz = p[:, 1:] - p[:, :1]
        area = np.cross(xyz[:, 0], xyz[:, 1])
        self.degenerate = np.einsum("ij,ij->i", area, area) <= 1.e-22
        uv = self.faces[..., 3:]
        a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        self.uv_area = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
        self.outside = ((uv < -1e-5) | (uv > 1.00001)).any(axis=(1, 2))
        if self.degenerate.all():
            raise InputError("模型没有可用的非退化三角形")

    def report(self):
        def counts(mask):
            return np.bincount(self.parts[mask], minlength=len(self.names)).tolist()
        n = np.bincount(self.parts).tolist()
        bad, uv, neg, external = [counts(x) for x in
                                  (self.degenerate, abs(self.uv_area) < 1.e-12,
                                   self.uv_area < -1.e-12, self.outside)]
        entries = []
        for i, name in enumerate(self.names):
            entries.append(dict(name=name, triangles=n[i], degenerate=bad[i], zero_uv=uv[i],
                                flipped_uv=neg[i], external_uv=external[i],
                                bounds_m=np.round(np.array([self.lo[i], self.hi[i]], float), 6).tolist()))
        return dict(geometry_id=self.key, triangles=len(self.faces), part_count=len(self.names),
                    size_m=np.round((self.hi.max(0) - self.lo.min(0)).astype(float), 6).tolist(),
                    parts=entries)


def _obj(path, allow_missing=False):
    points, uvs, face, tex, parts, names = [], [], [], [], [], {}
    obj, group, slot = "", "", ""

    def index(raw, n):
        i = int(raw)
        if not i or i > n or i < -n:
            raise InputError("顶点或纹理坐标索引越界")
        return i-1 if i > 0 else n+i

    with path.open(encoding="utf-8-sig", errors="strict") as f:
        for num, line in enumerate(f, 1):
            keys = line.partition("#")[0].split()
            if not keys:
                continue
            word = keys[0]
            try:
                if word in ("v", "vt"):
                    width = 3 if word == "v" else 2
                    if len(keys) < width+1:
                        raise InputError("顶点分量不足")
                    (points if word == "v" else uvs).append(list(map(float, keys[1:width+1])))
                elif word == "o":
                    obj, group = " ".join(keys[1:]), ""
                elif word == "g":
                    group = " ".join(keys[1:])
                elif word == "usemtl":
                    slot = " ".join(keys[1:])
                elif word == "f":
                    if len(keys) < 4:
                        raise InputError("面至少需要三个顶点")
                    name = "/".join(x for x in (obj, group if group != obj else "", slot) if x) or "mesh"
                    pid = names.setdefault(name, len(names))
                    vertices, coords = [], []
                    for item in keys[1:]:
                        bits = item.split("/")
                        if (len(bits) < 2 or not bits[1]) and not allow_missing:
                            raise InputError("面缺少 UV，请展开 UV 后重新导出")
                        vertices.append(index(bits[0], len(points)))
                        coords.append(index(bits[1], len(uvs)) if len(bits)>1 and bits[1] else -1)
                    for i in range(2, len(vertices)):
                        face.append([vertices[0], vertices[i-1], vertices[i]])
                        tex.append([coords[0], coords[i-1], coords[i]])
                        parts.append(pid)
            except (ValueError, IndexError) as exc:
                raise InputError(f"OBJ 第 {num} 行 · {exc}") from exc
    if not face:
        raise InputError("OBJ 未找到面")
    uvs.append([0.,0.])  # Missing corners are only accepted before a full UV rebuild.
    data = np.concatenate([np.asarray(points, float)[face], np.asarray(uvs, float)[tex]], axis=2)
    return list(names), data, np.asarray(parts)


def _matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    q = np.asarray(node.get("rotation", [0., 0., 0., 1.]), float)
    if np.linalg.norm(q) < 1e-10:
        raise InputError("GLB 四元数无效")
    x, y, z, w = q / np.linalg.norm(q)
    r = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                  [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                  [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    result = np.eye(4)
    result[:3, :3] = r @ np.diag(node.get("scale", [1., 1., 1.]))
    result[:3, 3] = node.get("translation", [0., 0., 0.])
    return result


def _glb(path, allow_missing=False):
    raw = memoryview(path.read_bytes())
    if len(raw) < 20 or struct.unpack_from("<4sII", raw) != (b"glTF", 2, len(raw)):
        raise InputError("需要二进制 GLB 2.0")
    chunks, pos = {}, 12
    while pos < len(raw):
        length, typ = struct.unpack_from("<I4s", raw, pos)
        pos += 8
        if pos + length > len(raw) or typ in chunks:
            raise InputError("GLB 区块损坏")
        chunks[typ] = raw[pos:pos+length]
        pos += length
    g, buf = json.loads(bytes(chunks[b"JSON"])), chunks[b"BIN\x00"]
    if g.get("animations") or g.get("skins"):
        raise InputError("请先将动画或骨骼固化到静态姿态再导出")
    compressed = any('EXT_meshopt_compression' in v.get("extensions",{}) for v in g.get('bufferViews',[]))
    if (not compressed and len(g["buffers"]) != 1) or any('uri' in b for b in g["buffers"]) or len(buf) < g["buffers"][0]["byteLength"]:
        raise InputError("仅支持内嵌几何数据的 GLB")
    if compressed:
        from .meshopt import unpack
        buf=unpack(g,buf)
    types = {5120:"i1", 5121:"u1", 5122:"<i2", 5123:"<u2", 5125:"<u4", 5126:"<f4"}

    def get(seq, idx):
        if type(idx) is not int or not 0 <= idx < len(seq):
            raise InputError("GLB 索引不存在")
        return seq[idx]

    def read(idx, form):
        a = get(g["accessors"], idx)
        if "sparse" in a or a["type"] != form or "bufferView" not in a:
            raise InputError("GLB 需要展开的常规顶点属性")
        view = get(g["bufferViews"], a["bufferView"])
        if view["buffer"] != 0 or "EXT_meshopt_compression" in view.get("extensions", {}):
            raise InputError("请导出未压缩 GLB")
        dtype = np.dtype(types[a["componentType"]])
        count = a["count"]
        n = dict(VEC3=3, VEC2=2, SCALAR=1)[form]
        w = n*dtype.itemsize
        stride, offset = view.get("byteStride", w), a.get("byteOffset", 0)
        start = view.get("byteOffset", 0)
        if (min(start, offset) < 0 or not 0 < count <= 60_000_000 or stride < w or
                offset + stride*(count-1) + w > view["byteLength"] or start+view["byteLength"] > len(buf)):
            raise InputError("GLB 缓冲区越界")
        arr = np.ndarray((count, n), dtype, buf, offset+start, strides=(stride, dtype.itemsize))
        if form == "SCALAR" and (dtype.kind != "u" or a.get("normalized")):
            raise InputError("GLB 三角形索引必须为无符号整数")
        if dtype.kind != "f" and a.get("normalized"):
            return np.maximum(arr.astype(float) / np.iinfo(dtype).max, -1.)
        return arr

    names, blocks, parts, seen = [], [], [], set()
    def visit(idx, parent):
        if idx in seen:
            raise InputError("GLB 节点重复或循环")
        seen.add(idx)
        node = get(g["nodes"], idx)
        world = parent @ _matrix(node)
        if "mesh" in node:
            mesh = get(g["meshes"], node["mesh"])
            for j, prim in enumerate(mesh["primitives"]):
                if (prim.get("mode", 4) != 4 or "targets" in prim or
                        "KHR_draco_mesh_compression" in prim.get("extensions", {})):
                    raise InputError("仅支持未压缩静态三角形 GLB")
                attr = prim["attributes"]
                if "TEXCOORD_0" not in attr and not allow_missing:
                    raise InputError("GLB 部件缺少 UV0")
                p = read(attr["POSITION"], "VEC3")
                uv = read(attr["TEXCOORD_0"], "VEC2") if "TEXCOORD_0" in attr else np.zeros((len(p),2))
                if len(p) != len(uv):
                    raise InputError("UV0 数量与顶点数量不同")
                tri = read(prim["indices"], "SCALAR") if "indices" in prim else np.arange(len(p))
                tri = tri.reshape((-1, 3))
                if not len(tri) or tri.max() >= len(p):
                    raise InputError("GLB 三角形索引越界")
                if np.linalg.det(world[:3, :3]) < 0:
                    tri = tri[:, [0, 2, 1]]
                pos = p @ world[:3, :3].T + world[:3, 3]
                coords = np.column_stack([pos, uv[:, 0], 1.-uv[:, 1]])
                label = node.get("name") or mesh.get("name") or f"node_{idx}"
                if "material" in prim:
                    slot = get(g["materials"], prim["material"])
                    label += "/" + (slot.get("name") or f"slot_{prim['material']}")
                if label in names:
                    label += f"@{idx}.{j}"
                blocks.append(coords[tri])
                parts.append(np.full(len(tri), len(names), np.int32))
                names.append(label)
        for child in node.get("children", []):
            visit(child, world)

    scene = get(g["scenes"], g.get("scene", 0))
    for idx in scene.get("nodes", []):
        visit(idx, np.eye(4))
    if not names:
        raise InputError("GLB 默认场景中没有网格")
    return names, np.concatenate(blocks), np.concatenate(parts)


def load(path, units="m", up="auto", *, allow_missing=False):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".obj", ".glb") or units not in UNITS or up not in ("auto", "Y", "Z", "X"):
        raise InputError("仅支持 OBJ / GLB，请检查单位和向上轴")
    try:
        names, data, ids = (_glb if suffix == ".glb" else _obj)(path,allow_missing)
    except InputError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, struct.error, RecursionError, OverflowError) as exc:
        raise InputError(f"几何数据无效 · {exc}") from exc
    if up == "auto":
        up = "Y" if suffix == ".glb" else "Z"
    p = data[..., :3]
    if up == "Y":
        p[:] = p[..., [0, 2, 1]] * [1, -1, 1]
    if up == "X":
        p[:] = p[..., [1, 2, 0]]
    p *= UNITS[units]
    lo, hi = p.min(axis=(0, 1)), p.max(axis=(0, 1))
    p -= [(lo[0]+hi[0])*.5, (lo[1]+hi[1])*.5, lo[2]]
    return Geometry(names, data, ids)
