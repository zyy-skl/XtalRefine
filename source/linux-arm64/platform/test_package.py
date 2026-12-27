#!/usr/bin/env python3
"""Exercise a Linux ARM64 release natively or via QEMU user mode for offline tests."""
from pathlib import Path
import argparse, os, platform as host, subprocess, tempfile, shutil, hashlib

def require(test, why):
    if not test: raise RuntimeError(why)
def run(*items, code=0, contains=''):
    p=subprocess.run([*prefix,*map(str,items)],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                     env=env,stdin=subprocess.DEVNULL,timeout=90)
    print(items[0],p.returncode,p.stdout.strip()[:340],flush=True)
    require(p.returncode==code and contains in p.stdout, p.stdout)
def elf(path):
    header = path.open('rb').read(20)
    return header[:6]==b'\x7fELF\x02\x01' and int.from_bytes(header[18:20],'little')==183
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('package',type=Path)
p.add_argument('--qemu',type=Path)
p.add_argument('--sysroot',type=Path)
p.add_argument('--gpu',action='store_true')
args=p.parse_args()
root=args.package.resolve()
require(elf(root/'.dotnet/dotnet'),'Wrong runtime architecture')
require((args.qemu is None)==(args.sysroot is None),'Specify both --qemu and --sysroot')
require(not (args.qemu and args.gpu),'Use native ARM64 for GPU tests')
with tempfile.TemporaryDirectory(prefix='XTR ARM64 ') as t:
    temp=Path(t)
    copy=temp/'portable';shutil.copytree(root,copy)
    app=copy/'app/XtalRefine.dll'
    env=dict(os.environ,DOTNET_ROOT=str(copy/'.dotnet'),HOME=str(temp),DOTNET_CLI_TELEMETRY_OPTOUT='1')
    if args.qemu:
        env.update(DOTNET_PROCESSOR_COUNT='2',DOTNET_GCHeapHardLimit='0x20000000')
        prefix=[str(args.qemu),'-L',str(args.sysroot),str(copy/'.dotnet/dotnet'),str(app)]
    else:
        require(host.machine()=='aarch64','Use --qemu and --sysroot when cross-testing')
        prefix=[str(copy/'xtr')]
    run('--version',contains='portable.3.1.arm64')
    run('--list-targets',contains='Linux ARM64 portable | embedded CUDA: sm_60, sm_61, sm_70, sm_75, sm_80, sm_86, sm_87, sm_89, sm_90, sm_100, sm_103, sm_120, sm_121')
    run('--verify-package',contains='Verified')
    run('--worker','--backend','cpu',contains='__XTR_WORKER_READY__\tCPU FP64')
    run('--install-cublas',copy/'LICENSE.txt',code=2,contains='SHA-256 mismatch')
    install=temp/'new installation'
    if args.gpu:
        run('--doctor',contains='GPU arithmetic check passed')
        run('--install',install,contains='Installed.')
        run('--install',install,contains='Already installed.')
    elif args.qemu:
        env['CUDA_VISIBLE_DEVICES']='-1'
        env.pop('XTR_MATH',None)
        run('--doctor',contains='CPU FP64 arithmetic check passed')
        run('--install',install,contains='Installed.')
        run('--install',install,contains='Already installed.')
        run('--gpu-check',code=2)
        for backend in ('auto','cpu'):
            run(copy/'examples/twin.ins','--backend',backend,'--cycles','2','--no-map','--output',temp/backend,contains='[CPU FP64]')
        for suffix in ('.cycles.csv','.parameters.csv','.res'):
            require((temp/('auto'+suffix)).read_bytes()==(temp/('cpu'+suffix)).read_bytes(),'CPU replay mismatch')
    (copy/'examples/twin.ins').write_text('tamper')
    run('--verify-package',code=2,contains='verification failed')
    print('PASS ARM64 package checks. GPU executed:',args.gpu)
