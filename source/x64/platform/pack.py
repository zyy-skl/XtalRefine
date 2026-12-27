#!/usr/bin/env python3
"""Package the same .NET 8 assembly for Windows x64 or Linux x64. No network access."""
import argparse
import hashlib
from pathlib import Path
import shutil
import tarfile
import gzip
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'platform'
APP = ROOT / 'linux/bin/Release/net8.0'
FILES = ('XtalRefine.dll', 'XtalRefine.deps.json', 'XtalRefine.runtimeconfig.json',
         'absorption_nist.csv', 'anomalous_dispersion.csv', 'scattering.csv', 'spacegroups.dat')

def hash_file(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()

def write_archive(dest,packed):
    files=sorted((p for p in dest.rglob('*') if p.is_file()),
                 key=lambda f:f.relative_to(dest).as_posix())
    if packed.suffix=='.zip':
        with zipfile.ZipFile(packed,'x') as out:
            for path in files:
                entry=zipfile.ZipInfo(path.relative_to(dest.parent).as_posix())
                entry.create_system=3
                entry.external_attr=0o100644<<16
                out.writestr(entry,path.read_bytes(),zipfile.ZIP_DEFLATED,5)
    else:
        with packed.open('xb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=5) as gz:
            with tarfile.open(fileobj=gz,mode='w',format=tarfile.GNU_FORMAT) as out:
                for path in files:
                    rel=path.relative_to(dest).as_posix()
                    entry=tarfile.TarInfo(dest.name+'/'+rel)
                    entry.mode=0o755 if rel in ('.dotnet/dotnet','xtr','install.sh') else 0o644
                    entry.size=path.stat().st_size
                    with path.open('rb') as f:
                        out.addfile(entry,f)

def write_package(args):
    windows = args.os == 'windows'
    host = 'dotnet.exe' if windows else 'dotnet'
    if not (args.runtime/host).is_file() or not list((args.runtime/'shared/Microsoft.NETCore.App').glob('8.*')):
        raise SystemExit('Supply the extracted matching .NET 8 x64 runtime with --runtime')
    if (args.runtime/'sdk').exists():
        raise SystemExit('Supply the standalone .NET runtime, not an SDK')
    with (args.runtime/host).open('rb') as binary:
        prefix=binary.read(64)
        if windows:
            binary.seek(int.from_bytes(prefix[60:64],'little'))
            valid=prefix[:2]==b'MZ' and binary.read(6)==b'PE\x00\x00\x64\x86'
        else:
            valid=prefix[:6]==b'\x7fELF\x02\x01' and int.from_bytes(prefix[18:20],'little')==62
        if not valid:
            raise SystemExit('Wrong .NET runtime architecture for '+args.os+' x64')
    with (args.app/'XtalRefine.dll').open('rb') as f:
        f.seek(60)
        f.seek(int.from_bytes(f.read(4),'little'))
        if f.read(6)!=b'PE\x00\x00\x64\x86':
            raise SystemExit('Expected an x64 application assembly')
    name = 'XtalRefine-portable-3.1-' +args.os+'-x64'
    args.out.mkdir(parents=True,exist_ok=True)
    target = args.out/name
    archive = args.out/(name+('.zip' if windows else '.tar.gz'))
    if target.exists() or archive.exists():
        raise SystemExit('Existing package in output directory, choose a fresh destination')
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        dest=Path(temp)/name
        (dest/'app').mkdir(parents=True)
        for f in FILES:
            shutil.copyfile(args.app/f, dest/'app'/f)
        shutil.copytree(args.runtime, dest/'.dotnet')
        shutil.copyfile(ROOT/'LICENSE.txt', dest/'LICENSE.txt')
        shutil.copytree(ROOT/'licenses',dest/'licenses')
        (dest/'examples').mkdir()
        for f in ('twin.ins','twin.hkl'):
            shutil.copyfile(ROOT/'examples'/f,dest/'examples'/f)
        if args.cuda:
            libs=('cublas64_12.dll','cublasLt64_12.dll') if windows else ('libcublas.so.12','libcublasLt.so.12')
            (dest/'cuda').mkdir()
            for f in (*libs,'License.txt'):
                shutil.copyfile(args.cuda/f,dest/'cuda'/f)
        shutil.copyfile(SCRIPT/'PACKAGE.md',dest/'README.md')
        launchers = ('xtr.cmd','Install.cmd','Setup.cmd','xtr.ps1','Install.ps1') if windows else ('xtr','install.sh')
        for filename in launchers:
            data=(SCRIPT/filename).read_bytes().replace(b'\r\n',b'\n')
            if windows:
                data=data.replace(b'\n',b'\r\n')
            (dest/filename).write_bytes(data)
            if not windows:
                (dest/filename).chmod(0o755)
        if not windows:
            (dest/'.dotnet'/host).chmod(0o755)
        files=sorted(p for p in dest.rglob('*') if p.is_file())
        if len({str(p.relative_to(dest)).casefold() for p in files})!=len(files):
            raise SystemExit('Duplicated filenames under case-insensitive comparison')
        (dest/'SHA256SUMS').write_text(''.join(hash_file(p)+'  '+p.relative_to(dest).as_posix()+'\n' for p in files),encoding='utf-8')
        packed=Path(temp)/archive.name
        # Do not publish local identities, file times or filesystem metadata.
        write_archive(dest,packed)
        dest.rename(target)
        packed.rename(archive)
    print(hash_file(archive)+'  '+archive.name)
    print('Application SHA256:',hash_file(target/'app/XtalRefine.dll'))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--os',choices=['linux','windows'],required=True)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--app',type=Path,default=APP)
    parser.add_argument('--cuda',type=Path,help='Optional authorized local cuBLAS pair and License.txt')
    parser.add_argument('--out',type=Path,required=True)
    write_package(parser.parse_args())
