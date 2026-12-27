#!/bin/sh
# Cross-build with Zig 0.13.0 on Linux. Only KERNEL32.dll is needed at runtime.
# Usage: ZIG=/path/to/zig sh build-launcher.sh [output-directory]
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
CloseHandle
CreateProcessW
ExitProcess
GetCommandLineW
GetExitCodeProcess
GetFileAttributesW
GetModuleFileNameW
GetStdHandle
SetConsoleCtrlHandler
SetEnvironmentVariableW
WaitForSingleObject
WriteFile
DEFS
"$zig" dlltool -m i386:x86-64 -d "$tmp/kernel32.def" -l "$tmp/kernel32.lib"
"$zig" cc -target x86_64-windows-gnu -std=c11 -Oz -g0 -Wall -Wextra -Werror \
    -ffreestanding -fno-stack-protector -fno-sanitize=all \
    -c "$src/launcher.c" -o "$tmp/launcher.obj"
"$zig" lld-link /machine:x64 /subsystem:console /entry:launcher_entry /nodefaultlib \
    /dynamicbase /highentropyva /nxcompat /timestamp:0 /manifest:embed \
    "/out:$out/XtalRefine.exe" "$tmp/launcher.obj" "$tmp/kernel32.lib"
