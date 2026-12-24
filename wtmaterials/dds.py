"""Explicit ground-material channel transform and BC3 mip chain.
No game filenames are inferred. Callers provide an actual, verified slot table.
"""
from pathlib import Path
import io
import re
import struct
import zipfile
import numpy as np
from PIL import Image

from . import InputError
from .native import library, I, P, _ptr, _lock
from .catalog import keys, identifier
from .pipeline import destination, verify, sha


def convert(pixels, channel, alpha="opaque"):
    tile = np.empty((*pixels.shape[:2],4),np.uint8)
    if channel=="normal":
        tile[...,0] = 255-pixels[...,7]  # smoothness
        tile[...,1] = 255-pixels[...,5]  # -Y
        tile[...,2] = pixels[...,8]      # metallic
        tile[...,3] = pixels[...,4]      # +X
    elif channel=="ao":
        tile[...,:3]=pixels[...,9:10]
        tile[...,3]=255
    elif channel=="color":
        tile[...,:3]=pixels[...,:3]
        if alpha=="texture" or alpha=="cutout":
            tile[...,3]=pixels[...,3]
        elif alpha=="paint_mask":
            tile[...,3]=0
        elif alpha=="opaque":
            tile[...,3]=255
        else:
            raise InputError(f"未知颜色透明度布局 {alpha}")
    else:
        raise InputError(f"未知 DDS 类型 {channel}")
    return tile


