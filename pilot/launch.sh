#!/bin/bash
set -euo pipefail

fail() {
  echo "$*" >&2
  exit 2
}

require_weight() {
  [[ -f $1 && -s $1 && ! -e $1.aria2 ]] || fail "Missing or incomplete weight: $1"
}

engine=$1
model=$2
spec=$3
ctx=$4
slots=${5:-1}
card=${CARD:-0}
[[ $engine == ruby || $engine == mix ]] || fail "Choose ruby or mix"
[[ $model == q || $model == g ]] || fail "Choose q or g"
[[ $card == 0 || $card == 1 ]] || fail "Choose CARD=0 or CARD=1"

# The extracted engines and Glimmer weights live beside the pilot directory.
cd "$(dirname "$0")/.."
port=$((18976 + card))
gpu=/sys/class/drm/card$card/device
shopt -s nullglob
sensors=("$gpu"/hwmon/hwmon*)
[[ ${#sensors[@]} == 1 ]] || fail "Expected one hwmon directory for card $card"
test "$(cat "$gpu/mem_info_vram_used")" -lt 1073741824 || fail "GPU still occupied"
[[ $(cat "${sensors[0]}/power1_cap") == 150000000 ]] || fail "Expected a 150 W cap"

cores=("$PWD/$engine"/opt/rocm/core-*/)
[[ ${#cores[@]} == 1 ]] || fail "Expected one ROCm core directory for $engine"
rocm=${cores[0]%/}
export ROCR_VISIBLE_DEVICES=$card
export ROCM_PATH="$rocm"
export LD_LIBRARY_PATH="$PWD/$engine/app:$rocm/lib:$rocm/lib/llvm/lib:$rocm/lib/rocm_sysdeps/lib:$PWD/$engine/usr/local/lib"
export ROCBLAS_USE_HIPBLASLT=0
ulimit -c 0

if [[ $model == q ]]; then
  prefix=/srv/models/Qwen4-35B-A3B-GGUF/UD-Q5_K_M/Qwen4-35B-A3B-UD-Q5_K_M
  file=$prefix-00001-of-00002.gguf
  require_weight "$prefix-00002-of-00002.gguf"
else
  file=Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf
  draft=dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf
  if [[ $spec != 0 ]]; then
    require_weight "$draft"
  fi
fi
require_weight "$file"

args=(--host 127.0.0.1 --port "$port")
if [[ $engine == ruby ]]; then
  binary=ruby/usr/local/bin/g9-server
  args=("$file" "${args[@]}" --ctx "$ctx" --slots "$slots")
  if [[ $model == q ]]; then
    args+=(--mtp "$spec")
  elif [[ $spec == 0 ]]; then
    export G9_GL_SPEC=0
  else
    args+=(--dflash-file "$draft" --dflash-n-max "$spec")
  fi
else
  binary=mix/app/llama-server
  args+=(-m "$file" -dev ROCm0 -ngl 99 -fa on -lm none --jinja -np "$slots" -c "$ctx" --alias local)
  if [[ $model == q ]]; then
    args+=(-ot per_layer_token_embd=CPU)
    if [[ $spec != 0 ]]; then
      args+=(--spec-type draft-mtp --spec-draft-n-max "$spec")
    fi
  elif [[ $spec != 0 ]]; then
    args+=(-md "$draft" --spec-type draft-dflash2 --spec-draft-n-max "$spec")
  fi
fi
exec "$binary" "${args[@]}"
