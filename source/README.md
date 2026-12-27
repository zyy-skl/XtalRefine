# Building XtalRefine Portable 3.1

[Home](../README.md) · [Runtime guide](common/platform/PACKAGE.md) · [Installer sources](../packaging/README.md)

The root Windows project is preserved from [upstream e72dc0a](https://github.com/zyy-skl/XtalRefine/tree/e72dc0af32d35e6407ffdd5f61201a0d7d1e0cb2). Build the portable CLI and worker in a new directory. The preparation step combines the upstream files listed in [files.tsv](files.tsv) with the shared changes in [common](common/) and exactly one host target. It works offline from a checkout or an extracted GitHub source archive. Edit the tracked sources and recreate the output directory to pick up changes.

Use a Linux x86-64 build host with Python 3.10+, Bash, the .NET 8 SDK and CUDA 12.9 NVRTC with its matching builtins. The release used SDK 8.0.428, NVRTC 12.9.86 and standalone .NET 8.0.34 runtime archives. A GPU is optional for compilation. The Linux ARM64 target can also be built on a native AArch64 Linux host.

## Windows and Linux x64

Start at the repository root. Supply the directory containing `libnvrtc.so.12` and the extracted platform runtimes. Use a fresh output directory for each build.

```bash
python3 source/prepare.py x64 out/x64
cd out/x64
bash linux/build.sh /path/to/nvrtc/lib
(cd linux && python3 -m unittest test_bench test_verify)
bash tests/verify_fallback.sh
python3 platform/pack.py --os linux --runtime /path/to/linux-x64-runtime --out dist
python3 platform/pack.py --os windows --runtime /path/to/windows-x64-runtime --out dist
python3 platform/test_package.py dist
python3 tests/test_cpu_fallback.py dist/XtalRefine-portable-3.1-linux-x64
python3 tests/test_discovery.py dist/XtalRefine-portable-3.1-linux-x64
```

The discovery test uses `cc` to simulate driver responses. Run `python3 platform/test_package.py dist --gpu` with a compatible physical GPU and the appropriate libraries. The x64 launchers share a managed assembly and each package includes its own host runtime.

## Linux ARM64

Start at the repository root again. This target has its own managed assembly, Linux runtime, GPU selection and checks.

```bash
python3 source/prepare.py linux-arm64 out/linux-arm64
cd out/linux-arm64
bash linux/build.sh /path/to/nvrtc/lib
(cd linux && python3 -m unittest test_bench test_verify)
python3 platform/pack.py --runtime /path/to/linux-arm64-runtime --out dist
python3 platform/test_package.py dist/XtalRefine-portable-3.1-linux-arm64
```

Run the last command on AArch64 or append `--qemu /path/to/qemu-aarch64-static --sysroot /path/to/aarch64-sysroot` for CPU checks on x86-64. The optional `--gpu` checks require native hardware.

## Native installers

The [installer sources](../packaging/README.md) include a Windows x64 setup wizard and Debian packages for amd64 and arm64. They report the build and detected CPU and GPU models. Package installation does not download drivers or cuBLAS. The builders verify the exact portable archives they consume.

## Validation and provenance

| Platform | Checks for portable 3.1 |
|---|---|
| Linux x64 | Package checks, install and reinstall, CPU fallback, worker recovery, strict GPU errors and 27 simulated discovery cases. Three synthetic 20-update runs matched the upstream CPU reference in the RES, parameters and cycle records. |
| Windows x64 | Windows 10 x64 passed silent installation, 211 manifest checks, the Start menu and version checks, overwrite protection, uninstallation and preservation of an extra user file. With the GPU hidden, the automatic and explicit CPU paths gave identical RES, cycle and parameter files on the two-cycle twin example. A forced GPU run failed as expected. |
| Linux ARM64 | Under QEMU, manifest, CPU diagnostics, installation, repeat installation, strict GPU failure and a two-cycle twin refinement passed. Native ARM64 execution remains unverified. |
| DEB | Isolated install, reinstall, removal, manifest and CPU checks passed. The arm64 test used QEMU and skipped host architecture and dependency checks. |
| CUDA | Compiled 11 x64 targets and 13 ARM64 targets. The Windows probe detected a GTX 1660 Ti (sm_75) and selected native FP64. The runtime reported missing CUDA 12 cuBLAS libraries. Physical GPU arithmetic remains unverified for this build. Timing data from earlier exploratory builds do not validate this release. |

Record the archive SHA-256, launcher `--version`, selected backend, accepted cycles and termination reason. The x64 version is `0.14.0-beta.1+portable.3.1` and ARM64 adds `.arm64`. Some generated RES, CIF and selection JSON fields still carry the upstream version. The [upstream data generators](../scripts/) remain in the repository. The archive includes the MIT license, data notices and runtime licenses. The user supplies the NVIDIA driver and any cuBLAS libraries.
