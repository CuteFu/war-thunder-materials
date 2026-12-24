"""Local queue with independent versioned outputs and resumable, verified builds."""
import csv
import html
import io
import json
import os
import re
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from . import __version__, InputError
from .catalog import read_json, save_json, keys, number, Library
from .decision import relative, scan_model
from .geometry import digest, load
from .native import NATIVE, ROOT
from .pipeline import sha, build, verify, destination
from .project import Project, size2
from .recognition import VEHICLES
from .thumbnail import thumbnail

LOOK="paint environment condition seed size rays threads radius gutter weld engine waterline_m operator era origin adjust".split()
FIELDS=["id","job","model","mapping","vehicle","vehicle_type","units","up","forward",*LOOK]
INTEGER={"size","rays","threads","gutter","seed"}
NUMERIC={"waterline_m","weld","radius"}
TERMINAL={'done','cached'}


def tasks(source,out,recursive=False):
    if source.is_dir():
        paths=source.rglob("*") if recursive else source.iterdir()
        data=[dict(model=f.relative_to(source).as_posix()) for f in sorted(paths)
              if f.is_file() and f.suffix.lower() in ('.glb','.obj') and not f.resolve().is_relative_to(out)]
        return source,data
    if source.suffix.lower()=='.csv':
        with source.open(encoding='utf-8-sig',newline='') as stream:
            rd=csv.DictReader(stream)
            fields=rd.fieldnames or []
            if len(fields)!=len(set(fields)) or not set(fields)&{'job','model'}:
                raise InputError("CSV 需要不重复的列名，至少应有 job 或 model 列")
            data=[]
            for row in rd:
                if None in row or None in row.values():
                    data.append({'_error':'CSV 列数与表头不符'})
                else:
                    data.append({k:v.strip() for k,v in row.items() if v.strip()})
    elif source.suffix.lower()=='.json':
        data=read_json(source)
        if isinstance(data,dict) and 'model' in data:
            return source.parent,[dict(job=source.name)]
        if not isinstance(data,list):
            raise InputError("批量 JSON 为任务数组，也可直接输入单车任务")
    elif source.suffix.lower() in ('.glb','.obj'):
        data=[dict(model=source.name)]
    else:
        raise InputError("请输入模型目录、CSV、JSON 或 OBJ / GLB")
    return source.parent,data


def parse(row,defaults):
    if isinstance(row,dict) and '_error' in row:
        raise InputError(row['_error'])
    keys(row,FIELDS,"任务行")
    if bool(row.get('job'))==bool(row.get('model')):
        raise InputError("每行恰好指定 job 或 model 中的一项")
    result={**row,**defaults}
    if 'vehicle_type' in result:
        if result.get('vehicle',result['vehicle_type'])!=result['vehicle_type']:
            raise InputError("请只用一种 vehicle 命名")
        result['vehicle']=result.pop('vehicle_type')
    if result.get('vehicle','ground') not in VEHICLES:
        raise InputError("载具类型无效")
    if 'job' in row and any(k in row for k in ['mapping','units','up','forward']):
        raise InputError('已确认任务的映射、单位和朝向应在任务中设置')
    for k,v in result.items():
        if isinstance(v,str):
            if k in INTEGER:result[k]=int(v)
            if k in NUMERIC:result[k]=float(v)
    return result


def fingerprint_source(path,hashes):
    stat=path.stat()
    if not path.is_file():raise InputError(f"需要普通文件 · {path}")
    uid=(path,stat.st_size,stat.st_mtime_ns)
    if uid not in hashes:hashes[uid]=sha(path)
    return hashes[uid]


