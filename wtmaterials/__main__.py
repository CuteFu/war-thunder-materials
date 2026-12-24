"""Offline authoring and batch commands."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from . import InputError, __version__
from .catalog import Library, KINDS, read_json, save_json
from .geometry import load, UNITS
from .native import library, ROOT
from .pipeline import destination, build, verify
from .project import ROUTES, read_job
from .recognition import VEHICLES


def scan(args):
    from .decision import scan_model
    route=args.route or "review"
    look={k:getattr(args,k) for k in ("paint","environment","condition","size","rays","waterline_m") if getattr(args,k,None) is not None}
    result=scan_model(args.model,args.output,route=route,units=args.units,up=args.up,mapping=args.mapping,
                      vehicle=getattr(args,'vehicle','ground'),forward=getattr(args,'forward','auto'),
                      use_names=not getattr(args,'geometry_only',False),look=look)
    print("扫描完成 ·",ROUTES[route],"·",result["total"],"组 ·",result["pending"],"组待复核")
    print(args.output/"review.html")


def preview(args):
    import shutil
    source = read_job(args.job)
    info=verify(args.input)
    if info["recipe_id"]!=source.recipe_id:
        raise InputError("任务或部件与所选输出不同，请先核对配方")
    if args.output.exists() or args.output.suffix.lower()!=".png":
        raise InputError("请使用尚不存在的 PNG 文件名")
    blender=args.blender or os.environ.get("WTM_BLENDER") or "blender"
    if not shutil.which(blender):
        raise InputError("未找到 Blender，请通过 --blender 或 WTM_BLENDER 指定可执行文件")
    if not 256 <= args.width <= 4096 or not 1 <= args.samples <= 256:
        raise InputError("预览宽度限 256–4096，采样数限 1–256")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    paths=[args.job.resolve(),args.input.resolve(),args.output.resolve()]
    subprocess.run([blender,"--background","--factory-startup","--python-exit-code","9",
                    "--python",str(ROOT/"tools/blender_preview.py"),"--",*map(str,paths),
                    str(args.width),str(args.samples),args.view,args.device],check=True)
    if not args.output.is_file():
        raise InputError("预览没有写入预期位置")
    print("预览完成",args.output)


def parser():
    p=argparse.ArgumentParser(prog="python -m wtmaterials", description="几何与 UV 驱动的程序化载具材质")
    p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(required=True,dest="cmd")
    sub.add_parser("doctor",help="检查本地运行环境和材质库")
    ls=sub.add_parser("list",help="浏览预设")
    ls.add_argument("category",choices=KINDS,nargs="?")
    ls.add_argument("--operator",help="服役方，例如 us、ussr、de、cn、uk、jp")
    ls.add_argument("--era")
    s=sub.add_parser("scan",help="体检几何并建立待核对的部件表")
    s.add_argument("model",type=Path)
    s.add_argument("--route",choices=ROUTES,default="review",help="默认 review 由程序初判，助手或人工复核。provided 复用确认表。旧选项 program 仍需复核")
    s.add_argument("--vehicle",choices=VEHICLES,default="ground")
    s.add_argument("--geometry-only",action="store_true",help="忽略名称线索，仅凭几何初判")
    s.add_argument("--forward",choices=["auto","X","Y","-X","-Y"],default="auto")
    for field in ["paint","environment","condition"]:
        s.add_argument("--"+field)
    for field in ["size","rays"]:
        s.add_argument("--"+field,type=int)
    s.add_argument("--waterline-m",type=float)
    prep=sub.add_parser("prepare",help="在副本中统一坐标、匿名、拆件或重建 UV")
    prep.add_argument("model",type=Path)
    prep.add_argument("--forward",choices=["X","Y","-X","-Y"],default="X")
    prep.add_argument("--units",choices=UNITS,default="m")
    prep.add_argument("--up",choices=["auto","X","Y","Z"],default="auto")
    prep.add_argument("--scale",type=float,default=1.)
    prep.add_argument("--freeze",action="store_true",help="用隔离的 Blender 进程固化 GLB 默认姿态，支持 Draco")
    prep.add_argument("--blender",help="与 --freeze 配合，指定 Blender 程序")
    prep.add_argument("--split",action="store_true")
    prep.add_argument("--min-faces",type=int,default=40)
    prep.add_argument("--anonymous",action="store_true")
    prep.add_argument("--unwrap",action="store_true")
    prep.add_argument("--resolution",type=int,default=2048)
    prep.add_argument("--padding",type=int,default=3)
    fix=sub.add_parser("apply",help="按几何编号复核、局部修正，另存新任务")
    fix.add_argument("job",type=Path)
    fix.add_argument("feedback",type=Path)
    thumb=sub.add_parser("proof",help="无需 Blender 的本地 CPU 贴图试投影")
    thumb.add_argument("job",type=Path)
    thumb.add_argument("input",type=Path)
    thumb.add_argument("--view",choices=["front","rear","side","top"],default="front")
    thumb.add_argument("--width",type=int,default=960)
    s.add_argument("--mapping",type=Path,help="按指纹复用本模型已确认的 parts.json 或任务")
    s.add_argument("--units",choices=UNITS,default="m")
    s.add_argument("--up",choices=["auto","X","Y","Z"],default="auto")
    batch=sub.add_parser("batch",help="批量处理目录、CSV 或 JSON，自动续跑")
    batch.add_argument("source",type=Path)
    batch.add_argument("--workers",type=int,default=1)
    batch.add_argument("--memory-mb",type=int,default=4096)
    batch.add_argument("--cache",type=Path)
    batch.add_argument("--recursive",action="store_true")
    batch.add_argument("--limit",type=int,help="本轮最多新生成的任务数")
    batch.add_argument("--vehicle",choices=VEHICLES)
    batch.add_argument("--engine",choices=["auto","embree","cpu"])
    for field in ("size","rays","threads","seed"):
        batch.add_argument("--"+field,type=int)
    for field in ("paint","environment","condition"):
        batch.add_argument("--"+field)
    b=sub.add_parser("build",help="从完整部件表生成通用 PBR")
    b.add_argument("job",type=Path)
    b.add_argument("--engine",choices=["cpu","embree","auto"])
    b.add_argument("--cache",type=Path,help="可选的几何缓存目录")
    sub.add_parser("verify",help="回读贴图，检查引用、通道和法线").add_argument("input",type=Path)
    pv=sub.add_parser("preview",help="用 Blender 渲染生成的 PBR")
    pv.add_argument("job",type=Path)
    pv.add_argument("input",type=Path)
    pv.add_argument("--blender")
    pv.add_argument("--width",type=int,default=1280)
    pv.add_argument("--samples",type=int,default=16)
    pv.add_argument("--device",choices=["cpu","optix"],default="cpu")
    pv.add_argument("--view",choices=["front","rear","side","top"],default="front")
    pack=sub.add_parser("pack",help="按显式地面车辆材质槽表导出 BC3 和 BLK")
    pack.add_argument("input",type=Path)
    pack.add_argument("profile",type=Path)
    for cmd in (s,b,pv,pack,fix,thumb,prep,batch):
        cmd.add_argument("-o","--output",type=Path,required=True)
    return p


def result_path(path):
    """Allow a batch row folder wherever a single-build PBR directory is expected."""
    path=Path(path)
    if (not (path/'report.json').is_file() and (path/'receipt.json').is_file()
            and (path/'job.json').is_file() and (path/'pbr'/'report.json').is_file()):
        return path/'pbr'
    return path


def main():
    args=parser().parse_args()
    if args.cmd in ('verify','proof','preview','pack'):
        args.input=result_path(args.input)
    if args.cmd in ("doctor","list"):
        lib=Library()
        if args.cmd=="doctor":
            import PIL, numpy
            print(f"WT Materials {__version__} · Python {sys.version.split()[0]} · NumPy {numpy.__version__} · Pillow {PIL.__version__}")
            print("核心接口",library().wtm_abi(),"·", "已指定可选 Embree 路径" if os.environ.get("WTM_EMBREE") else "内置 CPU 模式可用")
            print("  ".join(f"{k} {len(v)}" for k,v in lib.entries.items()))
        else:
            for kind,items in lib.entries.items():
                if args.category and kind!=args.category:
                    continue
                for code,entry in items.items():
                    if args.operator and entry.get("operator")!=args.operator:
                        continue
                    if args.era and entry.get("era")!=args.era:
                        continue
                    print(f"{kind:13} {code:22} {entry['label']}  {entry.get('era','')}  {entry['note']}")
    elif args.cmd=="batch":
        from .batch import run
        options={k:getattr(args,k) for k in ('vehicle','paint','condition','environment','size','rays','threads','seed','engine') if getattr(args,k) is not None}
        result=run(args.source,args.output,defaults=options,recursive=args.recursive,workers=args.workers,
                   memory_mb=args.memory_mb,cache=args.cache,limit=args.limit,progress=lambda r:print(
                       r['row'],r['id'],r['status'],r.get('message','')[:120],flush=True))
        for row in result["rows"]:
            if row["status"] in ("error","review"):
                print("需处理",row["row"],row["id"],row.get("message","")[:180])
        print("队列",result["counts"],"独立几何",result["geometries"],"·",args.output/"index.html")
        if result["counts"].get("error"):raise SystemExit(2)
        if result["counts"].get("review") or result["counts"].get("queued"):raise SystemExit(3)
    elif args.cmd=="prepare":
        from .prepare import prepare
        res=prepare(args.model,args.output,units=args.units,up=args.up,forward=args.forward,scale=args.scale,
                    rebuild=args.unwrap,split=args.split,minimum=args.min_faces,resolution=args.resolution,
                    padding=args.padding,anonymous=args.anonymous,freeze=args.freeze,blender=args.blender)
        print("白模副本",args.output/"white.glb","·",res["groups"],"组 ·",res["triangles"],"面 · 退化 UV",res["zero_uv"])
    elif args.cmd=="apply":
        from .decision import apply_feedback
        info=apply_feedback(args.job,args.feedback,args.output)
        print("记录已另存",args.output,info["status"],"待核对",len(info["todo"]))
    elif args.cmd=="proof":
        from .thumbnail import thumbnail
        pic=thumbnail(read_job(args.job),args.input,args.width,args.view)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        if args.output.suffix.lower()!=".png":
            raise InputError("快速预览请使用 PNG 文件名")
        with args.output.open("xb") as stream:pic.save(stream,format="PNG")
        print("试投影完成",args.output)
    elif args.cmd=="scan":
        scan(args)
    elif args.cmd=="build":
        proj=read_job(args.job)
        if args.engine:
            proj.engine=args.engine
        def progress(name, pixels, info, work):
            print(name,"·",info["size"],"·",info["backend"],"·",
                  "复用缓存" if info["reused"] else "已烘焙",flush=True)
        result=build(proj,args.output,args.cache,progress)
        print(f"完成 {len(result['pages'])} 页，{result['time_s']} 秒 · {args.output}")
        for warning in result["warnings"]:
            print("提示",warning)
    elif args.cmd=="verify":
        info=verify(args.input)
        print(f"回读通过 · {len(info['pages'])} 页 · {len(info['files'])} 个文件")
    elif args.cmd=="pack":
        from .dds import pack_result
        result=pack_result(args.input,read_json(args.profile),args.output)
        print("转换并回读",len(result),"张 DDS ·",args.output)
    else:
        preview(args)


def entry():
    # Windows pipes can otherwise use a legacy local encoding when used by an agent.
    if os.name=="nt" and not os.environ.get("PYTHONIOENCODING"):
        for stream in (sys.stdout,sys.stderr):
            if hasattr(stream,"reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8",errors="replace")
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError,EOFError,subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"未完成 · {exc}",file=sys.stderr)
        sys.exit(2)


if __name__=="__main__":
    entry()
