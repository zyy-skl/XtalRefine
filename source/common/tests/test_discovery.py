"""Simulate Linux CUDA discovery errors in isolated child processes. Requires cc."""
from pathlib import Path
import argparse, os, subprocess, tempfile

# This stand-in implements discovery only. Any attempt to create a context
# deliberately returns a failure to verify the post-selection boundary.
stub = r'''
#include <stdlib.h>
#include <stdio.h>
static int mode(void){ return atoi(getenv("XTR_TEST_CUDA_RESULT")); }
int cuInit(unsigned f){ return mode() < 0 ? 0 : mode(); }
int cuDeviceGetCount(int *n){ *n = mode() < -1; return mode()==-4 ? 100 : 0; }
int cuDeviceGet(int *device,int ordinal){ *device = 0; return 0; }
int cuDeviceComputeCapability(int *major,int *minor,int device){
    *major=mode()==-2 ? 5 : 7; *minor=mode()==-2 ? 2 : 5; return 0;
}
int cuDeviceGetName(char *p, int n, int device){ snprintf(p,n,"Test device"); return 0; }
int cuCtxCreate_v2(void **ctx,unsigned flags,int device){ *ctx=NULL; return 2; }
int cuGetErrorString(int status,const char **message){ *message="simulated error"; return 0; }
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    app=parser.parse_args().package.resolve()/'xtr'
    with tempfile.TemporaryDirectory(prefix='XTR discovery ') as name:
        d=Path(name)
        subprocess.run(['cc','-shared','-fPIC','-x','c','-','-o',str(d/'libcuda.so.1')],input=stub,text=True,check=True)
        env=dict(os.environ,LD_LIBRARY_PATH=name,DOTNET_PROCESSOR_COUNT='2')
        for k in ('XTR_MATH','XTR_V3_FUSION','XTR_UNFUSED'):
            env.pop(k,None)
        def run(status,cmd,rc,expect,**kw):
            case=dict(env,XTR_TEST_CUDA_RESULT=str(status),**kw)
            p=subprocess.run([str(app),cmd],env=case,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                             text=True,timeout=30,cwd=d)
            if p.returncode!=rc or expect not in p.stdout or ('Falling back to CPU' in p.stdout)!=(rc==0):
                raise RuntimeError(f'{cmd} simulated status {status}, rc {p.returncode}: {p.stdout}')
        for status in (34,100,803,804,-1,-2,-4):
            run(status,'--doctor',0,'CPU FP64 arithmetic check passed')
            run(status,'--device-info',0,'Selected backend: CPU FP64')
            run(status,'--gpu-check',2,'ERROR:')
        for status in (2,999,-3):
            run(status,'--doctor',2,'simulated error')
        run(100,'--doctor',2,'CUDA 100',XTR_MATH='fp64')
        run(100,'--device-info',2,'XTR_MATH must be',XTR_MATH='invalid')
        run(100,'--device-info',2,'XTR_V3_FUSION expects',XTR_V3_FUSION='invalid')
    print('PASS 27 simulated discovery, strict-mode and error-boundary checks.')

if __name__=='__main__':
    main()