def job_record(root,row,out,hashes,registry):
    """Share one review per model, orientation and kind, even for many paint variants."""
    opts={k:row[k] for k in LOOK if k in row}
    taskfile=None
    if 'job' in row:
        taskfile=(root/row['job']).resolve()
    else:
        model=(root/row['model']).resolve()
        side=Path(str(model)+'.job.json')
        sideparts=Path(str(model)+'.parts.json')
        mapping=(root/row['mapping']).resolve() if row.get('mapping') else (sideparts if sideparts.is_file() else None)
        if not mapping and side.is_file():
            taskfile=side
        elif mapping:
            job=dict(version=1,model=str(model),mapping=str(mapping),vehicle=row.get('vehicle','ground'),
                     up=row.get('up','auto'),units=row.get('units','m'),paint='generic_green',
                     environment='temperate_dust',condition='service')
            if not read_json(mapping).get('decision'):
                raise InputError('目录批处理需要带有已确认状态的部件表')
        else:
            flags=dict(vehicle=row.get('vehicle','ground'),units=row.get('units','m'),
                       up=row.get('up','auto'),forward=row.get('forward','auto'))
            key=digest('review-v1',str(model),fingerprint_source(model,hashes),flags)[:20]
            folder=out/'reviews'/key
            if key not in registry:
                if not folder.exists():
                    scan_model(model,folder,**flags)
                registry[key]=read_json(folder/'proposals.json')
            info=registry[key]
            taskfile=folder/'reviewed.json'
            if not taskfile.is_file():
                return dict(status='review',pending=info['pending'],geometry_id=info['geometry_id'],
                            review=folder.relative_to(out).as_posix()+'/review.html',
                            message=f"待核对 {info['pending']} / {info['total']} 组。确认后将 reviewed.json 放在复核页旁，重跑同一命令。")
    if taskfile:
        job=read_json(taskfile)
        if not isinstance(job,dict):raise InputError('任务文件格式无效')
        actual=(taskfile.parent/job['model']).resolve()
        if 'model' in row and actual!=model:raise InputError('复核文件指向的白模与清单不同')
        job['model']=str(actual)
        if job.get('mapping'):job['mapping']=str((taskfile.parent/job['mapping']).resolve())
    if 'vehicle' in row:job['vehicle']=row['vehicle']
    # A new named preset should not silently inherit the old preset's custom colors.
    if job.get('adjust') and 'adjust' not in opts:
        job['adjust']={k:v for k,v in job['adjust'].items() if k not in opts or opts[k]==job.get(k)}
    if 'size' in opts:
        pages=job.get('pages')
        if not pages and job.get('mapping'):
            pages=read_json(job['mapping']).get('pages')
        def resized(previous):
            size=opts['size']
            if isinstance(size,list):
                return size2(size)
            number(size,8,4096,'size',True)
            if isinstance(previous,list):
                wh=size2(previous)
                return [max(8,round(s*size/max(wh))) for s in wh]
            return size
        if pages:
            job['pages']={k:{**v,'size':resized(v.get('size',job.get('size')))} for k,v in pages.items()}
        opts['size']=resized(job.get('size'))
    job.update(opts)
    model=Path(job['model'])
    return dict(job=job,src_sha=fingerprint_source(model,hashes),
                map_sha=fingerprint_source(Path(job['mapping']),hashes) if job.get('mapping') else None)


def budget(job):
    pages=job.get('pages') or (read_json(job['mapping']).get('pages') if job.get('mapping') else {}) or {'main':{}}
    pixels=max(w*h for w,h in (size2(pg.get('size',job.get('size',512))) for pg in pages.values()))
    # Conservative estimate, not a hard OS limit. Compressed geometry can expand much further.
    return 220+int((pixels*208+Path(job['model']).stat().st_size*16)/1048576)


def snapshot(output):
    return {k:sha(output/k) for k in ('job.json','preview.jpg','pbr/report.json')}


def intact(folder,signature):
    if not (folder/'receipt.json').is_file():return None
    try:
        checks=read_json(folder/'receipt.json')
        if checks['signature']!=signature or snapshot(folder)!=checks['files']:return None
        report=verify(folder/'pbr')
        if report['recipe_id']!=checks['recipe_id']:return None
        return report
    except (OSError,KeyError,ValueError,TypeError,AttributeError,IndexError):
        return None


