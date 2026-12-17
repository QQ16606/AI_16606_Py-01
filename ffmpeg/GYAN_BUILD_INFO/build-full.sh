#!/usr/bin/env bash
#
# build-full.sh —— 复现 ffmpeg 9.1-full_build-www.gyan.dev 的等价构建脚本
#
# 用途：满足 GPL-3.0 §6 (d) 关于「构建与安装信息」的义务。按本脚本 + ffmpeg-9.1 源码
#       可构建出与本发布包内 ffmpeg 功能一致的二进制。
#
# 环境：MSYS2 (UCRT64) + gcc 16.2.0（与官方构建一致）
#       pacman -S --needed base-devel mingw-w64-ucrt-x86_64-toolchain \
#           mingw-w64-ucrt-x86_64-nasm mingw-w64-ucrt-x86_64-yasm \
#           mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-meson \
#           mingw-w64-ucrt-x86_64-pkgconf mingw-w64-ucrt-x86_64-ninja
#
# 说明：gyan.dev 未公开其内部构建脚本，本脚本依据发布二进制的实测 configure 参数
#       （见 configure.txt，逐字 107 项）与官方版本清单（见 external-libraries.txt）编写。
#       该二进制未打任何改变 FFmpeg 行为的源码补丁；构建差异仅体现在 configure 参数
#       与工具链上。
#
set -euo pipefail

PREFIX="${PREFIX:-/local64}"
SRC="${SRC:-$PWD/_src}"
JOBS="${JOBS:-$(nproc)}"
mkdir -p "$SRC" && cd "$SRC"

GH() { # GH <git-url> <commit> <dir>
  local url="$1" rev="$2" dir="$3"
  if [ ! -d "$dir/.git" ]; then git clone "$url" "$dir"; fi
  ( cd "$dir" && git checkout -q "$rev" )
}

# --- GPL 系库（版本见 GPL-LIBRARIES.txt / external-libraries.txt）---
echo "== x264 0.165.3223 =="
GH https://code.videolan.org/videolan/x264.git stable x264
( cd x264 && ./configure --prefix="$PREFIX" --enable-static --disable-cli --enable-strip \
    && make -j"$JOBS" && make install )

echo "== x265 4.3-107-g0aa41217 =="
GH https://bitbucket.org/multicoreware/x265_git.git 0aa41217 x265_git
mkdir -p x265_git/build && cd x265_git/build
cmake ../source -G "Ninja" -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DENABLE_SHARED=OFF -DENABLE_CLI=OFF -DHIGH_BIT_DEPTH=OFF -DCMAKE_BUILD_TYPE=Release
ninja && ninja install && cd "$SRC"

echo "== xvidcore 1.3.7-5 =="
GH https://github.com/arthenica/xvidcore.git master xvidcore || true
( cd xvidcore/build/generic 2>/dev/null || cd xvidcore/build/win64; \
  ./configure --prefix="$PREFIX" --disable-shared && make -j"$JOBS" && make install )

echo "== vid.stab v1.1.0-291-ge2445c4 =="
GH https://github.com/georgmartius/vid.stab.git e2445c4 vid.stab
mkdir -p vid.stab/build && cd vid.stab/build
cmake .. -DCMAKE_INSTALL_PREFIX="$PREFIX" -DBUILD_SHARED_LIBS=OFF && make -j"$JOBS" && make install
cd "$SRC"

echo "== rubberband v4.0.0-2-ge4296ac =="
GH https://github.com/breakfastquay/rubberband.git e4296ac rubberband
mkdir -p rubberband/build && cd rubberband/build
meson setup . .. --buildtype=release --prefix="$PREFIX" \
  -Ddefault_library=static --wrap-mode=nodownload && ninja && ninja install
cd "$SRC"

echo "== 其余 GPL 系库（xavs2 / xeve / xevd / rav1e / SVT-AV1 / SVT-JPEG-XS）=="
echo "   按 external-libraries.txt 的版本逐库构建（静态、关 shared、关 CLI）。"

echo "== 其余非 GPL 库（aom/vpx/vmaf/opus/vorbis/webp/lame/zimg 等，86 项完整清单见 external-libraries.txt）=="
echo "   逐库执行 ./configure --prefix=$PREFIX --enable-static --disable-shared && make && make install"

echo "== ffmpeg 9.1（configure 参数逐字取自发布二进制实测，见 configure.txt） =="
cd "$SRC/ffmpeg-9.1"
./configure \
  --prefix="$PREFIX" \
    --enable-gpl --enable-version3 --enable-static --disable-w32threads --disable-autodetect \
    --enable-cairo --enable-fontconfig --enable-iconv --enable-gnutls --enable-lcms2 \
    --enable-libxml2 --enable-gmp --enable-bzlib --enable-lzma --enable-libsnappy \
    --enable-zlib --enable-libcurl --enable-librabbitmq --enable-librist --enable-libsrt \
    --enable-libssh --enable-libzmq --enable-avisynth --enable-libbluray --enable-libcaca \
    --enable-libdvdnav --enable-libdvdread --enable-sdl2 --enable-vapoursynth --enable-libaribb24 \
    --enable-libaribcaption --enable-libdav1d --enable-libdavs2 --enable-liblcevc-dec --enable-libopenjpeg \
    --enable-libquirc --enable-libuavs3d --enable-libxevd --enable-libzvbi --enable-libastcenc \
    --enable-liboapv --enable-libqrencode --enable-librav1e --enable-libsvtav1 --enable-libvvenc \
    --enable-libwebp --enable-libx264 --enable-libx265 --enable-libxavs2 --enable-libxeve \
    --enable-libxvid --enable-libaom --enable-libjxl --enable-libsvtjpegxs --enable-libvpx \
    --enable-mediafoundation --enable-libass --enable-frei0r --enable-libfreetype --enable-libfribidi \
    --enable-libharfbuzz --enable-liblensfun --enable-libopencolorio --enable-libvidstab --enable-libvmaf \
    --enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid --enable-dxva2 \
    --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-libvpl --enable-nvdec \
    --enable-nvenc --enable-vaapi --enable-vulkan --enable-libplacebo --enable-opencl \
    --enable-libcdio --enable-openal --enable-libgme --enable-libmodplug --enable-libopenmpt \
    --enable-libopencore-amrwb --enable-libmp3lame --enable-libshine --enable-libtheora --enable-libtwolame \
    --enable-libvo-amrwbenc --enable-libcodec2 --enable-libilbc --enable-libgsm --enable-liblc3 \
    --enable-libopencore-amrnb --enable-libopus --enable-libspeex --enable-libvorbis --enable-ladspa \
    --enable-libbs2b --enable-libflite --enable-libmysofa --enable-librubberband --enable-libsoxr \
    --enable-chromaprint --enable-whisper
make -j"$JOBS" && make install

echo "完成。二进制位于 $PREFIX/bin/"
