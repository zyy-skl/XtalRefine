#if NET8_0_OR_GREATER || XTR_SM75
using System;
using System.Runtime.InteropServices;
#if NET8_0_OR_GREATER
using System.Text.Json;
#endif

namespace XtalRefine {
public sealed partial class Gpu {
 // These commands never open a model or call a CPU refinement implementation.
 internal static int RunStudy(string[] args,bool diagnostics=false){
   if(args[0]=="--gpu-check" && args.Length==1){
     using(var g=new Gpu()){
       Console.WriteLine(g.MathBanner);
       if(g.NativeFp64 && g.allowFusion)g.CheckFp64Fusion();
#if NET8_0_OR_GREATER
       if(diagnostics)g.PrintDeviceDiagnostics();
#endif
       // Odd sizes, both sides of the inverse/solve thresholds, multiple panels.
       foreach(int n in new[]{65,257,1025})g.CheckSystem(n);
     }
     return 0;
   }
#if XTR_SM75
   throw new ArgumentException("Use --gpu-check on sm_75. Paired Ozaki-7 requires sm_80 or later.");
#else
   int m,p,count;
   if(args[0]!="--gpu-matrix" || args.Length!=4 || !int.TryParse(args[1],out m) ||
      !int.TryParse(args[2],out p) || !int.TryParse(args[3],out count) ||
      m<1 || m>300000 || p<1 || p>8192 || (long)m*p>120000000L || count<1 || count>1000)
     throw new ArgumentException("Usage: --gpu-check or --gpu-matrix M P REPEATS (1..300000 rows, 1..8192 columns, M*P <= 120000000, 1..1000 repeats)");
   using(var g=new Gpu(true))g.PairMatrix(m,p,count);
   return 0;
#endif
 }

 void UploadStudy(int m,int n,double[] jac,double[] w,double[] wr){
   CopyTo(Ensure(ref bufJacCol,8L*m*n),jac,8L*m*n);
   CopyTo(Ensure(ref bufWeights,8L*m),w,8L*m);
   CopyTo(Ensure(ref bufWeightedRes,8L*m),wr,8L*m);
 }

 // Analytic oracle. The first M rows of sqrt(W)J are distinct nonconstant
 // Walsh columns plus a common row c^T. The last 3 have zero weight.
 // Thus H=M(I+cc^T), b=M c, and both step and inverse are known in closed form.
 void CheckSystem(int n){
   int m=1;
   while(m<=n)m*=2;
   var c=new double[n];
   double den=1;
   for(int i=0;i<n;i++){c[i]=((i%19)-9)/137.0;den+=c[i]*c[i];}
   foreach(int chunk in new[]{m+3,113}){
     for(int off=0;off<m+3;off+=chunk){
       int nr=Math.Min(chunk,m+3-off);
       var w=new double[nr];var wr=new double[nr];var jac=new double[nr*n];
       for(int r=0;r<nr;r++){
         int row=off+r;
         double root=1+(row%5);
         if(row<m){w[r]=root*root;wr[r]=root;}
         for(int i=0;i<n;i++){
           int bit=0;
           for(int v=row&(i+1);v!=0;v&=v-1)bit^=1;
           jac[i*nr+r]=((1-2*bit)+c[i])/root;
         }
       }
       UploadStudy(nr,n,jac,w,wr);
       LaunchNormalAndRhsWindow(nr,n,bufWeights.Ptr,bufWeightedRes.Ptr,off==0,off+nr==m+3,chunk<m+3);
     }
     var h=new double[n*n];var b=new double[n];
     Read(bufH.Ptr,h,8L*n*n);Read(bufRhs.Ptr,b,8L*n);
     double[] step;
     if(!Solve(h,b,n,0,out step) || !FactorOnGpu(h,n,0,true))
       throw new InvalidOperationException("GPU solve or factorization failed at P="+n);
     var cov=ComputeCovarianceFromFactoredOnGpu(n,1.0);
     double hErr=0,bErr=0,xErr=0,covErr=0;
     for(int i=0;i<n;i++){
       bErr=Math.Max(bErr,Math.Abs(b[i]/m-c[i]));
       xErr=Math.Max(xErr,Math.Abs(step[i]-c[i]/den));
       for(int j=0;j<n;j++){
         double id=i==j?1:0, prod=c[i]*c[j];
         hErr=Math.Max(hErr,Math.Abs(h[i*n+j]/m-(id+prod)));
         covErr=Math.Max(covErr,Math.Abs(cov[i*n+j]*m-(id-prod/den)));
       }
     }
     Console.WriteLine("mode={0} M={1} P={2} chunk={3} H={4:E4} b={5:E4} step={6:E4} cov={7:E4}",
        MathMode,m+3,n,chunk,hErr,bErr,xErr,covErr);
     if(!(hErr<1e-10 && bErr<1e-10 && xErr<1e-10 && covErr<1e-10))
       throw new InvalidOperationException("GPU analytic check failed at P="+n);
   }
 }

#if NET8_0_OR_GREATER
 [DllImport(Driver)] static extern int cuEventCreate(out IntPtr ev,uint flags);
 [DllImport(Driver)] static extern int cuEventDestroy_v2(IntPtr ev);
 [DllImport(Driver)] static extern int cuEventRecord(IntPtr ev,IntPtr stream);
 [DllImport(Driver)] static extern int cuEventSynchronize(IntPtr ev);
 [DllImport(Driver)] static extern int cuEventElapsedTime(out float ms,IntPtr start,IntPtr end);

