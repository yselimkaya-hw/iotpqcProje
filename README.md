# Kayıplı IoT bağlantılarında PQC imzalı veri iletimi

Bitirme projesi (sürüm `v1.0-bitirme`). Bir IoT sensörü B adet okumayı tek bir post-kuantum imzayla imzalar ve
802.15.4/6LoWPAN tarzı küçük parçalar hâlinde kayıplı bir bağlantıdan gönderir. Tek bir parça kaybolursa
mesajın tamamı yeniden gönderilir. Proje şu soruları inceler (ayrıntı: [CLAUDE.md](CLAUDE.md)):

1. İmza algoritması, batch boyutu, kayıp ve gecikme; teslim gecikmesini ve başarıyı nasıl etkiliyor?
2. Analitik model (n = ⌈(Bd+s)/f⌉, q = (1−p)^(n+1)) ölçümleri ne kadar iyi açıklıyor?
3. Modele dayalı (algoritma, B) seçici ne kazandırıyor ve sensörde çalışabilir mi?
4. Cihaz RAM'i seçimi nasıl kısıtlıyor?
5. Uyarlamalı seçici, kayıp enjekte eden bir saldırgana (downgrade) karşı nasıl korunur?

Algoritmalar: Falcon-512, ML-DSA-44, ML-DSA-65, SLH-DSA-SHA2-128s; referans Ed25519.
**Bütün bulgular, tablolar ve sınırlılıklar: [results/SUMMARY.md](results/SUMMARY.md).**
Rapor: [report/rapor.docx](report/rapor.docx) (ve `.odt`), LaTeX kaynağı `report/`.

## Klasör yapısı

| Klasör | İçerik |
|---|---|
| `src/` | Python modülleri: imzalar, protokol (v1 ve v2), sensör, ağ geçidi, analitik model (`src/model/`), seçici, uyarlamalı seçici, demo bileşenleri |
| `scripts/` | Komut satırı araçları: kurulum, ağ emülasyonu, ölçüm koşucuları, analizler, şekiller, rapor üretimi |
| `configs/` | Deney ayarları (YAML/TOML): ızgara, kampanyalar, cihaz, senaryolar, demo, downgrade deneyi |
| `data/` | Ham ölçümler (`raw*/`, yapılandırma başına bir klasör) ve Falcon imza boyutu dağılımı; repoda |
| `results/` | Özet (`SUMMARY.md`), sonuç CSV'leri ve makale şekilleri (`figures/paper/`) repoda; diğer çıktılar git'e girmez |
| `firmware/` | Cortex-M4 tarafı: bellek ölçümü ve analitik seçicinin C sürümü, QEMU'da ([firmware/README.md](firmware/README.md)) |
| `report/` | Rapor: LaTeX bölümleri, kaynakça, Word/ODT çıktısı, jüri soruları |
| `docs/` | Tasarım notları (demo ve downgrade planı) |
| `tests/` | Testler (`pytest`) |

## 1. Kurulum

Gerekenler: Linux, Python 3.11+, `git`, `gcc`, OpenSSL geliştirme dosyaları, `iproute2`, `iputils` (ping).
İsteğe bağlı: LibreOffice (raporun ODT'si ve kontrol PDF'i), `arm-none-eabi-gcc` ve `qemu-system-arm` (firmware),
`pdftoppm`/`pdfinfo` (poppler; rapor kontrolü).

```bash
scripts/install_liboqs.sh                 # sudo gerekmez
.venv/bin/python -m pytest                # kurulumu doğrula
```

Script sırasıyla:

1. `.venv/` içinde bir Python ortamı kurar ve `requirements.txt`'teki paketleri yükler
   (`cmake`, `ninja` ve rapor için pandoc'u getiren `pypandoc_binary` da buradadır, sisteme kurulmaz).
2. liboqs 0.17.0 kaynağını geçici bir klasöre indirir.
3. Yalnızca projedeki PQC algoritmalarını derler ve sonucu `.local/` içine koyar.

Kaldırmak için `.venv/` ve `.local/` klasörlerini silmek yeterlidir.

**sudo kuralı:** ağ namespace'i ve `tc` gerektiren her şey (ölçüm ızgarası, kampanyalar, demo ve downgrade
deneyinin netns modu) `sudo` ile çalışır; Python yolu `.venv/bin/python` olmalıdır. Analizler, benzetimler,
şekiller, loopback demo ve rapor sudo gerektirmez.

## Sonuçları yeniden üretme

