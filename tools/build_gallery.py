"""Rebuild the offline index after adding or editing JSON presets. No network access."""
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from wtmaterials.catalog import Library,read_json


def build_gallery():
    lib=Library()
    source=ROOT/"docs"
    cards=[]
    for kind in ("paints","environments","conditions","materials"):
        for path in sorted((lib.root/kind).rglob("*.json")):
            record=lib.get(kind,read_json(path)["id"])
            code=record["id"]
            picture=source/"samples"/(code+".jpg")
            cards.append(dict(kind=kind,file="../"+path.relative_to(ROOT).as_posix(),
                              photo="samples/"+picture.name if picture.is_file() else None,**record))
    info=dict(cards=cards,sources=lib.sources,example=read_json(ROOT/"examples/surveyor/glb.json"))
    payload=json.dumps(info,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    html=(ROOT/"tools/catalog.html").read_text(encoding="utf-8")
    (source/"index.html").write_text(html.replace("__LIBRARY__",payload),encoding="utf-8")
    print(f"目录包含 {len(cards)} 个预设，{sum(bool(c['photo']) for c in cards)} 张渲染小样")


if __name__=="__main__":
    build_gallery()
