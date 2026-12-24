"""Run via python -m wtmaterials preview. Read the same normalized triangle arrays as the baker."""
import bpy
import sys
import math
import json
from pathlib import Path
import numpy as np
from mathutils import Vector

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from wtmaterials.geometry import load

jobfile,folder,output,width,samples,angle,device=sys.argv[sys.argv.index("--")+1:]
jobfile=Path(jobfile)
folder=Path(folder)
job=json.loads(jobfile.read_text(encoding="utf-8-sig"))
result=json.loads((folder/"resolved.json").read_text(encoding="utf-8"))
data=load(jobfile.parent/job["model"],job.get("units","m"),job.get("up","auto"))
if data.key!=result["geometry_id"]:
    raise ValueError("Geometry does not match the chosen surface set")
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine="CYCLES"
scene.cycles.samples=int(samples)
scene.cycles.use_denoising=True
scene.cycles.max_bounces=4
scene.cycles.diffuse_bounces=2
scene.cycles.glossy_bounces=2
scene.cycles.transparent_max_bounces=6
scene.cycles.seed=18
scene.render.threads_mode="FIXED"
scene.render.threads=8
if device=="optix":
    prefs=bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type='OPTIX'
    prefs.get_devices()
    for d in prefs.devices:
        d.use=d.type=="OPTIX"
    if any(d.use for d in prefs.devices):
        scene.cycles.device="GPU"
scene.render.resolution_x=int(width)
scene.render.resolution_y=round(int(width)*.625)
scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG"
scene.render.image_settings.color_mode="RGB"
scene.render.image_settings.compression=20
scene.render.filepath=str(output)
scene.view_settings.view_transform="AgX"
try:
    scene.view_settings.look="AgX - Medium High Contrast"
except TypeError:
    pass


def new(name,data):
    obj=bpy.data.objects.new(name,data)
    scene.collection.objects.link(obj)
    return obj


def material(name):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    return m,m.node_tree,m.node_tree.nodes.get('Principled BSDF')


def painted(name):
    m,nt,bs=material(name)
    def tex(tag):
        node=nt.nodes.new("ShaderNodeTexImage")
        image=bpy.data.images.load(str(folder/name/(tag+".png")))
        image.colorspace_settings.name='sRGB' if tag=="basecolor" else "Non-Color"
        image.alpha_mode='CHANNEL_PACKED'
        node.image=image
        node.extension="EXTEND"
        return node.outputs
    col=tex("basecolor")
    mult=nt.nodes.new("ShaderNodeMixRGB")
    mult.blend_type='MULTIPLY'
    mult.inputs[0].default_value=.51
    nt.links.new(col["Color"],mult.inputs[1])
    nt.links.new(tex("ao")["Color"],mult.inputs[2])
    nt.links.new(mult.outputs[0],bs.inputs['Base Color'])
    nt.links.new(col["Alpha"],bs.inputs["Alpha"])
    nt.links.new(tex("metallic")["Color"],bs.inputs["Metallic"])
    nt.links.new(tex("roughness")["Color"],bs.inputs["Roughness"])
    normal=nt.nodes.new("ShaderNodeNormalMap")
    normal.inputs["Strength"].default_value=.91
    nt.links.new(tex("normal")["Color"],normal.inputs["Color"])
    nt.links.new(normal.outputs[0],bs.inputs["Normal"])
    return m


mesh=bpy.data.meshes.new("Generated surfaces")
# Weld matching vertices within each part, retaining all original face-loop UVs.
pts=data.faces[...,:3].reshape(-1,3)
labels=np.repeat(data.parts,3)
key=np.column_stack([pts.view(np.uint32),labels.astype(np.uint32)])
_,ids,tri=np.unique(key,axis=0,return_index=True,return_inverse=True)
p=pts[ids]
extent=p.max(axis=0)-p.min(axis=0)
world_scale=3./float(max(extent))
p=np.ascontiguousarray(p*world_scale,dtype=np.float32)
n=len(data.faces)
mesh.vertices.add(len(p))
mesh.vertices.foreach_set("co",p.ravel())
mesh.loops.add(3*n)
mesh.loops.foreach_set("vertex_index",np.ascontiguousarray(tri.ravel(),dtype=np.int32))
mesh.polygons.add(n)
mesh.polygons.foreach_set("loop_start",np.arange(0,3*n,3,dtype=np.int32))
for page in result["pages"]:
    mesh.materials.append(painted(page))
indices=np.array([result["pages"][result["parts"][name]["page"]]["index"] for name in data.names],np.int32)
mesh.polygons.foreach_set("material_index",indices[data.parts])
texcoords=mesh.uv_layers.new(name="Surface")
texcoords.data.foreach_set("uv",np.ascontiguousarray(data.faces[...,3:]).ravel())
mesh.update(calc_edges=True)
mesh.polygons.foreach_set("use_smooth",np.ones(n,dtype=np.bool_))
if hasattr(mesh,"set_sharp_from_angle"):
    mesh.set_sharp_from_angle(angle=math.radians(32))
obj=new("Vehicle",mesh)

target=Vector((0.,0.,float(p[:,2].max())*.5))
def orient(obj):
    obj.rotation_euler=(target-obj.location).to_track_quat('-Z','Y').to_euler()
def area(label,loc,energy,color,size):
    lamp=bpy.data.lights.new(label,"AREA")
    lamp.energy=energy
    lamp.shape="DISK"
    lamp.color=color
    lamp.size=size
    o=new(label,lamp)
    o.location=loc
    orient(o)

scene.world=bpy.data.worlds.new("Studio")
scene.world.use_nodes=True
world=scene.world.node_tree.nodes.get("Background")
world.inputs[0].default_value=(.46,.53,.63,1)
world.inputs[1].default_value=.58
bpy.ops.mesh.primitive_plane_add(size=180,location=(0,0,-.002))
floor=bpy.context.object
m,nt,bs=material("Neutral floor")
bs.inputs["Base Color"].default_value=(.172,.184,.186,1)
bs.inputs["Roughness"].default_value=.77
floor.data.materials.append(m)
area("Key",(3.2,2.1,5.9),480,(1.,.955,.871),4.1)
area("Strip",(-2.7,-3.4,3.8),717,(.85,.93,1.),3.6)
area("Softbox",(2.6,-4.,2.8),189,(.92,.94,1.),2.8)
area("Low fill",(-1.,4.,1.25),152,(.87,.92,1.),3.3)
area("Rim",(-4.,1.1,4.1),268,(1.,.87,.74),2.9)
camera_data=bpy.data.cameras.new("Preview")
cam=new("Preview",camera_data)
scene.camera=cam
camera_data.type="ORTHO"
direction={"front":(1.18,1.59,.814),"rear":(-1.23,-1.47,.78),"side":(.01,1,.19),"top":(.01,0,1.)}[angle]
cam.location=target+Vector(direction).normalized()*12
orient(cam)
r=np.asarray(cam.rotation_euler.to_matrix())
mapped=(p-np.asarray(target))@r
low,high=mapped.min(0),mapped.max(0)
mid=(low+high)*.5
cam.location+=Vector(r@np.array([mid[0],mid[1],0]))
camera_data.ortho_scale=1.11*max(high[0]-low[0],(high[1]-low[1])*1.6)
bpy.ops.render.render(write_still=True)