Ham ölçümler `data/` altında repodadır; analizler ölçüm yapmadan yeniden çalıştırılabilir. Seed'ler sabittir:
aynı komut aynı CSV'leri üretir. Ayrıntılar aşağıdaki numaralı bölümlerdedir.

| Adım | Komut | Ürettiği | sudo | Süre |
|---|---|---|---|---|
| Ölçüm ızgarası (RQ1, RQ2) | `scripts/run_grid.py` (bölüm 6) | `data/raw/`, `results/grid_summary.csv` | evet | `--dry-run` tahmin eder |
| Ölçüm kampanyaları | `scripts/run_grid.py --grid configs/runs_*.yaml` (bölüm 8) | `data/raw_*/` | evet | 0,1-2,6 saat/kampanya |
| Model doğrulaması (RQ2) | `scripts/analyze_model.py` | `results/model_vs_measured.csv`, `results/figures/success_rate.pdf`, `latency_scatter.pdf` | hayır | ~15 s |
| Kuyruk doğrulaması | `scripts/analyze_queue.py [--grid configs/runs_long.yaml]` | `results/queue_*.csv`, `queue_*.pdf` | hayır | ~1 dk |
| Sınır, uç koşu, Falcon | `analyze_boundary.py`, `analyze_repeats.py`, `compare_falcon.py`, `analyze_falcon_padded.py` | `boundary_check.csv`, `repeat_outlier.csv`, `falcon_*.csv` | hayır | saniyeler |
| Seçici (RQ3, RQ4) | `scripts/select_report.py` | `results/selection.csv`, `no_option.csv`, geçiş haritaları | hayır | ~1 dk |
| Sabit seçimler, karar ağacı (RQ3) | `compare_baselines.py`, `train_tree.py` | `results/baseline_*.csv`, `results/tree_evaluation.csv`, `firmware/selector/tree_data.h` | hayır | ~1 dk |
| Sensörde seçici, RAM (RQ3, RQ4) | `firmware/bench/fetch.sh`, `scripts/measure_firmware.py`, `scripts/onboard_model.py` | `results/firmware_*.csv`, `results/onboard_model.csv` | hayır | dakikalar |
| Downgrade benzetimi (RQ5) | `scripts/simulate_adaptive.py` | `results/adaptive_simulation.csv`, `adaptive_energy_cap.pdf` | hayır | ~4 dk |
| Downgrade deneyi, loopback | `scripts/downgrade_experiment.py` (bölüm 9) | `results/downgrade_experiment_loopback.csv`, `downgrade_vs_simulation_loopback.csv` | hayır | ~36 dk |
| Downgrade deneyi, netns | `scripts/downgrade_experiment.py --mode netns ...` (bölüm 9) | `..._netns.csv` | evet | ~36 dk |
| Darbeli saldırı tekrarı | `downgrade_experiment.py --repeat [--mode netns ...]` | `results/downgrade_repeat_*.csv` | netns: evet | ~25 dk/mod |
| Makale şekilleri | `scripts/paper_figures.py` (yukarıdakilerden sonra) | `results/figures/paper/{tr,en,png}/` | hayır | ~10 s |
| Rapor | `scripts/build_docx.sh` (bölüm 10) | `report/rapor.docx`, `report/rapor.odt` | hayır | ~30 s |

Bütün komutlar `.venv/bin/python scripts/...` biçiminde, proje kökünden çalıştırılır.

## 2. İmza kontrolü

```bash
.venv/bin/python scripts/check_signatures.py
```

Her algoritma için anahtar üretir, imzalar, doğrular ve boyutları yazdırır. Örnek çıktı (byte):

| Algoritma | Açık anahtar | İmza |
|---|---|---|
| Falcon-512 | 897 | değişken, ort. 655 (ölçülen 646-665, üst sınır 752) |
| Falcon-padded-512 | 897 | sabit 666 |
| ML-DSA-44 | 1312 | 2420 |
| ML-DSA-65 | 1952 | 3309 |
| SLH-DSA-SHA2-128s | 32 | 7856 |
| Ed25519 (referans) | 32 | 64 |

- Ed25519 liboqs'ta bulunmadığı için `cryptography` paketinden gelir.
- Falcon-512 imzasının boyutu her imzada biraz değişir. Bu yüzden aynı B ve f ile bazı mesajlar
  7, bazıları 8 parça olabilir. Model, `data/signature_sizes/Falcon-512.csv` içindeki 100.000
  imzalık dağılımı kullanır. Yeniden ölçmek için: `scripts/measure_signature_sizes.py`.

## 3. Ağ emülasyonu (sudo gerekir)

