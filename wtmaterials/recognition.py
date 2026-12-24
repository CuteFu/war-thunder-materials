"""Geometry heuristics for assembled tracked vehicles. No filenames, part IDs or asset lookup."""
from __future__ import annotations
import numpy as np
from dataclasses import dataclass
from .roles import ROLES
import re

def name(i):
    return i

CUTOFF=.80
@dataclass
class Shape:
    p:np.ndarray
    d:np.ndarray
    a:np.ndarray
    b:np.ndarray
    n:int
    area:float
    span:np.ndarray
    axes:np.ndarray
    normals:np.ndarray
    planar:float
    curve:float
    rim:float
    sides:float
    edge:float
def shape(t):
    q=t.reshape(-1,3)
    a=q.min(0);b=q.max(0);d=b-a;p=(a+b)*.5
    u=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    w=np.linalg.norm(u,axis=1)
    area=w.sum()*.5
    n=u/(w[:,None]+1e-12)
    w=w/(w.sum()+1e-12)
    mean=w@t.mean(1)
    rel=q-mean
    _,ax=np.linalg.eigh((rel.T*np.repeat(w/3,3))@rel)
    spans=np.ptp(rel@ax,axis=0)
    order=spans.argsort()[::-1];ax=ax[:,order];spans=spans[order]
    hist=w@abs(n)
    planar=float(np.linalg.eigvalsh((n.T*w)@n)[2])
    # the sides of a wheel are vertical or radial about the transverse axis
    r=np.linalg.norm((q-p)[:,[0,2]],axis=1)*2/max(.000001,max(d[0],d[2]))
    rim=float(np.mean(abs(r-1)<.048))
    sides=float(w@(abs(n[:,1])>.95))
    edge=float(w@(abs(n[:,1])<.12))
    return Shape(p,d,a,b,len(t),area,spans,ax,hist,planar,float(w@(abs(n@ax[:,0])<.12)),rim,sides,edge)
