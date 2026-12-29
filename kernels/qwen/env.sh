set -eu
export ROCR_VISIBLE_DEVICES=1 TMPDIR=$PWD XDG_CACHE_HOME=$PWD/cache
export ROCM_PATH=$HOME/mi50-speed/mix/opt/rocm/core-10.1
export LD_LIBRARY_PATH=$ROCM_PATH/lib:$ROCM_PATH/llvm/lib:$ROCM_PATH/lib/rocm_sysdeps/lib
model=/srv/models/Qwen4-35B-A3B-GGUF/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf
run_case() {
    timeout 240 "$1" "$model" --ctx 4096 --chat --no-think --mtp 2 -f "$2.prompt" -n 1024 > "$3.out" 2> "$3.log"
    tail -5 "$3.log"
}
