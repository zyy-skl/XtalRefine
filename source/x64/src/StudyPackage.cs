#if NET8_0_OR_GREATER
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net.Http;
using System.Security.Cryptography;
using System.Runtime.InteropServices;

namespace XtalRefine {
public sealed partial class Gpu {
 [DllImport(Driver)] static extern int cuDriverGetVersion(out int version);
 [DllImport(Driver)] static extern int cuCtxGetDevice(out int device);
 [DllImport(Driver)] static extern int cuMemGetInfo_v2(out UIntPtr available,out UIntPtr total);
 internal void PrintDeviceDiagnostics(){
  Check(cuDriverGetVersion(out int api));
  Check(cuCtxGetDevice(out int device));
  Check(cuMemGetInfo_v2(out UIntPtr available,out UIntPtr total));
  Console.WriteLine("CUDA driver API {0}.{1}, visible ordinal {2}, {3} SMs, {4}/{5} MiB free/total",
   api/1000,(api%1000)/10,device,smCount,available.ToUInt64()>>20,total.ToUInt64()>>20);
 }
}
internal static class StudyPackage {
 const string CublasVersion="12.8.4.1";
 static bool Windows=>OperatingSystem.IsWindows();
 static string UserRoot {
  get{
   string home=Environment.GetFolderPath(Windows?Environment.SpecialFolder.LocalApplicationData:Environment.SpecialFolder.UserProfile);
   if(string.IsNullOrWhiteSpace(home)||!Path.IsPathFullyQualified(home))throw new IOException("Cannot locate the current user's home directory.");
   return Windows?Path.Combine(home,"XtalRefine","GPU-V3"):Path.Combine(home,".local","opt","xtalrefine-gpu-v3");
  }
 }
 internal static string UserBlas=>Path.Combine(UserRoot,"cublas-"+CublasVersion);
 static string Launcher=>Windows?"xtr.cmd":"xtr";
 static string PackageRoot=>Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,".."));
 internal static bool Handles(string command){
  return command=="--doctor"||command=="--install"||command=="--install-cublas"||command=="--verify-package";
 }
 internal static int Execute(string[] args){
  if(args.Length>2||args.Length>1&&(args[0]=="--doctor"||args[0]=="--verify-package"))
   throw new ArgumentException("Usage: --doctor | --verify-package | --install [NEW_DIRECTORY] | --install-cublas [LOCAL_WHEEL]");
  string arg=args.Length==2?args[1]:null;
  if(arg!=null&&(string.IsNullOrWhiteSpace(arg)||arg.StartsWith("--",StringComparison.Ordinal)))
   throw new ArgumentException("Expected a file or directory path.");
  switch(args[0]){
   case "--doctor":return CheckDevice();
   case "--verify-package":Verify(PackageRoot);return 0;
   case "--install-cublas":InstallBlas(arg);return 0;
   default:return Install(arg);
  }
 }
 static int CheckDevice(){
  Console.WriteLine("XtalRefine "+Program.Version+" | "+System.Runtime.InteropServices.RuntimeInformation.OSDescription);
  Console.WriteLine("Embedded CUDA targets: "+Gpu.EmbeddedTargets);
  Console.WriteLine("CUDA_VISIBLE_DEVICES="+(Environment.GetEnvironmentVariable("CUDA_VISIBLE_DEVICES")??"<inherited default>"));
  try{
   int code=Gpu.RunStudy(new[]{"--gpu-check"},true);
   if(LinuxCuda.BlasSource!=null)Console.WriteLine("cuBLAS: "+LinuxCuda.BlasSource);
   else Console.WriteLine("This selected mode is self-contained. For native FP64 verify again with XTR_MATH=fp64.");
   if(code==0)Console.WriteLine("GPU arithmetic check passed for the mode above.");
   return code;
  }catch(Gpu.UnavailableException missing) when(Program.AllowCpuFallback){
   Program.ReportCpuFallback(missing);
   // Use the production CPU solver on a small positive-definite system.
   if(!Calculation.Solve(new double[]{4,1,1,3},new double[]{6,7},2,0,out double[] x)
      || !(Math.Abs(x[0]-1)<1e-12 && Math.Abs(x[1]-2)<1e-12))
    throw new InvalidOperationException("CPU FP64 arithmetic check failed.");
   Console.WriteLine("CPU FP64 arithmetic check passed. GPU computation was not tested.");
   return 0;
  }catch(Exception e){
   throw new InvalidOperationException(e.Message+" Check the visible CUDA devices and NVIDIA driver. Use --list-targets for the supported SMs. SM 60/61/70/75 require XTR_MATH=fp64 or an unset XTR_MATH.",e);
  }
 }
 static string Hash(string path){
  using var f=File.OpenRead(path);
  return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant();
 }
 static IEnumerable<string> Verify(string root,string expectedId=null){
  string manifest=Path.Combine(root,"SHA256SUMS");
  if(!File.Exists(manifest))throw new FileNotFoundException("Missing SHA256SUMS. Unpack a complete GPU package.");
  if(expectedId!=null&&Hash(manifest)!=expectedId)throw new IOException("Different package already exists at "+root+". Choose a new directory.");
  var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
  foreach(string line in File.ReadLines(manifest)){
   if(line.Length<67||line.Substring(64,2)!="  ")throw new InvalidDataException("Malformed SHA256SUMS");
   string rel=line.Substring(66);
   if(rel.IndexOfAny(new[]{'\\',':','\0'})>=0||rel.Split('/').Any(s=>s.Length==0||s=="."||s=="..")||
      !names.Add(rel)||rel.Equals("SHA256SUMS",StringComparison.OrdinalIgnoreCase))
    throw new InvalidDataException("Unsafe or duplicate package path: "+rel);
   string file=Path.Combine(root,rel);
   if(!File.Exists(file)||Hash(file)!=line.Substring(0,64))
    throw new InvalidDataException("Package verification failed: "+rel+". Extract a fresh copy.");
  }
  foreach(string item in new[]{Launcher,"app/XtalRefine.dll","app/XtalRefine.runtimeconfig.json",
      "app/XtalRefine.deps.json","app/scattering.csv","app/anomalous_dispersion.csv","app/absorption_nist.csv",
      "app/spacegroups.dat",Windows?".dotnet/dotnet.exe":".dotnet/dotnet"})
   if(!names.Contains(item))throw new InvalidDataException("Incomplete package, missing "+item);
  // A manually added library may make a portable source pass diagnostics,
  // but it would be lost when copying only the manifest into the install.
  foreach(string library in new[]{LinuxCuda.BlasName,LinuxCuda.LtName}){
   string rel="cuda/"+library;
   if(File.Exists(Path.Combine(root,rel))&&!names.Contains(rel))
    throw new InvalidDataException("Unlisted library "+rel+". Move manual libraries outside the package and configure XTR_CUDA_BIN.");
  }
  if(!OperatingSystem.IsWindows()){
   foreach(string item in new[]{"xtr","install.sh",".dotnet/dotnet"})
    if((File.GetUnixFileMode(Path.Combine(root,item))&UnixFileMode.UserExecute)==0)
     throw new IOException("Missing executable permission on "+item+". Re-extract the original tar.gz using tar -xzf.");
  }
  Console.WriteLine("Verified "+names.Count+" package files in "+root);
  return names;
 }
 static int Install(string destination){
  string source=PackageRoot;
  var files=Verify(source);
  string id=Hash(Path.Combine(source,"SHA256SUMS"));
  string dest=Path.TrimEndingDirectorySeparator(Path.GetFullPath(destination??Path.Combine(UserRoot,id.Substring(0,16))));
  bool exists=Directory.Exists(dest);
  if(exists)Verify(dest,id);
  if(File.Exists(dest))throw new IOException("Install destination is an existing file: "+dest);
  int code=CheckDevice();
  if(code!=0)return code;
  if(!exists){
   string parent=Path.GetDirectoryName(dest)??throw new IOException("Choose a new directory.");
   Directory.CreateDirectory(parent);
   string stage=Path.Combine(parent,".xtr-install-"+Guid.NewGuid().ToString("N"));
   Directory.CreateDirectory(stage);
   try{
    foreach(string rel in files.Append("SHA256SUMS")){
     string from=Path.Combine(source,rel),to=Path.Combine(stage,rel);
     Directory.CreateDirectory(Path.GetDirectoryName(to));
     File.Copy(from,to);
     if(!OperatingSystem.IsWindows())File.SetUnixFileMode(to,File.GetUnixFileMode(from));
    }
    Verify(stage,id);
    Directory.Move(stage,dest);
   }finally{if(Directory.Exists(stage))Directory.Delete(stage,true);}
  }
  Console.WriteLine((exists?"Already installed. ":"Installed. ")+"Launcher: "+Path.Combine(dest,Launcher));
  Console.WriteLine("Use an explicit --output in a writable work directory. No global PATH changes.");
  return 0;
 }
 static void InstallBlas(string localWheel){
  // The download is opt-in. The hashes and exact wheel paths are pinned to
  // https://pypi.org/pypi/nvidia-cublas-cu12/12.8.4.1/json
  string url="https://files.pythonhosted.org/packages/"+(Windows?
   "70/61/7d7b3c70186fb651d0fbd35b01dbfc8e755f69fd58f817f3d0f642df20c3/nvidia_cublas_cu12-12.8.4.1-py3-none-win_amd64.whl":
   "dc/61/e24b560ab2e2eaeb3c839129175fb330dfcfc29e5203196e5541a4c44682/nvidia_cublas_cu12-12.8.4.1-py3-none-manylinux_2_27_x86_64.whl");
  string sha=Windows?"47e9b82132fa8d2b4944e708049229601448aaad7e6f296f630f2d1a32de35af":"8ac4e771d5a348c551b2a426eda6193c19aa630236b418086020df5ba9667142";
  long size=Windows?567544208:594346921;
  string dest=UserBlas;
  string[] names={LinuxCuda.LtName,LinuxCuda.BlasName,"License.txt"};
  if(Directory.Exists(dest)){
   if(!names.All(n=>File.Exists(Path.Combine(dest,n))))throw new IOException("Incomplete dependency directory. Move it aside: "+dest);
   Console.WriteLine("cuBLAS directory already exists. Verify with XTR_MATH=fp64 and --doctor: "+dest);
   return;
  }
  Directory.CreateDirectory(UserRoot);
  string stage=Path.Combine(UserRoot,".xtr-cublas-"+Guid.NewGuid().ToString("N"));
  Directory.CreateDirectory(stage);
  try{
   string file=localWheel??Path.Combine(stage,"runtime.whl");
   if(localWheel==null){
    Console.WriteLine("Downloading NVIDIA cuBLAS 12.8.4.1 ("+size+" bytes) from "+url);
    using var client=new HttpClient{Timeout=TimeSpan.FromMinutes(30),MaxResponseContentBufferSize=size};
    using var response=client.GetAsync(url,HttpCompletionOption.ResponseHeadersRead).GetAwaiter().GetResult();
    response.EnsureSuccessStatusCode();
    if(response.Content.Headers.ContentLength is long length&&length!=size)throw new IOException("Unexpected cuBLAS wheel size.");
    using var input=response.Content.ReadAsStream();
    using var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write);
    var buf=new byte[1048576];
    int n;
    while((n=input.Read(buf,0,buf.Length))>0){
     if(output.Position+n>size)throw new InvalidDataException("Oversized wheel");
     output.Write(buf,0,n);
    }
   }
   using(var f=File.OpenRead(file)){
    if(f.Length!=size||Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant()!=sha)
      throw new InvalidDataException("Expected the matching NVIDIA cuBLAS "+CublasVersion+" x64 wheel. Size or SHA-256 mismatch.");
    f.Position=0;
    using var z=new ZipArchive(f,ZipArchiveMode.Read);
    foreach(string name in names){
     string prefix=name=="License.txt"?"nvidia_cublas_cu12-"+CublasVersion+".dist-info/":Windows?"nvidia/cublas/bin/":"nvidia/cublas/lib/";
     var entry=z.GetEntry(prefix+name)??throw new InvalidDataException("Missing "+name);
     entry.ExtractToFile(Path.Combine(stage,name));
    }
   }
   if(localWheel==null)File.Delete(file);
   Directory.Move(stage,dest);
   Console.WriteLine("cuBLAS files and NVIDIA license installed in "+dest+". Verify with XTR_MATH=fp64 and --doctor.");
  }finally{if(Directory.Exists(stage))Directory.Delete(stage,true);}
 }
}
}
#endif