Namespace oluşturmak ve `tc` ayarlamak root yetkisi ister, bu yüzden aşağıdaki scriptler
`sudo` ile çalıştırılır. Yalnızca `sensor` ve `gateway` namespace'lerini etkiler; bilgisayarın
kendi ağ bağlantısına dokunmaz.

```
[sensor] veth-s 10.0.0.1  <---- veth ---->  10.0.0.2 veth-g [gateway]
```

```bash
sudo scripts/net_up.sh                                                    # kur
sudo scripts/net_set.sh --delay 20ms --loss 5 --rate 250kbit --seed 42    # ayarla
sudo scripts/net_set.sh --clear                                           # kısıtları kaldır
sudo scripts/net_down.sh                                                  # sil
```

Tasarım kararları:

- **Değerler tek yön içindir.** netem yalnızca arayüzden çıkan paketlere etki eder, bu yüzden
  veth'in iki ucuna da kurulur. `--loss 5`, gidişte %5 ve dönüşte %5 kayıp demektir; analitik
  modeldeki `p` budur.
- **Seed.** `--seed` değerinden iki yön için iki farklı tohum türetilir. Aynı seed ve aynı paket
  sırası aynı kayıpları verir, ama iki yönün kayıpları birbirinden bağımsızdır.
- **Statik ARP, kapalı IPv6.** Aksi halde bu paketler de kayba uğrar ve ölçümü bozar.
- **Varsayılan hız 250 kbit/s**, 802.15.4'ün nominal hızıdır. netem, 14 byte'lık Ethernet
  başlığını da sayar. 802.15.4'ün kendi çerçeve yapısı ve kanal erişimi (CSMA/CA) emüle edilmez.

## 4. Ağ kontrolü (sudo gerekir)

```bash
sudo scripts/net_up.sh
sudo python3 scripts/check_network.py
sudo scripts/net_down.sh
```

`configs/network_check.toml` içindeki senaryoları uygular, ping ile ölçer ve sonuçları
`results/network_check.csv` dosyasına yazar. Her senaryoda şunlar kontrol edilir:

| Kontrol | Beklenen değer |
|---|---|
| Ortalama RTT | `2 * (gecikme + paket_boyutu / hız)`, ±1 ms |
| Ping kaybı | `1 - (1-p)^2`, çünkü istek de cevap da kaybolabilir (p = %5 için %9,75) |
| Her yönün kaybı (`tc` sayaçları) | `p` |

Kayıp rastgele olduğu için ölçülen değer beklenene tam eşit çıkmaz. Fark, binom dağılımının 3
standart sapmasından küçükse kontrol geçer.

## 5. İletim deneyi (sudo gerekir)

```bash
sudo scripts/net_up.sh
sudo .venv/bin/python scripts/run_experiment.py configs/transport_lossless.toml   # netem yok
sudo .venv/bin/python scripts/run_experiment.py configs/transport_loss10.toml     # %10 kayıp
sudo scripts/net_down.sh
```

Her biri yaklaşık 2,7 dakika sürer (200 mesaj x 8 okuma x 100 ms). Burada `sudo python3` değil
`.venv/bin/python` gerekir, çünkü imza kütüphaneleri `.venv` içindedir.

### Protokol

```
mesaj = okuma_1 | ... | okuma_B | imza                                  (B*d + s byte)
parça = tür 1 | algoritma 1 | mesaj ID 4 | deneme 1 | indeks 2 | toplam 2 | B 2 | veri (en fazla f)
ACK   = tür 1 | mesaj ID 4 | deneme 1
```

- `f` yalnızca veridir; 13 byte'lık başlık buna dahil değildir.
- İmza; algoritma, mesaj ID, B ve d alanlarını da kapsar. Bu alanlar mesajda ek yer kaplamaz.
- Alıcı farklı denemelerin parçalarını birleştirmez. Tek parça bile eksikse deneme başarısızdır.
- Alıcı yalnızca imza geçerliyse ACK gönderir. ACK'in kendisi imzalı değildir.
- Gönderen, denemenin başından itibaren `n * (f + 13 + 42) * 8 / hız + timeout_ms` kadar bekler.
  İlk terim parçaların hatta basılma süresidir (42 = Ethernet + IP + UDP başlıkları).
- Okumalar, önceki mesaj hâlâ gönderilirken de üretilmeye devam eder.

### Çıktılar: `results/<config adı>/`

