"""Single-model pipeline. Bake cache never depends on paint, condition or weather."""
import contextlib
import hashlib
from pathlib import Path
import tempfile
import time
import os
import numpy as np
from PIL import Image

from . import InputError, __version__
from .geometry import digest
from .catalog import read_json, save_json
from .native import Renderer, NATIVE

CHANNELS = {"basecolor":slice(0,4), "normal":slice(4,7), "roughness":7, "metallic":8, "ao":9,
            "wear":10, "dirt":11, "snow":12, "wet":13, "rust":14, "coverage":15}


def sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda:f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


@contextlib.contextmanager
def destination(folder):
    folder = Path(folder).resolve()
    if folder.exists():
        raise InputError(f"输出目录已存在，为保留原始结果，请指定新的目录 · {folder}")
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".wtm_",dir=folder.parent) as tmp:
        work = Path(tmp)/"output"
        work.mkdir()
        yield work
        if folder.exists():
            raise InputError("输出路径已被其他任务占用")
        work.rename(folder)


def _obtain(renderer, page, cache):
    width,height = page["size"]
    key = digest(renderer.key,page["index"],width,height)
    if cache is not None:
        path = Path(cache) / (key + ".npy")
        meta = path.with_suffix(".json")
        if path.is_file() and meta.is_file():
            try:
                if read_json(meta)["sha256"] == sha(path):
                    buf = np.load(path,allow_pickle=False,mmap_mode="r")
                    if buf.dtype == np.dtype("<f4") and buf.shape == (height,width,16):
                        owners=buf.view("<i4")[...,14:16]
                        if owners.min()>=0 and owners.max()<=len(renderer.mesh.names):
                            return buf,key,True
                        del owners
                    del buf
            except (ValueError,OSError,KeyError,EOFError,AttributeError,TypeError):
                pass
        path.parent.mkdir(exist_ok=True,parents=True)
    data = renderer.bake(page["index"], width, height)
    if cache is not None:
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".bake_") as tmp:
            blob = Path(tmp)/path.name
            np.save(blob,data,allow_pickle=False)
            info = blob.with_suffix(".json")
            save_json(info,{"sha256":sha(blob)})
            os.replace(blob,path)
            os.replace(info,meta)
    return data,key,False


def conflicts(mesh, data, page, name):
    owners = data.view("<i4")[...,14:16]
    overlap = owners[...,1] != 0
    count = int(overlap.sum())
    cases = []
    if count:
        selected = owners[overlap].astype(np.int64)
        base = len(mesh.names)+1
        pairs, amount = np.unique(selected[:,0]*base+selected[:,1],return_counts=True)
        for code,cnt in sorted(zip(pairs,amount), key=lambda pair:-pair[1]):
            a,b = divmod(int(code),base)
            cases.append({"winner":mesh.names[a-1],"other":mesh.names[b-1],"pixels":int(cnt)})
        if page["overlap"]!="priority":
            focus = cases[0]
            raise InputError(f"页 {name} 有 {count} 个重叠像素，涉及 {focus['winner']} / {focus['other']}。"
                             "请复核后拆页，或设置 overlap 为 priority 并指定优先级")
    return count,cases


def surfaces(proj, cache=None):
    """Yield one page at a time. The caller can save PBR or feed another packer."""
    with Renderer(proj.mesh,proj.tags,proj.rays,proj.threads,proj.radius,proj.weld,proj.engine) as native:
        for name,page in proj.pages.items():
            start = time.perf_counter()
            data,key,reused = _obtain(native,page,cache)
            count,pairs = conflicts(proj.mesh,data,page,name)
            owners = data.view("<i4")[...,14]
            seen = np.bincount(owners.ravel(), minlength=len(proj.mesh.names)+1)
            hist = {part:int(seen[ix+1]) for ix,part in enumerate(proj.mesh.names)
                    if proj.specs[part]["page"]==name}
            info = dict(**page, cache_key=key, reused=reused, backend=native.backend,
                        occupied=int(owners.size-seen[0]), parts=hist, overlapping_pixels=count,
                        competing_owners=pairs)
            data2,regions = proj.patch(name,data)
            info["regions"] = {str(k):v for k,v in regions.items()}
            info["bake_s"] = round(time.perf_counter()-start,4)
            start = time.perf_counter()
            pixels = native.shade(data2,proj.rules,proj.settings,page["gutter"],
                                  original=data if data2 is not data else None)
            info["shade_s"] = round(time.perf_counter()-start,4)
            del owners, data, data2
            yield name, pixels, info
            del pixels


