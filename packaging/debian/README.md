# Debian packages for XtalRefine Portable 3.1

Choose the package that matches `dpkg --print-architecture`. These packages target glibc-based Debian and Ubuntu installations with OpenSSL 3 and a supported ICU package. Both architectures include CPU FP64, embedded NVIDIA kernels, the original reference tables and a private .NET 8.0.34 runtime.

From the directory containing the matching release download, run

```sh
sudo apt install "./xtalrefine-portable_3.1-1_$(dpkg --print-architecture).deb"
xtalrefine --verify-package
xtalrefine-hardware
xtalrefine --device-info
xtalrefine --doctor
```

Configuration reports the package version, architecture, CPU and any NVIDIA models it can identify. The hardware summary is advisory. It uses a time-limited system `nvidia-smi` query or the NVIDIA driver’s procfs records. It makes no downloads and runs no refinement. The system cuBLAS check cannot see every per-user installation. Run the diagnostics above as your normal user to check the selected backend.

Auto mode picks the first compatible visible GPU. It uses Ozaki-7 on an embedded SM 80 or newer with at least 84 KiB of opt-in shared memory per block. Native GPU FP64 requires CUDA 12 cuBLAS and cuBLASLt. Missing libraries after device selection cause an error. When discovery finds no compatible device, auto mode can fall back to CPU FP64. Unset `XTR_MATH` to allow this. Neither drivers nor cuBLAS ship in these packages.

Try the synthetic example from a writable directory with a fresh output stem.

```sh
xtalrefine /usr/share/doc/xtalrefine-portable/examples/twin.ins --backend cpu --cycles 2 --no-map --output trial
```

The launchers live in `/usr/bin`. The unmodified portable file contents, licenses, examples and SHA-256 manifest live under `/usr/lib/xtalrefine-portable`. Remove the package with `sudo apt remove xtalrefine-portable`. Files you create in your working directory or install in your home directory remain there.

## Rebuild the installers

Place the original `XtalRefine-portable-3.1-linux-x64.tar.gz` and `XtalRefine-portable-3.1-linux-arm64.tar.gz` release assets in `archives/`. With Python 3.10+, GNU coreutils and dpkg 1.21+ on Linux, run from the repository root

```sh
python3 packaging/debian/build.py archives --out out/deb
python3 packaging/debian/test_hardware.py
```

Use `--arch amd64` or `--arch arm64` to build one package. The builder checks pinned archive hashes, per-file checksums and the host ELF architecture. It requires no root privileges, network, GPU or cross-execution. Set `SOURCE_DATE_EPOCH` to override the fixed package timestamp. These steps repackage the published binaries. The repository’s `source/README.md` covers compilation.
