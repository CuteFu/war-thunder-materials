"""Optional, explicit preparation of a separate geometry-only static GLB."""
from pathlib import Path
import numpy as np

from . import InputError
from .geometry import load
from .static_mesh import save_glb
from .pipeline import destination, sha
from .catalog import save_json, number

ROTATIONS = {"X":(0,1,1,1), "-X":(0,1,-1,-1), "Y":(1,0,1,-1), "-Y":(1,0,-1,1)}


def components(tris):
    """Components sharing a vertex, including across UV seams. Do not weld nearby panels."""
    _, idx=np.unique(tris[:,:,:3].reshape(-1,3),axis=0,return_inverse=True)
    tri=idx.reshape(-1,3)
    parent=np.arange(int(tri.max())+1)
    for _ in range(128):
        x=parent[tri]
        root=x.min(1)
        if np.all(x==root[:,None]):
            return root
        np.minimum.at(parent,x,root[:,None])
        while not np.array_equal(parent,parent[parent]):
            parent=parent[parent]
    raise InputError("拓扑分组未收敛，请在建模软件拆件")


def split_groups(groups, minimum):
    out=[]
    for name,geom in groups:
        ids=components(geom)
        labels,counts=np.unique(ids,return_counts=True)
        if np.count_nonzero(counts>=minimum)==0 or len(labels)==1:
            out.append((name,geom))
            continue
        if len(out)+np.count_nonzero(counts>=minimum)>8192:
            raise InputError("拆出的独立部件过多，请提高 --min-faces")
        minor=np.ones(len(geom),bool)
        for ix,label in enumerate(labels[counts>=minimum],1):
            mask=ids==label
            out.append((f"{name}~{ix}",geom[mask]))
            minor[mask]=False
        if minor.any():
            out.append((f"{name}~rest",geom[minor]))
    return out


def unwrap(groups,resolution,padding):
    try:
        import xatlas
    except ImportError as exc:
        raise InputError("仅 --unwrap 需 xatlas。请给当前 Python 安装 xatlas 或在建模软件展开 UV") from exc
    atlas=xatlas.Atlas()
    for _,geom in groups:
        points,ix=np.unique(geom[:,:,:3].reshape(-1,3),axis=0,return_inverse=True)
        atlas.add_mesh(points,ix.reshape(-1,3).astype(np.uint32))
    cfg=xatlas.PackOptions()
    cfg.padding=padding
    cfg.resolution=resolution
    charts=xatlas.ChartOptions()
    charts.fix_winding=True
    atlas.generate(chart_options=charts,pack_options=cfg)
    if atlas.atlas_count!=1:
        raise InputError("展开结果超过一页，请按部件拆分后处理")
    for i,(_,geom) in enumerate(groups):
        vm,indices,uv=atlas[i]
        points=np.unique(geom[:,:,:3].reshape(-1,3),axis=0)
        if indices.shape!=geom.shape[:2] or not np.array_equal(points[vm[indices]],geom[:,:,:3]):
            raise InputError("UV 工具改变了面序，请手动展开")
        geom[:,:,3:]=uv[indices]
    return dict(width=atlas.width,height=atlas.height,charts=atlas.chart_count,
                padding=padding,utilization=round(float(atlas.utilization),5))


def prepare(model,output,*,units="m",up="auto",forward="X",scale=1.,rebuild=False,
            resolution=2048,padding=3,split=False,minimum=40,anonymous=False,freeze=False,blender=None):
    number(scale,.00001,100000,"scale")
    number(minimum,1,20000000,"min-faces",True)
    number(resolution,128,8192,"resolution",True)
    number(padding,0,24,"padding",True)
    if forward not in ROTATIONS:
        raise InputError("forward 使用 X、Y、-X、-Y")
    frozen=None
    if freeze:
        from .freeze import freeze_glb
        src,frozen=freeze_glb(model,units,up,rebuild,anonymous,blender)
    else:
        src=load(model,units,up,allow_missing=rebuild)
    groups=[]
    a,b,s,t=ROTATIONS[forward]
    order=np.argsort(src.parts,kind='stable')
    offsets=np.r_[0,np.cumsum(np.bincount(src.parts))]
    removed=0
    for i,name in enumerate(src.names):
        indices=order[offsets[i]:offsets[i+1]]
        if rebuild:
            indices=indices[~src.degenerate[indices]]
            removed+=int(src.degenerate[order[offsets[i]:offsets[i+1]]].sum())
        if not len(indices):
            continue
        data=src.faces[indices].copy()
        data[:,:,:2]=data[:,:,[a,b]]*[s,t]
        data[:,:,:3]*=scale
        groups.append((name,data))
    if split:
        groups=split_groups(groups,minimum)
    if anonymous:
        rng=np.random.default_rng(4059)
        groups=[(f"P{i:04d}",groups[j][1]) for i,j in enumerate(rng.permutation(len(groups)),1)]
    with destination(output) as work:
        atlas=unwrap(groups,resolution,padding) if rebuild else None
        result=work/"white.glb"
        save_glb(groups,result)
        mesh=load(result)
        if len(mesh.faces)+removed!=len(src.faces) or len(mesh.names)!=len(groups):
            raise InputError("几何与导出摘要不一致")
        info=dict(source_sha256=sha(model),white_sha256=sha(result),geometry_id=mesh.key,original_groups=len(src.names),
                  groups=len(groups),triangles=len(mesh.faces),size_m=mesh.report()["size_m"],removed_degenerate=removed,
                  zero_uv=int((abs(mesh.uv_area)<1e-12).sum()),outside=int(mesh.outside.sum()),anonymous=anonymous,
                  scale=scale,up=up,forward=forward,units=units,split=split,replaced_uv=rebuild,atlas=atlas)
        if frozen:info['frozen_default_pose']=frozen
        save_json(work/"preparation.json",info)
    return info
