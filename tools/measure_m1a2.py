"""Check paint, environmental and mechanical controls independently on the local vehicle."""
import argparse
import copy
import sys
from pathlib import Path
from collections import Counter
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from m1a2 import geometry,PROFILE
from wtmaterials.catalog import read_json,save_json,Library
from wtmaterials.project import Project
from wtmaterials.pipeline import _obtain
from wtmaterials.native import Renderer

CASES={
    "Alpha":{}, "Dust":{"environment":"desert_dust"}, "Sand":{"paint":"us_sand"},
    "Wear":{"condition":"heavy"}, "Mud":{"environment":"wet_mud"}, "Snow":{"environment":"winter_snow"},
    "Salt":{"environment":"coastal_salt"}, "Factory":{"condition":"factory"},
    "Three":{"paint":"de_three"}, "Pixel":{"paint":"cn_digital"}, "Olive4BO":{"paint":"ussr_4bo"},
    "Summer":{"paint":"uk_two"}, "Two":{"paint":"jp_two"},
    "Scratches":{"adjust":{"condition":{"damage":1.64}}},
    "Pigment":{"adjust":{"paint":{"colors":["#B8A37B"]}}}}
INDEX={"color":slice(0,3),"alpha":3,"normal":slice(4,7),"roughness":7,"metallic":8,"ao":9,"wear":10,
       "dirt":11,"snow":12,"wet":13,"rust":14,"coverage":15}


def check(mesh,engine,cache):
    lib=Library()
    job=read_json(PROFILE/"recipe.json")
    for opts in job["pages"].values():
        opts["size"]=[d//2 for d in opts["size"]]
    job.update(rays=24,engine=engine)
    table=read_json(PROFILE/"labels.json")
    jobs={k:Project(mesh,{**job,**changes},lib,table) for k,changes in CASES.items()}
    base=jobs["Alpha"]
    out={key:dict(trial=changes,cached=0,valid=0,fixed=0,fixed_changed=0,wear_sum=0,channels=Counter())
         for key,changes in CASES.items()}
    with Renderer(mesh,base.tags,base.rays,16,base.radius,base.weld,engine) as renderer:
        for name,pg in base.pages.items():
            data,_,reused=_obtain(renderer,pg,cache)
            data,regs=base.patch(name,data)
            if not all(regs.values()):
                raise RuntimeError(f"Empty local correction on {name}")
            part=data.view("<i4")[...,14]
            fixed=(np.r_[0.,base.rules[:,16]][part]==0.)&(part>0)
            ref=None
            for key,p in jobs.items():
                px=renderer.shade(data,p.rules,p.settings,pg["gutter"])
                if ref is None:
                    ref=px
                valid=px[...,15]>0
                diff=np.not_equal(ref,px)
                stats=out[key]
                stats["cached"]+=int(key!="Alpha" or reused)
                stats["valid"]+=int(valid.sum())
                stats["wear_sum"]+=int(px[...,10][valid].sum())
                stats["fixed"]+=int(fixed.sum())
                stats["fixed_changed"]+=int((fixed&diff.any(2)).sum())
                for channel,idx in INDEX.items():
                    hit=diff[...,idx]
                    if hit.ndim==3:
                        hit=hit.any(2)
                    stats["channels"][channel]+=int((hit&valid).sum())
    for key,stats in out.items():
        counts=stats["channels"]
        changes=CASES[key]
        keep={"alpha","coverage","ao"}
        if "paint" in changes or key=="Pigment":
            keep.update({"normal","metallic","dirt","wear","snow","rust","wet"})
            if stats["fixed_changed"]:
                raise RuntimeError(f"{key} changed a fixed substrate")
        if key=="Pigment":
            keep.add("roughness")
        if "environment" in changes:
            keep.add("wear")
        if any(counts[k] for k in keep):
            raise RuntimeError(f"{key} modified a channel that should be independent")
        stats["mean_wear"]=round(stats.pop("wear_sum")/stats["valid"]/255,7)
    return out


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project",type=Path)
    ap.add_argument("studio",type=Path)
    ap.add_argument("--engine",choices=["auto","cpu","embree"],default="auto")
    ap.add_argument("--cache",type=Path)
    ap.add_argument("--report",type=Path,required=True)
    args=ap.parse_args()
    result=check(geometry(args.project,args.studio),args.engine,args.cache)
    save_json(args.report,result)
    print(f"{len(result)} 套参数检查完成 · {result['Alpha']['valid']} 个有效像素")
