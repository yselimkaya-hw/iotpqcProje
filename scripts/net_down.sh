#!/usr/bin/env bash
# net_up.sh ile kurulan her şeyi kaldırır. Kurulu değilse hata vermez.
# Kullanım: sudo scripts/net_down.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/net_common.sh"
require_root

for ns in "$NS_S" "$NS_G"; do
    # Namespace silinince içindeki veth ve netem ayarları da silinir.
    if ns_exists "$ns"; then ip netns del "$ns"; echo "Silindi: $ns"; fi
done
