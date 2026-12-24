"""Double-click or drop a directory, manifest, GLB or OBJ onto demo.cmd."""
import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def demo():
    from wtmaterials.batch import run
    if len(sys.argv)>2:
        raise ValueError("一次拖入一份清单、一辆车或一个模型目录")
    source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/"examples/surveyor/glb.json"
    code=hashlib.sha256(str(source).encode()).hexdigest()[:12]
    target=ROOT/'output'/('queue-'+code)
    print("输入",source)
    result=run(source,target,cache=ROOT/'output/cache',progress=lambda row:print(
        row['row'],row['id'],row['status'],flush=True))
    print("汇总",result['counts'],"·",target/'index.html')
    for r in result['rows']:
        if r['status']=='review':
            print("先复核",target/r['review'])
            print("将导出的 reviewed.json 放在该复核页旁，再次拖入原模型或清单。")
        if r['status']=='error':
            print("异常",r['id'],r['message'])
    for r in result['rows'][:1]:
        if r.get('folder'):
            print("预览",target/r['folder']/'preview.jpg')
            print("贴图",target/r['folder']/'pbr')
    if result['counts'].get('error'):
        return 2
    return 3 if result['counts'].get('review') else 0


if __name__=="__main__":
    try:
        sys.exit(demo())
    except ModuleNotFoundError as err:
        print("Python 环境缺少",err.name,"，可先运行 python -m pip install -r requirements.txt",file=sys.stderr)
        sys.exit(2)
    except (OSError,KeyError,ValueError,TypeError,RuntimeError) as exc:
        print("未完成 ·",exc,file=sys.stderr)
        sys.exit(2)