def ground_shapes(mesh, swap, reverse=False):
    order=np.argsort(mesh.parts,kind='stable')
    fs=mesh.faces[order,:,:3].astype('float64')
    if swap:fs=fs[:,:,[1,0,2]]
    if reverse:fs[:,:,0]*=-1
    # Robust scale from assembled width. Keep original axes and ground the vehicle.
    lower=np.quantile(fs.reshape(-1,3),[.001,.999],axis=0)
    width=lower[1,1]-lower[0,1]
    ref=np.r_[np.mean(lower,axis=0)[:2],lower[0,2]]
    fs=(fs-ref)*(3.55/max(.1,width))
    ends=np.r_[0,np.cumsum(np.bincount(mesh.parts))]
    objs=[shape(fs[a:b]) for a,b in zip(ends[:-1],ends[1:])]
    spans=np.asarray([s.span for s in objs]);nfaces=np.asarray([s.n for s in objs]);zpos=np.asarray([s.p[2] for s in objs])
    out={}
    for i,o in enumerate(objs):
        x,y,z=o.p;dx,dy,dz=o.d
        ay=abs(y);h=o.b[2];foot=o.a[2]
        maxlen,mid,thin=o.span
        vec=abs(o.axes[:,0]);nx,ny,nz=o.normals
        tall=dz>max(dx,dy)*2.25
        flat=thin<mid*.27
        long=maxlen>mid*4.1
        short=maxlen<.42
        small=short and mid<.24
        faceted=o.n<=12
        plate=(o.planar>.78 or flat)
        disk=(max(dx,dz)<min(dx,dz)*1.15+.009 and dy<max(dx,dz)*1.55 and o.rim>.065)
        solid=o.area>maxlen*mid*1.5
        # Counts are geometric, independent of the numbering or mesh order.
        similar=[objs[k] for k in np.flatnonzero((abs(spans-o.span)<o.span*.12+.006).all(axis=1) & (abs(nfaces-o.n)<max(12,o.n*.24)) & (abs(zpos-z)<max(.55,.8*mid)))]
        count=len(similar)
        row=sum(abs(a.p[1]-y)<.14 and abs(a.p[2]-z)<.115 for a in similar)
        pair=any(a.p[1]*y<0 and abs(abs(a.p[1])-ay)<.18 and abs(a.p[0]-x)<.31 for a in similar)
        def tag(k,c,rule):
            assert k in ROLES
            out[name(i)]=dict(role=k,score=c,flag=c<CUTOFF,reason=rule)
        if o.area<1e-9 or maxlen<1e-9:tag('?',.05,'退化面')
        elif dx>3.8 and dy>1.75 and foot<.94 and o.area>13:tag('H',.97,'大跨度低位壳体')
        elif dx>3.5 and dy<1.04 and dz>.58 and foot<.28 and ay>.85 and o.area>4:tag('K',.98,'侧下长闭合带')
        elif dx>1.52 and dy>1.41 and z>1.38 and dz>.48 and o.area>6 and ay<.59:tag('T',.93,'高位中央大壳体')
        elif dx>1.75 and dy<.82 and dz<.85 and ay<.68 and z>1.25 and x>0 and vec[0]>.87:
            tag('G',.96 if dx>2.2 else .79,'中上部纵向长管')
        elif z<1.09 and ay>.80 and disk and .111<dx<1.24:
            if dx<.365 and z>.56:tag('R',.90 if row>=2 else .71,'上排小型同轴圆轮')
            elif row>=3 and z<.65 and dx>.39:tag('W',.95 if dy<dx*.8 and foot<.19 and o.rim>.085 and o.sides>.12 and o.edge>.12 and pair else .63,'下排同径轮候选，核查横轴、轮圈与触地关系')
            elif z<.61 and dx>.48 and abs(x)<2.54:tag('W',.76,'下部横轴圆轮')
            elif abs(x)>1.84 and dx>.36:
                # A toothed rim usually has more facets, a thinner extreme radius, or a rear location.
                tooth=(o.rim<.20)+int(o.n>2100)+int(x<-.7)
                if tooth>=2:tag('D',.83 if x<-.7 else .68,'端部轮，外缘断续或齿面密集')
                else:tag('I',.83 if x>.7 else .69,'端部轮，外周较平顺')
            else:tag('S',.62,'轮轴附近小型圆件')
        elif h<1.19 and ay>.68 and abs(y)<1.63 and dx<1.23 and dy<.89 and (row>=3 or pair):
            tag('S',.84 if row>=3 and dz>.14 else .61,'行走系内侧重复支承件')
        elif dz>1.04 and max(dx,dy)<.195 and z>1.45:tag('Z',.94,'上部竖向细杆')
        elif tall and max(dx,dy)<.095 and h>2.51:tag('Z',.73,'顶部短杆')
        elif maxlen>1.52 and vec[1]>.81 and x<-1.9 and mid<.37 and mid>.11 and thin>.09:
            tag('J',.75,'车尾横置长圆柱')
        elif maxlen>1.28 and mid<.16 and thin<.09 and o.curve>.51:tag('Y',.64,'沿外壳的细长形曲件')
        elif dx>1.69 and ay>1.31 and dy<.59 and dz<1.09 and z<1.65:
            if dz>dy*1.82 and foot<1.04:tag('F',.74,'低悬侧板')
            else:tag('P',.84 if dx>3.2 else .69,'长条侧向翼板')
        elif ay>1.25 and z<1.58 and (abs(x)>2.45 or foot<1.04) and dy>.24 and dz>.15 and dx<.48:
            tag('F',.74,'车端或侧下柔性板候选')
        elif ay>1.20 and z<1.60 and foot<1.12 and mid>.25 and thin<.12 and ny>.51:tag('F',.69,'低位垂直薄片')
        elif z>1.88 and dx>.78 and dx>1.6*dy and dz<.79 and ay<1.21:tag('A',.82 if h>2.54 else .65,'顶部前向武器形')
        elif z>2.30 and dx>.37 and o.n>480 and dy<.57 and dz<.78 and not plate:tag('A',.65,'高位复杂小型支座')
        elif .95<z<2.42 and .139<maxlen<.98 and mid>.08 and count>=5 and mid>maxlen*.28 and thin<mid*.79 and not faceted:
            tag('E',.83 if count>=9 and mid>.14 else .67,'侧面或上方成排的扁块')
        elif .94<z<2.52 and (row>=3 or count>=5) and .19<maxlen<.57 and .064<mid<.196 and thin>.051 and maxlen>mid*1.61 and o.curve>.51:
            tag('M',.73,'成簇短筒')
        elif z>1.26 and maxlen<.88 and mid<.16 and maxlen>.19 and thin>.055 and not plate and o.curve>.56 and ay>.58:tag('M',.59,'侧上部短圆筒')

        elif (small and (plate or o.n<32)) or (faceted and mid<.42 and plate):
            if x<-1.74 and z<1.74:tag('B',.77,'后部小面积反光片')
            elif x>1.61 and z<1.78 or (.72<mid/maxlen<1.13 and nx>.68 and ay>.4 and maxlen>.11):
                tag('L',.74,'前部透片或紧凑照明面')
            elif z>1.41 and nz<.64:tag('O',.82 if o.planar>.94 and maxlen>mid*1.42 and o.n<16 else .72,'高位小型立向平面')
            elif z>1.65:tag('O',.56,'高位小片')
            else:tag('XG',.48,'独立小型五金件')
        elif z>1.18 and .30<maxlen<1.20 and mid>.30 and dz<.27 and nz>.44 and ay<1.22:
            if x<-1.8 and o.planar>.75:tag('N',.66,'后甲板平面')
            else:tag('Q',.78,'上方横向扁盖')
        elif z>1.55 and mid>.33 and mid<.94 and maxlen<1.18 and o.rim>.12 and dy>=.30:tag('Q',.67,'炮塔顶圆盖候选')
        elif (x<-1.28 and z<1.91 and maxlen>.36 and (plate or o.n<=22) and (nx>.6 or nz>.6)):
            tag('N',.62,'尾部单面网片候选')
        elif x<-2.34 and o.curve>.3 and mid>.12 and mid<.60 and maxlen>.47 and z<1.58:
            tag('X',.54,'车尾管件')
        elif (x<-.75 or ay>1.01) and mid>.25 and thin>.12 and z>1.10 and maxlen<2.97:
            if z<1.64 and ny>.47 and thin<.25 and mid>.33:tag('P',.63,'侧面中短护板')
            else:tag('U',.64,'后方或车侧箱型部件')
        elif z>1.54 and ay<.63 and x>0 and mid>.25 and thin>.145 and o.n>200:tag('C',.51,'中上部不规则防护套候选')
        elif h>1.61 and .076<mid<.49 and maxlen<.78 and o.n>60 and not long and z<2.71:
            tag('V',.53,'高处独立小型装置')
        elif h>1.26 and maxlen<1.39 and thin<.12 and mid>.29:tag('Q',.51,'独立薄盖或外板')
        elif z>2.39 and mid>.068 and o.n>76:tag('A',.49,'顶部复杂附件')
        elif maxlen<.47 or (long and maxlen<1.35):tag('XG',.47,'小型构件，功能证据不足')
        else:tag('?',.21,'多义组合，无法稳判')
    return out,objs


