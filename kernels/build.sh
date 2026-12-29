#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
: "${ROCM_PATH:?set ROCM_PATH to the ROCm SDK root}"
export PATH="$ROCM_PATH/llvm/bin:$PATH"
export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib:${LD_LIBRARY_PATH:-}"
mkdir -p build
flags=(--rocm-path="$ROCM_PATH" --offload-arch=gfx906 -std=c++17 -O3 -ffp-contract=off)
clang++ "${flags[@]}" -c q4.hip -o build/q4.o
ar rcs build/libmi50.a build/q4.o
if [[ -z "${RUBY_SRC:-}" ]]; then exit 0; fi
src="$RUBY_SRC/src/models/muse-glimmer"
include=(-I"$RUBY_SRC/src/core" -I"$RUBY_SRC/src/kernels" -I"$RUBY_SRC/third_party/llama.cpp/ggml/include" -I"$RUBY_SRC/third_party/llama.cpp/include" -I"$src" -I.)
echo "d56d11501dfb444ce200944b7a4ae4537c7a39543ee4c890141b82dcd15fa57f  $src/gl_w4.hip" | sha256sum -c -
clang++ "${flags[@]}" "${include[@]}" -c "$src/gl_w4.hip" -o build/ruby.o
clang++ "${flags[@]}" "${include[@]}" tests/bench.hip build/ruby.o build/libmi50.a -o build/bench -lamdhip64 -L"$ROCM_PATH/lib"