def describe(pixels):
    mask = pixels[...,15]>0
    values = pixels[mask]
    lo, hi, avg = values.min(axis=0).tolist(), values.max(axis=0).tolist(), values.mean(axis=0).round(4).tolist()
    return {key:dict(min=lo[ix],max=hi[ix],mean=avg[ix]) for key,ix in CHANNELS.items()}


def save_maps(folder, pixels, minimal=False):
    folder.mkdir()
    for channel,ix in CHANNELS.items():
        if minimal and channel in ("wear","dirt","snow","wet","rust","coverage"):
            continue
        image = Image.fromarray(np.ascontiguousarray(pixels[...,ix]))
        image.save(folder/(channel+".png"),compress_level=3)


def build(proj, output, cache=None, callback=None):
    started = time.perf_counter()
    if cache and Path(cache).resolve().is_relative_to(Path(output).resolve()):
        raise InputError("请将烘焙缓存放在成品目录之外")
    warnings = proj.warnings.copy()
    job = proj.job
    with destination(output) as work:
        sources = {item["source"] for item in [*proj.look.values(),*proj.components.values()]}
        resolved = dict(version=1, geometry_id=proj.mesh.key, recipe_id=proj.recipe_id,
                        origin=job.get("origin","unknown"),operator=job.get("operator",proj.look["paint"]["operator"]),
                        era=job.get("era",proj.look["paint"]["era"]),vehicle=job.get("vehicle","ground"),
                        seed=job.get("seed",1042),waterline_m=job.get("waterline_m"),rays=proj.rays,radius=proj.radius,weld=proj.weld,
                        pages=proj.pages,decision=proj.decision,**proj.look,materials=proj.components,
                        sources={key:proj.lib.sources[key] for key in sorted(sources)},
                        parts=proj.specs,regions=proj.region_specs)
        save_json(work/"resolved.json",resolved)
        save_json(work/"geometry.json",proj.geometry)
        portable = {k:resolved[k] for k in ["geometry_id","decision","parts","regions"]}
        portable["pages"] = {page:{k:v for k,v in cfg.items() if k != "index"}
                             for page,cfg in proj.pages.items()}
        if job.get("waterline_m") is not None:portable["waterline_m"]=job["waterline_m"]
        save_json(work/"parts.json", portable)
        pages = {}
        for name,pixels,info in surfaces(proj,cache):
            if info["overlapping_pixels"]:
                warnings.append(f"{name} 按显式优先级解决了 {info['overlapping_pixels']} 个重叠像素，可查 competing_owners")
            if not all(info["parts"].values()):
                warnings.append(f"{name} 部分部件未获得独立像素，详见 parts")
            if not all(info["regions"].values()):
                warnings.append(f"{name} 有局部修正没有命中像素，详见 regions")
            info["statistics"] = describe(pixels)
            save_maps(work/name,pixels)
            pages[name] = info
            if callback:
                callback(name,pixels,info,work)
            del pixels
        files = {p.relative_to(work).as_posix():sha(p) for p in sorted(work.rglob("*")) if p.is_file()}
        report = dict(version=__version__, geometry_id=proj.mesh.key, recipe_id=proj.recipe_id,
                      native_sha256=sha(NATIVE), backend=next(iter(pages.values()))["backend"],
                      pages=pages, warnings=warnings, files=files,
                      time_s=round(time.perf_counter()-started,3))
        save_json(work/"report.json",report)
    return report


def verify(folder):
    folder = Path(folder).resolve()
    info = read_json(folder/"report.json")
    for file,checksum in info["files"].items():
        src = (folder/file).resolve()
        if not src.is_relative_to(folder) or not src.is_file() or sha(src)!=checksum:
            raise InputError(f"输出缺失或内容已变 · {file}")
    for name,page in info["pages"].items():
        for key,ix in CHANNELS.items():
            path = f"{name}/{key}.png"
            if path not in info["files"]:
                raise InputError(f"缺少贴图 · {path}")
            with Image.open(folder/path) as img:
                expected = {"basecolor":"RGBA", "normal":"RGB"}.get(key,"L")
                if list(img.size)!=page["size"] or img.mode!=expected:
                    raise InputError(f"贴图模式或分辨率错误 · {path}")
                if key=="coverage":
                    h = img.histogram()
                    if h[255]!=page["occupied"] or sum(h[1:255]):
                        raise InputError("覆盖率纹理与报告不一致")
                if key=="normal":
                    for y in range(0,img.height,256):
                        n = np.asarray(img.crop((0,y,img.width,min(img.height,y+256))),np.float32)/127.5-1.
                        if abs(np.linalg.norm(n,axis=2)-1.).max()>.008 or n[...,2].min()<0.:
                            raise InputError(f"法线长度或方向无效 · {name}")
                img.load()
    return info
