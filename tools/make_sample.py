"""Build an original, pre-labelled inspection rover from primitives.
No DCC or input assets are needed. The two encodings carry geometry and UV only.
"""
import argparse
import json
from math import sin, cos, pi, hypot, sqrt
from pathlib import Path
import struct
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from wtmaterials.geometry import load
from wtmaterials.catalog import save_json

islands=[]
parts={}
TAU=pi*2


def part(key,material,**props):
    parts[key]=dict(material=material,**props)
    return key


def rotation(angle,axis):
    c,s=cos(angle),sin(angle)
    if axis=="X":
        return np.array([(1,0,0),(0,c,-s),(0,s,c)])
    if axis=="Y":
        return np.array([(c,0,s),(0,1,0),(-s,0,c)])
    return np.array([(c,-s,0),(s,c,0),(0,0,1)])


def island(key, pos, uv, triangles):
    q=np.asarray(uv,float)
    q-=q.min(0)
    if q[:,1].max()>q[:,0].max():
        q=np.column_stack([q[:,1],q[:,0].max()-q[:,0]])
    islands.append([key,np.asarray(pos,float),q,np.asarray(triangles,np.int32)])


def shell(key,origin,outline,height,bevel=0,rot=None,cap=True):
    """Extrusion of a counterclockwise convex loop. UV strips follow perimeter length."""
    rot=np.eye(3) if rot is None else rot
    loop=np.array(outline,float)
    outer=np.abs(loop).max(0)
    depth=min(bevel,height*.36,float(outer.min())*.32)
    rings=[(-height*.5,depth), (height*.5,depth)]
    if depth>0:
        rings[1:1]=[(-height*.5+depth,0),(height*.5-depth,0)]
    n=len(outline)
    side, coords, tri=[],[],[]
    offsets=np.r_[0,np.cumsum(np.linalg.norm(np.roll(loop,-1,axis=0)-loop,axis=1))]
    for i,(z,b) in enumerate(rings):
        ring=loop*(1-b/outer)
        points=np.column_stack([ring,np.full(n,z)])@rot.T+origin
        if cap and i in (0,len(rings)-1):
            faces=[[0,j,j+1] for j in range(1,n-1)]
            if i==0:
                faces=[t[::-1] for t in faces]
            island(key,points,ring if i else ring*[1,-1],faces)
        start=len(side)
        side.extend(points)
        side.append(points[0])
        coords.extend([[x,z] for x in offsets])
        if i>0:
            for j in range(n):
                a=start+j
                tri.extend([[a-n-1,a-n,a+1],[a-n-1,a+1,a]])
    island(key,side,coords,tri)


def box(key,loc,dims,b=.005,r=None,chamfer=None):
    x,y,z=np.asarray(dims,float)*.5
    a=min(x*.46,y*.46,b if chamfer is None else chamfer)
    loop=[(-x,-y),(x,-y),(x,y),(-x,y)] if a==0 else [
        (-x+a,-y),(x-a,-y),(x,-y+a),(x,y-a),(x-a,y),(-x+a,y),(-x,y-a),(-x,-y+a)]
    shell(key,loc,loop,2*z,b,r)


def cyl(key,loc,radius,depth,axis="Z",sides=16,b=.002,angle=0):
    outline=[(radius*cos(TAU*i/sides+angle),radius*sin(TAU*i/sides+angle)) for i in range(sides)]
    rot=rotation(pi/2,"Y") if axis=="X" else rotation(-pi/2,"X") if axis=="Y" else np.eye(3)
    shell(key,loc,outline,depth,b,rot)


def rod(key,start,end,radius,sides=8):
    diff=np.subtract(end,start)
    height=np.linalg.norm(diff)
    z=diff/height
    x=np.cross([1,0,0] if abs(z[2])>.96 else [0,0,1],z)
    x/=np.linalg.norm(x)
    y=np.cross(z,x)
    loop=[(radius*cos(TAU*i/sides),radius*sin(TAU*i/sides)) for i in range(sides)]
    shell(key,(np.array(start)+end)/2,loop,height,0,np.stack([x,y,z],axis=1))


