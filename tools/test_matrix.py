"""Exercise all library combinations on small labelled test faces, not on full vehicles."""
from itertools import product
from pathlib import Path
import sys
import argparse
import time
import hashlib
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wtmaterials.catalog import Library, save_json
from wtmaterials.geometry import Geometry
from wtmaterials.native import Renderer
from wtmaterials.project import Project


def fixture(names):
    # Two connected faces per panel, one facing up and one facing out.
    faces,parts=[],[]
    n=len(names)
    for i in range(n):
        x=i*2
        left,right=i/n,(i+1)/n
        a,b,c=[x,0,0,left,.0],[x+1,0,0,right,.0],[x,0,.74,left,.54]
        d,e,f=[x+1,0,.74,right,.54],[x,1,.74,left,1.],[x+1,1,.74,right,1.]
        faces.extend([[a,b,c],[b,d,c],[c,d,e],[d,f,e]])
        parts.extend([i]*4)
    return Geometry(names,faces,parts)


def check():
    lib=Library()
    start=time.perf_counter()
    mats=lib.entries['materials']
    names=list(mats)
    n=len(names)
    mesh=fixture(names)
    job=dict(version=1,paint='us_olive',environment='temperate_dust',condition='service',size=[16*n,32],
             rays=4,seed=1042,geometry_id=mesh.key,parts={k:dict(material=k) for k in names})
    proj=Project(mesh,job,lib)
    bare=np.array([mats[k]["finish"]=="fixed" for k in names])
    protected=np.array([mats[k]["rust"]==0 for k in names])
    trials=0
    ref_masks,ref_bare={},{}
    appearances=set()
    per_condition={}
    with Renderer(mesh,proj.tags,proj.rays,1,engine="cpu") as engine:
        data=engine.bake(0,*job["size"])
        if not np.all(data.view("<i4")[...,14]):
            raise AssertionError("Test panels do not cover all pixels")
        for paint in lib.entries["paints"]:
            p=Project(mesh,dict(job,paint=paint),lib)
            for env,cond in product(lib.entries["environments"],lib.entries["conditions"]):
                cfg,_=lib.settings(dict(job,paint=paint,environment=env,condition=cond))
                pix=engine.shade(data,p.rules,cfg,0)
                shaped=pix.reshape(32,n,16,16)
                if np.any(shaped[:,protected,:,14]):
                    raise AssertionError(f"Iron oxide on a protected substrate: {paint} {env} {cond}")
                if not np.all(pix[...,15]==255):
                    raise AssertionError("Coverage lost")
                normal=pix[...,4:7].astype(np.float32)/127.5-1
                if np.abs(np.linalg.norm(normal,axis=2)-1).max()>.008:
                    raise AssertionError("Non-unit normal")
                mask=hashlib.sha256(pix[...,10].tobytes()).hexdigest()
                if mask!=ref_masks.setdefault(cond,mask):
                    raise AssertionError("Paint or environment has moved the wear mask")
                fixed=hashlib.sha256(shaped[:,bare].tobytes()).hexdigest()
                if fixed!=ref_bare.setdefault((env,cond),fixed):
                    raise AssertionError("A fixed material was unexpectedly painted")
                appearances.add(hashlib.sha256(pix.tobytes()).digest())
                per_condition[cond]=float(pix[...,10].mean()/255)
                trials+=n
    ordered=sorted(per_condition,key=lambda c:lib.get("conditions",c)["damage"])
    order=[per_condition[key] for key in ordered]
    if any(b<=a for a,b in zip(order,order[1:])):
        raise AssertionError("Wear did not increase with dose")
    return dict(fixture="Paired 16 x 32 px vertical and horizontal test faces per material",engine="cpu",
         catalog={k:len(v) for k,v in lib.entries.items()},material_combinations=trials,lighting_independent_passes=trials//n,
         unique_surface_sets=len(appearances),protected_materials=int(protected.sum()),fixed_materials=int(bare.sum()),
         wear_mean_fraction={k:round(per_condition[k],6) for k in ordered},
         checks=["all pixels covered","unit normals","no oxide on protected surfaces",
                 "fixed surfaces invariant across paint changes","wear stable across environments and paints",
                 "mean wear increases with condition damage"],
         time_s=round(time.perf_counter()-start,3))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path)
    dest=p.parse_args().report
    result=check()
    if dest:save_json(dest,result)
    print(result)