def smaller(src, normal):
    h,w=src.shape[:2]
    a=src.reshape(max(1,h//2),min(2,h),max(1,w//2),min(2,w),4)
    target=((a.sum(axis=(1,3),dtype=np.uint16)+min(2,h)*min(2,w)//2)//(min(2,h)*min(2,w))).astype(np.uint8)
    if normal:
        xy=src[...,[3,1]].astype(np.float32)/127.5-1
        zz=np.sqrt(np.maximum(0,1-(xy**2).sum(axis=2)))
        axes=(1,3)
        xy=xy.reshape(*a.shape[:-1],2).sum(axis=axes)
        zz=zz.reshape(a.shape[:-1]).sum(axis=axes)
        norm=np.sqrt(np.maximum(1.e-8,(xy**2).sum(axis=2)+zz**2))
        target[...,[3,1]]=np.rint(127.5*(xy/norm[...,None]+1)).clip(0,255).astype(np.uint8)
    return target


def encode(tile, *, normal=False, cutout=False, threads=12):
    data=np.ascontiguousarray(tile,dtype=np.uint8)
    height,width,bands=data.shape
    if bands!=4 or not (1<=width<=4096 and 1<=height<=4096) or width&(width-1) or height&(height-1):
        raise InputError("BC3 输入必须是边长为 2 的幂的四通道贴图")
    levels=max(height,width).bit_length()
    linear=((width+3)//4)*((height+3)//4)*16
    # DDS_HEADER + DDS_PIXELFORMAT (FOURCC)
    header=[124,0xA1007,height,width,linear,0,levels]+[0]*11+[32,4,int.from_bytes(b"DXT5","little")]+[0]*5
    header+=[0x401008,0,0,0,0]
    result=io.BytesIO()
    result.write(b"DDS "+struct.pack("<31I",*header))
    dll=library()
    dll.wtm_compress.argtypes=[P,I,I,I,P]
    coverage=np.mean(data[...,3]>=128) if cutout else 0.
    with _lock:
        for level in range(levels):
            h,w=data.shape[:2]
            if cutout and level:
                # Preserve approximate silhouette area at coarse mip levels.
                alpha=data[...,3].copy().ravel()
                k=int(round(w*h*coverage))
                rank=alpha.astype(np.int32)*16+(np.arange(w*h,dtype=np.int32)*13+np.arange(w*h,dtype=np.int32)//w*9)%16
                keep=np.zeros(w*h,bool)
                if k:keep[np.argpartition(rank,-k)[-k:]]=True
                data[...,3]=np.where(keep,np.maximum(171,alpha),np.minimum(70,alpha)).reshape(h,w)
            blocks=np.empty(((w+3)//4)*((h+3)//4)*16,dtype=np.uint8)
            n=dll.wtm_compress(_ptr(data),w,h,threads,_ptr(blocks))
            if n!=len(blocks):
                raise InputError("BC3 编码失败")
            result.write(memoryview(blocks))
            if level+1<levels:
                data=smaller(data,normal)
    return result.getvalue()


def inspect_dds(blob):
    if len(blob)<144 or blob[:4]!=b"DDS " or blob[84:88]!=b"DXT5":
        raise InputError("DDS 文件头无效")
    h,w,_,_,n=struct.unpack_from("<5I",blob,12)
    if not (1<=w<=4096 and 1<=h<=4096) or n!=max(w,h).bit_length():
        raise InputError("DDS 缩小层数量异常")
    length=128+sum(((max(1,w>>i)+3)//4)*((max(1,h>>i)+3)//4)*16 for i in range(n))
    if len(blob)!=length:
        raise InputError("DDS 缩小层大小不完整")
    with Image.open(io.BytesIO(blob)) as decoded:
        decoded.load()
        if decoded.size!=(w,h):
            raise InputError("DDS 解码尺寸错误")
    return w,h,n


def load_page(path):
    def read(key):
        with Image.open(Path(path)/(key+'.png')) as img:
            return np.array(img)
    color=read('basecolor')
    pixels=np.zeros((*color.shape[:2],16),np.uint8)
    pixels[...,:4]=color
    pixels[...,4:7]=read('normal')
    for i,layer in enumerate(("roughness","metallic","ao"),7):
        pixels[...,i]=read(layer)
    return pixels


def pack_sources(pages, profile, destination_dir):
    """pages yields (name, pixels) pairs. Profile is external to all material presets."""
    keys(profile,["unit","folder","bindings"],"profile",["unit","folder","bindings"])
    unit=identifier(profile["unit"])
    folder=profile["folder"]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,60}",folder):
        raise InputError("涂装文件夹名称无效")
    lookup, names, slots = {}, set(), set()
    for ref in profile["bindings"]:
        keys(ref,["page","name","from","channel","alpha"],"binding",["page","name","from","channel"])
        name, key = ref["name"], ref["from"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.dds",name) or not re.fullmatch(r"[a-zA-Z0-9_-]+",key):
            raise InputError("目标贴图名或材质槽名无效")
        if name.lower() in names or key.lower() in slots:
            raise InputError("贴图名或材质槽名重复")
        names.add(name.lower())
        slots.add(key.lower())
        lookup.setdefault(ref["page"],[]).append(ref)
    if not names:
        raise InputError("需要外部材质槽绑定")
    report={}
    with destination(destination_dir) as work:
        dst=work/folder
        dst.mkdir()
        for page,pixels in pages:
            for ref in lookup.pop(page,[]):
                channel=ref["channel"]
                alpha=ref.get("alpha","opaque")
                data=convert(pixels,channel,alpha)
                blob=encode(data,normal=channel=="normal",cutout=alpha=="cutout")
                w,h,n=inspect_dds(blob)
                target=dst/ref["name"]
                target.write_bytes(blob)
                report[ref["name"]]={"width":w,"height":h,"levels":n,"sha256":sha(target)}
        if lookup:
            raise InputError("未找到的贴图页 · "+", ".join(lookup))
        lines=['name:t="user"']
        for ref in profile["bindings"]:
            lines.append('replace_tex{\r\n  from:t="'+ref["from"]+'*"\r\n  to:t="'+ref["name"]+'"\r\n}')
        (dst/(unit+".blk")).write_bytes(("\r\n\r\n".join(lines)+"\r\n").encode())
        archive=work/(folder+".zip")
        with zipfile.ZipFile(archive,"w") as z:
            for f in sorted(dst.iterdir()):
                item=zipfile.ZipInfo(folder+"/"+f.name,date_time=(2025,1,1,0,0,0))
                z.writestr(item,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=5)
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or len(z.infolist())!=len(names)+1:
                raise InputError("压缩包校验失败")
        from .catalog import save_json
        save_json(work/"pack.json",dict(unit=unit,profile=profile,count=len(report),files=report,zip_sha256=sha(archive)))
    return report


def pack_result(source, profile, destination_dir):
    info=verify(source)
    return pack_sources(((name,load_page(Path(source)/name)) for name in info["pages"]),profile,destination_dir)