| `messages.csv` sütunu | Anlamı |
|---|---|
| `first_reading_ns`, `send_times_ns`, `ack_ns` | İlk okumanın üretimi, her denemenin başlangıcı, ACK'in gelişi (monotonik saat) |
| `attempts`, `bytes_sent` | Deneme sayısı; bütün denemelerde gönderilen UDP verisi (başlık dahil, alttaki 42 byte hariç) |
| `success` | Gönderen ACK aldı mı |
| `receiver_valid` | Alıcıda imza sonucu. Boşsa mesaj hiç tamamlanmadı |
| `queue_wait_ms` | Batch hazır olduktan sonra önceki mesajın bitmesini bekleme |
| `latency_mean_ms` | Mesajdaki okumaların ortalama gecikmesi |

`readings.csv` her okumanın gecikmesini içerir: ACK'in geldiği an eksi okumanın üretildiği an.
Teslim edilemeyen okumalarda gecikme boştur. Bu yüzden gecikme her zaman başarı oranıyla birlikte
verilmelidir. `success` False iken `receiver_valid` True ise mesaj ulaşmış, ACK'leri kaybolmuştur.

İmzalama ve doğrulama süreleri bu bilgisayarda ölçülür, gerçek bir IoT cihazını temsil etmez.

## 6. Ölçüm ızgarası (sudo gerekir)

