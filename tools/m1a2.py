"""Optional, local model regression. Uses the owner's existing geometry-only reader.
This adapter is isolated from the generic renderer. Do not supply untrusted scripts.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from wtmaterials import InputError
from wtmaterials.geometry import Geometry
from wtmaterials.project import Project
from wtmaterials.catalog import read_json, rgb
from wtmaterials.pipeline import build, verify, destination
from wtmaterials.dds import load_page, pack_sources

PROFILE=ROOT/"examples/m1a2"
TILES={4:("screen_f",256,256),5:("screen_c",256,256),21:("bore",64,256),
       24:("distant",1024,256),25:("olive",512,512),26:("inner",128,128)}
BASE={0:"hull",2:"lamp",7:"skirts",8:"guard",9:"turret",11:"roll",12:"can",13:"pack",
      14:"mount",15:"m240",16:"box",17:"belt_762",18:"m2hb",19:"belt_50",20:"gun",22:"apu",23:"track"}


def geometry(project,studio):
    reader=(project/"tools"/"geo.cjs").resolve()
    env=dict(os.environ,WTOOLS=str(studio.resolve()), NODE_PATH=str((studio/"node_modules").resolve()))
    buf=subprocess.check_output(["node","--expose-gc",str(reader)],env=env)
    n,f=map(int,np.frombuffer(buf,"<u4",2))
    if not n or not f or 8+28*n+21*f!=len(buf):
        raise InputError("本机几何入口的数据布局有变化")
    pos=8
    def take(count,cols,t):
        nonlocal pos
        arr=np.frombuffer(buf,t,count*cols,offset=pos).reshape(count,cols)
        pos+=arr.nbytes
        return arr if cols>1 else arr[:,0]
    p=take(n,3,"<f4")
    uv=take(n,2,"<f4")
    take(n,2,"<f4")  # secondary pattern coordinates are not used
    tri=take(f,3,"<i4")
    slot=take(f,1,"<i4")
    obj=take(f,1,"<i4")
    tags=take(f,1,"u1")
    faces=np.concatenate([p,uv],axis=1)[tri]
    x,y,z=faces[...,:3].mean(1).T
    # A representative link owns shared tread UVs, selected once for this model.
    selected=(slot==23)&(obj==100)&(abs(x)<.207)&(z<.221)
    labels=np.column_stack([slot,obj,tags,selected.astype(int)])
    keep=~np.isin(slot,list(TILES))
    groups,inverse=np.unique(labels[keep],axis=0,return_inverse=True)
    names=[]
    for s,o,tag,chosen in groups.tolist():
        pg=BASE[{1:0,3:2,6:0,10:9}.get(s,s)]
        names.append(f"{pg}-{o:03}-{s:02}-{tag}"+("-link" if chosen else ""))
    return Geometry(names,faces[keep],inverse.ravel())

def extra(slot,w,h,project):
    # The three tiled sheets and LOD/swatch slots are local to this mesh.
    # No source texture data or previous generated texture is sampled.
    y,x=np.indices((h,w),np.float32)
    x=(x+.5)/w; y=(y+.5)/h
    rng=np.random.default_rng(project.job["seed"]+121*slot)
    f=rng.random((h,w),dtype=np.float32)*2-1
    p=np.zeros((h,w,16),np.uint8)
    p[...,3]=255;p[...,4:7]=[128,128,255];p[...,9]=255;p[...,15]=255
    base=np.asarray(rgb(project.look["paint"]["colors"][0]))
    if slot in (4,5):
        n=16 if slot==4 else 10
        dist=np.minimum(np.abs(((x+y)*n+.5)%1-.5),np.abs(((x-y)*n+.5)%1-.5))
        tube=np.clip((.14-dist)*w/(1.6*n)+.5,0,1)
        p[...,3]=np.round(255*tube)
        color=base*.88
        c=color[None,None,:]+(f*6+6*tube)[...,None]
        height=.22*tube
        p[...,7]=154;p[...,8]=47;p[...,9]=218+29*tube
    elif slot==21:
        side=np.sin(2*np.pi*(x*9.+y*1.5))
        c=np.array([40,39,36])+(5*f+5*side-17*y)[...,None]
        height=.042*side
        p[...,7]=131;p[...,8]=135;p[...,9]=161+40*side
    elif slot==24:
        dx=np.abs((x*8+.5)%1-.5)
        dy=np.minimum(np.abs(y-.27),np.abs(y-.73))
        pad=(dx<.355)&(dy<.183)
        pin=((dx-.478)**2+(np.minimum(y,1-y)*.6)**2)<.0038
        c=np.where(pad[...,None],np.array([39,38,35]),np.array([94,89,81]))+(5*f)[...,None]
        c[pin]=[151,146,135]
        height=.5*pad+.3*pin
        p[...,7]=np.where(pad,202,126);p[...,8]=np.where(pad,0,160);p[...,9]=np.where(pad,234,169)
    else:
        c=(base if slot==25 else np.array([165,164,145]))+(f*2.2)[...,None]
        height=f*0
        p[...,7]=143;p[...,8]=6
    nx=np.roll(height,1,axis=1)-np.roll(height,-1,axis=1)
    ny=np.roll(height,-1,axis=0)-np.roll(height,1,axis=0)
    n=np.stack([nx,ny,np.ones_like(ny)],2)
    p[...,4:7]=np.round(127.5*(n/np.linalg.norm(n,axis=2,keepdims=True)+1))
    p[...,:3]=np.round(c).clip(0,255).astype(np.uint8)
    return p


def generate_pages(project,path,divisor):
    for page in project.pages:
        yield page,load_page(path/page)
    for ix,(page,w,h) in TILES.items():
        yield page,extra(ix,w//divisor,h//divisor,project)


def run(args):
    recipe=read_json(PROFILE/"recipe.json")
    table=read_json(PROFILE/"labels.json")
    profile=read_json(PROFILE/"bindings.json")
    for key in ("paint","environment","condition","seed","engine","rays"):
        if getattr(args,key) is not None:
            recipe[key]=getattr(args,key)
    for options in recipe["pages"].values():
        options["size"]=[value//args.divisor for value in options["size"]]
    if args.folder:
        profile["folder"]=args.folder
    renderer=Project(geometry(args.project,args.studio),recipe,mapping=table)
    def progress(key,tiles,entry,folder):
        print(key,entry["backend"],"cache" if entry["reused"] else "bake",entry["bake_s"],flush=True)
        if not all(entry["regions"].values()):
            raise InputError(f"{key} 局部修正有未命中区域，请核对模型或提高分辨率")
    with destination(args.output) as work:
        path=work/"pbr"
        build(renderer,path,args.cache,progress)
        verify(path)
        files=pack_sources(generate_pages(renderer,path,args.divisor),profile,work/"skin")
        print(f"已校验 {len(files)} 张贴图，输出至 {args.output}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project",type=Path,help="几何实验目录，需包含可信的 tools/geo.cjs")
    p.add_argument("studio",type=Path,help="现有本地几何读取工具目录，需包含 studio.cjs")
    p.add_argument("--output","-o",required=True,type=Path)
    p.add_argument("--cache",type=Path)
    p.add_argument("--divisor",type=int,choices=[1,2],default=1)
    p.add_argument("--rays",type=int)
    p.add_argument("--engine",choices=["auto","cpu","embree"])
    p.add_argument("--folder")
    p.add_argument("--paint")
    p.add_argument("--environment")
    p.add_argument("--condition")
    p.add_argument("--seed",type=int)
    try:
        run(p.parse_args())
    except (KeyError,OSError,ValueError,subprocess.CalledProcessError) as e:
        p.exit(2,f"未完成 · {e}\n")
