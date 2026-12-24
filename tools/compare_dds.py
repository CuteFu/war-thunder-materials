"""Compare actual DDS pairs by BLK binding, independently of the output file names."""
import argparse
from pathlib import Path
import hashlib
import json
import re
import sys
import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wtmaterials.dds import inspect_dds
from wtmaterials.catalog import save_json


def resolve(dir):
    cfg,=dir.glob("*.blk")
    matches=re.findall(r'from:t="([^"]+)"\s+to:t="([^"]+)"',cfg.read_text(encoding="utf-8"))
    table={}
    for src,dst in matches:
        fn=(dir/dst).resolve()
        if fn.parent!=dir.resolve() or fn.suffix.lower()!=".dds" or src in table:
            raise ValueError(src)
        table[src]=fn
    if not table:
        raise ValueError("未找到可比较的材质槽")
    return table


def compare(old,new):
    before,after=resolve(old),resolve(new)
    if set(before)!=set(after):
        raise ValueError(f"绑定不一致 · {set(before)^set(after)}")
    rows=[]
    for key,old_file in sorted(before.items()):
        new_file=after[key]
        x,y=old_file.read_bytes(),new_file.read_bytes()
        a,b=inspect_dds(x),inspect_dds(y)
        if a!=b:
            raise ValueError(f"贴图尺寸或层数不一致 · {key} · {a} {b}")
        with Image.open(old_file) as first,Image.open(new_file) as second:
            source=np.asarray(first.convert("RGBA"),np.int16)
            dest=np.asarray(second.convert("RGBA"),np.int16)
        delta=np.abs(source-dest)
        rows.append(dict(binding=key,source=old_file.name,result=new_file.name,size=list(a[:2]),levels=a[2],
                         encoding="BC3",byte_equal=x==y,
                         sha256_before=hashlib.sha256(x).hexdigest(),sha256_after=hashlib.sha256(y).hexdigest(),
                         mae_rgba=delta.mean((0,1)).round(5).tolist(),
                         changed_px=int(np.any(delta,axis=2).sum())))
    return dict(comparison="V1 vs general engine · mip 0 absolute difference in byte space",
                matching_layout=len(rows),byte_equal=sum(row["byte_equal"] for row in rows),files=rows)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("old","new","report"):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    result=compare(args.old,args.new)
    save_json(args.report,result)
    print("相同布局",result["matching_layout"],"字节相同",result["byte_equal"])
