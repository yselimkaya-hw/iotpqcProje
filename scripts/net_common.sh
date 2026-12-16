# Ağ scriptlerinin ortak ayarları. Doğrudan çalıştırılmaz, "source" edilir.
#
#   [sensor ns] veth-s 10.0.0.1  <------ veth ------>  10.0.0.2 veth-g [gateway ns]

# NET_SUFFIX: paralel ölçümde her işçi kendi namespace çiftini kullanır (sensor-w0, sensor-w1...).
# Boşsa adlar sensor ve gateway'dir. Çiftler birbirini görmediği için IP'ler aynı kalabilir.
NET_SUFFIX="${NET_SUFFIX:-}"
NS_S="sensor$NET_SUFFIX";   IF_S="veth-s";  IP_S="10.0.0.1";  MAC_S="02:00:00:00:00:01"
NS_G="gateway$NET_SUFFIX";  IF_G="veth-g";  IP_G="10.0.0.2";  MAC_G="02:00:00:00:00:02"

die() { echo "HATA: $*" >&2; exit 1; }

require_root() { [ "$(id -u)" -eq 0 ] || die "root yetkisi gerekli: sudo $0"; }

ns_exists() { ip netns list | grep -qE "^$1( |\$)"; }
