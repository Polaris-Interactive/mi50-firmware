#!/usr/bin/env bash
set -eu
src=${1:?Ruby source path}
variant=${2:?kernel directory}
clang++ --rocm-path="$ROCM_PATH" --offload-arch=gfx906 -std=c++17 -O3 -ffp-contract=off \
  -I"$src/src/core" -I"$src/src/kernels" -I"$src/third_party/llama.cpp/ggml/include" \
  -I"$src/third_party/llama.cpp/include" -I"$src/src/models/muse-glimmer" -Ikernels \
  kernels/verify/check.hip "$variant/kernel.o" -L"$ROCM_PATH/lib" -lamdhip64 -o "$variant/check"
