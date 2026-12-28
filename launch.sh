#!/bin/bash
set -eu
engine=$1
model=$2
spec=$3
ctx=$4
slots=${5:-1}
card=${CARD:-0}
port=$((18976+card))
gpu=/sys/class/drm/card$card/device
test "$(cat "$gpu/mem_info_vram_used")" -lt 1073741824
test "$(cat "$gpu"/hwmon/*/power1_cap)" = 150000000
export ROCR_VISIBLE_DEVICES=$card
rocm=("$PWD/$engine"/opt/rocm/core-*)
export ROCM_PATH="$rocm"
export LD_LIBRARY_PATH="$PWD/$engine/app:$rocm/lib:$rocm/lib/llvm/lib:$rocm/lib/rocm_sysdeps/lib:$PWD/$engine/usr/local/lib"
export ROCBLAS_USE_HIPBLASLT=0
ulimit -c 0
if [[ $model = q ]];then
  file=(/srv/models/Qwen4*/*/*00001*.gguf)
else
  file=(Muse*XL.gguf)
fi
draft=(dflash*.gguf)
test -s "$file" && test ! -f "$file.aria2" || exit 2
args=(--host 127.0.0.1 --port "$port")
if [[ $engine = ruby ]];then
  args=("$file" "${args[@]}" --ctx "$ctx" --slots "$slots")
  if [[ $model = q ]];then args+=(--mtp "$spec")
  elif [[ $spec = 0 ]];then export G9_GL_SPEC=0
  else args+=(--dflash-file "$draft" --dflash-n-max "$spec");fi
  binary=ruby/usr/local/bin/g9-server
else
  dev=ROCm0
  args+=(-m "$file" -dev "$dev" -ngl 99 -fa on -lm none --jinja -np "$slots" -c "$ctx" --alias local)
  if [[ $model = q ]];then
    args+=(-ot per_layer_token_embd=CPU)
    if [[ $spec != 0 ]];then args+=(--spec-type draft-mtp --spec-draft-n-max "$spec");fi
  elif [[ $spec != 0 ]];then args+=(-md "$draft" --spec-type draft-dflash2 --spec-draft-n-max "$spec");fi
  binary=$engine/app/llama-server
fi
exec "$binary" "${args[@]}"