def summarize(out,folder,report,status):
    return dict(status=status,folder=folder.relative_to(out).as_posix(),geometry_id=report['geometry_id'],
                recipe_id=report['recipe_id'],pages=len(report['pages']),warnings=report["warnings"],
                cache_hits=sum(pg['reused'] for pg in report['pages'].values()) if status=='done' else 0,
                message=" · ".join(report["warnings"][:2]))


def execute(item,out,cache):
    """Run inside a worker process. A complete output, including preview, is published atomically."""
    job=item['job']
    task=out/item['folder']
    if sha(job['model'])!=item['src_sha'] or (job.get('mapping') and sha(job['mapping'])!=item['map_sha']):
        raise InputError('排队期间模型或分配表发生变化，请重新运行')
    mesh=load(job['model'],job.get('units','m'),job.get('up','auto'))
    mapping=read_json(job['mapping']) if job.get('mapping') else {}
    project=Project(mesh,job,mapping=mapping)
    with destination(task) as temp:
        # Snapshot resolved decisions, even if the original sidecar is changed afterwards.
        jobfile={k:v for k,v in project.job.items() if k!='mapping'}
        jobfile.update(model=relative(job['model'],task),geometry_id=mesh.key,decision=project.decision,
                       parts=project.specs,regions=project.region_specs,
                       pages={p:{k:v for k,v in props.items() if k!='index'} for p,props in project.pages.items()})
        save_json(temp/'job.json',jobfile)
        build(project,temp/'pbr',cache)
        report=verify(temp/'pbr')
        img=thumbnail(project,temp/'pbr',verified=report)
        img.save(temp/'preview.jpg',quality=90,subsampling=0)
        save_json(temp/'receipt.json',dict(signature=item['signature'],recipe_id=project.recipe_id,
                  files=snapshot(temp),geometry_id=mesh.key))
    return summarize(out,task,report,'done')


def atomic_text(file,text,bom=False):
    with tempfile.TemporaryDirectory(dir=file.parent,prefix='.status_') as d:
        path=Path(d)/'file'
        path.write_text(text,encoding="utf-8-sig" if bom else "utf-8",newline="\n")
        os.replace(path,file)


def excel_cell(value):
    s=str(value)
    return "'"+s if s.lstrip().startswith(('=','+','-','@','\t','\r')) else s


def publish(out,rows,elapsed):
    totals=Counter(q["status"] for q in rows)
    summary=dict(version=__version__,tasks=len(rows),unique_inputs=len({r['source_hash'] for r in rows if r.get('source_hash')}),
                 geometries=len({q["geometry_id"] for q in rows if q.get('geometry_id')}),
                 counts=dict(totals),seconds=round(elapsed,3),warnings=sum(bool(r.get('warnings')) for r in rows),
                 reused_pages=sum(q.get('cache_hits',0) for q in rows),rows=rows)
    txt=json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)
    atomic_text(out/'batch.json',txt+'\n')
    stream=io.StringIO()
    wr=csv.writer(stream)
    wr.writerow(['行','任务','状态','模型','说明','结果或复核位置'])
    for q in rows:
        if q['status'] in TERMINAL and not q.get('warnings'):continue
        msg=' / '.join(q.get('warnings',[])) or q.get('message','')
        wr.writerow([excel_cell(x) for x in (q['row'],q['id'],q['status'],q['model'],msg,q.get('review') or q.get('folder',''))])
    atomic_text(out/'issues.csv',stream.getvalue(),True)
    html_doc=(ROOT/'tools/batch.html').read_text(encoding='utf-8')
    atomic_text(out/'index.html',html_doc.replace('__PAYLOAD__',txt.replace('<',r'\u003c')))
    return summary


def failure(exc):
    return dict(status='error',message=f'{type(exc).__name__} · {str(exc)[:850]}')


