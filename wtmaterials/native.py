"""Small typed bridge. Only load local libraries selected by the operator."""
import ctypes as c
import os
from pathlib import Path
import sys
import threading
import numpy as np

from . import InputError
from .geometry import digest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "bin" / ("wtm.dll" if os.name == "nt" else "wtm.dylib" if sys.platform == "darwin" else "wtm.so")
_lock = threading.RLock()
I, F, P = c.c_int, c.c_float, c.c_void_p
ABI = 104


def _ptr(arr):
    if not arr.flags.c_contiguous:
        raise InputError("内部数据需要连续数组")
    return arr.ctypes.data_as(P)


def library():
    if sys.byteorder != "little":
        raise InputError("仅支持小端架构")
    if not NATIVE.is_file():
        raise InputError("缺少烘焙核心。请运行 python tools/compile_native.py 或使用带二进制文件的发行包")
    dll = c.CDLL(str(NATIVE))
    dll.wtm_abi.argtypes = []
    if dll.wtm_abi() != ABI:
        raise InputError("本地烘焙核心版本不符，请重新编译")
    dll.wtm_begin.argtypes = [P, P, I, F, c.c_char_p]
    dll.wtm_bake.argtypes = [I, I, I, I, I, F, P, P]
    dll.wtm_end.argtypes = []
    dll.wtm_end.restype = None
    dll.wtm_shade.argtypes = [I, I, P, P, I, P, I, I, P, P]
    return dll


class Renderer:
    """Own the triangle arrays until the native scene is released."""
    def __init__(self, mesh, tags, rays=32, threads=0, radius=.68, weld=.00015, engine="auto"):
        self.mesh = mesh
        self.tags = np.ascontiguousarray(tags, dtype="<i4")
        self.rays = rays
        self.threads = threads or min(16, os.cpu_count() or 2)
        self.weld = weld
        self.radius = radius
        self.engine = engine
        self.lib = library()
        if (self.tags.shape != (len(mesh.faces), 4) or self.tags[:, 0].min() < 0 or
                self.tags[:, 0].max() >= len(mesh.names) or engine not in ("auto", "cpu", "embree") or
                not 1 <= rays <= 256 or not .001 <= radius <= 15 or not .000001 <= weld <= .01):
            raise InputError("几何、加速器或烘焙参数有误")

    def __enter__(self):
        accel = (os.environ.get("WTM_EMBREE") or None) if self.engine != "cpu" else None
        if accel:
            if not Path(accel).is_absolute() or not Path(accel).is_file():
                raise InputError("WTM_EMBREE 应指向可信的本地 Embree 4 动态库绝对路径，或取消此环境变量")
            accel = str(Path(accel).resolve()).encode("utf8")
        _lock.acquire()
        try:
            rc = self.lib.wtm_begin(_ptr(self.mesh.faces), _ptr(self.tags), len(self.tags), self.weld, accel)
            if rc < 0:
                raise InputError(f"场景构建失败，返回值 {rc}")
            self.backend = "embree" if rc == 2 else "cpu"
            if self.engine == "embree" and rc != 2:
                raise InputError("Embree 4 加速器不可用，请检查 WTM_EMBREE 路径和依赖")
            self.key = digest("bake-2", ABI, self.mesh.key, self.tags, self.rays, self.radius, self.weld, self.backend)
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *args):
        self.lib.wtm_end()
        _lock.release()

    def bake(self, index, width, height):
        data = np.zeros((height, width, 16), "<f4")
        conflict = np.zeros((height, width), "<i4")
        rc = self.lib.wtm_bake(index, width, height, self.rays, self.threads, self.radius, _ptr(data), _ptr(conflict))
        if rc == 0:
            raise InputError("此贴图页没有可烘焙的像素，请检查 UV 和分辨率")
        if rc < 0:
            raise InputError(f"烘焙失败，返回值 {rc}")
        return data

    def shade(self, data, rules, settings, gutter, *, original=None):
        height, width, depth = data.shape
        if (depth != 16 or data.dtype != np.dtype("<f4") or rules.ndim != 2 or rules.shape[1] != 32 or len(rules) < len(self.mesh.names)
                or rules.dtype != data.dtype or settings.shape != (50,) or settings.dtype != data.dtype):
            raise InputError("材质参数或烘焙缓存的形状无效")
        if original is not None and (original.shape != data.shape or original.dtype != data.dtype):
            raise InputError("局部修正与基础烘焙不匹配")
        pixels = np.empty((height, width, 16), np.uint8)
        rc = self.lib.wtm_shade(width, height, _ptr(data), _ptr(rules), len(rules), _ptr(settings),
                                self.threads, gutter, _ptr(pixels), _ptr(original) if original is not None else None)
        if rc != 0:
            raise InputError(f"表面合成失败，返回值 {rc}")
        return pixels
