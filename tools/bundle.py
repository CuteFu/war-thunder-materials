"""Create the Windows release from tracked source files and a freshly built native core."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import zipfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from wtmaterials import __version__
from wtmaterials.native import NATIVE,library

prefix='war-thunder-materials/'


def git(*args):
    return subprocess.check_output(['git',*args],cwd=root)


def make(folder):
    if sys.platform!="win32" or sys.maxsize<2**32:
        raise ValueError("请在 Windows x64 构建发布包")
    library()
    if git('status','--porcelain','--untracked-files=no'):
        raise ValueError('请先提交当前修改，确认软件包对应已提交的版本')
    files=sorted(x.decode() for x in git('ls-files','-z').split(b'\0') if x and not x.startswith(b'.'))
    if not {'SKILL.md','LICENSE','NOTICE.md','tools/compile_native.py','examples/surveyor/surveyor.glb'}.issubset(files):
        raise ValueError('源码或示例不完整')
    folder.mkdir(parents=True,exist_ok=True)
    dst=folder/f'WT-Materials-{__version__}-win64.zip'
    digest=[]
    with zipfile.ZipFile(dst,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        def write(name,data):
            item=zipfile.ZipInfo(prefix+name,date_time=(2025,1,1,0,0,0))
            item.external_attr=0o100644<<16
            item.create_system=3
            z.writestr(item,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
        for name in files+['bin/wtm.dll']:
            path=root/name
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError(name)
            data=path.read_bytes()
            if name.endswith('.cmd'):data=data.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            digest.append(hashlib.sha256(data).hexdigest()+'  '+name)
            write(name,data)
        write('SHA256SUMS.txt',('\n'.join(digest)+'\n').encode())
    with zipfile.ZipFile(dst) as z:
        if z.testzip() is not None:raise OSError('ZIP 回读失败')
    result=hashlib.sha256(dst.read_bytes()).hexdigest()+'  '+dst.name
    with (folder/'SHA256SUMS.txt').open('x',encoding='ascii',newline='\n') as f:f.write(result+'\n')
    print(result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-o','--output',type=Path,required=True)
    make(parser.parse_args().output.resolve())
