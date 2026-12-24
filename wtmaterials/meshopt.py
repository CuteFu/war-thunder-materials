"""Offline EXT_meshopt_compression. Extract only the arrays consumed by the static importer."""
import json
from pathlib import Path
import shutil
import subprocess
from . import InputError


def unpack(doc, binary):
    node = shutil.which("node")
    if not node:
        raise InputError("Meshopt 压缩的 GLB 需要本机 Node.js，或先另存为未压缩 GLB")
    views = doc["bufferViews"]
    need = set()
    for mesh in doc["meshes"]:
        for part in mesh["primitives"]:
            a = part["attributes"]
            for ix in (a.get("POSITION"), a.get("TEXCOORD_0"), part.get("indices")):
                if ix is None:
                    continue
                if type(ix) is not int or ix < 0:
                    raise InputError("GLB 属性索引无效")
                need.add(doc["accessors"][ix]["bufferView"])
    directory, packed, order = [], [], []
    offset = 0
    for ix in sorted(need):
        if type(ix) is not int or ix < 0:
            raise InputError("GLB 缓冲区索引无效")
        view = views[ix]
        meta = view.get("extensions", {}).get("EXT_meshopt_compression")
        if not meta:
            continue
        start, size = meta.get("byteOffset", 0), meta["byteLength"]
        n, stride, mode = meta["count"], meta["byteStride"], meta["mode"]
        filt = meta.get("filter", "NONE")
        if (any(type(x) is not int for x in (n,stride,start,size)) or meta["buffer"] != 0 or
                min(size, n, stride) <= 0 or start < 0 or start+size > len(binary) or
                mode not in ("ATTRIBUTES","INDICES","TRIANGLES") or
                (mode == "TRIANGLES" and n % 3) or
                (stride not in (2,4) if mode != "ATTRIBUTES" else stride % 4 or stride > 256) or
                filt not in ("NONE","OCTAHEDRAL","QUATERNION","EXPONENTIAL","COLOR") or
                n*stride != view["byteLength"] or offset+n*stride > 512*1024**2):
            raise InputError("Meshopt 数据无效或展开后大于 512 MiB")
        directory.append([n,stride,mode,filt,size])
        packed.append(binary[start:start+size])
        order.append(ix)
        offset += n*stride
    if not directory:
        return binary
    packet = b''.join([json.dumps(directory).encode()+b'\n', *packed])
    helper = Path(__file__).resolve().parents[1]/"tools/meshopt.mjs"
    try:
        proc = subprocess.run([node, str(helper)], input=packet, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise InputError("Meshopt 解码超时") from exc
    if proc.returncode or len(proc.stdout) != offset:
        raise InputError("Meshopt 解码失败，请在建模软件中导出未压缩 GLB")
    pos = len(binary)
    for ix in order:
        view=views[ix]
        view.update(buffer=0, byteOffset=pos)
        view["extensions"].pop("EXT_meshopt_compression")
        pos+=view["byteLength"]
    return memoryview(b''.join((binary,proc.stdout)))
