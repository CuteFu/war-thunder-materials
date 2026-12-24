"""Pure static mesh writer, also usable in Blender without Pillow."""
import json
from pathlib import Path
import struct


def save_glb(groups,path):
    """Static, unindexed glTF 2.0. Supply no materials, animations or external data."""
    scene=dict(asset=dict(version="2.0",generator="WT Materials"),scene=0,
               scenes=[{"nodes":list(range(len(groups)))}],nodes=[],meshes=[],
               bufferViews=[],accessors=[],buffers=[])
    stream=bytearray()
    for name,t in groups:
        k=len(scene["meshes"])
        vec=t.reshape(-1,5)[:,[0,2,1,3,4]].copy(order="C")
        vec[:,2]*=-1
        vec[:,4]=1-vec[:,4]
        scene["nodes"].append(dict(name=name,mesh=k))
        scene["meshes"].append(dict(primitives=[dict(attributes={"POSITION":2*k,"TEXCOORD_0":2*k+1})]))
        scene["bufferViews"].append(dict(buffer=0,byteOffset=len(stream),byteLength=vec.nbytes,byteStride=20,target=34962))
        scene["accessors"].append(dict(bufferView=k,componentType=5126,count=len(vec),type="VEC3",
            min=vec[:,:3].min(0).tolist(),max=vec[:,:3].max(0).tolist()))
        scene["accessors"].append(dict(bufferView=k,componentType=5126,count=len(vec),type="VEC2",byteOffset=12))
        stream.extend(vec.tobytes())
    scene["buffers"].append(dict(byteLength=len(stream)))
    head=json.dumps(scene,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    head+=b" "*(-len(head)%4)
    with Path(path).open("xb") as file:
        file.write(struct.pack("<4sIIII",b"glTF",2,28+len(head)+len(stream),len(head),0x4E4F534A))
        file.write(head)
        file.write(struct.pack("<I4s",len(stream),b"BIN\0"))
        file.write(stream)
