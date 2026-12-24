"""Install a verified, self-contained skill tree without modifying Python or old versions."""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if os.name=="nt" and not os.environ.get("PYTHONIOENCODING"):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8",errors="replace")

ROOT=Path(__file__).resolve().parents[1]
NAME="war-thunder-materials"
CODEX_HOME=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
DEFAULT=CODEX_HOME/"skills"/NAME
LOOSE={"SKILL.md","README.md","LICENSE","NOTICE.md","requirements.txt","install.cmd","demo.cmd"}
PACKAGES={"agents","bin","catalog","docs","examples","native","references","scripts","tests","tools","wtmaterials"}
ALLOWED={".md",".txt",".html",".obj",".png",".jpg",".glb",".c",".h",".json",".csv",
         ".py",".yaml",".mjs",".cmd"}
RUNTIMES={"bin/wtm.dll","bin/wtm.so","bin/wtm.dylib"}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inventory(root):
    """Prefer the release inventory. Source checkouts can install their local build."""
    checks=root/"SHA256SUMS.txt"
    if checks.is_file():
        seen=set()
        for line in checks.read_text(encoding="utf-8").splitlines():
            expected,rel=line.split("  ",1)
            path=root/rel
            if (rel in seen or not path.resolve().is_relative_to(root) or path.is_symlink()
                    or rel!=Path(rel).as_posix() or ".." in Path(rel).parts or not path.is_file()):
                raise ValueError(f"安装包文件路径异常 · {rel}")
            if digest(path)!=expected:
                raise ValueError(f"文件校验失败 · {rel}。请重新解压未改动的版本。")
            seen.add(rel)
        return sorted(seen)
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
                  and not path.is_symlink() and path.resolve().is_relative_to(root)
                  and path.relative_to(root).parts[0] in LOOSE|PACKAGES
                  and not any(n.startswith('.') or n=='__pycache__' for n in path.relative_to(root).parts)
                  and (path.suffix.lower() in ALLOWED or path.name=="LICENSE"
                       or path.relative_to(root).as_posix() in RUNTIMES))


def install(target):
    target=Path(target).expanduser()
    if target.exists() or target.is_symlink():
        raise ValueError(f"目录已存在，未覆盖 · {target}。如需更新，请先把旧目录移至 skills 目录之外备份。")
    target=target.resolve()
    if target.is_relative_to(ROOT) or ROOT.is_relative_to(target):
        raise ValueError("请把安装位置和解压目录分开")
    files=inventory(ROOT)
    if not {"SKILL.md","scripts/wtm.py","LICENSE","agents/openai.yaml"}.issubset(files):
        raise ValueError("文件不完整，请确认下载了完整安装包")
    if not RUNTIMES.intersection(files):
        raise ValueError("源码版请先按 README 编译，或改用带烘焙核心的发行包")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".wtm-install-",dir=target.parent) as tmp:
        dest=Path(tmp)/NAME
        for rel in files:
            p=dest/rel
            p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/rel,p)
            if digest(p)!=digest(ROOT/rel):
                raise OSError(f"复制校验失败 · {rel}")
        if (ROOT/'SHA256SUMS.txt').is_file():
            shutil.copyfile(ROOT/'SHA256SUMS.txt',dest/'SHA256SUMS.txt')
        env={k:v for k,v in os.environ.items() if k.upper()!="PYTHONPATH"}
        subprocess.run([sys.executable,"-X","utf8","-B",str(dest/"scripts/wtm.py"),"doctor"],
                       check=True,cwd=dest,env=env)
        if target.exists():
            raise ValueError("目标已存在，请选择空闲位置")
        dest.rename(target)
    return target


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target",type=Path,default=DEFAULT,help="指定尚不存在的最终 Skill 文件夹")
    try:
        print("已安装",install(ap.parse_args().target)/"SKILL.md")
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:
        print(f"安装未完成 · {exc}\n请确认使用 Python 3.10+，并在解压目录运行 python -m pip install -r requirements.txt",file=sys.stderr)
        sys.exit(2)