`configs/grid.yaml` içindeki bütün kombinasyonları (1400 yapılandırma, 30'ar mesaj) çalıştırır.
`net_up.sh` gerekmez; her paralel işçi kendi namespace çiftini kurar ve kaldırır.

```bash
.venv/bin/python scripts/run_grid.py --dry-run      # sayı ve süre tahmini
sudo .venv/bin/python scripts/run_grid.py           # başlat ya da kaldığı yerden devam et
.venv/bin/python scripts/summarize.py               # özeti yeniden üret (ölçüm sürerken de olur)
```

- **Durdurma ve devam:** Ctrl-C ile durdurulabilir. Aynı komut tamamlananları atlar; o sırada
  yarım kalan yapılandırmalar baştan ölçülür.
- **Parametre değişirse** koşucu eski ve yeni sonuçları karıştırmaz, hata verip durur.
- **Seed:** Her yapılandırmanın seed'i ana seed ve adından türetilir.
- **Zaman aşımı:** `timeout_ms = 2 * gecikme + 50`; parçaların hatta basılma süresi ayrıca eklenir.
- `--workers` paralel işçi sayısını, `--limit N` yalnızca N yapılandırma çalıştırmayı sağlar.

### Özet tablo: `results/grid_summary.csv`

| Sütun | Anlamı |
|---|---|
| `latency_mean_ms`, `latency_median_ms`, `latency_p95_ms` | Teslim edilen okumaların gecikmesi |
| `latency_no_queue_mean_ms` | Önceki mesajın bitmesini bekleme hariç gecikme |
| `success_rate`, `attempts_mean` | Mesaj başarı oranı ve ortalama deneme (başarısızlar dahil) |
| `bytes_per_reading` | Gönderilen UDP verisi / üretilen okuma |
| `bytes_per_delivered_reading` | Gönderilen UDP verisi / teslim edilen okuma |
| `deadline_miss_rate` | Deadline'ı aşan **veya hiç teslim edilmeyen** okumaların oranı |
| `deadline_miss_no_queue_rate` | Aynı oran, önceki mesajı bekleme süresi çıkarılarak |
| `late_rate` | Yalnızca teslim edilip deadline'ı aşanların oranı |
| `utilization`, `overloaded` | Ortalama gönderim süresi / batch'in dolma süresi; 1'den büyükse ağ yetişemiyor |
| `model_success`, `model_attempts` | Analitik modelin öngörüsü |

Aşırı yüklü yapılandırmalarda kuyruk sürekli büyür, bu yüzden `latency_mean_ms` gönderilen mesaj
sayısına bağlıdır. Yapılandırmaları karşılaştırırken `latency_no_queue_mean_ms` kullanılmalıdır.

Deadline varsayılan olarak 2000 ms'dir ve yalnızca özette kullanılır; başka bir değer için
`scripts/summarize.py --deadline-ms 5000` yeterlidir, ölçümü tekrarlamak gerekmez.

## 7. Analitik model ve ölçümle karşılaştırma (sudo gerekmez)

```bash
.venv/bin/python scripts/analyze_model.py             # Türkçe grafikler: results/figures/
.venv/bin/python scripts/analyze_model.py --lang en   # İngilizce: results/figures/en/
```

Izgaranın tamamının ölçülmüş olmasını gerektirir. Formüller ve türetimleri
`src/model/analytic.py` içinde açıklanır. Model, önceki mesajın bitmesini bekleme (kuyruk)
süresini **içermez**. Bu yüzden grafikler kuyruk hariç ölçümle karşılaştırır; kuyruğun etkisi
`latency_scatter.pdf` içinde görülür.

| Dosya | İçerik |
|---|---|
| `success_rate.pdf` | Başarı oranı (dört gecikme birleştirilmiş, nokta başına 120 mesaj, %95 güven aralığı) |
| `latency_f50.pdf`, `latency_f100.pdf` | Teslim edilen okumaların ortalama gecikmesi, logaritmik eksen |
| `deadline_f50.pdf`, `deadline_f100.pdf` | Deadline ihlal oranı (teslim edilmeyenler dahil) |
| `latency_scatter.pdf` | Tahmin ve ölçüm, kuyruk hariç ve dahil (en az 10 teslim) |
| `../model_vs_measured.csv` | Yapılandırma başına bütün ölçüm ve tahminler |

İmza boyutu, imzalama ve doğrulama süresi modele ölçülen ortalamalar olarak verilir; gecikmeye
uydurulan bir parametre yoktur.

## 8. Kuyruk, cihaz modeli ve seçici

### Ölçüm kampanyaları (sudo gerekir)

| Dosya | Amaç | Tahmini süre |
|---|---|---|
| `configs/runs_service_f98.yaml` | f = 98 için servis süresi örnekleri | 1,5 saat |
| `configs/runs_boundary.yaml` | Başarısı %95-99,9 olanlarda 2000 mesajlık başarı ölçümü | 1,4 saat |
| `configs/runs_long.yaml` | T_s = 100 ms, yük 0,7-1,0 arası, 1000 mesaj | 2,6 saat |
| `configs/runs_validate_1s.yaml` | T_s = 1 s'de kuyruk hesabının doğrulanması | 0,4 saat |
| `configs/runs_falcon_padded.yaml` | Sabit uzunluklu Falcon'un 8 koşulda doğrulanması (`analyze_falcon_padded.py`) | 10 dakika |
| `configs/runs_repeat_outlier.yaml` | 1 s doğrulamasındaki uç koşunun 10 seed ile tekrarı | 6 dakika (`--workers 10`) |

```bash
sudo systemd-inhibit --what=sleep:idle:handle-lid-switch .venv/bin/python scripts/run_grid.py \
    --grid configs/runs_service_f98.yaml configs/runs_boundary.yaml \
           configs/runs_long.yaml configs/runs_validate_1s.yaml
```

Yarıda kesilirse aynı komut kaldığı yerden devam eder. Ham veriler `data/raw_*/` altına yazılır.

**f neden 98?** 802.15.4 çerçevesi en fazla 127 byte'tır: 11 (MAC) + 5 (6LoWPAN parça başlığı) +
13 (bizim başlığımız) + 98. f = 100 bu sınırı 2 byte aşar. İlk ızgara (f = 100) modelin
doğrulanması için geçerlidir; seçici ve yeni ölçümler f = 50 ve 98 kullanır.

### Analiz (sudo gerekmez)

```bash
.venv/bin/python scripts/select_report.py      # seçimler, çözümsüz koşullar, haritalar
.venv/bin/python scripts/analyze_queue.py      # kararlılık ve kuyruk, ilk ızgarayla
.venv/bin/python scripts/compare_falcon.py     # değişken ve sabit uzunluklu Falcon
.venv/bin/python scripts/compare_selections.py ONCE.csv SONRA.csv   # seçim nerede değişti
# Kampanyalar bitince:
.venv/bin/python scripts/analyze_boundary.py
.venv/bin/python scripts/analyze_queue.py --grid configs/runs_long.yaml
.venv/bin/python scripts/analyze_queue.py --grid configs/runs_validate_1s.yaml \
    --samples configs/runs_service_f98.yaml
.venv/bin/python scripts/analyze_optimism.py   # sınırdaki küçük sapmanın sebebi (~5 dakika)
.venv/bin/python scripts/analyze_repeats.py --predict   # uç koşu: ölçümden önce öngörü
.venv/bin/python scripts/analyze_repeats.py             # uç koşu: ölçüm ve model
# Duyarlılık: değişken uzunluklu Falcon; %99,5 başarı eşiği
.venv/bin/python scripts/select_report.py --exclude Falcon-padded-512 --results results/duyarlilik_degisken_falcon
.venv/bin/python scripts/select_report.py --min-success 0.995 --results results/duyarlilik_esik_995
# Araştırma sorusu 3: sabit seçimler ve kural; karar ağacı (firmware/selector/tree_data.h'yi de yazar)
.venv/bin/python scripts/compare_baselines.py
.venv/bin/python scripts/train_tree.py
# Analitik seçicinin sensörde çalıştırılması: C sürümü, Python ile uyum, QEMU'da komut sayısı (~10 s)
.venv/bin/python scripts/onboard_model.py
# Araştırma sorusu 5, ağsız ön benzetim ve enerji üst sınırı (tasarım: docs/demo_downgrade_plan.md, ~3 dk)
.venv/bin/python scripts/simulate_adaptive.py
.venv/bin/python scripts/hmac_ack_cost.py      # demo: HMAC'li ACK'in enerji maliyeti
# Makale şekilleri (yukarıdakiler tr ve en için çalıştıktan sonra)
.venv/bin/python scripts/paper_figures.py
```

- **Cihaz değerleri** `configs/device.yaml` içindedir, kaynaklarıyla birlikte. Hepsi geçicidir:
  imzalama cycle'ı ve stack'i pqm4'ten, akımlar datasheet'lerden gelir. `firmware/` ölçümleriyle
  değiştirilecektir. Ham bilgisayar ölçümleri (`sign_ms` sütunu) değiştirilmez.
- **Senaryolar** `configs/scenarios.yaml` içindedir. Deadline'lar varsayımdır.
- **Seçici** (`src/selector.py`) sırayla güvenlik tabanı, RAM, kararlılık, başarı ve deadline
  kısıtlarını uygular; kalanlar içinde okuma başına enerjisi en az olanı seçer.
- **Enerji** = (radyo byte'ı x E_byte + imzalama cycle'ı x E_cycle) / B. ACK beklerken alıcıyı açık
  tutma enerjisi ana hedefte yoktur; `enerji+dinleme` hedefi olarak ayrıca raporlanır.
- **Seçicinin kuyruğu** ölçülen servis örneklerinden değil model dağılımından hesaplanır: koşul
  başına 30 örnek, yük 1'e yakınken yetmez. `--samples` yalnızca bu karşılaştırma içindir.
- **Kararlı duruma ulaşmayan koşular** `queue_*.csv` içinde `steady_state = False` ile işaretlidir
  ve R² onlar dahil ve hariç ayrı raporlanır.
- **netem kayıplarının yeniden hesabı** (`src/netem_prng.py`): çekirdeğin rastgele sayı üretecini
  aynı seed ile çalıştırır. Ölçülen kayıpların yalnızca netem'den geldiğini ve bir sapmanın
  seed rastlantısı olup olmadığını gösterir.
- **Falcon:** ana sonuçlarda sabit uzunluklu Falcon-padded-512 (666 byte) kullanılır, çünkü cycle
  değeri bu uzunluğu üreten FN-DSA uygulamasından gelir. Değişken uzunluklu Falcon-512, aynı cycle
  varsayılarak ayrı karşılaştırılır. Aday listesi `configs/scenarios.yaml` içindeki `exclude` ile seçilir.
- **Kuyruk** (`src/model/queueing.py`): yük rho = E[S] / (B x T_s). rho >= 1 ise ortalama gecikme
  deney süresine bağlıdır; bu yapılandırmalar gecikme doğrulamasından çıkarılır.

| Çıktı | İçerik |
|---|---|
| `firmware/README.md`, `results/firmware_*.csv` | Cortex-M4 stack, flash ve statik RAM ölçümü (QEMU) |
| `results/SUMMARY.md` | **Bütün bulguların özeti, tablolar ve sınırlılıklar** |
| `results/figures/paper/` | Makale şekilleri (tr ve en) |
| `results/figures/crossover_map.pdf` | Ana şekil: kayıp ve E_byte/E_cycle oranına göre algoritma geçişi |
| `results/figures/crossover_all.pdf` | Aynı harita, bütün senaryolar |
| `results/figures/stability_*.pdf` | Kararlı ve uygulanabilir B aralıkları, senaryo başına |
| `results/figures/queue_grid.pdf` | Kuyruk büyümesi ve bekleme tahminleri |
| `results/falcon_variants.csv` | Sabit ve değişken uzunluklu Falcon: parça, başarı, enerji |
| `results/selection.csv`, `results/no_option.csv` | Bütün seçimler; uygun seçenek olmayan koşullar ve sebepleri |

## 9. Canlı demo: uyarlamalı seçici ve downgrade (loopback modu sudo gerektirmez, netns modu gerektirir)

Sensör her mesajdan önce (algoritma, B) seçer (`src/adaptive.py`); ağ geçidi tabanı, tazeliği ve imzayı
kontrol eder; saldırgan kaybı artırır. Protokol v2'dir (`src/protocol_v2.py`: HMAC'li ACK, tazelik, çok
tamponlu birleştirici); ölçümlerdeki v1 değişmez. Loopback modunda kayıp, gecikme (50 ms) ve hız sınırını
(250 kbit/s) aktarıcı (`src/relay.py`) uygular. Ayarlar `configs/demo.yaml`, kayıtlar `results/demo/<zaman>/`.

