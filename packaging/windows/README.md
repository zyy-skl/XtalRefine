# Windows x64 installer

Run `XtalRefine-Portable-3.1-Setup-x64.exe` on x64 Windows. The installer uses English or Simplified Chinese according to the Windows UI language. It installs the CLI, worker and a private .NET 8 runtime for the current user. The default destination is `%LOCALAPPDATA%\Programs\XtalRefine Portable 3.1`. Select a new folder with a path of at most 150 characters.

The first page shows the exact build, CPU and detected display hardware. The x64 probe queries the system CUDA driver without creating a compute context. It predicts the default arithmetic using the first visible GPU with an embedded target and checks the 84 KiB opt-in shared memory threshold. It reports driver failures separately. The installer verifies the payload and runs `--device-info` after copying it. The summary distinguishes a successful installation from a failed GPU initialization.

Open **XtalRefine Portable 3.1 → XtalRefine CLI** from the Start menu. From that prompt, run

```bat
XtalRefine.exe --version
XtalRefine.exe --doctor
XtalRefine.exe --verify-package
```

For native GPU FP64, install the matching CUDA 12 cuBLAS and cuBLASLt libraries or set `XTR_CUDA_BIN` to an absolute directory containing them. Setup downloads nothing. If the libraries are missing, use `--backend cpu` or review the NVIDIA terms before running `XtalRefine.exe --install-cublas`. A successful CPU check does not validate the GPU.

To remove the program, use Windows Apps or the installed `Uninstall.exe`. The uninstaller removes the files it ships and leaves unrelated output files in place. The installer does not change PATH or install Olex2 integration. Silent installation and removal accept `/S`. Setup refuses to overwrite a registered copy or an existing destination.

## Build from Linux

The installer uses the published Windows x64 portable ZIP. Its SHA-256 is pinned in `build.py`. The build uses Python 3.10+, NSIS 3.09 with Unicode plug-ins and Zig 0.13.0. No GPU or Windows SDK is required. Run from the repository root with `makensis` and `zig` on PATH, or set `ZIG` to the compiler path.

```bash
python3 packaging/windows/build.py archives/XtalRefine-portable-3.1-windows-x64.zip --out out/setup
cd packaging/windows
cc -std=c11 -Wall -Wextra -Werror -Itests tests/test-probe.c -o ../../out/test-probe
../../out/test-probe
```

The two native programs target AMD64. NSIS uses its standard Unicode bootstrap and rejects non-x64 systems. The launcher passes the original arguments, current working directory, standard streams and exit status to the bundled host. The hardware probe also runs independently as `XtrProbe.exe`. It returns 0 for predicted Ozaki-7, 10 for native GPU FP64, 20 for CPU fallback and 30 for an inconclusive check. The runtime makes the final decision.