# Deliberately short, bounded words. Ignore path names, project IDs and old textures.
VEHICLES = ('ground','tracked','wheeled','fixed_wing','helicopter','ship')
AIR = {'fixed_wing','helicopter'}
ALIASES = [
    ('F',r'mud ?flaps?|rubber skirt|挡泥胶|橡胶裙'),
    ('S',r'suspension|control arm|torsion|shock|damper|roller arm|wheel arm|rocker|axle|悬挂|减振|轮轴'),
    ('TY',r'tires?|tyres?|rubber|橡胶|轮胎'),
    ('W',r'road ?wheels?|负重轮'),('R',r'return roller|return wheel|托带轮'),
    ('D',r'sprocket|drive wheel|主动轮'),('I',r'idler|诱导轮'),
    ('K',r'tracks?|track ?link|treads?|caterpillar|履带|链节'),
    ('E',r'era|reactive|add ?on armor|附加装甲|爆反|反应装甲'),
    ('N',r'grill[e]?|grating|radiator screen|格栅|滤网'),
    ('B',r'tail ?lights?|brake ?light|rear light|尾灯|刹车灯'),
    ('L',r'head ?lights?|lamps?|lights?|beacon|车灯|前灯|大灯|探照灯'),
    ('O',r'periscope|optics?|lens|瞄准镜|潜望镜|镜片'),
    ('GL',r'glazing|canopy|windscreen|windshield|glass|windows?|舷窗|座舱盖|风挡|玻璃'),
    ('X',r'nozzles?|exhaust|afterburner|funnel|排气|尾喷|烟囱'),
    ('C',r'cloth|canvas|baggage|tarps?|帆布|蓬布|篷布'),
    ('J',r'wood|timber|log|自救木|木材'),
    ('Y',r'cables?|rope|钢缆|锚绳'),
    ('A',r'machine ?gun|weapon station|mg|机枪|武器站'),
    ('M',r'smoke|smoke launcher|烟幕'),
    ('G',r'gun|barrel|cannon|主炮|炮管'),
    ('P',r'side ?skirt|fenders?|侧裙|翼子板'),
    ('Z',r'antenna|aerial|mast|天线|桅杆'),
    ('Q',r'hatch|door|舱盖|车门'),
    ('T',r'turret|炮塔'), ('HW',r'wheels?|车轮'),
    ('H',r'body|chassis|hull|车体|底盘'),
]
SPECIAL = {
    "air":[('GL',r'canopy glass|canopy|windscreen|glass|window|风挡|座舱盖|舷窗'),
           ('RH',r'rotor hub|propeller hub|hub|桨毂'),
           ('RT',r'blades?|rotors?|propeller|旋翼|桨叶|螺旋桨'),
           ('AF',r'door|fuselage|airframe|nacelle|机身|舱门'),
           ('TY',r'tires?|tyres?|轮胎'),('RG',r'landing gear|gear|strut|起落架'),
           ('WI',r'wings?|wingtip|tailplane|stabilizer|aileron|flaps?|机翼|尾翼|襟翼')],
    "ship":[('PR',r'propeller|screw|螺旋桨'),('TY',r'fenders?|rubber|护舷'),
            ('SU',r'deckhouse|superstructure|bridge|wheelhouse|上层建筑|船楼|驾驶室'),
            ('DK',r'deck|甲板'),('SH',r'hull|body|船体|船壳')]
}
# A matching keyword is a suggestion. Near-round hubs, optics and mixed meshes stay visible.
PROTECTED = set('L B O N A K D I R F C J M E V G GL TY HW RT RH PR RG SH X'.split())


