using System;
using System.Runtime.InteropServices;

namespace XtalRefine {
public sealed partial class Gpu {
 // GPU comparison backend. The existing GPU owns the current CUDA context
 // and uses the legacy default stream. One cuBLAS handle lives in this context
 // on that stream, with host scalars and the library's FP64 DSYRK algorithm.
 // In particular, native FP64 Tensor Cores on SM80 are allowed here.
#if XTR_SM75
 const string Blas12="cublas64_12.dll";
#else
 const string Blas12="libcublas.so.12";
#endif
 const int BlasUpper=1,BlasTranspose=1;
 [DllImport(Blas12,CallingConvention=CallingConvention.Cdecl)]
 static extern int cublasCreate_v2(out IntPtr handle);
 [DllImport(Blas12,CallingConvention=CallingConvention.Cdecl)]
 static extern int cublasDestroy_v2(IntPtr handle);
 [DllImport(Blas12,CallingConvention=CallingConvention.Cdecl)]
 static extern int cublasGetVersion_v2(IntPtr handle,out int version);
 [DllImport(Blas12,CallingConvention=CallingConvention.Cdecl)]
 static extern int cublasDsyrk_v2(IntPtr handle,int uplo,int trans,int n,int k,
    ref double alpha,ulong a,int lda,ref double beta,ulong c,int ldc);

 public int BlasVersion {get; private set;}
 IntPtr fp64Blas,fnFp64WeightRhs,fnFp64Mirror;
 IntPtr fnFp64Factors,fnFp64FusedRhs;
 static void CheckBlas(int status,string operation){
   if(status!=0)throw new InvalidOperationException(operation+" failed, cuBLAS status "+status);
 }
 internal void PrepareFp64(){
   if(fp64Blas!=IntPtr.Zero)return;
   Check(cuModuleGetFunction(out fnFp64WeightRhs,module,"fp64_weight_rhs"));
   Check(cuModuleGetFunction(out fnFp64Mirror,module,"fp64_mirror_lower"));
   if(NativeFp64&&allowFusion){
     Check(cuModuleGetFunction(out fnFp64Factors,module,"fp64_factors_v3"));
     Check(cuModuleGetFunction(out fnFp64FusedRhs,module,"fp64_fused_rhs_v3"));
   }
   IntPtr handle;
   CheckBlas(cublasCreate_v2(out handle),"cublasCreate_v2");
   fp64Blas=handle;
   int version;
   CheckBlas(cublasGetVersion_v2(handle,out version),"cublasGetVersion_v2");
   BlasVersion=version;
 }
 void ReleaseFp64(){
   if(fp64Blas==IntPtr.Zero)return;
   // Do not let a previous asynchronous error prevent CUDA context cleanup.
   int rc=cublasDestroy_v2(fp64Blas);
   fp64Blas=IntPtr.Zero;
   BlasVersion=0;
   if(rc!=0)Console.Error.WriteLine("WARNING: cublasDestroy_v2 returned "+rc);
 }

 // Row-major C(lower) = alpha * A A^T + beta * C(lower), A[rows,inner].
 // The same bytes viewed by cuBLAS are column-major A^T and C^T(upper).
 // The explicit strides permit panel views into the Cholesky and covariance
 // buffers. This routine enqueues only and never mirrors the other triangle.
 void Fp64Syrk(int rows,int inner,ulong a,int lda,ulong c,int ldc,double alpha,double beta){
   PrepareFp64();
   CheckBlas(cublasDsyrk_v2(fp64Blas,BlasUpper,BlasTranspose,rows,inner,
       ref alpha,a,lda,ref beta,c,ldc),"cublasDsyrk_v2");
 }

