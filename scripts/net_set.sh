#!/usr/bin/env bash
# netem ile gecikme, kayıp ve bant genişliği ayarlar. Değerler HER YÖN İÇİN ayrı uygulanır.
#
# Kullanım:
#   sudo scripts/net_set.sh --delay 20ms --loss 5 --rate 250kbit --seed 42
#   sudo scripts/net_set.sh --clear          # bütün kısıtları kaldır
#
#   --delay  tek yön gecikme (us, ms, s)       varsayılan 0ms
#   --loss   tek yön kayıp, yüzde (0-100)      varsayılan 0
#   --rate   bant genişliği (kbit, mbit) ya da "none" (sınırsız)
#            varsayılan 250kbit: IEEE 802.15.4'ün 2.4 GHz'deki nominal hızı
#   --seed   kayıp dizisinin tohumu            varsayılan 1
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/net_common.sh"

DELAY="0ms"; LOSS="0"; RATE="250kbit"; SEED="1"; CLEAR=0
while [ $# -gt 0 ]; do
    case "$1" in
        --clear) CLEAR=1; shift ;;
        --delay|--loss|--rate|--seed)
            [ $# -ge 2 ] || die "$1 bir değer ister"
            case "$1" in
                --delay) DELAY="$2" ;;
                --loss)  LOSS="$2" ;;
                --rate)  RATE="$2" ;;
                --seed)  SEED="$2" ;;
            esac
            shift 2 ;;
        *) die "bilinmeyen seçenek: $1 (kullanım için dosyanın başına bakın)" ;;
    esac
done

# Yanlış birimle sessizce yanlış deney yapmamak için değerleri baştan kontrol et.
[[ "$DELAY" =~ ^[0-9]+(\.[0-9]+)?(us|ms|s)$ ]] || die "geçersiz --delay: $DELAY (örnek: 20ms)"
[[ "$LOSS" =~ ^(100|[0-9]{1,2}(\.[0-9]+)?)$ ]] || die "geçersiz --loss: $LOSS (0-100, % işareti olmadan)"
[[ "$RATE" =~ ^([1-9][0-9]*(kbit|mbit)|none)$ ]] || die "geçersiz --rate: $RATE (örnek: 250kbit)"
[[ "$SEED" =~ ^[0-9]+$ ]] || die "geçersiz --seed: $SEED"

require_root
ns_exists "$NS_S" && ns_exists "$NS_G" || die "ağ kurulu değil. Önce: sudo scripts/net_up.sh"

# İki yöne ve her deneye birbirinden bağımsız ama tekrarlanabilir tohum türet.
# Aynı tohum iki yönde aynı paketleri düşürürdü; kayıplar bağımsız olmazdı.
derive_seed() { echo $((16#$(printf '%s' "$SEED:$1" | sha256sum | cut -c1-8))); }

# netem yalnızca arayüzden ÇIKAN paketlere etki eder. İki yön için iki uca da kurulur.
# Tohum, namespace adından değil rolden (sensor/gateway) türetilir: paralel ölçümde sonuç
# hangi işçinin çalıştırdığına bağlı olmasın.
apply() {  # apply <namespace> <arayüz> <rol>
    # Önce sil: kayıp dizisi ve sayaçlar baştan başlasın, eski ayar kalmasın.
    ip netns exec "$1" tc qdisc del dev "$2" root 2>/dev/null || true
    [ "$CLEAR" -eq 1 ] && return
    local rate_args=()
    [ "$RATE" != "none" ] && rate_args=(rate "$RATE")
    # limit: kuyruk taşması istemediğimiz ek kayıp yaratmasın diye büyük tutulur.
    ip netns exec "$1" tc qdisc add dev "$2" root netem limit 10000 \
        delay "$DELAY" loss random "$LOSS%" seed "$(derive_seed "$3")" "${rate_args[@]}"
}
apply "$NS_S" "$IF_S" sensor
apply "$NS_G" "$IF_G" gateway

if [ "$CLEAR" -eq 1 ]; then
    echo "Kısıtlar kaldırıldı."
else
    echo "Her yön için: gecikme=$DELAY kayıp=%$LOSS hız=$RATE (seed=$SEED)"
fi
