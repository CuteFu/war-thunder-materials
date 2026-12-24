"""End-to-end tests using only the public fixture and tiny hand-authored surfaces."""
import csv
import json
import os
from unittest.mock import patch
import struct
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
import numpy as np

from wtmaterials import InputError
from wtmaterials.batch import run
from wtmaterials.catalog import read_json, save_json
from wtmaterials.decision import apply_feedback, scan_model
from wtmaterials.geometry import Geometry, load
from wtmaterials.native import ROOT
from wtmaterials.pipeline import verify, surfaces, sha
from wtmaterials.prepare import prepare
from wtmaterials.project import Project, read_job
from wtmaterials.recognition import propose
from wtmaterials.thumbnail import thumbnail

SAMPLE=ROOT/'examples/surveyor'
DEFAULTS=dict(size=96,rays=2,threads=1,engine='cpu')
QUAD="""o Test
v 0 0 0
v 0 1 0
v 0 1 1
v 0 0 1
vt 0 0
vt 1 0
vt 1 1
vt 0 1
f 1/1 2/2 3/3
f 1/1 3/3 4/4
"""


class Workspace(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.src=self.base/"模型"
        self.src.mkdir()
        self.model=self.src/"test.obj"
        self.model.write_text(QUAD,encoding="utf8")
        self.out=self.base/"结果"
        self.patch=self.base/"patch.json"

    def confirm(self,folder,**edit):
        job=read_json(folder/'job.json')
        base=dict(geometry_id=job['geometry_id'],by='fixture',note='verified examples')
        save_json(self.patch,{**base,**edit})
        return apply_feedback(folder/'job.json',self.patch,folder/'reviewed.json')


class ReviewTests(Workspace):
    def test_default_proposes_but_never_signs(self):
        info=scan_model(self.model,self.out,vehicle="tracked")
        self.assertEqual((info['total'],info['pending']),(1,1))
        self.assertTrue(info['groups'][0]['why'])
        self.assertTrue((self.out/'check-01.png').is_file())
        self.assertEqual(read_json(self.out/'job.json')['decision']['route'],'review')
        with self.assertRaises(InputError):read_job(self.out/'job.json')
        result=self.confirm(self.out,accept=[1])
        self.assertEqual(result['status'],'reviewed')
        self.assertEqual(read_job(self.out/'reviewed.json').mesh.key,info['geometry_id'])
        with self.assertRaises(FileExistsError):self.confirm(self.out,accept=[1])

    def test_ai_route_needs_actual_material(self):
        scan_model(self.model,self.out,route='ai')
        with self.assertRaises(InputError):self.confirm(self.out,accept=[1])
        self.confirm(self.out,parts={'#001':dict(material='rubber')})
        p=read_job(self.out/'reviewed.json')
        self.assertEqual(next(iter(p.specs.values()))['material'],'rubber')

    def test_partial_review_and_geometry_binding(self):
        d=scan_model(SAMPLE/"surveyor.glb",self.out,vehicle='tracked')
        self.assertTrue(1<d['pending']<32)
        k=next(i+1 for i,r in enumerate(d['groups']) if r['review'])
        with self.assertRaises(InputError):
            self.confirm(self.out,parts={f'#{k}':dict(material='aluminium')},accept=[k])
        result=self.confirm(self.out,parts={f'#{k}':dict(material='aluminium')})
        self.assertEqual(result['status'],'pending')
        self.assertEqual(len(result['todo']),d['pending']-1)
        with self.assertRaises(InputError):read_job(self.out/'reviewed.json')
        with self.assertRaises(InputError):
            self.confirm(self.out,geometry_id="incorrect",accept=[k])

    def test_mapping_preserves_confirmation(self):
        job=read_json(SAMPLE/'glb.json')
        job['model']=str(SAMPLE/'surveyor.glb')
        del job['parts']
        mapping=read_json(SAMPLE/'parts.json')
        mapping['decision']=dict(status='pending',route='review',todo=['01_tub'])
        save_json(self.patch,mapping)
        job['mapping']=self.patch.name
        task=self.base/'job.json'
        save_json(task,job)
        with self.assertRaises(InputError):read_job(task)
        mapping['decision']=dict(status='reviewed',route='review',todo=[])
        save_json(self.patch,mapping)
        self.assertEqual(len(read_job(task).specs),32)

    def test_change_a_region_then_remove_it(self):
        scan_model(self.model,self.out)
        action={'part':1,'box':[[-1,-1,-1],[1,0,2]],'set':{'material':'rubber'}}
        self.confirm(self.out,accept=[1],regions=[action],settings=DEFAULTS)
        fixed=self.out/'reviewed.json'
        p=read_job(fixed)
        pages=list(surfaces(p))
        self.assertEqual(pages[0][2]['regions'],{'0':96*48})
        save_json(self.patch,dict(geometry_id=p.mesh.key,by='fixture',note='undo',remove_regions=[0]))
        new=self.base/'copies/revised.json'
        apply_feedback(fixed,self.patch,new)
        self.assertFalse(read_job(new).regions)
        self.assertEqual(len(read_job(new).decision['history']),2)
        self.assertTrue(read_job(fixed).regions)

    def test_anonymous_ignores_aliases(self):
        a=load(SAMPLE/'surveyor.glb')
        b=Geometry([f'K{i:03d}' for i in range(len(a.names))],a.faces,a.parts)
        blind=lambda m:[(e['role'],e['review'],e['spec']) for e in propose(m,'tracked',use_names=False)]
        self.assertEqual(blind(a),blind(b))

    def test_single_mesh_and_wrong_wheel_axes_need_review(self):
        sample=load(self.model)
        mesh=Geometry(['hull','wheel'],np.concatenate([sample.faces,sample.faces+[2.,0,0,0,0]]),[0,0,1,1])
        row=propose(mesh,'tracked',forward='X')[1]
        self.assertTrue(row['review'])
        self.assertLess(row['score'],.8)


class PrepareTests(Workspace):
    def test_blank_blender_bridge(self):
        from wtmaterials.freeze import strip_glb
        raw=(SAMPLE/'surveyor.glb').read_bytes()
        n=struct.unpack_from('<I',raw,12)[0]
        doc=json.loads(raw[20:20+n])
        doc.update(animations=[{"name":"ignored-animation"}],images=[{"uri":"unused-image.png"}],
                   textures=[{"source":0}],materials=[{"name":"ignored-material"}])
        head=json.dumps(doc,separators=(',',':')).encode()
        head+=b' '*(-len(head)%4)
        new=self.base/'source.glb'
        new.write_bytes(struct.pack('<4sIII4s',b'glTF',2,len(raw)+len(head)-n,len(head),b'JSON')+head+raw[n+20:])
        dest=self.base/'filtered.glb'
        stats=strip_glb(new,dest,anonymous=True)
        self.assertEqual(stats['animations'],1)
        self.assertEqual(stats['images_removed'],1)
        white=dest.read_bytes()
        for secret in (b'ignored-animation',b'ignored-material',b'unused-image',b'01_tub'):
            self.assertNotIn(secret,white)
        self.assertEqual(len(load(new.parent/'filtered.glb').faces),len(load(SAMPLE/'surveyor.glb').faces))

    @unittest.skipUnless(os.environ.get('WTM_BLENDER'),"optional Blender is not configured")
    def test_frozen_blender_copy(self):
        info=prepare(SAMPLE/'surveyor.glb',self.out,freeze=True,anonymous=True)
        ref=load(SAMPLE/'surveyor.glb')
        self.assertEqual(info['triangles'],len(ref.faces))
        np.testing.assert_allclose(info['size_m'],ref.report()['size_m'],atol=.0001)
        self.assertFalse(info['frozen_default_pose']['images_removed'])
        self.assertEqual(info['zero_uv'],0)

    def test_anonymous_geometry_only(self):
        old=sha(self.model)
        status=prepare(self.model,self.out,anonymous=True,scale=2,forward="-Y")
        data=(self.out/'white.glb').read_bytes()
        n=struct.unpack_from('<I',data,12)[0]
        attrs=json.loads(data[20:20+n])
        self.assertFalse(set(attrs)&{'images','materials','textures','animations','extensions','skins'})
        self.assertNotIn('Test',json.dumps(attrs))
        model=load(self.out/'white.glb')
        self.assertEqual(model.key,status['geometry_id'])
        np.testing.assert_allclose(model.hi[0]-model.lo[0],[2,0,2])
        self.assertEqual(old,sha(self.model))
        with self.assertRaises(InputError):prepare(self.model,self.out)

    def test_split_disconnected(self):
        with self.model.open('a') as f:f.write('v 3 0 0\nv 3 1 0\nv 3 0 1\nf 5/1 6/2 7/3\n')
        r=prepare(self.model,self.out,split=True,minimum=1)
        self.assertEqual((r['original_groups'],r['groups'],r['triangles']),(1,2,3))

    @unittest.skipUnless(find_spec("xatlas"), "optional xatlas is not installed")
    def test_missing_uv_needs_explicit_opt_in(self):
        self.model.write_text('o slab\nv 0 0 0\nv 2 0 0\nv 0 1 0\nf 1 2 3\n')
        with self.assertRaises(InputError):prepare(self.model,self.out)
        result=prepare(self.model,self.out,rebuild=True,resolution=256)
        self.assertTrue(result['replaced_uv'])
        self.assertEqual((result['zero_uv'],result['outside']),(0,0))


class QueueTests(Workspace):
    def test_one_review_and_cache_for_two_looks(self):
        tasks=self.src/'cases.csv'
        tasks.write_text("id,model,paint\na,test.obj,us_olive\nb,test.obj,us_sand\n")
        result=run(tasks,self.out,defaults=DEFAULTS)
        self.assertEqual(result['counts'],dict(review=2))
        a,b=result['rows']
        self.assertEqual(a['review'],b['review'])
        self.confirm((self.out/a['review']).parent,accept=[1])
        first=run(tasks,self.out,defaults=DEFAULTS,limit=1)
        self.assertEqual(first['counts'],dict(done=1,queued=1))
        next_run=run(tasks,self.out,defaults=DEFAULTS)
        self.assertEqual(next_run['counts'],dict(cached=1,done=1))
        self.assertEqual(next_run['reused_pages'],1)
        self.assertEqual(next_run['geometries'],1)
        self.assertEqual(run(tasks,self.out,defaults=DEFAULTS)['counts'],dict(cached=2))
        a=self.out/next_run['rows'][0]['folder']
        src=a/'pbr/main/basecolor.png'
        src.write_bytes(b'partial file')
        again=run(tasks,self.out,defaults=DEFAULTS)
        self.assertEqual(again['counts'],dict(done=1,cached=1))
        self.assertEqual(src.read_bytes(),b'partial file')
        self.assertNotEqual(self.out/again['rows'][0]['folder'],a)

    def test_folder_with_sidecar_and_malformed_input(self):
        tmp=self.base/'review'
        scan_model(self.model,tmp)
        self.confirm(tmp,accept=['#1'])
        job=read_json(tmp/'reviewed.json')
        job['model']=self.model.name
        save_json(Path(str(self.model)+'.job.json'),job)
        nest=self.src/'nested'
        nest.mkdir()
        (nest/'wrong.obj').write_text("no vertices")
        result=run(self.src,self.out,defaults=DEFAULTS,workers=2,recursive=True)
        self.assertEqual(result['counts'],dict(error=1,done=1))
        self.assertEqual(result['geometries'],1)
        self.assertIn('wrong.obj',(self.out/'issues.csv').read_text(encoding='utf-8-sig'))
        ok=self.out/next(r['folder'] for r in result['rows'] if r['status']=='done')
        p=read_job(ok/'job.json')
        from wtmaterials.__main__ import result_path
        self.assertEqual(result_path(ok),ok/'pbr')
        self.assertEqual(result_path(ok/'pbr'),ok/'pbr')
        self.assertEqual(result_path(self.out),self.out)
        self.assertEqual(verify(ok/'pbr')['geometry_id'],p.mesh.key)
        self.assertGreater(thumbnail(p,ok/'pbr',width=200).size[1],80)

    def test_interrupt_and_corrupt_row(self):
        tasks=self.src/'queue.json'
        valid=dict(job=str(SAMPLE/'glb.json'))
        save_json(tasks,[valid,dict(valid,paint='us_sand'),dict(id='=2+3',job='missing.json'),42])
        def stop(row):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run(tasks,self.out,defaults=DEFAULTS,progress=stop)
        self.assertEqual(read_json(self.out/'batch.json')['counts'],dict(done=1,queued=1,error=2))
        result=run(tasks,self.out,defaults=DEFAULTS)
        self.assertEqual(result['counts'],dict(cached=1,done=1,error=2))
        with (self.out/'issues.csv').open(encoding='utf-8-sig',newline='') as f:
            self.assertIn("'=2+3",[entry[1] for entry in csv.reader(f)])
        self.assertNotIn("NaN",(self.out/'index.html').read_text(encoding='utf8'))

    @patch.dict(os.environ,{"WTM_EMBREE":""})
    def test_empty_optional_backend_falls_back(self):
        rec=run(SAMPLE/'glb.json',self.out,defaults=dict(DEFAULTS,engine='auto'))
        self.assertEqual(rec['counts'],{'done':1})
        dest=self.out/rec['rows'][0]['folder']
        self.assertEqual(verify(dest/'pbr')['pages']['main']['backend'],'cpu')

    def test_non_square_and_budget(self):
        scan_model(self.model,self.base/'case')
        self.confirm(self.base/'case',accept=[1],settings={'pages':{'main':{'size':[256,128]}}})
        file=self.base/'case/reviewed.json'
        rec=run(file,self.out,defaults=DEFAULTS)
        dest=self.out/rec['rows'][0]['folder']
        self.assertEqual(verify(dest/'pbr')['pages']['main']['size'],[96,48])
        self.assertEqual(run(file,self.out,defaults={'size':2048},memory_mb=256)['counts'],{'error':1})


class Features(Workspace):
    def test_erosion_and_waterline(self):
        mesh=load(self.model)
        name=mesh.names[0]
        def recipe(feature,level=None,axis='X'):
            j=dict(version=1,paint='fleet_blue',environment='coastal_salt',condition='heavy',
                   parts={name:dict(material='armor_steel',feature=feature,axis=axis)},**DEFAULTS)
            if level is not None:j['waterline_m']=level
            return next(surfaces(Project(mesh,j)))[1]
        ordinary=recipe('plain')
        np.testing.assert_array_equal(ordinary,recipe('leading',axis='Y'))
        self.assertTrue((ordinary[...,10]!=recipe('leading')[...,10]).any())
        self.assertTrue((ordinary[...,10]!=recipe('rotor',axis='Z')[...,10]).any())
        with self.assertRaises(InputError):recipe('waterline')
        with self.assertRaises(InputError):recipe('waterline',1.1)
        line=recipe('waterline',.45)
        self.assertTrue((line[60:,:,:3]!=ordinary[60:,:,:3]).any())
        self.assertFalse(np.all(line==recipe('waterline',.7)))
        np.testing.assert_array_equal(ordinary[...,15],line[...,15])


if __name__=='__main__':
    unittest.main()
