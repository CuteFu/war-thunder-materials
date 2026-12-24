"""Compile a saved part decision into a material plan. Inputs must have an explicit part decision."""
from collections import OrderedDict
from pathlib import Path
import numpy as np

from . import InputError
from .catalog import Library, keys, number, identifier, read_json
from .geometry import load, digest

ROUTES = {"provided": "已有部件表", "program": "程序建议（仍需复核）", "ai": "AI 判断", "review": "程序初判后 AI 复核"}
SETTINGS = "version model units up origin operator era vehicle paint environment condition adjust seed waterline_m".split()
OPTIONS = "size rays gutter threads radius weld engine pages decision geometry_id parts mapping regions".split()
SLOT = "material page feature axis priority assembly tire scale rough_offset adjust".split()
PATCH = "material feature axis tire scale rough_offset adjust".split()


def size2(value):
    pair = value if isinstance(value, list) else [value, value]
    if len(pair) != 2:
        raise InputError("贴图大小应是整数或 [宽, 高]")
    return [number(d, 8, 4096, "size", True) for d in pair]


def merge(base, update):
    out = dict(base)
    for k, v in update.items():
        if k == "adjust" and isinstance(v, dict) and base.get("material") == update.get("material",base.get("material")):
            out[k] = {**base.get(k, {}), **v}
        else:
            out[k] = v
    if "material" in update and base.get("material") != update["material"] and "adjust" not in update:
        out.pop("adjust", None)
    return out


def template(mesh, model, route="provided", up="auto", units="m"):
    return dict(version=1, model=str(model), up=up, units=units, geometry_id=mesh.key,
                decision={"route":route, "status":"pending"},
                paint="generic_green", environment="temperate_dust", condition="service",
                size=512, seed=1042, parts={key:{"material":None} for key in mesh.names})


def read_job(path, lib=None):
    path = Path(path).resolve()
    job = read_json(path)
    keys(job, SETTINGS+OPTIONS, "job", ["model"])
    if not isinstance(job["model"], str):
        raise InputError("请指定模型文件")
    m = load(path.parent / job["model"], job.get("units","m"), job.get("up","auto"))
    mapped = read_json(path.parent / job["mapping"]) if job.get("mapping") else {}
    return Project(m, job, lib, mapped)


def vector(value, name):
    if not isinstance(value, list) or len(value)!=3:
        raise InputError(f"{name} 需要三个数值")
    return np.asarray([number(k,-1501,1501,name) for k in value], dtype=np.float32)


