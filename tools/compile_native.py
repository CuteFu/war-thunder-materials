"""Build with a C11 compiler, e.g. python tools/compile_native.py --cc zig."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
suffix = ".dll" if os.name == "nt" else ".dylib" if sys.platform == "darwin" else ".so"


def compile_native(cc=None):
    cc = cc or os.environ.get("CC") or next((x for x in ("zig","gcc","clang","cc") if shutil.which(x)), None)
    if not cc:
        raise RuntimeError("未找到 C11 编译器。安装 Zig、GCC 或 Clang，或使用已经编译好的发行包。")
    cmd = [cc]
    if Path(cc).stem.lower() == "zig":
        cmd += ["cc"]
    out = root / "bin"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        build = Path(tmp) / ("wtm" + suffix)
        cmd += ["-std=c11", "-Wall", "-Wextra", "-O3", "-ffp-contract=off", "-shared"]
        if sys.platform != "darwin":
            cmd += ["-s"]
        if os.name != "nt":
            cmd += ["-fPIC", "-pthread"]
        cmd += ["-o", str(build)] + [str(f) for f in sorted((root / "native").glob("*.c"))]
        if os.name != "nt":
            cmd += ["-lm"] + ([] if sys.platform == "darwin" else ["-ldl"])
        subprocess.run(cmd, check=True, cwd=root)
        build.replace(out / build.name)
    print("已生成", out / build.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", help="编译器名称或完整路径")
    compile_native(parser.parse_args().cc)
