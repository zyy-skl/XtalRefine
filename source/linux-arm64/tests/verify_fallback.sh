#!/usr/bin/env bash
# Validate routing and the exact cubins bundled in the full Linux ARM64 package.
set -euo pipefail
export DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1
cd "$(dirname "$0")/.."
tempdir=$(mktemp -d)
trap 'rm -rf -- "$tempdir"' EXIT
dotnet run -c Release --project tests/FallbackProbe -- "${1:-linux/bin/Release/net8.0/XtalRefine.dll}" "$tempdir/kernels"
for file in "$tempdir"/kernels/sm_*.cubin; do
    sm=${file##*_}
    python3 linux/check_cubin.py "$file" "${sm%.cubin}"
done
python3 - "$tempdir/kernels" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "linux")
from check_cubin import kernels,required_entries
for path in sorted(Path(sys.argv[1]).glob('sm_*.cubin')):
    sm = int(path.stem[3:])
    entries = kernels(path.read_bytes(), sm)
    extra = {entry for entry in entries if entry.endswith('_v3') or entry.startswith('v3_')}
    if extra != {'fp64_factors_v3', 'fp64_fused_rhs_v3'}:
        raise SystemExit(f'{path} unexpected research kernels {sorted(extra)}')
print('PASS only the two FP64 fusion entry points were added to each CUDA image')
PY