```bash
.venv/bin/python scripts/demo.py                 # taban 1: saldırıda Falcon'a (kategori 1) iner
.venv/bin/python scripts/demo.py --floor 2       # taban 2: iniş yok, enerji sınırlı yedek seçim
.venv/bin/python scripts/demo.py --attack elle   # saldırıyı tuşla aç/kapa (0 yok, 1 sürekli, 2 darbeli, 3 hedefli,
                                                 # 4 sahte ACK, 5 eski mesaj, 6 sahte parça)
.venv/bin/python scripts/demo.py --attack hedefli --cap yok --hysteresis off --no-screen
```

Protokol saldırıları (`--attack` ya da ekranda 4, 5, 6):

| Saldırı | Saldırgan ne yapar | v1'de | v2'de |
|---|---|---|---|
| `sahte_ack` | Her denemeye sahte etiketli ACK; denemelerin yarısında mesajı düşürür | Sensör teslim edildi sanar, mesaj sessizce kaybolur | Etiket tutmaz, ACK sayılıp yok sayılır |
| `tekrar` | Geçmiş, geçerli imzalı bir mesajı 2 s'de bir yeniden yollar | Ağ geçidi yine kabul eder | "eski" diye reddedilir |
| `sahte_parca` | Her denemenin ortasına başka deneme numaralı tek sahte parça | Tek tampon sıfırlanır, deneme boşa gider (`--buffers 1` ile görülür) | İki tampon dayanır |

