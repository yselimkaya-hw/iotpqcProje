#!/usr/bin/env bash
# Python sanal ortamını (.venv) kurar, liboqs'u kaynaktan derleyip .local/ içine yükler.
# sudo GEREKTİRMEZ; proje klasörünün dışında hiçbir şeyi değiştirmez.
# Kullanım: scripts/install_liboqs.sh
set -euo pipefail

LIBOQS_VERSION="0.17.0"   # requirements.txt'teki liboqs-python sürümüyle aynı olmalı
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
PREFIX="$ROOT/.local"

for tool in git gcc python3; do
    command -v "$tool" >/dev/null || { echo "HATA: '$tool' kurulu değil." >&2; exit 1; }
done

echo "== 1/3 Python ortamı: $VENV"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$ROOT/requirements.txt"

# cmake, ninja'yı PATH üzerinden bulur; ikisi de .venv içinde.
export PATH="$VENV/bin:$PATH"

# Kurulu sürüm doğruysa ve son eklenen algoritmayı içeriyorsa yeniden derleme.
CONFIG_H="$PREFIX/include/oqs/oqsconfig.h"
if grep -qs "OQS_VERSION_TEXT \"$LIBOQS_VERSION\"" "$CONFIG_H" \
        && grep -qs "define OQS_ENABLE_SIG_falcon_padded_512 1" "$CONFIG_H"; then
    echo "== liboqs $LIBOQS_VERSION zaten kurulu, derleme atlandı."
else
    # Kaynak kod geçici klasörde durur, script bitince silinir.
    BUILD_DIR="$(mktemp -d)"
    trap 'rm -rf "$BUILD_DIR"' EXIT

    echo "== 2/3 liboqs $LIBOQS_VERSION indiriliyor"
    git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$LIBOQS_VERSION" \
        https://github.com/open-quantum-safe/liboqs "$BUILD_DIR/liboqs"

    echo "== 3/3 liboqs derleniyor"
    # BUILD_SHARED_LIBS : Python ctypes ile .so yükler, statik kütüphane işe yaramaz
    # OQS_BUILD_ONLY_LIB: liboqs'un kendi testlerini derleme (daha hızlı)
    # OQS_MINIMAL_BUILD : yalnızca projedeki algoritmalar (hepsini derlemek dakikalar sürer)
    # INSTALL_LIBDIR    : her dağıtımda lib/ olsun (bazılarında lib64/ olur)
    cmake -S "$BUILD_DIR/liboqs" -B "$BUILD_DIR/build" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DBUILD_SHARED_LIBS=ON \
        -DOQS_BUILD_ONLY_LIB=ON \
        -DOQS_MINIMAL_BUILD="SIG_falcon_512;SIG_falcon_padded_512;SIG_ml_dsa_44;SIG_ml_dsa_65;SIG_slh_dsa_pure_sha2_128s" \
        -DCMAKE_INSTALL_LIBDIR=lib \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" >/dev/null
    cmake --build "$BUILD_DIR/build" --target install >/dev/null
fi

echo "Tamam. Denemek için: .venv/bin/python scripts/check_signatures.py"
