"""Create a proposed job and turn an explicit, geometry-bound review into a new job."""
import os
import json
from pathlib import Path

from . import InputError
from .catalog import read_json, save_json, keys, Library
from .project import template, Project, merge, SLOT
from .geometry import load
from .pipeline import destination
from .recognition import propose, VEHICLES, CUTOFF


def relative(path, folder):
    try:
        return Path(os.path.relpath(Path(path).resolve(),Path(folder).resolve())).as_posix()
    except ValueError:
        return str(Path(path).resolve())


def scan_model(source, output, *, route='review', mapping=None, units='m', up='auto',
               vehicle='ground',forward='auto',use_names=True,look=None):
    from .review import review_sheet
    output=Path(output)
    mesh=load(source,units,up)
    if vehicle not in VEHICLES or forward not in ('auto','X','Y','-X','-Y'):
        raise InputError('请检查车型和前向。轴以导入并转为 Z 向上后的坐标为准')
    job=template(mesh,relative(source,output),route,up,units)
    job['vehicle']=vehicle
    if vehicle in ('fixed_wing','helicopter','ship'):
        job['paint']={'fixed_wing':'air_slate','helicopter':'rotor_sage','ship':'fleet_blue'}[vehicle]
        if vehicle=='ship':
            job['environment']='coastal_salt'
        else:
            job['condition']='light'
    if look:
        keys(look,['paint','environment','condition','seed','size','rays','engine','operator','origin','era','adjust','waterline_m','threads','radius','gutter','weld','pages'],'扫描参数')
        job.update(look)
    Library().settings(job)
    decision=job['decision']
    rows=[]
    if mapping:
        saved=read_json(mapping)
        if saved.get('geometry_id')!=mesh.key:
            raise InputError("已有部件表来自不同几何版本，无法直接套用")
        if not isinstance(saved.get("parts"),dict) or set(saved["parts"])!=set(mesh.names):
            raise InputError("已有部件表的分组清单与输入不符")
        for field in ("parts","regions","pages","waterline_m"):
            if field in saved and not (look and field in look):
                job[field]=saved[field]
        prior=saved.get('decision',{})
        if (route in ('provided','program') and prior.get('status') in ('ready','reviewed')
                and not prior.get('todo') and (prior.get('route')!='review' or prior['status']=='reviewed')):
            decision.update(status='ready',note='复用几何与部件均匹配的已确认分配表')
            Project(mesh,job)
    elif route in ('review','program'):
        rows=propose(mesh,vehicle,forward,use_names)
        job['parts']={row['name']:row['spec'].copy() for row in rows}
    if not rows:
        rows=[dict(name=k,role=None,label='已有分配' if mapping else '未判定',score=None,
                   rule='同几何部件表' if mapping else '逐组确定用途',review=decision['status']=='pending',
                   why=[],spec=job['parts'][k].copy()) for k in mesh.names]
    todo=[r['name'] for r in rows if r['review']]
    if decision['status']=='pending' and not todo:
        # A new vehicle always gets a real check of at least one representative group.
        important=max(mesh.report()['parts'],key=lambda x:x['triangles'])['name']
        for r in rows:
            if r['name']==important:
                r['review']=True
                r['why'].append('首件复核')
        todo=[important]
    if todo:
        decision.update(todo=todo,note='初判只给建议，待助手或人工看图核对')
    report=dict(geometry_id=mesh.key,vehicle=vehicle,forward=forward,threshold=CUTOFF,
                names_used=bool(use_names and not mapping and route in ('review','program')),
                total=len(rows),pending=len(todo),groups=rows)
    with destination(output) as work:
        save_json(work/'job.json',job)
        save_json(work/'geometry.json',mesh.report())
        save_json(work/'proposals.json',report)
        save_json(work/'feedback-template.json',dict(geometry_id=mesh.key,by='',note='',accept=[],parts={},regions=[],settings={}))
        review_sheet(mesh,work,report)
    return report


