"""Internal script for a factory-startup Blender process, never the open scene."""
import sys
from pathlib import Path
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wtmaterials.static_mesh import save_glb

src,dst,mode=sys.argv[sys.argv.index('--')+1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
status=bpy.ops.import_scene.gltf(filepath=src,import_pack_images=False,merge_vertices=False)
if 'FINISHED' not in status:
    raise RuntimeError("glTF importer rejected file")
bpy.context.view_layer.update()
graph=bpy.context.evaluated_depsgraph_get()
groups=[]
for i,instance in enumerate(graph.object_instances):
    obj=instance.object
    if obj.type!='MESH':continue
    m=obj.to_mesh(preserve_all_data_layers=True,depsgraph=graph)
    try:
        m.calc_loop_triangles()
        n=len(m.loop_triangles)
        if not n:continue
        def array(seq,field,count,dim,dtype):
            a=np.empty((count,dim),dtype)
            seq.foreach_get(field,a.ravel())
            return a
        matrix=np.asarray(instance.matrix_world,dtype=np.float64)
        vertices=array(m.vertices,'co',len(m.vertices),3,np.float32)
        pts=vertices@matrix[:3,:3].T+matrix[:3,3]
        vid=array(m.loop_triangles,'vertices',n,3,np.int32)
        lid=array(m.loop_triangles,'loops',n,3,np.int32)
        slot=array(m.loop_triangles,'material_index',n,1,np.int32).ravel()
        face=np.zeros((n,3,5),dtype='<f4')
        face[:,:,:3]=pts[vid]
        if m.uv_layers:
            uv=array(m.uv_layers[0].data,'uv',len(m.loops),2,np.float32)
            face[:,:,3:]=uv[lid]
        elif mode!='rebuild':
            raise ValueError("NO_UV")
        if np.linalg.det(matrix[:3,:3])<0:face=face[:,[0,2,1]]
        for s in np.unique(slot):
            groups.append((f'{obj.name}~{i}_{s}',face[slot==s]))
    finally:
        obj.to_mesh_clear()
if not groups:raise ValueError('No evaluated meshes')
save_glb(groups,dst)