class Project:
    def __init__(self, mesh, job, lib=None, mapping=None):
        self.mesh, self.job = mesh, job
        self.lib = lib or Library()
        mapping = mapping or {}
        keys(job, SETTINGS+OPTIONS, "job", ["version","paint","environment","condition"])
        keys(mapping, ["geometry_id","decision","parts","regions","pages","waterline_m"], "部件修正表", ["geometry_id"] if mapping else [])
        if job["version"] != 1:
            raise InputError("不支持此任务版本")
        self.warnings = []
        for source in (mapping, job):
            if "geometry_id" in source and source["geometry_id"] != mesh.key:
                raise InputError("几何或 UV 已变，原有部件表需要复核。请重新 scan 比较后更新 geometry_id")
        if "geometry_id" not in job and "geometry_id" not in mapping:
            self.warnings.append("未绑定几何指纹。保存并复用部件表前请核对本次 geometry_id")
        self.decision = job.get("decision",mapping.get("decision",{"route":"provided","status":"ready"}))
        keys(self.decision, ["route","status","note","todo","history"], "decision", ["route","status"])
        route, status = self.decision["route"], self.decision["status"]
        if route not in ROUTES or status not in ("pending","ready","reviewed"):
            raise InputError("部件分配渠道或状态无效")
        if mapping and "decision" in mapping and "decision" in job:
            saved=mapping["decision"]
            if (not isinstance(saved,dict) or saved.get("status") not in ("ready","reviewed")
                    or saved.get("todo") or (saved.get("route")=="review" and saved["status"]!="reviewed")):
                raise InputError("部件表仍待确认，请先复核后再作为完整任务引用")
        todo=self.decision.get("todo",[])
        if not isinstance(todo,list) or any(t not in mesh.names for t in todo):
            raise InputError("待核对清单与当前模型不一致")
        if todo and status!="pending":
            raise InputError("仍有部件待确认，请先完成待复核清单")
        if "waterline_m" in mapping and "waterline_m" not in job:
            self.job=job={**job,"waterline_m":mapping["waterline_m"]}
        self.settings, self.look = self.lib.settings(job)
        self.default_size = size2(job.get("size",512))
        self.rays = number(job.get("rays",32), 1, 256, "rays", True)
        self.threads = number(job.get("threads",0), 0, 32, "threads", True)
        self.gutter = number(job.get("gutter",8), 0, 64, "gutter", True)
        self.radius = number(job.get("radius",.68), .001, 15, "radius")
        self.weld = number(job.get("weld",.00015), .000001, .01, "weld")
        self.engine = job.get("engine","auto")
        self.pages = OrderedDict()
        pages = job.get("pages",mapping.get("pages", {"main":{}}))
        if not pages or not isinstance(pages,dict):
            raise InputError("需要至少一个贴图页")
        for name, opts in pages.items():
            identifier(name)
            if name in {"con","nul","aux","prn",*[f"com{i}" for i in range(10)],*[f"lpt{i}" for i in range(10)]}:
                raise InputError("请更换贴图页名")
            keys(opts, ["size","overlap","gutter","uv"], name)
            allow = opts.get("overlap","error")
            policy = opts.get("uv", "strict")
            if allow not in ("error","priority") or policy not in ("strict","clip"):
                raise InputError(f"贴图页 {name} 的重叠或越界方式无效")
            self.pages[name] = dict(index=len(self.pages),size=size2(opts.get("size",self.default_size)),
                                    overlap=allow, uv=policy,
                                    gutter=number(opts.get("gutter", self.gutter),0,64,"gutter",True))
        for data in (mapping,job):
            keys(data.get("parts",{}), mesh.names, "部件名称")
        self.specs = {}
        missing, rows, tags, groups = [], [], [], {}
        self.geometry = mesh.report()
        for ix, name in enumerate(mesh.names):
            a, b = (src.get("parts",{}).get(name,{}) for src in (mapping,job))
            for entry in (a,b):
                keys(entry, SLOT, name)
            spec = merge(a,b)
            if not spec.get("material"):
                missing.append(name)
                continue
            page = spec.get("page","main")
            if page not in self.pages:
                raise InputError(f"{name} 没有相应的贴图页 {page}")
            spec["page"] = page
            extra = self.geometry["parts"][ix]
            if extra["external_uv"]:
                if self.pages[page]["uv"] == "strict":
                    raise InputError(f"{name} 的 UV 超出 0–1。请拆分图集或明确选择 clip 仅处理本页")
                self.warnings.append(f"{name} 仅采样单位方格内的 UV")
            if extra["degenerate"] or extra["zero_uv"]:
                self.warnings.append(f"{name} 存在退化几何或 UV，详见 geometry.json")
            priority = number(spec.get("priority",0), -99999,99999,"priority",True)
            moving = spec.get("assembly","fixed")
            if not isinstance(moving,str) or not moving:
                raise InputError("活动分组名称应为非空字符串")
            tags.append([ix,self.pages[page]["index"],priority,groups.setdefault(moving,len(groups))])
            rows.append(self.lib.rule(spec, self.look["paint"], mesh.lo[ix], mesh.hi[ix]))
            self.specs[name] = spec
        if missing:
            raise InputError(f"{len(missing)} 个部件待指定材质 · " + "、".join(missing[:32]))
        if status == "pending" or (route == "review" and status != "reviewed"):
            raise InputError(f"{ROUTES[route]} 仍待确认，完成部件表后更新 decision.status")
        self.tags = np.ascontiguousarray(np.asarray(tags,"<i4")[mesh.parts])
        self.rules = np.asarray(rows, dtype="<f4")
        self.regions = []
        self.region_specs = []
        for src in (mapping,job):
            if not isinstance(src.get("regions",[]), list):
                raise InputError("regions 必须为数组")
            for region in src.get("regions",[]):
                fields = ["part","box","normal","min_dot","set"]
                keys(region,fields,"regions",["part","box","set"])
                target = region["part"]
                if target not in self.specs:
                    raise InputError(f"局部修正缺少目标部件 {target}")
                box = region["box"]
                if not isinstance(box,list) or len(box)!=2:
                    raise InputError("box 使用 [最小值,最大值] 两组三维坐标")
                lo, hi = [vector(v,"box") for v in box]
                if (lo>hi).any():
                    raise InputError("box 方向颠倒")
                n = vector(region["normal"],"normal") if "normal" in region else None
                if n is not None:
                    if np.linalg.norm(n) < 1.e-8:
                        raise InputError("normal 不能为零向量")
                    n /= np.linalg.norm(n)
                threshold = number(region.get("min_dot",.8),-1,1,"min_dot")
                change = region["set"]
                keys(change,PATCH,"set")
                index = mesh.names.index(target)
                spec = merge(self.specs[target],change)
                rows.append(self.lib.rule(spec,self.look["paint"],mesh.lo[index],mesh.hi[index]))
                self.regions.append((index+1,lo,hi,n,threshold,len(rows),spec["page"]))
                self.region_specs.append(region)
        if any(row[26]==12 for row in rows):
            level=job.get("waterline_m",0.)
            if not 0 < level < float(mesh.hi[:,2].max()):
                raise InputError("请通过 waterline_m 指定相对模型最低点的实际水线高度，单位米")
        self.rules = np.asarray(rows, dtype="<f4")
        self.components = {name:self.lib.get("materials", name) for name in sorted(
            {s["material"] for s in self.specs.values()} | {r["set"]["material"] for r in self.region_specs if "material" in r["set"]})}
        self.recipe_id = digest(mesh.key,self.rules,self.tags,self.pages,self.settings,self.region_specs,
                                self.radius,self.rays,self.weld)

    def patch(self, page, data):
        """Local material corrections operate after the geometry cache."""
        if not self.regions:
            return data, {}
        source = data.view("<i4")[...,14]
        output, results = None, {}
        for index,(part,lo,hi,n,threshold,assigned,pg) in enumerate(self.regions):
            if pg != page:
                continue
            if output is None:
                output = data.copy()
            mask = source == part
            for k in range(3):
                mask &= data[...,k] >= lo[k]
                mask &= data[...,k] <= hi[k]
            if n is not None:
                mask &= np.einsum("ijk,k->ij",data[...,3:6], n)>=threshold
            results[index] = int(mask.sum())
            output.view("<i4")[...,14][mask] = assigned
        return output if output is not None else data, results
