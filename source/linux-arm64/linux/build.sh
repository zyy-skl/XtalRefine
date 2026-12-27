#!/usr/bin/env bash
# Build the Linux GPU study from source. NVRTC does not require a live GPU.
# Full build requires CUDA 12.9 for sm_103 and sm_121. With CUDA 12.8 choose a subset, for example:
# XTR_SMS="90 89" XTR_BUILD_JOBS=2 bash linux/build.sh
set -euo pipefail
export DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1

if [[ $(uname -sm) != "Linux x86_64" && $(uname -sm) != "Linux aarch64" ]]; then
    echo "Build on Linux x86-64 or Linux aarch64." >&2
    exit 2
fi
if (( $# > 1 )); then
    echo "Usage: bash linux/build.sh [NVRTC_LIB_DIR]" >&2
    exit 2
fi
for tool in dotnet python3 xargs; do
    command -v "$tool" >/dev/null || { echo "Missing $tool (requires .NET 8 SDK, Python 3 and xargs)." >&2; exit 2; }
done
allowed="60 61 70 75 80 86 87 89 90 100 103 120 121"
jobs=${XTR_BUILD_JOBS:-3}
if [[ ! $jobs =~ ^[1-9][0-9]?$ ]]; then
    echo 'XTR_BUILD_JOBS must be an integer in 1..99.' >&2; exit 2
fi
read -r -a requested <<< "${XTR_SMS-$allowed}"
if (( ${#requested[@]} == 0 )) || [[ ${XTR_SMS-} == *$'\n'* ]]; then
    echo "XTR_SMS must be a space-separated subset of $allowed" >&2; exit 2
fi
for sm in "${requested[@]}"; do
    if [[ " $allowed " != *" $sm "* ]]; then
        echo "Unsupported SM target '$sm'. Valid targets: $allowed" >&2; exit 2
    fi
done
# Normalize duplicate/unsorted requests to the order in Gpu.EmbeddedTargets.
sms=()
expected=""
for sm in $allowed; do
    if [[ " ${requested[*]} " == *" $sm "* ]]; then
        sms+=("$sm")
        expected="${expected:+$expected, }sm_$sm"
    fi
done

nvrtc=${1:-${XTR_NVRTC_DIR:-${CUDA_HOME:-/usr/local/cuda}/lib64}}
if [[ ! -f $nvrtc/libnvrtc.so.12 ]]; then
    echo "Expected CUDA 12.9 (12.8 without sm_103 or sm_121) libnvrtc.so.12 and matching builtins in $nvrtc. Set XTR_NVRTC_DIR." >&2
    exit 2
fi
nvrtc=$(cd "$nvrtc" && pwd -P)
cd "$(dirname "${BASH_SOURCE[0]}")"
export LD_LIBRARY_PATH="$nvrtc${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
stage=$(mktemp -d "$PWD/.xtr-build-XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT

# Keep the resource-free compiler and all intermediate caches private to this build.
build=(dotnet build XtalRefine.csproj -c Release --nologo)
"${build[@]}" -p:XtrBootstrap=true -p:BaseIntermediateOutputPath="$stage/obj/" -o "$stage/bootstrap"
echo "Compiling $expected"
printf '%s\n' "${sms[@]}" | xargs -P "$jobs" -n 1 bash -ec '
    stage=$1
    nvrtc=$2
    sm=$3
    dotnet "$stage/bootstrap/XtalRefine.dll" --compile-kernel "$stage/sm_$sm.cubin" "$nvrtc" "$sm"
    python3 check_cubin.py "$stage/sm_$sm.cubin" "$sm"
' compile-one "$stage" "$nvrtc"
"${build[@]}" -p:BaseIntermediateOutputPath="$stage/final-obj/" -p:XtrKernelDir="$stage" -o "$stage/final"
if [[ $(uname -m) == aarch64 ]]; then
targets=$(dotnet "$stage/final/XtalRefine.dll" --list-targets)
echo "$targets"
if [[ $targets != *"embedded CUDA: $expected" ]]; then
    echo "Unexpected CUDA targets in final assembly. Expected $expected." >&2
    exit 1
fi
fi
out="$PWD/bin/Release/net8.0"
mkdir -p "$out"
cp -R "$stage/final/." "$out/"
echo "Linux ARM64 build ready: $out/XtalRefine.dll"