def rover():
    hull=part('01_tub','armor_steel')
    upper=part('02_deck','painted_alloy',feature='top')
    trim=part('03_hinges','gunmetal',feature='connector')
    head=part('04_sensor_pod','cast_armor',assembly='pod')
    glass=part('05_optics','optic',assembly='pod')
    tint=part('06_filter','optic_violet',assembly='pod')
    rubber=part('07_gaskets','rubber')
    bolt=part('08_fasteners','bare_steel')
    light=part('09_lamp','headlight',feature='lens')
    red=part('10_marker','tail_lamp',feature='lens')
    grip=part('11_walkways','grip',feature='top')
    vents=part('12_vents','heat_steel',feature='exhaust')
    tracks=part('13_track_links','track_steel',assembly='tread',feature='track')
    pads=part('14_track_pads','track_pad',assembly='tread')
    cable=part('15_loop','tow_cable')
    lid=part('16_hatches','armor_steel')
    canvas=part('17_pouch','canvas')
    straps=part('18_belts','webbing')
    covers=part('19_shields','armor_steel',feature='skirt')
    handles=part('20_rails','aluminium')
    antenna=part('21_aerial','plastic')
    front=part('22_guard','armor_steel',feature='skirt')
    box(hull,(-.04,0,.462),(2.21,1.076,.54),.044,chamfer=.19)
    box(rubber,(-.02,0,.731),(2.25,1.17,.038),.007,chamfer=.115)
    box(upper,(0,0,.799),(2.32,1.25,.124),.024,chamfer=.128)
    box(front,(1.107,0,.627),(.169,1.085,.334),.024,rotation(-.34,"Y"))
    box(front,(1.202,0,.488),(.099,1.162,.084),.017)
    box(trim,(1.188,0,.626),(.073,.406,.098),.015,rotation(-.34,"Y"))
    for j in range(5):
        box(vents,(1.216,(j-2)*.067,.634),(.021,.039,.059),.002,rotation(-.34,"Y"))
    for side in (-1,1):
        y=.65*side
        sideid="L" if side>0 else "R"
        # A continuous run of links, with an individual dark contact pad per link.
        R=.256
        half=.851
        length=4*half+TAU*R
        count=42
        pitch=length/count
        for j in range(count):
            t=(j+.25)*pitch
            if t<2*half:
                x,z,ang=t-half,.552,0.
            elif t<2*half+pi*R:
                ang=(t-2*half)/R
                x,z=half+R*sin(ang),.296+R*cos(ang)
            elif t<4*half+pi*R:
                x,z,ang=3*half+pi*R-t,.04,pi
            else:
                ang=pi+(t-4*half-pi*R)/R
                x,z=-half+R*sin(ang),.296+R*cos(ang)
            m=rotation(ang,"Y")
            box(tracks,(x,y,z),(pitch*.96,.296,.037),.003,m,.009)
            box(pads,(x+.026*sin(ang),y,z+.026*cos(ang)),(pitch*.75,.226,.027),.004,m,.012)
            cyl(tracks,(x,y+.149*side,z),.021,.012,"Y",8,.002)
        for wi,xc in enumerate(np.linspace(-half,half,5)):
            label=part('wheel_'+sideid+str(wi+1),'armor_steel',feature='roadwheel',axis='Y',assembly='axle_'+str(wi),tire=.789)
            cyl(label,(xc,y,.288),.209,.238,"Y",28,.011)
            cyl(label,(xc,y+.12*side,.288),.148,.018,"Y",24,.006)
            cyl(trim,(xc,y+.134*side,.288),.076,.018,"Y",20,.003)
            cyl(label,(xc,y+.149*side,.288),.059,.028,"Y",16,.006)
            for t in np.arange(6)*TAU/6:
                cyl(bolt,(xc+.108*cos(t),y+.134*side,.288+.108*sin(t)),.011,.014,"Y",6,0)
        box(upper,(0,y,.715),(2.345,.356,.064),.01,chamfer=.059)
        for k in range(3):
            x=(k-1)*.704
            box(covers,(x,side*.809,.593),(.694,.047,.251),.01,chamfer=.018)
            box(trim,(x,side*.833,.685),(.147,.018,.046),.005)
            for h in (-1,1):
                cyl(bolt,(x+h*.275,side*.835,.634),.015,.016,"Y",6,.002)
        box(grip,(0,side*.699,.756),(1.886,.165,.026),.007,chamfer=.035)
        box(trim,(1.16,side*.418,.68),(.093,.189,.133),.018)
        cyl(rubber,(1.218,side*.418,.68),.061,.038,"X",20,.004)
        cyl(light,(1.241,side*.418,.68),.048,.012,"X",20,.002)
        box(trim,(-1.144,side*.395,.654),(.062,.196,.094),.014)
        box(red,(-1.182,side*.395,.655),(.027,.145,.057),.008)
        box(trim,(1.248,side*.402,.481),(.076,.112,.103),.011)
        cyl(bolt,(1.269,side*.402,.482),.022,.151,"Y",12,.002)
        for q in [-.879,-.35,.31,.87]:
            cyl(bolt,(q,side*.537,.867),.018,.017,"Z",6,.002)
        for a,b in [(-.969,-.575),(.659,.995)]:
            for x in (a,b):
                rod(handles,(x,side*.53,.839),(x,side*.53,.93),.014)
            rod(handles,(a-.01,side*.53,.928),(b+.01,side*.53,.928),.014)
    # Service panels, cooling louvers and the removable optical head.
    box(rubber,(-.602,0,.864),(.852,.912,.029),.01,chamfer=.075)
    box(lid,(-.602,0,.891),(.824,.885,.043),.014,chamfer=.06)
    for j in range(11):
        box(vents,(-.914+j*.063,-.14,.923),(.042,.46,.026),.004,rotation(-.21,"Y"))
    box(canvas,(-.605,.269,.985),(.616,.224,.16),.026,chamfer=.044)
    for x in (-.794,-.416):
        box(straps,(x,.269,.991),(.045,.238,.172),.006)
        box(bolt,(x,.389,1.002),(.053,.014,.033),.004)
    box(lid,(.793,0,.87),(.457,.822,.044),.013,chamfer=.035)
    for y in [-.214,.214]:
        box(trim,(.574,y,.899),(.076,.136,.039),.008)
    for i in range(13):
        a,b=pi*i/13,pi*(i+1)/13
        path=lambda t:(.798+.143*sin(t),.302*cos(t),.914+.018*sin(2*t))
        rod(cable,path(a),path(b),.017)
    for y in [-.31,.31]:
        box(trim,(.799,y,.918),(.135,.081,.044),.009)
    cyl(rubber,(.153,0,.891),.358,.061,"Z",36,.008)
    cyl(lid,(.153,0,.935),.326,.062,"Z",36,.011)
    for j in range(14):
        a=TAU*j/14
        cyl(bolt,(.153+.288*cos(a),.288*sin(a),.968),.012,.013,"Z",6,.002)
    cyl(trim,(.153,0,.997),.216,.082,"Z",28,.009)
    box(head,(.153,0,1.154),(.451,.613,.329),.038,chamfer=.065)
    box(head,(.177,0,1.332),(.543,.648,.048),.012,chamfer=.044)
    box(trim,(.388,0,1.169),(.055,.517,.235),.011)
    for j,(y,r,slot) in enumerate([(.123,.092,glass),(-.105,.078,tint)]):
        cyl(rubber,(.432,y,1.171),r+.017,.066,"X",28,.008)
        cyl(handles,(.469,y,1.171),r+.004,.015,"X",28,.003)
        cyl(slot,(.479,y,1.171),r-.006,.012,"X",28,.002)
    for side in (-1,1):
        cyl(head,(.142,side*.304,1.152),.116,.074,"Y",24,.014)
        cyl(trim,(.142,side*.343,1.152),.053,.017,"Y",16,.004)
    cyl(trim,(-.16,-.45,.89),.054,.08,"Z",16,.006)
    cyl(antenna,(-.16,-.45,1.005),.026,.178,"Z",12,.004)
    rod(antenna,(-.16,-.45,1.09),(-.267,-.45,1.639),.009)
    cyl(rubber,(-.267,-.45,1.635),.015,.036,"Z",10,.002)