```bash
.venv/bin/python scripts/demo.py --attack sahte_parca --buffers 1   # v1 birleştiricisi: okumalar kaybolur
.venv/bin/python scripts/demo.py --attack sahte_parca                # v2: etkisiz
```

**netns modu (sudo gerekir).** Sensör `sensor` namespace'inde, ağ geçidi ve saldırgan aktarıcı `gateway`
namespace'inde çalışır; gecikme, hız ve kayıp veth üzerindeki netem'dendir. Aktarıcı yalnızca saldırgandır:
kayıp saldırılarında netem'in kayıp oranını `tc qdisc change` ile değiştirir (kuyruk silinmez), hedefli ve
protokol saldırılarını kendisi yapar. Koşu bitince netem temizlenir, dosyalar kullanıcıya geri verilir.

```bash
sudo scripts/net_up.sh
sudo .venv/bin/python scripts/demo.py --mode netns              # diğer seçenekler loopback ile aynı
sudo scripts/net_down.sh
```

Zaman hızlandırılmıştır (stres senaryosu, T_s = 0,1 s, deadline 2 s). Bir koşu 300 s: 60 s saldırısız, 120 s
saldırı (%3 kayıp), 120 s dönüş. Ekran için terminal en az 100 x 32 olmalı. Bitince `ozet.json` yazılır:
tabanın altında gönderilen okuma oranı, enerji artışı, kaybolan ve geç okumalar, dönüş süresi.

**Etkileşimsiz downgrade deneyi.** Aynı bileşenler ekransız ve seed'li olarak koşar. Matris
`configs/downgrade_experiment.yaml` dosyasında: saldırı {sürekli, darbeli, hedefli} × taban {1, 2} ×
sınır {yok, 5×} × histerezis {kapalı, açık}. Buna dört protokol saldırısı koşusu eklenir. Toplam 28 koşu
var, her biri yaklaşık 305 s sürer. Dört paralel işçiyle toplam süre yaklaşık 36 dakika. Biten koşular
atlanır, böylece yarıda kalan deney kaldığı yerden sürer. Her koşulun sonucu, aynı ayarlarla yapılan ağsız
ön benzetimle (20 seed) karşılaştırılır.