 // With no dResult, bufJacCol holds the finalized, unweighted J for
 // readback and diagnostics. Otherwise project the raw complex derivatives
 // only while writing sqrt(W) J. This leaves both source columns intact.
 void LaunchFp64NormalAndRhsWindow(int nr,int np,ulong dWeights,ulong dWeightedRes,
                                  bool isFirstWindow,bool isLastWindow,
                                  ulong dResult=0,ulong dExtG=0,int realOnly=0,
                                  double scale=0.0,int extIdx=-1,double extX=0.0){
   PrepareFp64();
   Ensure(ref bufSqrtW,8L*nr);
   Ensure(ref bufRhs,8L*np);
   Ensure(ref bufH,8L*np*np);
   // After derivatives are evaluated, the phase cache is dead. Reuse its
   // storage for sqrt(W) J, sized to this window rather than all reflections.
   phaseRows=0;
   ulong weighted=Ensure(ref bufOzakiS8,8L*np*nr);

   if(dResult!=0){
     if(!NativeFp64||!allowFusion)throw new InvalidOperationException("FP64 fusion is disabled.");
     StageWatch.Count("v3_fused");
     Ensure(ref bufJacFac4,32L*nr);
     StageWatch.G("rhs");
     ArgI(0,nr);ArgD(1,scale);ArgI(2,extIdx);ArgD(3,extX);
     ArgP(4,dExtG);ArgP(5,dResult);ArgP(6,dWeights);ArgP(7,bufJacFac4.Ptr);ArgP(8,bufSqrtW.Ptr);
     Check(cuLaunchKernel(fnFp64Factors,(uint)((nr+255)/256),1,1,256,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
     ArgI(0,nr);ArgI(1,realOnly);ArgI(2,extIdx);ArgD(3,scale);ArgD(4,extX);
     ArgP(5,dExtG);ArgP(6,bufJacCol.Ptr);ArgP(7,bufJacFiCol.Ptr);ArgP(8,bufJacFac4.Ptr);
     ArgP(9,bufSqrtW.Ptr);ArgP(10,dWeightedRes);ArgP(11,weighted);ArgP(12,bufRhs.Ptr);
     ArgI(13,isFirstWindow?0:1);
     Check(cuLaunchKernel(fnFp64FusedRhs,(uint)np,1,1,256,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
   }else{
     StageWatch.G("rhs");
     ArgI(0,nr);ArgP(1,dWeights);ArgP(2,bufSqrtW.Ptr);
     Check(cuLaunchKernel(fnPrecompSqrtW,(uint)((nr+255)/256),1,1,256,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
     ArgI(0,nr);ArgP(1,bufJacCol.Ptr);ArgP(2,bufSqrtW.Ptr);ArgP(3,dWeightedRes);
     ArgP(4,weighted);ArgP(5,bufRhs.Ptr);ArgI(6,isFirstWindow?0:1);
     Check(cuLaunchKernel(fnFp64WeightRhs,(uint)np,1,1,256,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
   }
   StageWatch.H();

   StageWatch.G("syrk");
   Fp64Syrk(np,nr,weighted,nr,bufH.Ptr,np,1.0,isFirstWindow?0.0:1.0);
   if(isLastWindow){
     // Host readback, sparse restraints and projection expect full symmetry.
     ArgI(0,np);ArgP(1,bufH.Ptr);
     uint blocks=(uint)Math.Min(1024,((long)np*np+255)/256);
     Check(cuLaunchKernel(fnFp64Mirror,blocks,1,1,256,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
   }
   StageWatch.H();
 }

 // --gpu-check: compare raw dFr/dFi -> weighted J, H, b on the device.
 // The existing analytic test starts with finalized J and skips this stage.
 void CheckFp64Fusion(){
   const int np=19;
   const double scale=0.317,extX=0.0031;
   foreach(int realOnly in new[]{0,1})foreach(int ext in new[]{-1,8}){
     var reference=new System.Collections.Generic.List<double[]>();
     foreach(bool fused in new[]{false,true}){
       int test=0;
       foreach(int nr in new[]{521,67}){
         bool first=nr==521;
         var dr=new double[nr*np];var di=new double[nr*np];
         var f=new double[3*nr];var w=new double[nr];var wr=new double[nr];var gh=new double[nr];
         for(int r=0;r<nr;r++){
           f[3*r]=((r+5)%31-14)/7.0;f[3*r+1]=realOnly!=0?0:((r+2)%17-10)/3.0;
           gh[r]=(r%11)/7.0;w[r]=r%7==0?0:1.0/(r+3);
           wr[r]=w[r]*((r+4)%19-8);
           for(int j=0;j<np;j++){
             if((r+j)%13==0)continue;
             dr[j*nr+r]=((r+3*j)%29-13)/13.0;
             di[j*nr+r]=((7*r+j)%23-9)/11.0;
           }
         }
         CopyTo(Ensure(ref bufJacCol,8L*dr.Length),dr,8L*dr.Length);
         CopyTo(Ensure(ref bufJacFiCol,8L*di.Length),di,8L*di.Length);
         CopyTo(Ensure(ref bufWeights,8L*nr),w,8L*nr);
         CopyTo(Ensure(ref bufWeightedRes,8L*nr),wr,8L*nr);
         CopyTo(Ensure(ref bufExtG,8L*nr),gh,8L*nr);
         CopyTo(Ensure(ref bufResult,24L*nr),f,24L*nr);
         if(!fused){
           ArgI(0,nr);ArgI(1,np);ArgI(2,realOnly);ArgD(3,scale);ArgI(4,ext);ArgD(5,extX);
           ArgP(6,bufExtG.Ptr);ArgP(7,bufResult.Ptr);ArgP(8,bufJacCol.Ptr);ArgP(9,bufJacFiCol.Ptr);
           Check(cuLaunchKernel(fnFinalizeJac,(uint)((nr+127)/128),(uint)((np+15)/16),1,128,1,1,0,IntPtr.Zero,paramBuf,IntPtr.Zero));
         }
         LaunchFp64NormalAndRhsWindow(nr,np,bufWeights.Ptr,bufWeightedRes.Ptr,first,!first,
           fused?bufResult.Ptr:0UL,bufExtG.Ptr,realOnly,scale,ext,extX);
         var weighted=new double[nr*np];var rhs=new double[np];
         Read(bufOzakiS8.Ptr,weighted,8L*weighted.Length);
         Read(bufRhs.Ptr,rhs,8L*np);
         var outputs=new System.Collections.Generic.List<double[]>{weighted,rhs};
         if(!first){
           var h=new double[np*np];
           Read(bufH.Ptr,h,8L*h.Length);
           outputs.Add(h);
         }
         foreach(var v in outputs){
           if(!fused){reference.Add(v);continue;}
           var expected=reference[test++];
           for(int i=0;i<v.Length;i++)
             if(v[i]!=expected[i]||double.IsInfinity(v[i]))
               throw new InvalidOperationException("V3 FP64 fusion mismatch at output "+test+", entry "+i);
         }
       }
     }
     Console.WriteLine("V3 FP64 fusion realOnly={0} ext={1} weighted J, H and b agree",realOnly,ext);
   }
 }
}
}
