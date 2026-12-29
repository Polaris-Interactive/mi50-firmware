#!/usr/bin/env bash
# Compare complete float32 arrays across paths. Only synthetic prompts.
set -euo pipefail
export ROCR_VISIBLE_DEVICES=${1:?card}
[[ "$1" == 0 || "$1" == 1 ]]
device=/sys/class/drm/card$1/device
[[ $(cat "$device/mem_info_vram_used") -lt 100000000 && $(cat "$device/gpu_busy_percent") == 0 ]]
exe=${2:?g9-gen}
model=${3:?Glimmer GGUF}
export MI50_TEST_DUMP=1 ROCBLAS_USE_HIPBLASLT=0
dir=$(mktemp -d)
trap 'rm -f "$dir"/{0,1}.{bin,log}; rmdir "$dir"' EXIT
for prompt in 'Return a Python function that adds two integers.' 'Reply with a JSON array containing the first three primes.'; do
    for mode in 0 1; do
        MI50_EXPERIMENT=$mode "$exe" "$model" --ctx 2048 -p "$prompt" -n 16 --temp 0 --check-n \
            3>"$dir/$mode.bin" >"$dir/$mode.log" 2>&1 || { tail -15 "$dir/$mode.log"; exit 1; }
        grep 'check-n: 0 of 16 columns differ' "$dir/$mode.log"
        test -s "$dir/$mode.bin"
        if grep -q 'MI50 experimental Q4_K path active' "$dir/$mode.log"; then
            [[ $mode == 1 ]]
        else
            [[ $mode == 0 ]]
        fi
    done
    cmp "$dir/0.bin" "$dir/1.bin"
    printf 'Equal logits, bytes=%s sha256=%s\n' "$(wc -c <"$dir/0.bin")" "$(sha256sum "$dir/0.bin"|cut -d' ' -f1)"
done
