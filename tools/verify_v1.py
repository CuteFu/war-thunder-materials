"""Optional preservation check for the external M1A2 experiment. No source asset is bundled."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def digest(file):
    h=hashlib.sha256()
    with file.open('rb') as stream:
        for block in iter(lambda:stream.read(1<<20), b''):
            h.update(block)
    return h.hexdigest()


def check(project, studio_tools, embree, report):
    project, studio_tools, embree = map(Path.resolve,(project,studio_tools,embree))
    manifest=json.loads((project/'work/audit.json').read_text(encoding='utf-8'))
    original=project/'M1A2_FreshOlive_V1'
    assert len(manifest['sha256'])==63
    assert all(digest(original/f)==v for f,v in manifest['sha256'].items())
    env=dict(os.environ, RAYS='192', WTOOLS=str(studio_tools), NODE_PATH=str(studio_tools/'node_modules'),
             PATH=str(embree.parent)+os.pathsep+os.environ['PATH'])
    results=[]
    report.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='legacy_',dir=report.parent) as temp:
        t=Path(temp)
        (t/'tools').mkdir()
        (t/'work').mkdir()
        for f in ['geo.cjs','layout.cjs','dds.cjs','bake.cjs']:
            shutil.copyfile(project/'tools'/f,t/'tools'/f)
        for f in ['bake.exe','finish.exe']:
            shutil.copyfile(project/'work'/f,t/'work'/f)
        for args in (['node','tools/bake.cjs'],[str(t/'work/finish.exe')],['node','tools/dds.cjs']):
            subprocess.run(args,cwd=t,env=env,check=True)
        files=t/original.name
        assert {f.name for f in files.iterdir()}==set(manifest['sha256'])
        for f in sorted(files.iterdir()):
            sha=digest(f)
            results.append(dict(file=f.name,byte_count=f.stat().st_size,matches=sha==manifest['sha256'][f.name],sha256=sha))
    out=dict(engine='external dedicated V1 reference, isolated',dds=sum(r['file'].endswith('.dds') for r in results),
             matched=sum(r['matches'] for r in results),files=results)
    report.write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
    print('V1 baseline',out['dds'],'DDS,',out['matched'],'matching files')
    if out['matched']!=63:raise SystemExit(2)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('project','studio_tools','embree','report'):ap.add_argument(key,type=Path)
    check(**vars(ap.parse_args()))
