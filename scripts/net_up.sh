#!/usr/bin/env bash
# sensor ve gateway namespace'lerini kurar ve bir veth çiftiyle birbirine bağlar.
# Kullanım: sudo scripts/net_up.sh
set -Eeuo pipefail   # -E: aşağıdaki ERR trap fonksiyon içindeki hatalarda da çalışsın
source "$(dirname "${BASH_SOURCE[0]}")/net_common.sh"
require_root

if ns_exists "$NS_S" || ns_exists "$NS_G"; then
    die "namespace zaten var. Önce: sudo scripts/net_down.sh"
fi

# Yarıda hata olursa arkada yarım kurulum bırakma. (Namespace silinince veth de silinir.)
trap 'ip netns del "$NS_S" 2>/dev/null || true; ip netns del "$NS_G" 2>/dev/null || true' ERR

ip netns add "$NS_S"
ip netns add "$NS_G"
# Sabit MAC: aşağıdaki statik ARP kayıtları her kurulumda aynı olsun.
ip link add "$IF_S" netns "$NS_S" address "$MAC_S" type veth \
    peer name "$IF_G" netns "$NS_G" address "$MAC_G"

# setup <namespace> <arayüz> <kendi IP'si> <karşı IP> <karşı MAC>
setup() {
    # IPv6 kapalı: kendiliğinden gönderdiği paketler kayıp sırasını ve sayaçları bozar.
    ip netns exec "$1" sysctl -qw net.ipv6.conf.all.disable_ipv6=1 \
                                  net.ipv6.conf.default.disable_ipv6=1
    ip -n "$1" addr add "$3/24" dev "$2"
    ip -n "$1" link set lo up
    ip -n "$1" link set "$2" up
    # Statik ARP: yoksa ARP paketleri de kaybolur ve ölçüme karışır.
    ip -n "$1" neigh replace "$4" lladdr "$5" dev "$2" nud permanent
}
setup "$NS_S" "$IF_S" "$IP_S" "$IP_G" "$MAC_G"
setup "$NS_G" "$IF_G" "$IP_G" "$IP_S" "$MAC_S"

echo "Kuruldu: $NS_S ($IP_S) <-> $NS_G ($IP_G)"
