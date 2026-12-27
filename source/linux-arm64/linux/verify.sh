#!/usr/bin/env bash
# Run only on an allocated GPU. No installation, networking or experimental inputs.
set -euo pipefail
umask 077
if (( $# != 1 )); then echo 'Usage: bash linux/verify.sh NEW_OUTPUT_DIR' >&2; exit 2; fi
out=$1
export CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES-0}
if [[ -z "$CUDA_VISIBLE_DEVICES" || $CUDA_VISIBLE_DEVICES == *,* || $CUDA_VISIBLE_DEVICES == -1 ]]; then
    echo 'Select exactly one allocated GPU using CUDA_VISIBLE_DEVICES.' >&2; exit 2
fi
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
dll="$root/linux/bin/Release/net8.0/XtalRefine.dll"
[[ -s $dll ]] || { echo "Missing $dll. Build via bash linux/build.sh." >&2; exit 2; }
command -v dotnet >/dev/null || { echo 'Missing .NET 8 runtime.' >&2; exit 2; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else "Python 3.10+ required")'
mkdir -- "$out"
export XTR_UNFUSED=${XTR_UNFUSED:-0} XTR_MATH=fp64 PYTHONDONTWRITEBYTECODE=1
fusion=0
if [[ ${XTR_V3_FUSION:-0} == 1 && $XTR_UNFUSED != 1 ]]; then fusion=1; fi

# NVML can enumerate GPUs outside CUDA_VISIBLE_DEVICES. Use the actual CUDA
# context to select the verification path, keeping nvidia-smi for diagnostics.
printf 'CUDA_VISIBLE_DEVICES=%s\n' "$CUDA_VISIBLE_DEVICES" > "$out/nvidia-smi.log"
timeout 15s nvidia-smi --query-gpu=index,name,driver_version,memory.total --format=csv \
    >> "$out/nvidia-smi.log" 2>&1 || echo 'nvidia-smi unavailable, continuing with CUDA device information.' >&2
dotnet "$dll" --device-info 2>&1 | tee "$out/device.log"
sm=$(awk -v expected="fusion_allowed=$fusion" '/^XTR_MATH=/ {
    nf=0; nb=0
    for(i=3;i<=NF;i++){
        if($i==expected) nf++
        if($i~/^cublas=[1-9][0-9]*$/) nb++
    }
    if ($1!="XTR_MATH=fp64" || nf!=1 || nb!=1) exit 2
    print $2
}' "$out/device.log")
case "$sm" in
    sm_60|sm_61|sm_70|sm_75) modes=(fp64) ;;
    sm_80|sm_86|sm_87|sm_89|sm_90|sm_100|sm_103|sm_120|sm_121) modes=(fp64 ozaki-normal ozaki-chol ozaki7) ;;
    *) echo "Unsupported or ambiguous GPU identity. See $out/device.log." >&2; exit 2 ;;
esac
for math in "${modes[@]}"; do
    XTR_MATH=$math dotnet "$dll" --gpu-check 2>&1 | tee "$out/check-$math.log"
done
if (( fusion )); then
    for real in 0 1; do
        for ext in -1 8; do
            grep -Fxq "V3 FP64 fusion realOnly=$real ext=$ext weighted J, H and b agree" "$out/check-fp64.log" ||
                { echo "FP64 fusion check missing for realOnly=$real ext=$ext" >&2; exit 2; }
        done
    done
fi

if (( ${#modes[@]} > 1 )); then
    dotnet "$dll" --gpu-matrix 4097 257 4 | tee "$out/matrix.json"
    python3 "$root/linux/bench.py" --out "$out/twin" --repeats 1 --detail 1
else
    echo "$sm supports FP64 only in this build. No Ozaki-7 comparison."
    mkdir -- "$out/twin"
    dotnet "$dll" "$root/examples/twin.ins" --backend gpu --cycles 20 --no-map \
        --require-convergence --output "$out/twin/run" 2>&1 | tee "$out/twin/cli.log"
    python3 - "$root/linux" "$out/twin" "$sm" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from bench import TWIN, digest, inspect, write

directory = Path(sys.argv[2])
markers = [s for s in (directory / "cli.log").read_text().splitlines() if s.startswith("XTR_MATH=")]
if len(markers) != 1 or markers[0].split()[:2] != ["XTR_MATH=fp64", sys.argv[3]]:
    raise SystemExit("Unverified GPU backend for the synthetic twin.")
row = dict(mode="fp64", sm=sys.argv[3], directory=str(directory))
inspect(row, 20, dict(ins=digest(TWIN), hkl=digest(TWIN.with_suffix(".hkl"))), True)
write(directory / "summary.json", row)
if row["termination"] != "shift_tests_passed" or row["accepted"] != 20 or row["covariance"] is not True:
    raise SystemExit("Synthetic twin needs 20 accepted cycles, convergence and valid covariance.")
print("FP64 twin passed, BASF1 =", row["basf1"])
PY
fi
