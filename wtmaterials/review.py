"""A local, static, pickable part sheet. No 3D payload or network calls."""
import base64
import colorsys
from io import BytesIO
import json
import numpy as np
from PIL import Image

from . import InputError
from .native import library, _ptr, ROOT, P, I
from .catalog import Library, read_json, FEATURES
from .project import ROUTES


def review_sheet(mesh, work, proposals=None):
    if len(mesh.names)>65535:
        raise InputError("交互分件图最多显示 65535 个分组，请先合并重复分组")
    dll=library()
    dll.wtm_review.argtypes=[P,P,I,I,I,P,P]
    views=[]
    palette=[[0,0,0]]
    for i in range(len(mesh.names)):
        rgb=colorsys.hsv_to_rgb((.47+i*.61803398875)%1,.47+.2*((i*7)%5)/4,.83+.17*((i*11)%3)/2)
        palette.append([round(255*c) for c in rgb])
    lut=np.array(palette,dtype=np.float32)
    sheet=Image.new("RGB",(1920,1080),(24,31,35))
    for ix,(label,look) in enumerate([("斜前",[1,1.48,.65]),("斜后",[-1,-1.48,.65]),
                                     ("侧面",[0,1,.08]),("俯视",[0,0,1])]):
        eye=np.array(look,np.float32)
        raster=np.zeros((540,960,3),np.uint8)
        rc=dll.wtm_review(_ptr(mesh.faces),_ptr(mesh.parts),len(mesh.faces),960,540,_ptr(eye),_ptr(raster))
        if rc:
            raise InputError("分件视图生成失败")
        buf=BytesIO()
        Image.fromarray(raster).save(buf,format="PNG",compress_level=5)
        views.append([label,base64.b64encode(buf.getvalue()).decode("ascii")])
        ids=raster[...,0].astype(np.int32)+raster[...,1].astype(np.int32)*256
        img=np.rint(lut[ids]*raster[...,2:]/255).astype(np.uint8)
        img[ids==0]=[24,31,35]
        sheet.paste(Image.fromarray(img),(960*(ix%2),540*(ix//2)))
    sheet.save(work/"parts.png")
    lib=Library()
    options={kind:[[key,entry["label"]] for key,entry in table.items()] for kind,table in lib.entries.items()}
    job=read_json(work/"job.json")
    record=dict(job=job,proposals=proposals,geometry=mesh.report(),palette=palette,views=views,library=options,
                features=FEATURES,route=ROUTES[job["decision"]["route"]])
    html=(ROOT/"tools/review.html").read_text(encoding="utf-8")
    payload=json.dumps(record,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    (work/"review.html").write_text(html.replace("__PAYLOAD__",payload),encoding="utf-8")

    report=mesh.report()
    pending=set(job['decision'].get('todo',[]))
    sheets=make_sheets(mesh,work,pending,dll,views) if pending else []
    legend=["# 部件核对清单","",f"当前渠道为 **{ROUTES[job['decision']['route']]}**。共 {len(mesh.names)} 组，{len(pending)} 组待复核。规则分只用于排序，未自动调用外部模型。",
            "", "　".join(f"[待审图 {i+1}]({p})" for i,p in enumerate(sheets)),
            "", "[逐组建议及依据](proposals.json)　·　[反馈模板](feedback-template.json)",
            "", "## 复核方法", "",
            "1. 查看 [分件图](parts.png)、[可点选的四视图](review.html) 和 [几何报告](geometry.json)。图中颜色是分组编号，同色区域可能包含多种用途。",
            "2. 先核对实际尺寸和向上轴。遇到不认识的装置，保留待定并列出疑问，尤其注意玻璃、橡胶、帆布、附件及活动部件。",
            "3. 在 [任务副本](job.json) 的 parts 中逐项填写 material。结合位置、相邻结构和多个视角判断，不能只凭编号或名称。一个合并网格内的局部例外可用 regions 和法向筛选。",
            "4. 共用 UV 先判断两侧是否真的需要不同材质。优先级只会保留某一面。需要同时保留时应拆页或修改 UV。",
            "5. 用交互页复核或填写反馈模板。保留几何指纹。在 accept 中写已查验的编号，parts 中只写需要改的分组，by 和 note 写明复核者与依据。用 apply 另存。未完成会保留待审状态。",
            "", "## 编号与形状", "", "编号与图中一致。上排展示分件，下排橙色为可见部分，黄圈标出包围盒中心。", "",
            "| 编号 | 色值 | 分组 | 三角面 | 外包尺寸（毫米） | 初判 | 处理 |","| --- | --- | --- | ---: | --- | --- | --- |"]
    for i,row in enumerate(report["parts"]):
        size=" × ".join(str(round((b-a)*1000,2)) for a,b in zip(*row["bounds_m"]))
        color="#%02X%02X%02X"%tuple(palette[i+1])
        name=row["name"].replace("|","｜").replace("\n"," ").replace("<","＜").replace(">","＞").replace(chr(96),"′")
        pred=proposals['groups'][i]['label'] if proposals else '—'
        tag='核对' if row['name'] in pending else '已分配'
        legend.append(f"| {i+1:03d} | {color} | {name} | {row['triangles']} | {size} | {pred} | {tag} |")
    legend+=["","## 材质选项","","| 编号 | 材质 | 建议用途 |","| --- | --- | --- |"]
    for k,m in lib.entries["materials"].items():
        legend.append(f"| {k} | {m['label']} | {m['note']} |")
    legend+=["","## 可选特征","","、".join(FEATURES),
             "", "没有把握时使用 plain 或暂时留待复核。roadwheel 只用在轮芯和胶圈共用几何的车轮上。"]
    (work/"review.md").write_text("\n".join(legend)+"\n",encoding="utf-8")


def make_sheets(mesh, work, pending, dll, views):
    """Numbered detail and two position views, including occluded groups."""
    from PIL import ImageDraw,ImageFont
    # Four views + tabular diagnostics remain usable on a highly fragmented import.
    if len(pending)>1000:
        return []
    bases=[]
    for _,png in [views[2],views[3]]:
        a=np.asarray(Image.open(BytesIO(base64.b64decode(png))))
        ids=a[:,:,0].astype('i4')+256*a[:,:,1].astype('i4')
        mono=np.where(ids>0,a[:,:,2]*.74,29).astype('u1')
        bases.append((np.stack([mono]*3,axis=-1),ids))
    order=np.argsort(mesh.parts,kind='stable')
    offsets=np.r_[0,np.cumsum(np.bincount(mesh.parts))]
    focus=[idx for idx,name in enumerate(mesh.names) if name in pending]
    output=[]
    font=ImageFont.load_default(size=15) if hasattr(ImageFont,"load_default_imagefont") else ImageFont.load_default()
    for start in range(0,len(focus),16):
        tiles=focus[start:start+16]
        sheet=Image.new('RGB',(4*380,((len(tiles)+3)//4)*258),(23,30,33))
        draw=ImageDraw.Draw(sheet)
        for j,i in enumerate(tiles):
            x,y=380*(j%4),258*(j//4)
            f=mesh.faces[order[offsets[i]:offsets[i+1]]].copy(order='C')
            d=mesh.hi[i]-mesh.lo[i]; pos=.5*(mesh.hi[i]+mesh.lo[i])
            parts=np.zeros(len(f),np.int32)
            draw.text((x+6,y+2),'#%03d   %s mm'%(i+1,' x '.join(str(round(float(v)*1000)) for v in d)),fill=(161,235,206),font=font)
            draw.text((x+6,y+21),'XYZ %+.2f %+.2f %+.2f m'%tuple(pos),fill=(201,213,220),font=font)
            for k,vec in enumerate(([1,1.32,.68],[-1.4,-.64,.9])):
                pix=np.zeros((114,184,3),'u1');eye=np.asarray(vec,'f4')
                if dll.wtm_review(_ptr(f),_ptr(parts),len(f),184,114,_ptr(eye),_ptr(pix)):
                    raise InputError('分件特写生成失败')
                shape=np.repeat(pix[:,:,2:3],3,axis=2)
                shape[pix[:,:,0]==0]=[28,37,40]
                sheet.paste(Image.fromarray(shape),(x+4+186*k,y+41))
                base,ids=bases[k][:2]
                locate=base.copy()
                locate[ids==i+1]=[255,160,37]
                img=Image.fromarray(locate).resize((184,100))
                # Mark the centre even if a component is inside the shell.
                z=np.array([0,1,.08] if not k else [0,0,1],float)
                z/=np.linalg.norm(z)
                right=np.cross([0,0,1] if not k else [0,1,0],z)
                right/=np.linalg.norm(right); up=np.cross(z,right)
                if j==0 and start==0:
                    points=mesh.faces[:,:,:3].reshape(-1,3)
                    b=points@np.stack((right,up),axis=1)
                    low=b.min(0); high=b.max(0)
                    factor=.917*min(960/max(high[0]-low[0],1e-7),540/max(high[1]-low[1],1e-7))
                    bases[k]=bases[k]+((low+high)*.5,factor)
                center,scale=bases[k][2:]
                a,b=(np.array([pos@right,pos@up])-center)*scale
                tx=(.5+a/960)*184;ty=(.5-b/540)*100
                ImageDraw.Draw(img).ellipse((tx-4,ty-4,tx+4,ty+4),outline=(255,203,78),width=1)
                sheet.paste(img,(x+4+186*k,y+156))
        output.append(f'check-{1+start//16:02d}.png')
        sheet.save(work/output[-1],compress_level=4)
    return output