 static double RelativeError(double[] baseline,double[] other){
   double err=0,norm=0;
   for(int i=0;i<baseline.Length;i++){
     double d=baseline[i]-other[i];
     err+=d*d;norm+=baseline[i]*baseline[i];
   }
   return Math.Sqrt(err/Math.Max(norm,1e-300));
 }

 // A paired microbenchmark. J, W and weighted residuals stay at the same
 // device addresses. Time from finalized J through symmetric H and b, including
 // packing/reconstruction. Exclude transfers, factorization and file output.
 void PairMatrix(int m,int n,int count){
   if(Capability<80)throw new NotSupportedException("Paired matrix timing requires Ozaki-7. Use --gpu-check on sm_"+Capability+".");
   PrepareFp64();
   var rng=new Random(409080);
   var j=new double[m*n];var w=new double[m];var wr=new double[m];
   for(int i=0;i<j.Length;i++)j[i]=rng.NextDouble()*2-1;
   for(int i=0;i<m;i++){w[i]=0.1+rng.NextDouble();wr[i]=(rng.NextDouble()*2-1)*w[i];}
   UploadStudy(m,n,j,w,wr);
   void Product(bool native){
     if(native)LaunchFp64NormalAndRhsWindow(m,n,bufWeights.Ptr,bufWeightedRes.Ptr,true,true);
     else LaunchOzakiFinalized(m,n,bufWeights.Ptr,bufWeightedRes.Ptr,true,true,false);
   }
   Product(true);Product(false);Product(false);Product(true);Synchronize();
   var h=new double[n*n];var b=new double[n];var h2=new double[n*n];var b2=new double[n];
   Read(bufH.Ptr,h,8L*n*n);Read(bufRhs.Ptr,b,8L*n);
   Product(false);
   Read(bufH.Ptr,h2,8L*n*n);Read(bufRhs.Ptr,b2,8L*n);
   double hRelative=RelativeError(h,h2),bRelative=RelativeError(b,b2);
   if(!(hRelative<1e-10 && bRelative<1e-10))
     throw new InvalidOperationException("GPU matrix mismatch H="+hRelative+" rhs="+bRelative);
   var fp64Ms=new float[count];var ozaki7Ms=new float[count];
   IntPtr start=IntPtr.Zero,stop=IntPtr.Zero;
   try{
     Check(cuEventCreate(out start,0));Check(cuEventCreate(out stop,0));
     for(int r=0;r<count;r++)for(int k=0;k<2;k++){
       bool native=((r+k)&1)==0;
       Check(cuEventRecord(start,IntPtr.Zero));
       Product(native);
       Check(cuEventRecord(stop,IntPtr.Zero));Check(cuEventSynchronize(stop));
       float ms;Check(cuEventElapsedTime(out ms,start,stop));
       if(!(ms>0))throw new InvalidOperationException("Invalid GPU time");
       (native?fp64Ms:ozaki7Ms)[r]=ms;
     }
   }finally{
     if(stop!=IntPtr.Zero)cuEventDestroy_v2(stop);
     if(start!=IntPtr.Zero)cuEventDestroy_v2(start);
   }
   Console.WriteLine(JsonSerializer.Serialize(new{device=Name,sm=Capability,cublas=BlasVersion,rows=m,parameters=n,hRelative,bRelative,fp64Ms,ozaki7Ms}));
 }
#endif
}
}
#endif
