#!/usr/bin/env bash
set -euo pipefail
: "${ROCM_PATH:?set ROCM_PATH to the ROCm SDK root}"
export PATH="$ROCM_PATH/bin:$ROCM_PATH/llvm/bin:$PATH"
export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib:${LD_LIBRARY_PATH:-}"
lab=$(cd "$(dirname "$0")" && pwd)
src=$(python3 "$lab/adapters/integrate.py" "${1:?Ruby archive}" "${2:?new build directory}/src")
cmake -S "$src" -B "$2/build" -DMI50_SOURCE="$lab" -DCMAKE_HIP_COMPILER="$ROCM_PATH/llvm/bin/clang++" \
      -DCMAKE_HIP_COMPILER_ROCM_ROOT="$ROCM_PATH" -DCMAKE_PREFIX_PATH="$ROCM_PATH" \
      -DCMAKE_HIP_FLAGS="--rocm-path=$ROCM_PATH" -DRUBY_PORTABLE=ON -DGGML_HIP=OFF
cmake --build "$2/build" --target g9-gen -j "${JOBS:-6}"
