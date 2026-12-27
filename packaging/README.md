# Installers for XtalRefine Portable 3.1

The [Windows x64 setup](windows/README.md) and [Debian packages](debian/README.md) wrap the same .NET 8 binaries as the matching [portable archives](https://github.com/honghaocao838/XtalRefine/releases/tag/portable-3.1). They print the package version and identify available hardware without downloading a driver. The selected backend is checked at run time. The Windows setup wizard and Debian packages are unsigned.

To reproduce the published installers, place the three original ZIP and tar.gz files in `archives/` at the repository root. Each builder checks its inputs against pinned SHA-256 values, then verifies the portable manifest. To build the application and portable archives first, see the [source instructions](../source/README.md). For a different build, review the regenerated archives and update the corresponding hash pins before packaging.