def run(source, output, *, defaults=None, cache=None, recursive=False,
        workers=1,memory_mb=4096,limit=None,progress=None):
    start=time.perf_counter()
    source=Path(source).resolve()
    if Path(output).is_symlink():raise InputError("输出不应为链接")
    out=Path(output).resolve()
    if out==source or source.is_relative_to(out):
        raise InputError("批处理输出不能覆盖输入根目录")
    if out.exists() and any(out.iterdir()) and not (out/'.wtm-batch').is_file():
        raise InputError('请使用一个新目录或既有 WT Materials 队列')
    number(workers,1,16,'workers',True)
    number(memory_mb,256,1048576,'memory-mb',True)
    if limit is not None:number(limit,1,1000000,'limit',True)
    root,data=tasks(source,out,recursive)
    if not data:raise InputError('没有匹配的任务或 OBJ / GLB')
    out.mkdir(exist_ok=True,parents=True)
    marker=out/'.wtm-batch'
    if not marker.exists():
        marker.write_text("WT Materials queue 1\n",encoding='ascii')
    cache=Path(cache).resolve() if cache else out/'cache'
    lib=Library()
    runtime=digest(__version__,sha(NATIVE),lib.entries,lib.sources,os.environ.get('WTM_EMBREE',''),
                   [sha(f) for f in sorted((ROOT/'wtmaterials').glob('*.py'))])
    rows=[];queue=[];registry={};hashes={};occ=Counter()
    for k,slot in enumerate(data,1):
        name=(slot.get('id') or slot.get('job') or slot.get('model')) if isinstance(slot,dict) else None
        row=dict(row=k,id=str(name or k),status='queued',model='',message='')
        rows.append(row)
        try:
            cfg=parse(slot,defaults or {})
            row['model']=str(cfg.get('job') or cfg.get('model'))
            if 'model' in cfg:
                row['source_hash']=fingerprint_source((root/cfg['model']).resolve(),hashes)
            item=job_record(root,cfg,out,hashes,registry)
            if item.get('status')=='review':
                row.update(item)
                continue
            job=item['job']
            row.update(model=Path(job['model']).name,source_hash=item['src_sha'],paint=job.get('paint'),
                       environment=job.get('environment'),condition=job.get('condition'))
            signature=digest(item,runtime)
            item['signature']=signature
            slug=re.sub(r'[^A-Za-z0-9_-]+','-',row['id']).strip('-')[:36] or 'vehicle'
            key=slug+'-'+signature[:14]
            occ[key]+=1
            if occ[key]>1:key+=f'-copy{occ[key]}'
            folder=out/'results'/key
            retry=0
            while folder.exists():
                old=intact(folder,signature)
                if old is not None:
                    row.update(summarize(out,folder,old,'cached'))
                    break
                retry+=1
                folder=out/'results'/(key+f'-r{retry}')
            if row['status']=='cached':continue
            item['folder']=folder.relative_to(out).as_posix()
            item['budget']=budget(job)
            if item['budget']>memory_mb:
                raise InputError(f"预计单任务需要 {item['budget']} MiB，超过预算。降低尺寸或调整 --memory-mb")
            if limit is None or len(queue)<limit:
                queue.append((row,item))
        except Exception as exc:
            row.update(failure(exc))
    def flush():return publish(out,rows,time.perf_counter()-start)
    flush()
    completed=0
    def finish(r,res):
        nonlocal completed
        r.update(res)
        completed+=1
        if progress:progress(r)
        if completed%5==0 or res['status']=='error':flush()
    def waves(waiting):
        while waiting:
            wave=[];reserved=0;seen=set();rest=[]
            for r,item in waiting:
                # Two paint variants of the same source must not race the first bake.
                if len(wave)<workers and item['budget']+reserved<=memory_mb and item['src_sha'] not in seen:
                    wave.append((r,item));reserved+=item['budget'];seen.add(item['src_sha'])
                else:rest.append((r,item))
            yield wave
            waiting=rest
    try:
        if workers==1:
            for r,item in queue:
                try:res=execute(item,out,cache)
                except Exception as exc:res=failure(exc)
                finish(r,res)
        elif queue:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for wave in waves(queue):
                    fs={pool.submit(execute,it,out,cache):r for r,it in wave}
                    for future in as_completed(fs):
                        try:res=future.result()
                        except Exception as exc:res=failure(exc)
                        finish(fs[future],res)
    finally:
        summary=flush()
    return summary
