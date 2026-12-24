import argparse
import copy
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

import numpy as np
from PIL import Image

from wtmaterials import InputError
from wtmaterials.catalog import Library, read_json, save_json,validate
from wtmaterials.geometry import Geometry,load
from wtmaterials.native import ROOT,Renderer
from wtmaterials.pipeline import build,surfaces,verify
from wtmaterials.project import Project,read_job
from wtmaterials.dds import encode,inspect_dds,pack_result
from wtmaterials.__main__ import scan

LIB=Library()
SAMPLE=ROOT/"examples/surveyor"


def square(x=0.,z=0.):
    a=[x,0,z,0,0]
    b=[x+1,0,z,1,0]
    c=[x,1,z,0,1]
    d=[x+1,1,z,1,1]
    return [[a,b,c],[c,b,d]]


def geometry():
    # Two plates with common UVs but disjoint world positions.
    return Geometry(["A","B"],square()+square(x=2.),[0,0,1,1])


def job():
    return dict(version=1,engine="cpu",seed=311,size=64,rays=8,threads=2,
                paint="us_olive",environment="temperate_dust",condition="service",
                pages={"main":{},"other":{}},
                parts={"A":{"material":"armor_steel"},"B":{"material":"optic","page":"other"}})


def outputs(recipe,mesh=None):
    p=Project(mesh if mesh is not None else geometry(), recipe,LIB)
    return {name:pixels for name,pixels,meta in surfaces(p)}


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)