def _term(name,vehicle):
    bank=SPECIAL.get('air' if vehicle in AIR else vehicle,[])+ALIASES
    blocks=name.split('/')
    sub=re.sub('[^a-z]+',' ',blocks[-1].lower()).strip()
    if len(blocks)>1 and sub in {'periscope','lamp','glass','lens','rubber','tire','tyre','beacon','headlight','tail light','window'}:
        blocks=blocks[::-1]
    for word in (blocks[0],*reversed(blocks[1:])):
        text=re.sub(r'([a-z])([A-Z])',r'\1 \2',word)
        text=' '.join(re.findall('[a-z]+|[\u3400-\u9fff]+',text.lower()))
        if 'steering wheel' in text:return 'XG'
        if 'canopy frame' in text:return 'AF'
        for code,regex in bank:
            if re.search(r'(?<![a-z])(?:'+regex+r')(?![a-z])',text):
                if vehicle in AIR and code in {'H','Q'}:code='AF'
                if vehicle=='tracked' and code=='HW':code='W'
                return code
    return None


def propose(mesh,vehicle='ground',forward='auto',use_names=True):
    """Return per-group proposals and reasons. Never auto-sign off an unreviewed job."""
    if vehicle not in VEHICLES:
        raise ValueError('未支持的载具种类')
    n=len(mesh.names)
    size=np.maximum(mesh.hi.max(0)-mesh.lo.min(0),1e-6)
    swap=(size[1]>size[0]) if forward=='auto' else forward in ('Y','-Y')
    cross='X' if swap else 'Y'
    outer=np.maximum(size,1.e-6)
    ground=vehicle not in AIR and vehicle!='ship'
    if ground and n<=2048:
        geom,shapes=ground_shapes(mesh,swap,forward.startswith('-'))
    else:
        geom={};shapes=[]
    rows=[]
    for i,name_ in enumerate(mesh.names):
        q=geom.get(i,dict(role='?',score=.18,reason='没有可直接采用的陆战几何规则'))
        role,score,note=q['role'],q['score'],q['reason']
        ext=mesh.hi[i]-mesh.lo[i]
        wide=int(np.count_nonzero(ext/outer>.77))
        if not ground and wide:
            role='AF' if vehicle in AIR else 'SH'
            score,note=.62,'大跨度主结构候选，检查是否含附件'
        term=_term(name_,vehicle) if use_names else None
        doubts=[]
        if term:
            agrees=term==role
            if role!='?' and not agrees and score>=CUTOFF:
                doubts.append('名称与几何高分结果不一致')
            note=f'名称提示{ROLES[term][0]}，'+note
            role=term
            score=.96 if agrees else .83 if role in {'Q','T','H','AF','WI','Z','S','SU','DK'} else .73
        if n==1:
            role='AF' if vehicle in AIR else 'SH' if vehicle=='ship' else 'H'
            score=.16
            doubts.append('整车只有一组，须核对合并网格或添加局部修正')
        if wide>=2:
            doubts.append('跨越主体，检查混合表面')
        if role in PROTECTED:
            doubts.append('关键或容易混淆的材质')
        if role=='W':
            ok=bool(shapes and q['role']=='W' and q['score']>=.9 and shapes[i].d[1]<.8*shapes[i].d[0])
            if not ok or vehicle=='wheeled':
                doubts.append('未通过成排轮径、横轴、触地和轮圈检查')
                score=min(.69,score)
        if role=='R' and q['role']=='R' and q['score']>.86 and shapes and shapes[i].rim>.08 and shapes[i].sides>.09 and shapes[i].edge>.1 and shapes[i].d[1]<shapes[i].d[0]*1.1:
            doubts=[d for d in doubts if d!='关键或容易混淆的材质']
        if ground and not term and role in ('O','B','L','V','?','P','U','Q'):
            doubts.append('形状不足以区分用途')
        if score<CUTOFF:
            doubts.append('规则分低于 0.80')
        _,material,feature,_=ROLES[role]
        if role=='?':material=None
        spec=dict(material=material)
        if feature!='plain':
            spec['feature']=feature
        if feature=='roadwheel':
            spec['axis']=cross
        if feature=='leading':
            spec['axis']='Y' if swap else 'X'
            if forward.startswith('-'):
                doubts.append('建议先将前向转到 +X，避免前缘方向反转')
        if feature=='rotor':
            spec['axis']='Z' if vehicle=='helicopter' else ('Y' if swap else 'X')
        rows.append(dict(name=name_,role=role,label=ROLES[role][0],score=round(score,2),
                         rule=note,review=bool(doubts),why=doubts,spec=spec))
    return rows
