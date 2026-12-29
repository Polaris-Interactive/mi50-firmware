#!/usr/bin/env bash
# g9-gen --check-n compares all logits of isolated and grouped decoding.
set -euo pipefail
export ROCR_VISIBLE_DEVICES=1 ROCBLAS_USE_HIPBLASLT=0 MI50_TEST_DUMP=1
ulimit -c 0
for width in 8 16; do
    for mode in bin wide; do
        for i in {1..20};do
            [[ $(cat /sys/class/drm/card1/device/mem_info_vram_used) -lt 100000000 && $(cat /sys/class/drm/card1/device/gpu_busy_percent) == 0 ]] && break
            sleep 1
        done
        [[ $(cat /sys/class/drm/card1/device/mem_info_vram_used) -lt 100000000 && $(cat /sys/class/drm/card1/device/gpu_busy_percent) == 0 ]]
        echo "$mode $width"
        build/"$mode"/g9-gen ../Muse-Glimmer*.gguf --ctx 2048 -p 'Write an iterative binary search routine.' -n "$width" --temp 0 --check-n \
            3>"$1/$mode.$width.bin" >"$1/$mode.$width.log" 2>&1
        grep "check-n: 0 of $width columns differ" "$1/$mode.$width.log"
        test "$(wc -c <"$1/$mode.$width.bin")" -eq "$((width * 202048 * 4))"
        sha256sum "$1/$mode.$width.bin"
    done
    cmp "$1/bin.$width.bin" "$1/wide.$width.bin"
done
