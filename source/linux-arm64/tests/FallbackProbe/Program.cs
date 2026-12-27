using System.Reflection;

// Invoke the selector from the shipping DLL. No GPU or installed CUDA driver needed.
if (args.Length != 2) throw new ArgumentException("Supply XtalRefine.dll and a new export directory");
var assembly = Assembly.LoadFile(Path.GetFullPath(args[0]));
var select = assembly.GetType("XtalRefine.Gpu", true)
    .GetMethod("SelectMath", BindingFlags.Static | BindingFlags.NonPublic);
int checks = 0;
void Check(string request, int sm, int bytes, bool pair, string expected) {
    string actual;
    try {
        actual = (string)select.Invoke(null, new object[]{ request, sm, bytes, pair });
    } catch (TargetInvocationException e) when (e.InnerException is NotSupportedException) {
        actual = "unsupported";
    } catch (TargetInvocationException e) when (e.InnerException is ArgumentException) {
        actual = "invalid";
    }
    if (actual != expected)
        throw new Exception($"sm_{sm} shared={bytes} pair={pair} request={request}: expected {expected}, got {actual}");
    checks++;
}
if (Directory.Exists(args[1])) throw new IOException("Use a new output directory");
Directory.CreateDirectory(args[1]);
int[] sms = {60,61,70,75,80,86,87,89,90,100,103,120,121};
foreach (int sm in sms) {
    using var stream = assembly.GetManifestResourceStream("KernelImage_sm"+sm);
    if (stream == null) throw new Exception("Missing embedded cubin sm_"+sm);
    using var image = File.Create(Path.Combine(args[1], $"sm_{sm}.cubin"));
    stream.CopyTo(image);
    foreach (int bytes in new[]{0, 86015, 86016, 102400}) {
        bool eligible = sm >= 80 && bytes >= 86016;
        Check(null, sm, bytes, false, eligible ? "ozaki7" : "fp64");
        Check("fp64", sm, bytes, false, "fp64");
        Check("fp64", sm, bytes, true, eligible ? "fp64" : "unsupported");
        foreach (string mode in new[]{"ozaki7","ozaki-normal","ozaki-chol"})
            Check(mode, sm, bytes, false, eligible ? mode : "unsupported");
        Check("invalid", sm, bytes, false, "invalid");
    }
}
Console.WriteLine($"PASS {checks} simulated arithmetic selection checks. Exported {sms.Length} production cubins.");