def pack():
    """One non-overlapping atlas of strips and planar endcaps."""
    padding=.015
    widths=[np.max(uv,axis=0) for _,_,uv,_ in islands]
    extent=max(sqrt(sum((u+padding)*(v+padding) for u,v in widths))*1.05,max(u for u,v in widths)+2*padding)
    order=sorted(range(len(islands)), key=lambda i:-widths[i][1])
    row_height=0
    x=y=padding
    for i in order:
        u,v=widths[i]
        if x+u+padding>extent:
            x=padding;y+=row_height+padding;row_height=0
        islands[i][2]+=np.array([x,y])
        x+=u+padding;row_height=max(row_height,v)
    scale=max(extent,y+row_height+padding)
    data={k:[[],[],[],0] for k in parts}
    for key,pos,uv,tri in islands:
        entry=data[key]
        entry[0].append(pos)
        entry[1].append(uv/scale)
        entry[2].append(tri+entry[3])
        entry[3]+=len(pos)
    return {k:tuple(np.concatenate(chunk) for chunk in entry[:3]) for k,entry in data.items()}


def write_obj(data,path):
    offset=1
    with path.open("w",encoding="utf8",newline="\n") as f:
        f.write("# WT Materials | Surveyor | metres | +Z up | no materials\n")
        for name,(p,uv,tri) in data.items():
            f.write("o "+name+"\n")
            for v in p:
                f.write("v %.9g %.9g %.9g\n"%tuple(v))
            for t in uv:
                f.write("vt %.9g %.9g\n"%tuple(t))
            for face in tri+offset:
                f.write("f "+" ".join(f"{i}/{i}" for i in face)+"\n")
            offset+=len(p)


