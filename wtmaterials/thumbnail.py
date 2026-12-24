"""Fast CPU contact sheets from the verified maps. No Blender or model calls."""
from pathlib import Path
import ctypes as c
import numpy as np
from PIL import Image

from .native import library, _ptr, P, I
from . import InputError
from .catalog import read_json
from .pipeline import verify


def thumbnail(project,folder,width=640,view="front",*,verified=None):
    report=verify(folder) if verified is None else verified
    if report['recipe_id']!=project.recipe_id:
        raise InputError("预览内容与任务不匹配")
    if not 128<=width<=2048:
        raise InputError("快速预览宽度应在 128 至 2048 之间")
    angle={'front':[1.,1.4,.70],'rear':[-1.,-1.45,.85],'side':[.08,1.,.16],'top':[0.,0.,1.]}
    mesh=project.mesh
    if project.job.get('vehicle') in ('helicopter','fixed_wing'):
        angle['front']=[1.,1.35,1.21]
    eye=np.array(angle[view],dtype='<f4')
    w=2*width;h=round(w*.61)
    depth=np.full((h,w),-1e24,dtype='<f4')
    rgb=np.empty((h,w,3),np.uint8)
    bg=np.linspace([171,185,192],[207,210,203],h)
    rgb[:]=np.rint(bg[:,None])
    func=library().wtm_thumb
    func.argtypes=[P,P,I,P,I,I,I,I,I,P,P,P]
    func.restype=I
    for key,pg in report['pages'].items():
        tw,th=pg['size']
        maps=np.empty((th,tw,7),np.uint8)
        for kind,slot in [('basecolor',slice(0,4)),('roughness',4),('metallic',5),('ao',6)]:
            with Image.open(Path(folder)/key/(kind+'.png')) as im:
                maps[:,:,slot]=np.asarray(im)
        rc=func(_ptr(mesh.faces),_ptr(project.tags),len(mesh.faces),_ptr(eye),w,h,pg['index'],tw,th,
                _ptr(maps),_ptr(depth),_ptr(rgb))
        if rc:raise InputError("预览投影失败")
    if (depth<-1e22).all():raise InputError("此视角没有可见面，检查轴向、透明度和 UV")
    return Image.fromarray(rgb).resize((width,round(width*.61)),Image.Resampling.LANCZOS)
