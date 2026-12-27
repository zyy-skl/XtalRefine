#!/usr/bin/env python3
"""Check unpacked release trees on Linux. Runs the real GPU only with --gpu."""
import argparse
import hashlib
from pathlib import Path
import tempfile
import os
import subprocess
import shutil

def check(ok,why):
    if not ok:
        raise RuntimeError(why)

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1<<20),b''):
            h.update(chunk)
    return h.hexdigest()

def verify(root):
    count=0
    for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        sha,name=line.split('  ',1)
        check(digest(root/name)==sha,'Corrupt file: '+name)
        count+=1
    print(root.name,count,'manifest entries OK')

def run(*args,code=0,contains=None,env=None):
    cmd=[str(x) for x in args]
    p=subprocess.run(cmd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
    check(p.returncode==code and (contains is None or contains in p.stdout),repr(cmd)+'\n'+p.stdout)
    print(Path(cmd[0]).name,cmd[1],'->',p.returncode)
    if '--doctor' in cmd:
        print(p.stdout.strip())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path,help='Directory holding both extracted release trees')
    parser.add_argument('--gpu',action='store_true',help='Also run arithmetic and install checks on the currently allocated GPU')
    args=parser.parse_args()
    linux=args.out.resolve()/'XtalRefine-portable-3.1-linux-x64'
    win=args.out.resolve()/'XtalRefine-portable-3.1-windows-x64'
    for root in (linux,win):
        verify(root)
    check(digest(linux/'app/XtalRefine.dll')==digest(win/'app/XtalRefine.dll'),'Managed assemblies differ')
    check((win/'.dotnet/dotnet.exe').read_bytes()[:2]==b'MZ','Invalid Windows runtime')
    check((linux/'.dotnet/dotnet').read_bytes()[:4]==b'\x7fELF','Invalid Linux runtime')
    for f in ('Install.cmd','Setup.cmd','xtr.cmd','xtr.ps1','Install.ps1'):
        check(b'\r\n' in (win/f).read_bytes(),f+' invalid line endings')
    with tempfile.TemporaryDirectory(prefix='XTR package test ') as folder:
        d=Path(folder)
        copied=d/'portable pack'
        shutil.copytree(linux,copied)
        xtr=copied/'xtr'
        run(xtr,'--list-targets',contains='embedded CUDA: sm_')
        run(xtr,'--verify-package',contains='Verified')
        install=copied/'install.sh'
        mode=install.stat().st_mode
        install.chmod(0o644)
        run(xtr,'--verify-package',code=2,contains='Missing executable permission')
        install.chmod(mode)
        if not (copied/'cuda').exists():
            (copied/'cuda').mkdir()
            manual=copied/'cuda/libcublas.so.12'
            manual.write_text('unlisted')
            run(xtr,'--verify-package',code=2,contains='Unlisted library')
            manual.unlink()
        run(xtr,'--worker','--backend','cpu',contains='__XTR_WORKER_READY__\tCPU FP64')
        run(xtr,'--install-cublas',win/'Install.cmd',env=dict(os.environ,HOME=folder),code=2,contains='SHA-256 mismatch')
        keep=d/'existing'
        keep.mkdir()
        (keep/'user').write_text('keep')
        run(copied/'install.sh',keep,code=2,contains='Missing SHA256SUMS')
        check((keep/'user').read_text()=='keep','Existing file changed')
        hidden=dict(os.environ,CUDA_VISIBLE_DEVICES='-1')
        hidden.pop('XTR_MATH',None)
        run(xtr,'--doctor',contains='CPU FP64 arithmetic check passed',env=hidden)
        run(install,d/'cpu installation',contains='Installed.',env=hidden)
        run(install,d/'cpu installation',contains='Already installed.',env=hidden)
        run(d/'cpu installation/xtr','--device-info',contains='Selected backend: CPU FP64',env=hidden)
        if args.gpu:
            installed=d/'installed version'
            run(xtr,'--doctor',contains='GPU arithmetic check passed')
            run(copied/'install.sh',installed,contains='Installed.')
            run(copied/'install.sh',installed,contains='Already installed.')
            run(installed/'xtr','--verify-package',contains='Verified')
            run(installed/'xtr','--device-info',contains='XTR_MATH=')
        (copied/'examples/twin.ins').write_text('tamper')
        run(xtr,'--verify-package',code=2,contains='verification failed')
        run(copied/'install.sh',d/'broken',code=2,contains='verification failed')
        check(not (d/'broken').exists(),'Corrupt package was installed')
    print('Package checks passed. GPU test:',args.gpu)

if __name__=='__main__':
    main()
