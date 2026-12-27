#if NET8_0_OR_GREATER
using System;
using System.IO;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;

namespace XtalRefine {
// Both platforms run the same managed assembly. Resolve lazily so offline
// package verification and compilation never initialize CUDA.
internal static class LinuxCuda {
 internal static bool Windows => OperatingSystem.IsWindows();
 internal static string BlasName => Windows?"cublas64_12.dll":"libcublas.so.12";
 internal static string LtName => Windows?"cublasLt64_12.dll":"libcublasLt.so.12";
 internal static string BlasSource;
 static readonly Lazy<IntPtr> Driver = new Lazy<IntPtr>(() => {
  string name=Windows?Path.Combine(Environment.SystemDirectory,"nvcuda.dll"):"libcuda.so.1";
  if(NativeLibrary.TryLoad(name,out IntPtr handle))return handle;
  throw new DllNotFoundException("Cannot load "+name+". Install a current NVIDIA display/compute driver or enable GPU passthrough. The CUDA toolkit alone is insufficient.");
 });
 static readonly Lazy<IntPtr> Blas = new Lazy<IntPtr>(LoadBlas);
 static IntPtr nvrtc;

 [ModuleInitializer]
 internal static void InstallResolver() {
#if !XTR_ARM_CROSS_COMPILER
  if (!OperatingSystem.IsLinux() || RuntimeInformation.ProcessArchitecture!=Architecture.Arm64)
   throw new PlatformNotSupportedException("This package requires Linux ARM64 (aarch64).");
#endif
  NativeLibrary.SetDllImportResolver(typeof(LinuxCuda).Assembly, Resolve);
 }
 static IntPtr Resolve(string name, Assembly assembly, DllImportSearchPath? searchPath) {
  switch(name){
   case "nvcuda.dll": return Driver.Value;
   case "libcublas.so.12": return Blas.Value;
   case "nvrtc64_120_0.dll":
    if(nvrtc==IntPtr.Zero)throw new InvalidOperationException("Set the NVRTC directory before compiling kernels.");
    return nvrtc;
   default:return IntPtr.Zero;
  }
 }
 internal static void ConfigureNvrtc(string libraryDir){
  nvrtc=NativeLibrary.Load(Path.Combine(libraryDir,Windows?"nvrtc64_120_0.dll":"libnvrtc.so.12"));
 }
 static IEnumerable<string> BlasDirectories(){
  string path=Environment.GetEnvironmentVariable("XTR_CUDA_BIN");
  if(!string.IsNullOrEmpty(path)){
   if(!Path.IsPathFullyQualified(path))throw new ArgumentException("XTR_CUDA_BIN must be an absolute path.");
   yield return path;
   yield break;
  }
  yield return Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,"..","cuda"));
  yield return StudyPackage.UserBlas;
  string cuda=Environment.GetEnvironmentVariable("CUDA_PATH");
  if(!string.IsNullOrEmpty(cuda)&&Path.IsPathFullyQualified(cuda))yield return Path.Combine(cuda,Windows?"bin":"lib64");
  if(Windows){
   string programs=Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
   for(int minor=9;minor>=0;minor--)yield return Path.Combine(programs,"NVIDIA GPU Computing Toolkit","CUDA","v12."+minor,"bin");
  }else{
   yield return "/usr/local/cuda/lib64";
   yield return "/usr/local/cuda/targets/sbsa-linux/lib";
   yield return "/usr/local/cuda/targets/aarch64-linux/lib";
   yield return "/usr/lib/aarch64-linux-gnu";
   for(int minor=9;minor>=0;minor--)yield return "/usr/local/cuda-12."+minor+"/lib64";
  }
  // Inspect active environments without invoking their Python interpreter.
  foreach(string key in new[]{"VIRTUAL_ENV","CONDA_PREFIX"}){
   string prefix=Environment.GetEnvironmentVariable(key);
   if(string.IsNullOrEmpty(prefix)||!Path.IsPathFullyQualified(prefix))continue;
   if(Windows){
    yield return Path.Combine(prefix,"Library","bin");
    yield return Path.Combine(prefix,"Lib","site-packages","nvidia","cublas","bin");
    yield return Path.Combine(prefix,"Lib","site-packages","torch","lib");
   }else{
    string lib=Path.Combine(prefix,"lib");
    yield return lib;
    if(!Directory.Exists(lib))continue;
    string[] paths;
    try{paths=Directory.GetDirectories(lib,"python3.*");}
    catch(Exception e)when(e is IOException||e is UnauthorizedAccessException){continue;}
    Array.Sort(paths,StringComparer.Ordinal);
    foreach(string folder in paths){
     yield return Path.Combine(folder,"site-packages","nvidia","cublas","lib");
     yield return Path.Combine(folder,"site-packages","torch","lib");
    }
   }
  }
  if(!Windows){
   // Use the system loader cache or the allocation's LD_LIBRARY_PATH.
   yield return "";
  }
 }
 static IntPtr LoadBlas(){
  string reason="";
  foreach(string dir in BlasDirectories()){
   string main=Path.Combine(dir,BlasName),lt=Path.Combine(dir,LtName);
   if(dir.Length!=0&&(!File.Exists(main)||!File.Exists(lt)))continue;
   try{
    // Load the matching Lt first, before native resolution of cuBLAS dependencies.
    // Keep both handles alive for the lifetime of the assembly.
    NativeLibrary.Load(lt);
    IntPtr result=NativeLibrary.Load(main);
    BlasSource=main;
    return result;
   }catch(Exception e)when(e is DllNotFoundException||e is BadImageFormatException){
    reason=" "+e.Message;
    break; // Do not mix a successfully loaded Lt with a different library pair.
   }
  }
  throw new DllNotFoundException("cuBLAS 12 Linux AArch64 is required for this arithmetic mode. Set XTR_CUDA_BIN to a directory with "+BlasName+" and "+LtName+" or run --install-cublas. Check the OS runtime dependencies."+reason);
 }
}
}
#endif