```bash
.venv/bin/python scripts/downgrade_experiment.py --dry-run     # koşul listesi ve süre tahmini
.venv/bin/python scripts/downgrade_experiment.py               # loopback modu
# netns modu: işçi başına bir namespace çifti
for w in 0 1 2 3; do sudo NET_SUFFIX=-w$w scripts/net_up.sh; done
sudo .venv/bin/python scripts/downgrade_experiment.py --mode netns --net-suffixes=-w0,-w1,-w2,-w3
for w in 0 1 2 3; do sudo NET_SUFFIX=-w$w scripts/net_down.sh; done
```

Çıktılar:
- `results/downgrade_experiment_<mod>.csv`: koşu başına özet.
- `results/downgrade_vs_simulation_<mod>.csv`: ölçüm ile benzetim yan yana. Ölçüm, benzetim
  ortalamasından 2 standart sapmadan fazla saparsa `fark` sütununda işaretlenir.

**Tekrarlı ölçüm ve yeniden koşu.** Ana deney her koşulu bir kez koşar. İki ek seçenek var:

```bash
# --repeat: config'teki "repeat" koşulları (darbeli saldırı, taban 1) x 5 seed; önce netns, sonra loopback
sudo .venv/bin/python scripts/downgrade_experiment.py --repeat --mode netns --net-suffixes=-w0,-w1,-w2,-w3
.venv/bin/python scripts/downgrade_experiment.py --repeat
# --rerun: ana deneyden seçilen koşular, kendi seed'leriyle, --copies kez (varsayılan 2)
sudo .venv/bin/python scripts/downgrade_experiment.py --mode netns --net-suffixes=-w0,-w1,-w2,-w3 \
    --rerun darbeli_taban1_sinir5_histkapali,darbeli_taban1_sinir5_histacik
```

- `--repeat`: `results/downgrade_repeat_<mod>.csv` (koşu başına) ve `results/downgrade_repeat_comparison.csv`
  (koşul başına netns / loopback / benzetim, ortalama ± standart sapma; enerji oranı ortak paydayla da).
- `--rerun`: `results/downgrade_rerun_<mod>.csv`; ekrana ilk koşuyla yan yana yazar.
- netns modunda yazılan bütün dosyalar sudo'yu çağıran kullanıcıya geri verilir.

## 10. Rapor

`report/` altında IEEE dergi şablonunda (IEEEtran) Türkçe rapor var. Her bölüm `report/sections/` altında
ayrı bir dosyadır. Şekiller `results/figures/paper/tr/` klasöründen gelir. Metinde iki tür işaret bulunur:
- `[DOĞRULA]`: kontrol edilmesi gereken bilgi.
- `[KAYNAK: konu]`: eklenmesi gereken kaynak.

Jüri soruları `report/juri_sorulari.md` dosyasındadır.

**Word ve ODT sürümü** (sudo gerekmez): `report/rapor.docx` ve `report/rapor.odt` LaTeX kaynağından tek komutla
üretilir. Pandoc `.venv` içindeki `pypandoc_binary` paketinden gelir. ODT ve kontrol PDF'i için LibreOffice
gerekir.

```bash
scripts/build_docx.sh     # pandoc requirements.txt ile kurulur (pypandoc_binary)
```

Script şu işleri yapar:
- `scripts/report_docx.py`: bölüm, şekil, tablo ve denklem numaralarını düz metne çevirir.
- pandoc: denklemleri Word'ün düzenlenebilir formüllerine (OMML) çevirir. Atıfları `references.bib` ve
  `report/ieee.csl` ile oluşturur; bu stile yalnızca not alanı eklendi.
- `scripts/docx_filter.lua`: `[DOĞRULA]` ve `[KAYNAK]` işaretlerine sarı vurgu verir.
- `scripts/lo_export.py`: içindekileri güncelleyip ODT'ye ve PDF'e çevirir. ODT'de formüller LibreOffice
  Math nesnesidir.
- `scripts/check_docx.py`: şekil, formül, alt yazı, kaynakça ve kırık atıf sayılarını LaTeX'le karşılaştırır.

Biçim: Times New Roman 12 pt, 1,5 satır aralığı, 2,5 cm kenar boşluğu, başlıklar Heading 1/2/3 stilinde. Bölümün
şablonu `report/sablon.docx` adıyla konursa script onu kullanır. Şekiller `results/figures/paper/png/` altındaki
300 dpi PNG'lerdir (`scripts/paper_figures.py` üretir).

PDF'i LaTeX'ten derlemek için texlive gerekir (pdflatex, bibtex, IEEEtran, babel-turkish): `cd report && make`.

## Testler (sudo gerekmez)

```bash
.venv/bin/python -m pytest
```
