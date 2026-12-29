#!/usr/bin/env bash
# Run only on an idle MI50. Keep result directories distinct.
set -euo pipefail
: "${ROCM_PATH:?set ROCM_PATH}"
export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib:${LD_LIBRARY_PATH:-}"
export ROCR_VISIBLE_DEVICES=${1:?card index}
[[ "$1" == 0 || "$1" == 1 ]]
device=/sys/class/drm/card$1/device
[[ $(cat "$device/mem_info_vram_used") -lt 100000000 && $(cat "$device/gpu_busy_percent") == 0 ]]
out=${2:?output directory}
mkdir "$out"
unset G9_GL_W4_DOT4 G9_GL_W4_S
lab=$(dirname "$0")
for model in "${@:3}"; do
    tag=$(basename "$model" .gguf)
    python3 "$lab/tensors.py" "$model" | awk '$3 < 65536 && !seen[$2,$3]++' > "$out/$tag.shapes"
    "$lab/../build/bench" "$model" < "$out/$tag.shapes" > "$out/$tag.csv"
done
