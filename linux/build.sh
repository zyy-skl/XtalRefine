#!/usr/bin/env bash
# Build the CLI from the same model, solver and kernel sources as build.ps1.
set -euo pipefail
if [[ $(uname -sm) != "Linux x86_64" ]]; then
    echo "Expected Linux x86-64." >&2
    exit 2
fi
if (( $# == 0 )); then
    variant=cpu
    expected=none
elif (( $# == 2 )) && [[ $1 == --cuda && -f $2/libnvrtc.so.12 ]]; then
    variant=cuda
    nvrtc=$(cd -- "$2" && pwd -P)
    expected='sm_86, sm_89, sm_120'
else
    echo "Usage: bash linux/build.sh [--cuda DIRECTORY_CONTAINING_libnvrtc.so.12]" >&2
    exit 2
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
stage=$(mktemp -d "$PWD/.xtr-build-XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT
build=(dotnet build XtalRefine.csproj --nologo -c Release)
resources=()
if [[ $variant == cuda ]]; then
    "${build[@]}" -p:BaseIntermediateOutputPath="$stage/bootstrap-obj/" -o "$stage/bootstrap"
    for sm in 86 89 120; do
        LD_LIBRARY_PATH="$nvrtc${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
            dotnet "$stage/bootstrap/XtalRefine.dll" --compile-kernel "$stage/sm_$sm.cubin" "$nvrtc" "$sm"
    done
    resources=(-p:KernelDir="$stage")
fi
"${build[@]}" -p:BaseIntermediateOutputPath="$stage/obj/" "${resources[@]}" -o "$stage/final"
targets=$(dotnet "$stage/final/XtalRefine.dll" --list-targets)
echo "$targets"
if [[ $targets != *"embedded CUDA: $expected" ]]; then
    echo "Unexpected CUDA targets. Expected $expected." >&2
    exit 1
fi
mkdir -p "bin/$variant"
cp -R "$stage/final/." "bin/$variant/"
echo "Built $PWD/bin/$variant/XtalRefine.dll"
