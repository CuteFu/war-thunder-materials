"""Opt-in bridge for rigged or Draco GLBs. No source textures are given to Blender."""
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from . import InputError
from .geometry import load


def strip_glb(source,output,*,anonymous=False):
    raw=memoryview(Path(source).read_bytes())
    if len(raw)<28 or struct.unpack_from("<4sII",raw)!=(b'glTF',2,len(raw)):
        raise InputError("--freeze 需要 GLB 2.0")
    chunks={}
    i=12
    while i<len(raw):
        if i+8>len(raw):raise InputError("不完整的 GLB")
        n,key=struct.unpack_from("<I4s",raw,i)
        i+=8
        if key in chunks or i+n>len(raw):raise InputError("GLB 区块不完整")
        chunks[key]=raw[i:i+n]
        i+=n
    doc=json.loads(bytes(chunks[b'JSON']))
    if len(doc['buffers'])!=1 or 'uri' in doc['buffers'][0] or b'BIN\0' not in chunks:
        raise InputError("固化过程需要内嵌几何的单缓冲区 GLB")
    if any('EXT_meshopt_compression' in v.get('extensions',{}) for v in doc['bufferViews']):
        raise InputError("Meshopt 请先转为非压缩静态网格，静态模型不必使用 --freeze")
    buf=bytearray(chunks[b'BIN\0'])
    images=doc.get('images',[])
    for image in images:
        if 'bufferView' in image:
            v=doc['bufferViews'][image['bufferView']]
            start,n=v.get('byteOffset',0),v['byteLength']
            if start<0 or n<0 or start+n>len(buf):raise InputError('无效的 GLB 图像范围')
            buf[start:start+n]=bytes(n)
    counts=dict(animations=len(doc.get('animations',[])),skins=len(doc.get('skins',[])),images_removed=len(images))
    for key in ('extensions','animations','images','samplers','textures','materials','cameras','extras'):
        doc.pop(key,None)
    ok={'KHR_draco_mesh_compression','KHR_mesh_quantization','EXT_mesh_gpu_instancing'}
    for key in ('extensionsUsed','extensionsRequired'):
        allowed=[s for s in doc.pop(key,[]) if s in ok]
        if allowed:doc[key]=allowed
    for i,node in enumerate(doc['nodes']):
        node.pop('camera',None)
        node.pop('extras',None)
        if anonymous:node['name']=f'N{i}'
        ext=node.pop('extensions',{})
        if 'EXT_mesh_gpu_instancing' in ext:
            node['extensions']={'EXT_mesh_gpu_instancing':ext['EXT_mesh_gpu_instancing']}
    materials=[]
    draco=0
    for i,mesh in enumerate(doc['meshes']):
        mesh.pop('extras',None)
        if anonymous:mesh['name']=f'M{i}'
        for prim in mesh['primitives']:
            if prim.get('mode',4)!=4:raise InputError('静态固化仅接受三角网格')
            # Use blank temporary indices solely to retain primitive boundaries.
            prim["material"]=len(materials)
            materials.append({'name':f'Slot{len(materials)}'})
            ext=prim.pop("extensions",{})
            if "KHR_draco_mesh_compression" in ext:
                prim['extensions']={'KHR_draco_mesh_compression':ext['KHR_draco_mesh_compression']}
                draco+=1
    counts['draco_primitives']=draco
    doc['materials']=materials
    head=json.dumps(doc,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    head+=b' '*(-len(head)%4)
    with output.open('xb') as stream:
        stream.write(struct.pack('<4sIII4s',b'glTF',2,28+len(head)+len(buf),len(head),b'JSON'))
        stream.write(head)
        stream.write(struct.pack('<I4s',len(buf),b'BIN\0'))
        stream.write(buf)
    return counts


def freeze_glb(source,units,up,allow_missing,anonymous,blender=None):
    executable=shutil.which(blender or os.environ.get('WTM_BLENDER') or 'blender')
    if not executable:raise InputError('请通过 --blender 或 WTM_BLENDER 指向安装的 Blender')
    if Path(source).suffix.lower()!='.glb' or up not in ('auto','Y'):
        raise InputError('--freeze 只接收标准 Y 向上的 GLB，OBJ 请直接 prepare')
    script=Path(__file__).resolve().parents[1]/'tools'/'freeze_glb.py'
    with tempfile.TemporaryDirectory(prefix='wtm-freeze-') as d:
        src=Path(d)/'source.glb'
        dst=Path(d)/'static.glb'
        try:
            stats=strip_glb(source,src,anonymous=anonymous)
        except InputError:
            raise
        except (KeyError,IndexError,TypeError,ValueError,AttributeError,struct.error,OverflowError) as exc:
            raise InputError(f"GLB 几何或骨骼记录无效 · {exc}") from exc
        proc=subprocess.run([executable,'--background','--factory-startup','--disable-autoexec',
                  '--python-exit-code','9','--python',str(script),'--',str(src),str(dst),
                  'rebuild' if allow_missing else 'keep'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if proc.returncode or not dst.is_file():
            log=proc.stdout.decode('utf8','replace')
            if 'NO_UV' in log:raise InputError('源模型有部件缺少 UV。允许换 UV 时加上 --unwrap')
            raise InputError('Blender 固化失败，请检查 Draco 支持和模型有效性。'+log[-750:])
        return load(dst,units,'auto',allow_missing=allow_missing),stats
