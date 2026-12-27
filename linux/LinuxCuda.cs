using System;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;

namespace XtalRefine {
// Both Gpu and StageWatch import the Windows driver name. Resolve it only
// when a CUDA entry point is called so CPU operation needs no NVIDIA libs.
internal static class LinuxCuda {
 static readonly Lazy<IntPtr> driver=new Lazy<IntPtr>(()=>NativeLibrary.Load("libcuda.so.1"));
 static IntPtr nvrtc;

 [ModuleInitializer]
 internal static void Install(){
  if(!OperatingSystem.IsLinux()||RuntimeInformation.ProcessArchitecture!=Architecture.X64)
   throw new PlatformNotSupportedException("This build requires Linux x86-64.");
  NativeLibrary.SetDllImportResolver(typeof(Gpu).Assembly,Resolve);
 }
 internal static void LoadCompiler(string directory){
  nvrtc=NativeLibrary.Load(Path.Combine(directory,"libnvrtc.so.12"));
 }
 static IntPtr Resolve(string name,Assembly assembly,DllImportSearchPath? searchPath){
  if(name=="nvcuda.dll")return driver.Value;
  if(name=="nvrtc64_120_0.dll")return nvrtc;
  return IntPtr.Zero;
 }
}
}