class InputTests(Sandbox):
    def test_two_encodings_same_positions(self):
        a=load(SAMPLE/"surveyor.obj")
        b=load(SAMPLE/"surveyor.glb")
        self.assertEqual(a.names,b.names)
        self.assertEqual(len(b.names),32)
        np.testing.assert_allclose(a.faces,b.faces,rtol=0,atol=3.e-7)
        self.assertFalse(a.degenerate.any() or b.outside.any())
        self.assertTrue(np.all(abs(a.uv_area)>1e-12))

    def test_missing_uv_and_bad_index(self):
        p=self.folder/"bad.obj"
        for t in ["f 1 2 3","f 1/1 2/2 9/3","f 1/1 2/2 3/0"]:
            p.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\n"+t)
            with self.assertRaises(InputError):
                load(p)

    def test_obj_orientation_and_negative_indices(self):
        p=self.folder/"quad.obj"
        p.write_text("mtllib MISSING.mtl\no top\nv 0 0 0\nv 100 0 0\nv 100 0 50\nv 0 0 50\n"
                     "vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nusemtl dummy\nf -4/-4 -3/-3 -2/-2 -1/-1")
        m=load(p,units="cm",up="Y")
        self.assertEqual(m.report()["size_m"],[1.,.5,0.])
        self.assertEqual(len(m.faces),2)
        self.assertEqual(m.names,["top/dummy"])

    def test_glb_interleaved_and_mirror(self):
        xyz=np.array([[0,0,0,0,0],[1,0,0,1,0],[0,1,0,0,1]],"<f4")
        cfg=dict(asset=dict(version="2.0"),scene=0,scenes=[{"nodes":[0]}],
            nodes=[dict(children=[1],scale=[-2,2,2]),dict(mesh=0,name="part")],
            meshes=[{"primitives":[{"attributes":{"POSITION":0,"TEXCOORD_0":1}}]}],
            buffers=[{"byteLength":60}],bufferViews=[{"buffer":0,"byteStride":20,"byteLength":60}],
            accessors=[dict(bufferView=0,componentType=5126,count=3,type="VEC3"),
                       dict(bufferView=0,componentType=5126,byteOffset=12,count=3,type="VEC2")])
        p=self.folder/"mirror.glb"
        def emit():
            desc=json.dumps(cfg).encode()
            desc+=b" "*((-len(desc))%4)
            p.write_bytes(struct.pack("<4sIII4s",b"glTF",2,88+len(desc),len(desc),b"JSON")+desc+
                          struct.pack("<I4s",60,b"BIN\x00")+xyz.tobytes())
        emit()
        m=load(p)
        self.assertEqual(m.report()["size_m"],[2.,0.,2.])
        a,b,c=m.faces[0,:,:3]
        self.assertLess(float(np.cross(b-a,c-a)[1]),0)
        cfg["accessors"][0]["count"]=4
        emit()
        with self.assertRaises(InputError):
            load(p)
        cfg["accessors"][0]["count"]=3
        del cfg["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
        emit()
        with self.assertRaisesRegex(InputError,"UV0"):
            load(p)

    def test_incomplete_and_nonfinite_geometry(self):
        with self.assertRaises(InputError):
            Geometry(["a"],np.full((2,3,5),np.nan),[0,0])
        with self.assertRaises(InputError):
            Geometry(["a"],square(),[-1,0])
        with self.assertRaises(InputError):
            Geometry(["a"],np.zeros((2,3,5)),[0,0])

    def test_json_duplicate_key(self):
        p=self.folder/"data.json"
        p.write_text('{"parts":1,"parts":2}')
        with self.assertRaises(InputError):
            read_json(p)

    def test_job_geometry_pinning(self):
        with self.assertRaisesRegex(InputError,"几何或 UV 已变"):
            Project(geometry(),job(),LIB,{"geometry_id":"not valid"})
        m=read_job(SAMPLE/"override.json",LIB)
        self.assertEqual(m.specs["01_tub"]["material"],"cast_armor")
        self.assertEqual(m.specs["05_optics"]["material"],"optic")

    def test_scan_and_routes(self):
        for route in ("program","ai","review","provided"):
            a=argparse.Namespace(model=SAMPLE/"surveyor.glb",units="m",up="auto",
                                  output=self.folder/route,route=route,mapping=SAMPLE/"parts.json")
            with redirect_stdout(io.StringIO()):
                scan(a)
            task=read_json(a.output/"job.json")
            self.assertEqual(task["decision"]["route"],route)
            self.assertTrue((a.output/"review.html").stat().st_size>2048)
            self.assertTrue((a.output/"review.md").exists())
            if route in ("review","ai"):
                with self.assertRaisesRegex(InputError,"待确认"):
                    read_job(a.output/"job.json",LIB)
            else:
                self.assertEqual(read_job(a.output/"job.json",LIB).decision["status"],"ready")

    def test_manual_gate(self):
        for tag in ["program","review","ai","provided"]:
            with self.assertRaises(InputError):
                Project(geometry(),dict(job(),decision=dict(route=tag,status="pending")),LIB)
        with self.assertRaises(InputError):
            Project(geometry(),dict(job(),decision=dict(route="review",status="ready")),LIB)
        Project(geometry(),dict(job(),decision=dict(route="review",status="reviewed")),LIB)
        with self.assertRaisesRegex(InputError,"B"):
            Project(geometry(),dict(job(),parts={"A":{"material":"aluminium"}}),LIB)

    def test_bad_uv(self):
        g=geometry()
        raw=g.faces.copy()
        raw[:,:,3]+=2
        with self.assertRaisesRegex(InputError,"UV"):
            outputs(job(),Geometry(g.names,raw,g.parts))
        raw[:,:,3:]=0
        with self.assertRaisesRegex(InputError,"像素"):
            outputs(job(),Geometry(g.names,raw,g.parts))

    def test_invalid_config_values(self):
        for k,bad in [("size",0),("size",512.5),("rays",257),("seed",-1),("seed",True),
                      ("gutter",333),("threads",56),("radius",float("inf")),("paint","bogus")]:
            with self.assertRaises(InputError,msg=k):
                outputs(dict(job(),**{k:bad}))
        with self.assertRaisesRegex(InputError,"多余"):
            outputs(dict(job(),enviroment="wet_mud"))
        with self.assertRaisesRegex(InputError,"铁锈"):
            LIB.get("materials","rubber",{"rust":.2})
        with self.assertRaisesRegex(InputError,"铁锈"):
            LIB.get("materials","painted_alloy",{"rust":1})
        with self.assertRaises(InputError):
            LIB.get("paints","us_sand",{"colors":["invalid"]})
        with self.assertRaises(InputError):
            LIB.get("paints","us_sand",{"mode":"organic"})
        with self.assertRaises(InputError):
            LIB.get("environments","wet_mud",{"wind":[2,0]})
        with self.assertRaises(InputError):
            LIB.get("conditions","factory",{"damage":3.2})


class PhysicsTests(Sandbox):
    def test_same_look_all_thread_counts(self):
        a=outputs(dict(job(),threads=1))
        b=outputs(dict(job(),threads=5))
        for k in a:
            np.testing.assert_array_equal(a[k],b[k])
        c=outputs(dict(job(),seed=32))
        self.assertFalse(np.array_equal(a["main"],c["main"]))

    def test_uv_overlap_across_and_within_parts(self):
        p=job()
        del p["pages"]["other"]
        p["parts"]["B"]["page"]="main"
        with self.assertRaisesRegex(InputError,"重叠"):
            outputs(p)
        p["pages"]["main"]["overlap"]="priority"
        p["parts"]["B"]["priority"]=8
        a=outputs(p)["main"]
        b=outputs(job())["other"]
        np.testing.assert_array_equal(a,b)
        mesh=Geometry(["a"],square()+square(0,1),[0,0,0,0])
        with self.assertRaisesRegex(InputError,"重叠"):
            outputs(dict(p,pages={"main":{}},parts={"a":{"material":"brass"}}),mesh)

    def test_visible_but_not_nearby_plate(self):
        geo=Geometry(["A","B"],square()+square(z=.05),[0,0,1,1])
        base=outputs(job(),geo)
        self.assertLess(base["main"][...,9].mean(),base["other"][...,9].mean()-10)
        recipe=job()
        recipe["parts"]["B"]["assembly"]="mobile"
        moved=outputs(recipe,geo)
        self.assertGreater(moved["main"][...,9].mean(),base["main"][...,9].mean())

    def test_paint_and_weather_are_independent(self):
        a=outputs(job())
        b=outputs(dict(job(),paint="us_sand"))
        c=outputs(dict(job(),environment="winter_snow"))
        for group in a:
            for i in [3,4,5,6,8,9,10,11,12,13,14,15]:
                np.testing.assert_array_equal(a[group][...,i],b[group][...,i])
            for i in [9,10,15]:
                np.testing.assert_array_equal(a[group][...,i],c[group][...,i])
        np.testing.assert_array_equal(a["other"],b["other"])
        self.assertGreater(b["main"][...,0].mean(),a["main"][...,0].mean()+30)
        self.assertGreater(c["main"][...,12].mean(),90)
        self.assertFalse(c["other"][...,14].any())

    def test_new_paint_with_mud(self):
        a=job()
        a.update(environment="wet_mud",condition="factory")
        b=dict(a,adjust={"condition":{"dirt":1.7}})
        clean,dirty=outputs(a)["main"],outputs(b)["main"]
        np.testing.assert_array_equal(clean[...,10],dirty[...,10])
        self.assertGreater(dirty[...,11].mean(),clean[...,11].mean()*2)

    def test_partial_overrides_do_not_need_new_bake(self):
        cache=self.folder/"cache"
        recipes=[job(),dict(job(),paint="cn_digital"),dict(job(),environment="wet_mud"),
                 dict(job(),regions=[dict(part="A",box=[[0,0,-1],[.5,1,1]],normal=[0,0,1],set={"material":"optic"})])]
        results=[]
        for i,recipe in enumerate(recipes):
            pages=list(surfaces(Project(geometry(),recipe,LIB),cache))
            self.assertTrue(all(meta["reused"]==bool(i) for k,pix,meta in pages))
            results.append(pages[0])
        self.assertEqual(results[-1][2]["regions"],{"0":2048})
        a=results[0][1]
        b=results[-1][1]
        self.assertLess(b[:,:31,7].mean(),a[:,:31,7].mean())
        np.testing.assert_array_equal(b[:,32:],a[:,32:])
        k=results[0][2]["cache_key"]
        with (cache/(k+".npy")).open("r+b") as f:
            f.write(b"BROKEN")
        recalc=list(surfaces(Project(geometry(),job(),LIB),cache))
        self.assertFalse(recalc[0][2]["reused"])
        self.assertTrue(recalc[1][2]["reused"])
        changed=list(surfaces(Project(geometry(),dict(job(),rays=15),LIB),cache))
        self.assertFalse(any(x[2]["reused"] for x in changed))

    def test_masks_outside_padding(self):
        g=geometry()
        arr=g.faces.copy()
        arr[...,3:]=arr[...,3:]*.5+.25
        a=outputs(job(),Geometry(g.names,arr,g.parts))["main"]
        self.assertEqual(int((a[...,15]>0).sum()),1024)
        self.assertEqual(int(a[32,13,15]),0)
        np.testing.assert_array_equal(a[32,13,:3],a[32,16,:3])

    @unittest.skipUnless(os.environ.get("WTM_EMBREE"),"未指定可选 Embree 4")
    def test_ray_engines(self):
        geo=Geometry(["A","B"],square()+square(z=.05),[0,0,1,1])
        cpu=outputs(job(),geo)
        fast=outputs(dict(job(),engine="embree"),geo)
        for sheet in cpu:
            delta=np.abs(cpu[sheet].astype(int)-fast[sheet])
            self.assertLess(float(delta.mean()),.025)
            np.testing.assert_array_equal(cpu[sheet][...,15],fast[sheet][...,15])


class OutputTests(Sandbox):
    def test_write_read_no_clobber(self):
        out=self.folder/"result"
        p=Project(geometry(),job(),LIB)
        info=build(p,out)
        self.assertEqual(verify(out)["recipe_id"],info["recipe_id"])
        self.assertEqual(len(info["files"]),25)
        with self.assertRaises(InputError):
            build(p,out)
        (out/"main/ao.png").write_bytes(b"changed")
        with self.assertRaises(InputError):
            verify(out)

    def test_saved_multi_page_mapping(self):
        p=Project(geometry(),job(),LIB)
        result=self.folder/"result"
        build(p,result)
        saved=read_json(result/"parts.json")
        recipe=job()
        del recipe["parts"],recipe["pages"]
        second=Project(geometry(),recipe,LIB,saved)
        self.assertEqual(p.recipe_id,second.recipe_id)
        self.assertCountEqual(second.pages,["main","other"])

    def test_atomic_failure(self):
        out=self.folder/"unfinished"
        def refuse(*a):
            raise RuntimeError("stop")
        with self.assertRaises(RuntimeError):
            build(Project(geometry(),job(),LIB),out,callback=refuse)
        self.assertFalse(out.exists())

    def test_bc3_small_and_nonsquare(self):
        for shape in [(1,1),(32,128),(4,2),(64,32)]:
            data=np.zeros((*shape,4),np.uint8)
            data[:]=[117,131,57,188]
            blob=encode(data,normal=True)
            self.assertEqual(inspect_dds(blob),(*shape[::-1],max(shape).bit_length()))
            with Image.open(io.BytesIO(blob)) as im:
                self.assertLess(np.abs(np.asarray(im).astype(int)-data).max(),6)
            with self.assertRaises(InputError):
                inspect_dds(blob[:-1])
        with self.assertRaises(InputError):
            encode(np.zeros((13,13,4),np.uint8))

    def test_explicit_binding_and_zip(self):
        p=Project(geometry(),job(),LIB)
        result=self.folder/"result"
        build(p,result)
        profile=dict(unit="sample_test",folder="Test_Kit",bindings=[
            {"name":"panel_c.dds","from":"test_body_c","page":"main","channel":"color","alpha":"paint_mask"},
            {"name":"glass_n.dds","from":"test_window_n","page":"other","channel":"normal"}])
        valid=pack_result(result,profile,self.folder/"skin")
        self.assertEqual(len(valid),2)
        with zipfile.ZipFile(self.folder/"skin/Test_Kit.zip") as z:
            self.assertIn("Test_Kit/sample_test.blk",z.namelist())
            self.assertIsNone(z.testzip())
            with Image.open(io.BytesIO(z.read("Test_Kit/panel_c.dds"))) as im:
                self.assertFalse(np.asarray(im)[...,3].any())
        for field,bad in [("name","../x.dds"),("name","panel_c.dds"),("from","x*"),("from","test_body_c"),("page","missing")]:
            altered=copy.deepcopy(profile)
            altered["bindings"][1][field]=bad
            with self.assertRaises(InputError):
                pack_result(result,altered,self.folder/"invalid")
            self.assertFalse((self.folder/"invalid").exists())


if __name__=="__main__":
    unittest.main()
