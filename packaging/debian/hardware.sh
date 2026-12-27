#!/bin/sh
# Read-only inventory. Never load CUDA or run the application as part of dpkg.
PATH=/usr/sbin:/usr/bin:/sbin:/bin
LC_ALL=C
export PATH LC_ALL
arch='@ARCH@'

cpu_model() {
    /usr/bin/awk -F ': *' '
        /^model name[[:space:]]*:/ { model=$2; exit }
        /^Hardware[[:space:]]*:/ { model=$2 }
        /^CPU implementer[[:space:]]*:/ && !vendor { vendor=$2 }
        /^CPU part[[:space:]]*:/ && !part { part=$2 }
        END {
            if (!model && part) model="ARM implementer " vendor ", CPU part " part
            gsub(/[^[:print:]]/, "", model)
            print substr(model,1,160)
        }' /proc/cpuinfo 2>/dev/null
}

gpu_rows() {
    if [ -x /usr/bin/nvidia-smi ]; then
        rows=$(/usr/bin/timeout -k 1s 2s /usr/bin/nvidia-smi \
               --query-gpu=name,compute_cap --format=csv,noheader,nounits 2>/dev/null) &&
            [ -n "$rows" ] && [ "$rows" != 'No devices were found' ] &&
            { printf '%s\n' "$rows"; return; }
    fi
    # Older drivers may not implement the compute_cap query.
    for info in /proc/driver/nvidia/gpus/*/information; do
        [ -r "$info" ] || continue
        /usr/bin/awk -F ': *' '/^Model[[:space:]]*:/ { print $2 ", unknown"; exit }' "$info"
    done
}

classify() {
    /usr/bin/awk -F ', *' -v arch="$arch" '
        NF >= 2 && length($1) {
            model=$1
            gsub(/[^[:print:]]/,"",model)
            model=substr(model,1,160)
            cc=$NF
            gsub(/[[:space:]]/,"",cc)
            name="SM unknown"
            mode="mode unknown"
            if (cc ~ /^[0-9][0-9]?[.][0-9]$/) {
                sub(/[.]/,"",cc)
                name="sm_" cc
                if (cc ~ /^(60|61|70|75)$/)
                    mode="native GPU FP64 (requires CUDA 12 cuBLAS and cuBLASLt)"
                else if (cc ~ /^(80|86|89|90|100|103|120)$/ ||
                         (arch == "arm64" && cc ~ /^(87|121)$/))
                    mode="Ozaki-7 if opt-in shared memory >= 84 KiB per block, otherwise native GPU FP64"
                else
                    mode="no embedded kernel, skipped in auto mode"
            }
            printf "NVIDIA GPU %d: %s (%s) - %s\n", count++, model, name, mode
        }
        END {
            if (!count) print "NVIDIA GPU: none detected or driver unavailable. GPU model and SM unknown."
            print "Auto uses the first compatible visible GPU, with CPU FP64 fallback if none is usable at discovery."
        }'
}

blas_pair() {
    for dir in /usr/local/cuda/lib64 /usr/local/cuda-12.?/lib64 \
        /usr/local/cuda/targets/sbsa-linux/lib /usr/local/cuda/targets/aarch64-linux/lib; do
        [ -f "$dir/libcublas.so.12" ] && [ -f "$dir/libcublasLt.so.12" ] && return 0
    done
    /sbin/ldconfig -p 2>/dev/null | /usr/bin/awk -v arch="$arch" '
        (arch=="amd64" && /x86-64/) || (arch=="arm64" && /AArch64|aarch64/){
            if ($1=="libcublas.so.12") main=1
            if ($1=="libcublasLt.so.12") lt=1
        }
        END { exit !(main && lt) }'
}

cpu=$(cpu_model)
printf 'XtalRefine Portable 3.1 (Linux %s, package @VERSION@) | CPU: %s\n' "$arch" "${cpu:-unknown}"
gpu_rows | classify
if blas_pair; then
    echo 'System CUDA 12 cuBLAS + cuBLASLt files detected. Runtime loading is untested.'
else
    echo 'System CUDA 12 cuBLAS + cuBLASLt pair not found. Native GPU FP64 needs both.'
    echo 'If installed elsewhere, set XTR_CUDA_BIN to their absolute directory as your normal user.'
fi
echo 'Use --backend cpu for CPU-only refinement. Confirm your selection with xtalrefine --doctor.'
exit 0
