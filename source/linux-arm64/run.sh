#!/usr/bin/env bash
# Portable Linux CLI, with no global installation or network requests.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
if [[ $(uname -sm) != "Linux aarch64" ]]; then
    echo "Expected Linux aarch64." >&2; exit 2
fi
if [[ -x "$root/.dotnet/dotnet" ]]; then
    export DOTNET_ROOT="$root/.dotnet"
    export PATH="$DOTNET_ROOT:$PATH"
fi
command -v dotnet >/dev/null || { echo "Use the portable archive or install the .NET 8 runtime." >&2; exit 2; }
export DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 PYTHONDONTWRITEBYTECODE=1
# Preserve the image's installed libraries. Find pip CUDA 12 without importing torch.
if command -v python3 >/dev/null; then
    blas=$(python3 - <<'PY'
from pathlib import Path
import site
import sys
for base in site.getsitepackages()+[site.getusersitepackages(),str(Path(sys.prefix)), "/usr/local/cuda"]:
    for sub in ("nvidia/cublas/lib","torch/lib","lib","lib64"):
        p=Path(base)/sub
        if all((p/lib).is_file() for lib in ("libcublas.so.12","libcublasLt.so.12")):
            print(p)
            raise SystemExit
PY
)
    if [[ -n $blas ]]; then export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}$blas"; fi
fi
dll="$root/linux/bin/Release/net8.0/XtalRefine.dll"
case "${1:---list-targets}" in
    verify) shift; exec bash "$root/linux/verify.sh" "$@" ;;
    bench) shift; exec python3 "$root/linux/bench.py" "$@" ;;
    --list-targets) exec dotnet "$dll" --list-targets ;;
    *) exec dotnet "$dll" "$@" ;;
esac
