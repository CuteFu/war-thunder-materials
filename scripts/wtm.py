"""Launch the skill's CLI from any working directory, including Windows workers."""
import sys
import os
from pathlib import Path

if os.name=="nt" and not os.environ.get("PYTHONIOENCODING"):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8",errors="replace")

if sys.version_info < (3,10):
    sys.exit("WT Materials 需要 Python 3.10 或更高版本。")

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
try:
    from wtmaterials.__main__ import entry
except ModuleNotFoundError as exc:
    if exc.name in {"PIL","numpy"}:
        sys.exit(f'缺少 Python 依赖。请运行 "{sys.executable}" -m pip install -r "{root / "requirements.txt"}"')
    raise

if __name__=="__main__":
    entry()