def write_glb(data,path):
    file=dict(asset=dict(version="2.0",generator="WT Materials / Surveyor"),nodes=[],meshes=[],
              scene=0,scenes=[dict(nodes=list(range(len(data))))],accessors=[],bufferViews=[])
    buf=bytearray()
    def add(arr,kind,component):
        a=np.ascontiguousarray(arr,dtype="<u4" if component==5125 else "<f4")
        offset=len(buf)
        buf.extend(a.tobytes())
        ix=len(file["accessors"])
        attrs=dict(bufferView=ix,type=kind,count=len(a),componentType=component)
        if kind=="VEC3":
            attrs.update(min=a.min(0).tolist(),max=a.max(0).tolist())
        file["accessors"].append(attrs)
        file["bufferViews"].append(dict(buffer=0,byteOffset=offset,byteLength=a.nbytes))
        return ix
    for i,(key,(p,uv,faces)) in enumerate(data.items()):
        pos=add(p[:,[0,2,1]]*[1,1,-1],"VEC3",5126)
        tex=add(np.column_stack([uv[:,0],1.-uv[:,1]]),"VEC2",5126)
        idx=add(faces.ravel(),"SCALAR",5125)
        file["meshes"].append(dict(primitives=[dict(attributes=dict(POSITION=pos,TEXCOORD_0=tex),indices=idx)]))
        file["nodes"].append(dict(name=key,mesh=i))
    file["buffers"]=[dict(byteLength=len(buf))]
    desc=json.dumps(file,separators=(",",":")).encode()
    desc+=b' '*((-len(desc))%4)
    path.write_bytes(struct.pack("<4sIII4s",b"glTF",2,28+len(desc)+len(buf),len(desc),b"JSON")+desc+struct.pack("<I4s",len(buf),b"BIN\x00")+buf)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    args=parser.parse_args()
    folder=args.directory
    folder.mkdir(parents=True,exist_ok=False)
    rover()
    data=pack()
    for fmt,fun in [("glb",write_glb),("obj",write_obj)]:
        target=folder/("surveyor."+fmt)
        fun(data,target)
        g=load(target)
        print(target.name,len(g.faces),len(g.names),g.report()["size_m"],g.key[:12])
        recipe=dict(version=1,model=target.name,geometry_id=g.key,units="m",up="auto",vehicle="tracked",
                    origin="unknown",decision=dict(route="provided",status="ready",note="原创样件的作者标注"),
                    paint="us_woodland",environment="temperate_dust",condition="service",seed=1042,size=1024,
                    rays=24,gutter=4,parts=parts)
        save_json(folder/(fmt+".json"),recipe)
    demo=dict(recipe,model="surveyor.glb",geometry_id=load(folder/"surveyor.glb").key,paint="cn_digital",
              environment="red_clay",condition="light",mapping="parts.json")
    save_json(folder/"parts.json",{k:demo.pop(k) for k in ["geometry_id","decision","parts"]})
    demo["parts"]={"01_tub":{"material":"cast_armor"}}
    save_json(folder/"override.json",demo)
