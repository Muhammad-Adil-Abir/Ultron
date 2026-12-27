#!/bin/bash
# Builds the local AI engine (llama.cpp's llama-server) for Windows x64, from source, on Linux.
#
#   tools/engine/build_engine.sh LLAMA_CPP_FOLDER BUILD_FOLDER "python3 -m ziglang"
#
# Everything ULTRON does not need is left out: web page, downloads (no TLS library), tool running and remote connections.
set -euo pipefail
SOURCE=$(realpath "$1"); BUILD=$(realpath -m "$2"); export ULTRON_ZIG="${3:-zig}"
HERE=$(dirname "$(realpath "$0")")
WANTED=a08d6ab
[[ "$(git -C "$SOURCE" rev-parse HEAD)" == "$WANTED"* ]] || { echo "Please check out llama.cpp commit $WANTED first"; exit 1; }
mkdir -p "$BUILD/bin-tools"; export ULTRON_TOOLS="$BUILD/bin-tools"
for tool in cc c++ ar ranlib rc; do
  extra=""; [[ $tool == c* ]] && extra="-target x86_64-windows-gnu"
  printf '#!/bin/sh\nexec %s %s %s "$@"\n' "$ULTRON_ZIG" "$tool" "$extra" > "$BUILD/bin-tools/zig-$tool"
  chmod +x "$BUILD/bin-tools/zig-$tool"
done
MAP="-ffile-prefix-map=$SOURCE=llama.cpp -ffile-prefix-map=$BUILD=build"
cmake -S "$SOURCE" -B "$BUILD/out" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$HERE/windows.cmake" -DULTRON_TOOLS="$BUILD/bin-tools" \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$MAP" -DCMAKE_CXX_FLAGS="$MAP" -DCMAKE_EXE_LINKER_FLAGS=-s -DBUILD_SHARED_LIBS=OFF \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_APP=OFF \
  -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_CONNECT=OFF -DLLAMA_SUBPROCESS=OFF \
  -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON
ninja -C "$BUILD/out" llama-server
sha256sum "$BUILD/out/bin/llama-server.exe"
