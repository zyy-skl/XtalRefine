#!/bin/sh
# Linux cross-build with Zig 0.13.0. No CUDA SDK or redistributable runtime.
# Usage: ZIG=/path/to/zig sh build-probe.sh [output-directory]
set -eu
zig=${ZIG:-zig}
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=${1:-.}
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/kernel32.def" <<'DEFS'
LIBRARY KERNEL32.dll
EXPORTS
ExitProcess
GetEnvironmentVariableW
GetLastError
GetProcAddress
GetStdHandle
GetSystemDirectoryW
LoadLibraryExW
SetErrorMode
SetLastError
WriteFile
DEFS
cat > "$tmp/user32.def" <<'DEFS'
LIBRARY USER32.dll
EXPORTS
EnumDisplayDevicesW
DEFS
for lib in kernel32 user32; do
    "$zig" dlltool -m i386:x86-64 -d "$tmp/$lib.def" -l "$tmp/$lib.lib"
done
"$zig" cc -target x86_64-windows-gnu -std=c11 -Oz -g0 -Wall -Wextra -Werror \
    -ffreestanding -fno-stack-protector -fno-sanitize=all \
    -c "$src/probe.c" -o "$tmp/probe.obj"
"$zig" lld-link /machine:x64 /subsystem:console /entry:probe_entry /nodefaultlib \
    /dynamicbase /highentropyva /nxcompat /timestamp:0 /manifest:embed \
    "/out:$out/XtrProbe.exe" "$tmp/probe.obj" "$tmp/kernel32.lib" "$tmp/user32.lib"
