#!/bin/sh
# pqm4 ve mupq kaynaklarını sabit commit'lerden indirir (bir kez, internet gerekir).
# pqm4 commit'i configs/device.yaml'daki cycle ve stack değerlerinin alındığı commit'tir.
set -eu
cd "$(dirname "$0")"
PQM4=1e8dc49a41a51682a944db28d47ff71e6cc48696
MUPQ=9b966d8c9f7a1e6b7c45daf8eb9c88619c73a07e   # bu pqm4 commit'inin submodule'ü
[ -f deps/pqm4/mupq/common/fips202.c ] && { echo "Kaynaklar zaten var: deps/pqm4"; exit 0; }

mkdir -p deps
get() {   # depo adı, commit, beklenen sha256
    [ -f "deps/$1.tgz" ] || curl -sSfL --retry 3 -o "deps/$1.tgz" \
        "https://codeload.github.com/mupq/$1/tar.gz/$2"
    echo "$3  deps/$1.tgz" | sha256sum -c --quiet
}
get pqm4 $PQM4 e6f5c323ce8722021035057d7e22abd7f5db8fcef7ad23fefd0f09a10b6ae301
get mupq $MUPQ f6f47ae08baaa57da6146f6a453e8d7a6fcc3902b81e92bdf37e536c3187fc63
rm -rf deps/pqm4
mkdir -p deps/pqm4/mupq
tar xzf deps/pqm4.tgz -C deps/pqm4 --strip-components=1
tar xzf deps/mupq.tgz -C deps/pqm4/mupq --strip-components=1
echo "Hazır: deps/pqm4"
