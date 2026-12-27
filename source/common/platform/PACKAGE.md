# XtalRefine portable 3.1

Independent review build based on XtalRefine 0.14.0-beta.1. The archive includes a platform-specific .NET 8 runtime. Use a matching 64-bit OS and extract the complete package. Linux needs a glibc-based distribution with the usual .NET system libraries, including ICU. Keep the hidden `.dotnet` directory.

## Quick check

On Windows x64, open PowerShell in the extracted folder. Double-clicking `Setup.cmd` also runs the user-level installer.

```powershell
.\xtr.cmd --verify-package
.\xtr.cmd --doctor
.\Install.cmd
```

On Linux, use the x64 tar archive on x86_64 or the separate ARM64 archive on AArch64. Extract with `tar -xzf` to preserve executable permissions.

```bash
./xtr --verify-package
./xtr --doctor
./install.sh
```

Installation is optional. The installer verifies the payload and runs diagnostics before copying files. It prints the installed launcher path, leaves the global PATH unchanged and does not register an Olex2 plugin. Use a fresh destination as the sole installer argument to choose a custom location. To uninstall, remove that version directory after saving your outputs. Optional cuBLAS libraries may be shared between versions.

## Refinement

From a writable directory, substitute the launcher path printed by the installer. To test the portable package in its extracted directory, make a new `trial` folder and run the synthetic example.

```bash
./xtr examples/twin.ins --backend auto --cycles 2 --no-map --output trial/run
```

```powershell
.\xtr.cmd examples\twin.ins --backend auto --cycles 2 --no-map --output trial\run
```

- `--backend auto` is the default. It honors `CUDA_VISIBLE_DEVICES` and chooses the first visible NVIDIA GPU with an embedded kernel. Missing driver, no usable device, an unsupported compute target or a recognized driver mismatch triggers a visible warning and CPU FP64. No CUDA libraries are needed for CPU operation.
- `--backend cpu` selects the existing CPU FP64 engine directly. Its host Jacobian limit is 160 million doubles. Use it when CUDA dependencies cannot be provided.
- `--backend gpu` requires a working GPU. Use it for timing. `--gpu-check`, `--gpu-matrix` and `--compare` also require a GPU. An explicit `XTR_MATH` setting in automatic mode requests CUDA strictly. Unset it to allow CPU fallback.
- `--device-info` shows the selected backend. `--list-targets` and `--verify-package` work offline. `--doctor` checks known solutions on the selected backend. A CPU check does not validate the GPU. Use `--gpu-check` for that purpose.
- The backend is chosen before refinement. Errors such as missing cuBLAS after GPU selection, out-of-memory conditions, failed arithmetic checks and refinement errors are reported without restarting the job on another backend. Inspect the startup banner and the arithmetic field in the uncertainty summary.
- Exit codes are 0 for normal completion, 2 for an error and 3 when requested convergence checks fail after output has been written. Use a distinct output stem for every run. Completion alone does not establish convergence.

## GPU selection and dependencies

The x64 images target sm_60, 61, 70, 75, 80, 86, 89, 90, 100, 103 and 120. Linux ARM64 also includes sm_87 and sm_121. An embedded target indicates compilation coverage. Driver and host compatibility still need verification on the intended machine.

sm_60 through sm_75 use native GPU FP64. On supported sm_80 and later devices with at least 84 KiB of opt-in shared memory per block, auto selects Ozaki-7. Lower shared memory selects native GPU FP64. The optional native FP64 fusion experiment is disabled by default. `XTR_V3_FUSION=1` enables it and `XTR_UNFUSED=1` takes precedence.

Ozaki-7 needs the NVIDIA driver. Native and mixed modes additionally need matching 64-bit CUDA 12 cuBLAS and cuBLASLt. Set `XTR_CUDA_BIN` to an absolute directory containing both libraries if necessary. To check a specific mode, set `XTR_MATH` to `fp64`, `ozaki7`, `ozaki-normal` or `ozaki-chol` and run `--gpu-check`. Clear it after testing.

`--install-cublas` optionally downloads a pinned [NVIDIA cuBLAS 12.8.4.1 wheel](https://pypi.org/project/nvidia-cublas-cu12/12.8.4.1/) for this platform. Only invoke it after reviewing the NVIDIA terms. Allow about 2 GB of temporary space. An optional local wheel path avoids network access. The installer checks the expected byte count and SHA-256, then extracts just the library pair and license to a per-user directory. No driver is installed.

For Linux ARM64, prefer the system CUDA 12 libraries for the target platform. An SBSA wheel is unsuitable for Jetson. Use the matching JetPack libraries there. CUDA 13 libraries cannot be substituted by renaming them to CUDA 12 filenames. Native ARM64 GPU execution still requires validation.