def save_new(path,content):
    path=Path(path)
    data=json.dumps(content,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('x',encoding='utf8',newline='\n') as f:
        f.write(data)


def apply_feedback(task, feedback, output):
    """A patch cannot silently sign off other groups or switch to an unrelated model."""
    task=Path(task).resolve()
    output=Path(output).resolve()
    job=read_json(task)
    change=read_json(feedback)
    keys(change,['geometry_id','by','note','accept','parts','regions','settings','remove_regions'],'复核',
         ['geometry_id','by','note'])
    if not all(isinstance(change[k],str) and change[k].strip() for k in ('by','note')):
        raise InputError('请填写实际复核者 by 和修改依据 note')
    model=(task.parent/job['model']).resolve()
    mesh=load(model,job.get('units','m'),job.get('up','auto'))
    mapping=read_json(task.parent/job.pop('mapping')) if 'mapping' in job else {}
    if (change['geometry_id']!=mesh.key or job.get('geometry_id',mesh.key)!=mesh.key or
            mapping.get('geometry_id',mesh.key)!=mesh.key):
        raise InputError('反馈与当前几何指纹不同，需要重新扫描')
    job['model']=relative(model,output.parent)
    job['geometry_id']=mesh.key
    if mapping:
        keys(mapping,['geometry_id','parts','regions','decision','pages','waterline_m'],'部件表',['geometry_id'])
        for field in ('pages','decision','waterline_m'):
            if field in mapping:job.setdefault(field,mapping[field])
        job['regions']=mapping.get('regions',[])+job.get('regions',[])
        keys(mapping.get('parts',{}),mesh.names,'分配表')
        keys(job.get('parts',{}),mesh.names,'任务部件')
        job['parts']={n:merge(mapping.get('parts',{}).get(n,{}),job.get('parts',{}).get(n,{})) for n in mesh.names}
    specs=job['parts']
    if set(specs)!=set(mesh.names):raise InputError('任务分组与模型不匹配')
    dec=job.setdefault('decision',dict(route='provided',status='ready'))
    todo=set(dec.get('todo',mesh.names if dec.get('status')=='pending' else []))
    def key(value):
        if isinstance(value,str) and value in specs:return value
        if isinstance(value,str) and value.startswith('#') and value[1:].isdigit():
            value=int(value[1:])
        if type(value) is int and 1<=value<=len(mesh.names):
            return mesh.names[value-1]
        raise InputError(f'未知部件 {value!r}')
    if not isinstance(change.get('accept',[]),list) or not isinstance(change.get('parts',{}),dict):
        raise InputError('accept 需为已查验编号列表，parts 需为修改表')
    agreed={key(v) for v in change.get('accept',[])}
    if not agreed<=todo:raise InputError('accept 内有非待审组，请核对待审清单')
    edits={}
    for target,delta in change.get('parts',{}).items():
        part=key(target)
        if part in edits or part in agreed or not delta:
            raise InputError('不要重复确认、空改或重复修改同一分组')
        keys(delta,SLOT,'部件改动')
        old=specs[part]
        if delta.get('material',old.get('material'))!=old.get('material'):
            old={k:v for k,v in old.items() if k in ('page','priority','assembly')}
        edits[part]=merge(old,delta)
    updates=change.get('settings',{})
    keys(updates,['paint','condition','environment','size','rays','gutter','threads','seed','adjust',
                  'waterline_m','engine','operator','era','origin','pages','radius','weld'],'方案修改')
    if job.get('adjust') and 'adjust' not in updates:
        job['adjust']={k:v for k,v in job['adjust'].items() if k not in updates or updates[k]==job.get(k)}
    job.update(updates)
    specs.update(edits)
    additions=change.get('regions',[])
    removed=change.get('remove_regions',[])
    old_regions=job.get('regions',[])
    if (not isinstance(removed,list) or any(type(i)!=int or not 0<=i<len(old_regions) for i in removed)
            or not isinstance(additions,list)):
        raise InputError('regions 应是数组，remove_regions 使用原列表的零起始序号')
    for rule in additions:
        if not isinstance(rule,dict) or 'part' not in rule:
            raise InputError("局部修正需要指定 part")
        rule['part']=key(rule['part'])
    job['regions']=[v for i,v in enumerate(old_regions) if i not in removed]+additions
    if not (edits or agreed or updates or additions or removed):
        raise InputError('没有收到需要确认或修改的内容')
    todo-=agreed|set(edits)
    todo.update(n for n,s in specs.items() if not s.get('material'))
    for part in agreed:
        if part in todo:raise InputError(f'{part} 缺少材质，不能直接确认')
    dec['status']='pending' if todo else 'reviewed'
    dec['todo']=[k for k in mesh.names if k in todo]
    dec['note']=change['note']
    dec.setdefault('history',[]).append(dict(by=change['by'],note=change['note'],accepted=sorted(agreed),
          changed=list(edits),regions_added=len(additions),regions_removed=removed,settings=list(updates)))
    # Validate even a partial review with a private, temporary fallback for unresolved slots.
    check={**job,'decision':dict(route='provided',status='ready'),
           'parts':{n:(s if s.get('material') else {**s,'material':'armor_steel'}) for n,s in specs.items()}}
    Project(mesh,check)
    save_new(output,job)
    return dec
