# Analiz özeti

Analiz 17 Aralık 2026'da donduruldu. Bu dosyadaki sayılar `results/` altındaki CSV'lerden ve analiz
scriptlerinin çıktılarından alınmıştır. Şekiller `results/figures/paper/tr/` (Türkçe) ve
`results/figures/paper/en/` (İngilizce) altındadır; aşağıda yalnızca dosya adları yazılır.

**Kurulum.** Sensör B okumayı (32 byte) tek imzayla gönderir. Tek parça kaybolursa mesajın tamamı
yeniden gönderilir (en fazla K = 10 deneme). Seçici; güvenlik tabanı, RAM, kararlılık (ρ < 1),
başarı (≥ %99) ve deadline (okumaların ≥ %99'u zamanında) kısıtlarını sağlayanlar içinde okuma başına
enerjisi en az olan (algoritma, B) çiftini seçer.

| Senaryo | Okuma aralığı T_s | Deadline (varsayım) |
|---|---|---|
| Stres | 0,1 s | 2 s |
| Endüstriyel | 1 s | 10 s |
| Yavaş izleme | 10 s | 60 s |
| Çevre izleme | 60 s | 600 s |

Her senaryoda 56 ağ koşulu vardır: tek yön kayıp p = 0, 1, 2, 5, 10, 15, 20 (%), gecikme D = 10, 50,
100, 200 ms, parça boyutu f = 50, 98 byte. Üç güvenlik tabanı ve üç RAM bütçesiyle toplam 2016 durum
eder; bunların 747'sinde bir seçim vardır, 1269'unda uygun seçenek yoktur.

**"Falcon" burada sabit uzunluklu Falcon-padded-512'dir (666 byte).** İmzalama süresinin alındığı
pqm4 uygulaması da 666 byte üretir. Değişken uzunluklu Falcon-512 ayrıca karşılaştırılmıştır (bulgu 7).

## 1. Ana bulgular

1. **Kategori 1 tabanında en iyi algoritma kayba göre değişiyor: düşük kayıpta ML-DSA-44, yüksek
   kayıpta Falcon.** 64 KB RAM ile çözümü olan 128 durumun 69'unda ML-DSA-44, 59'unda Falcon seçiliyor.
   Nominal cihazda ve f = 98'de Falcon'un başladığı kayıp:

   | Senaryo | D = 10 ms | 50 ms | 100 ms | 200 ms | Falcon'un üst sınırı |
   |---|---|---|---|---|---|
   | Stres | %2,25 | %1,5 | %0,875 | %0,25 | %8,625 / 4,75 / 2,625 / 0,875 (D sırasıyla) |
   | Endüstriyel | %2,625 | %2,125 | %1,375 | %0,375 * | %10,375 (D = 200'de %10,25) |
   | Yavaş izleme | %3,5 | %3,5 | %3,5 | %3,5 | %10,375 |
   | Çevre izleme | %3,375 | %3,375 | %3,375 | %3,375 | %10,375 |

   \* Bu panelde seçim daha yüksek kayıpta bir süre ML-DSA-44'e geri dönüyor. Harita adımı 0,125 puandır.

   Dayanak: `fig1_crossover_map.pdf` (endüstriyel), `figS2_crossover_all.pdf` (bütün senaryolar),
   `results/selection.csv`.

2. **Geçişin sebebi, ML-DSA-44'ün büyük batch'i kullanamaz hale gelmesi.** Stres senaryosunda ML-DSA-44
   geçiş noktasında uygulanabilirliğini tümüyle yitiriyor. Diğerlerinde kısıtlar B'yi küçültüyor
   (10 → 5 veya 5 → 2) ve okuma başına enerji sıçrıyor. Dayanak: `fig1_crossover_map.pdf`,
   `scripts/select_report.py` çıktısı.

3. **İki algoritmanın enerjisi farklı yerde harcanıyor.** Endüstriyel senaryo, D = 50 ms, f = 98, p = %2,
   B = 10: ML-DSA-44 okuma başına 1,54 mJ (%80'i radyo), Falcon 2,09 mJ (%84'ü imzalama). Bu yüzden
   kayıp, yani yeniden gönderim, ML-DSA-44'ü daha çok etkiliyor. En ucuz uygulanabilir B ile:

   | Kayıp p | ML-DSA-44 | Falcon |
   |---|---|---|
   | %0 | 1,00 mJ (B = 10) | 2,02 mJ (B = 10) |
   | %3 | 3,66 mJ (B = 5) | 2,13 mJ (B = 10) |
   | %5 | uygulanabilir değil | 2,24 mJ (B = 10) |
   | %10 | uygulanabilir değil | 11,23 mJ (B = 2) |

   Dayanak: `fig4_energy.pdf`, `results/energy_comparison.csv`, `results/energy_breakdown.csv`.

4. **Taban 2 ve 3'te algoritma seçimi koşula göre değişmiyor.** Çözümü olan her durumda taban 2'de
   ML-DSA-44, taban 3'te ML-DSA-65 seçiliyor. Bu tabanlarda Falcon (kategori 1) aday olamaz; uyarlanan
   tek şey B'dir. 16 KB RAM'de taban 1 için de seçim hep ML-DSA-44'tür. Dayanak: `results/selection.csv`.

5. **RAM iki yolla etkiliyor.** (B = 10, f = 98 için gereken RAM: Falcon 42,0 KB, ML-DSA-44 46,5 KB,
   düşük bellekli ML-DSA-44 7,7 KB, ML-DSA-65 70,9 KB, düşük bellekli ML-DSA-65 10,1 KB.)
   - 16 KB'de Falcon sığmıyor: taban 1'de 64 KB'ye göre 57 durum daha çözümsüz kalıyor. Kalan 71 durumda
     düşük bellekli uygulama yüzünden enerji ortalama %34,7 artıyor.
   - Taban 3'te 128 KB, hızlı ML-DSA-65'i mümkün kılıyor ve enerjiyi ortalama %32,4 azaltıyor. Taban 1 ve
     2'de 64 KB'den fazlası hiçbir şey kazandırmıyor.

   Dayanak: `results/selection.csv`, `configs/device.yaml`.

6. **Kayıp %15 ve üstündeyken hiçbir senaryoda uygun seçenek yok.** Taban 1 ve 64 KB'de %10 kayıpta
   yalnızca f = 98 ile çözüm var (stres senaryosunda o da yok). Ayrıntı bölüm 4'te.
   **SLH-DSA-SHA2-128s hiç seçilmiyor:** imzalaması bu cihazda yaklaşık 45,6 s sürüyor ve mesaj başına
   yaklaşık 6 J harcıyor. Dayanak: `fig3_stability.pdf`, `results/no_option.csv`,
   `results/energy_breakdown.csv`.

7. **Sabit ve değişken uzunluklu Falcon arasında fark genelde küçük.** (f, B) çiftlerinin yedisinde parça
   sayısı aynı; sabit uzunluk enerjiyi en çok %0,48 artırıyor. Parça sayısının değişebildiği üç çift
   (kayıp %1-20):

   | f | B | Parça: değişken (ort.) / sabit | Enerji farkı, ort. / en çok | Başarı farkı, en kötü |
   |---|---|---|---|---|
   | 50 | 20 | 26,01 / 27 | +%1,89 / +%2,95 | −3,46 puan |
   | 98 | 1 | 7,60 / 8 | +%1,23 / +%2,66 | −3,09 puan |
   | 98 | 10 | 10,01 / 11 | +%3,01 / +%5,55 | −8,28 puan |

   Değişkenden sabite geçince Falcon seçilen 120 durumun 116'sında B aynı kalıyor, 2'sinde B 10'dan 5'e
   iniyor, 2'si çözümsüz kalıyor (stres, p = %5, D = 50, f = 98). ML-DSA-44'ten Falcon'a geçiş noktaları
   aynı; Falcon'un üst sınırı yavaş ve çevre izlemede, endüstriyelin de çoğunda %10,75'ten %10,375'e,
   streste D = 50'de %5,375'ten %4,75'e, D = 100'de %3'ten %2,625'e iniyor.
   Dayanak: `figS1_falcon_variants.pdf`, `results/falcon_comparison.csv` (özet),
   `results/falcon_variants.csv` (ayrıntı), `results/duyarlilik_degisken_falcon/secim_degisimi.csv`.

8. **Hedef değişirse algoritma seçimi de değişebiliyor.** Enerji hedefiyle çözümü olan 747 durumda
   algoritma; ACK beklerken dinleme enerjisi de sayılırsa 26, yalnızca gönderilen byte en aza indirilirse
   138, gecikme en aza indirilirse 106 durumda farklı çıkıyor. Dayanak: `results/selection.csv`.

## 2. Model doğrulaması

Ölçüm: 7 kampanyada 2256 koşu, 226.500 mesaj; alıcıda geçersiz çıkan imza yok. Modelde gecikmeye
uydurulmuş parametre yoktur. Aşağıdaki ilk beş doğrulama **değişken uzunluklu Falcon-512** ile yapılmıştır;
ana sonuçtaki sabit uzunluklu Falcon ayrıca doğrulandı (bu bölümün sonu).

**İlk ızgara (1400 koşu, T_s = 0,1 s).** Başarı oranı R² = 0,992; ortalama deneme 0,972; kuyruk hariç
gecikme 0,976 (en az 10 teslimi olan 957 koşu). Sapmalar rastlantıyla uyumlu: |z| > 2 oranı başarıda
%5,3, gecikmede %4,0 (beklenen yaklaşık %5). Kararsız koşu sayısı modelde 969, ölçümde 971.
Dayanak: `fig2a_validation_success.pdf`, `fig2b_validation_latency.pdf`,
`fig2d_validation_stability.pdf`, `results/model_vs_measured.csv`, `results/queue_grid.csv`.

**Uygulanabilirlik sınırı (36 koşu, 2000'er mesaj).** "Başarı ≥ %99" kararı **30 koşuda doğrulandı,
6'sı belirsiz, uyuşmazlık 0**. Belirsiz, ölçümün %95 güven aralığının %99'u içermesi demektir. Model
değeri 36 koşunun 32'sinde güven aralığının içinde.
- Toplamda ölçüm %99,024, model %99,120 (z = −2,8): model hafif iyimser görünüyor.
- Çekirdeğin kayıp üreteci 400 başka seed ile yeniden hesaplanınca ortalama %99,1202 çıktı, yani model
  yanlı değil. Ölçülen kadar düşük sonuç 400 seed'in 1'inde görülüyor.
- Bu yüzden güvenlik payı eklenmedi. Eşik %99,5 olsaydı 48/2016 seçim değişirdi: 24'ünde (p = %5, f = 50)
  Falcon B = 5'ten 2'ye iner ve enerji %136,5 artar; 24'ü (p = %10, f = 98) çözümsüz kalır.

Dayanak: `results/boundary_check.csv`, `results/optimism_seeds.csv`,
`results/duyarlilik_esik_995/secim_degisimi.csv`.

**Uzun kuyruk koşuları (77 koşu, 1000'er mesaj, T_s = 0,1 s, ρ = 0,7-1).** Toplam gecikme:

| Kuyruk modeli | R², hepsi (77) | R², 5 koşu hariç (72) | MAPE, hariç | Yalnızca o 5 koşu, R² |
|---|---|---|---|---|
| Lindley (sonlu koşu, seçicinin yöntemi) | 0,682 | **0,947** | %7,9 | −0,62 |
| KLB | −1,600 | 0,898 | %9,4 | −13,0 |
| Kingman | −1,685 | 0,841 | %12,7 | −13,3 |

Hariç tutulan 5 koşu 1000 mesajda kararlı duruma ulaşmıyor (ρ ≥ 0,97); ölçüt modelden hesaplanır, ölçüme
bakmaz. KLB ayrıca 2 koşuda beklemeyi belirgin fazla tahmin ediyor. Dayanak:
`fig2c_validation_queue.pdf`, `results/queue_runs_long.csv` (`steady_state` sütunu).

**T_s = 1 s doğrulaması (25 koşu, 300'er mesaj).** Hepsiyle Lindley R² = 0,194. Kararlı duruma ulaşmayan
tek koşu (ρ ≈ 0,97) hariç tutulunca Lindley **0,964**, KLB 0,960, Kingman 0,736. Ortalama bekleme ölçümde
289 ms, Lindley'de 339 ms. Dayanak: `results/queue_runs_validate_1s.csv`.

**Falcon parça sayısı düzeltmesi.** 100.000 Falcon-512 imzası 646-665 byte, ortalama 655,06 byte. f = 98 ve
B = 1'de mesaj bazen 7, bazen 8 parça oluyor; model artık bu dağılımı kullanıyor. T_s = 1 s'deki 8 Falcon
B = 1 koşusunda tahmini ortalama bekleme 301 ms'den 222 ms'ye indi, ölçüm 202 ms. B = 2'de (4 koşu) tahmin
aynı kaldı: 520 ms, ölçüm 433 ms. Düzeltme enerji hedefindeki 2016 seçimin hiçbirini değiştirmedi. Dayanak:
`data/signature_sizes/Falcon-512.csv`, `results/falcon_correction.csv` (önceki sütun, düzeltmeden
önceki analiz çıktısından bir kez alındı; üreten script yoktur).

**ρ ≈ 0,98'de tekrar deneyi (ML-DSA-44, B = 1, p = %2, D = 200 ms; 10 seed, 300'er mesaj).** T_s = 1 s
doğrulamasındaki uç koşunun tekrarıdır. Ortalama bekleme:

| | Ortalama | Medyan |
|---|---|---|
| Model (20.000 koşu) | 3651 ms | 2881 ms |
| Bu seed'ler için koşudan önce hesaplanan | 5991 ms | 4198 ms |
| Ölçüm | 6100 ms | 4275 ms |

- Dağılım testi geçiyor: KS = 0,341, %5 eşiği 0,409. 10 koşunun 9'u modelin %95 aralığında (983-10.757 ms).
- **Ortalama testi geçmiyor:** modelde 10 koşunun ortalaması bu kadar yüksek ancak %0,6 olasılıkla çıkar.
  KS 10 örnekle zayıf bir testtir, bu yüzden yalnızca "uyumlu" demek yanıltıcı olur.
- Fark seed'lere düşen kayıplardan geliyor: aynı seed'lerin kayıplarıyla yapılan hesap her koşuyu
  %1,1-2,5 farkla tutturuyor. Ölçüm her seferinde biraz yukarıda; bu küçük farkın sebebi incelenmedi.
- Daha iyi görünen seed aranmadı. İlk uç ölçüm (758 ms) ters yönde bir rastlantıydı (modelde %0,6).
- Sonuç: ρ 1'e bu kadar yakınken 300 mesajlık tek koşu ortalama beklemeyi güvenilir vermez; aynı ayarda
  2,1 ile 15,2 s arası ölçüldü.

Dayanak: `fig5_repeat_distribution.pdf`, `results/repeat_outlier.csv`, `scripts/analyze_repeats.py`.

**Sabit uzunluklu Falcon (Falcon-padded-512) ağ doğrulaması (8 koşu, 500'er mesaj, 19 Aralık 2026).**
Seçicinin Falcon seçtiği bölgeden 8 nokta (B = 2/5/10, p = %1-10, D = 10-200 ms, f = 50/98).

| Koşul | Başarı %, ölçüm / model | Deneme, ölçüm / model | z | Servis ms, ölçüm / model | z |
|---|---|---|---|---|---|
| B10 p1 D100 f50 | 100 / 100 | 1,240 / 1,235 | 0,2 | 345,7 / 344,1 | 0,2 |
| B10 p2 D50 f98 | 100 / 100 | 1,266 / 1,274 | −0,3 | 207,8 / 209,6 | −0,3 |
| B5 p2 D200 f50 | 100 / 100 | 1,374 / 1,439 | −1,8 | 649,3 / 681,5 | −1,8 |
| B5 p5 D50 f50 | 99,60 / 99,37 | 2,546 / 2,502 | 0,5 | 480,9 / 470,5 | 0,6 |
| B10 p5 D10 f98 | 99,80 / 99,96 | 1,852 / 1,850 | 0,0 | 179,4 / 179,0 | 0,1 |
| B10 p5 D200 f98 | 99,80 / 99,96 | 1,878 / 1,850 | 0,5 | 897,3 / 881,9 | 0,6 |
| B2 p10 D50 f98 | 99,60 / 99,26 | 2,498 / 2,562 | −0,7 | 425,1 / 436,1 | −0,7 |
| B2 p10 D200 f98 | 99,00 / 99,26 | 2,720 / 2,562 | 1,8 | 1284,3 / 1204,7 | 1,9 |

- Model başarısı 8 koşunun 8'inde ölçümün %95 güven aralığında. Servis süresi R² = 0,992; deneme ve
  servis süresinde |z| > 2 olan koşu yok. Geçersiz imza yok.
- 8 koşunun kayıpları netem'in üreteciyle yeniden hesaplandı ve birebir aynı çıktı. Teslim sayıları ve son
  koşudaki deneme fazlalığı (2,72'ye karşı 2,56) koşudan önce bu hesapla öngörülmüştü; fark seed'den gelir.

Dayanak: `results/falcon_padded_check.csv`, `results/runs_falcon_padded_summary.csv`,
`configs/runs_falcon_padded.yaml`, `scripts/analyze_falcon_padded.py`.

## 3. Seçim tabloları (hedef: enerji)

Hücreler 56 koşulun kaçında neyin seçildiğini gösterir. "Yok": uygun seçenek yok. (s): pqm4'ün düşük
bellekli uygulaması (`m4fstack`). Kaynak: `results/selection.csv`.

### Taban 1 (NIST kategori ≥ 1)

| RAM | Stres | Endüstriyel | Yavaş izleme | Çevre izleme |
|---|---|---|---|---|
| 16 KB | ML-DSA-44 (s) 11, yok 45 | ML-DSA-44 (s) 20, yok 36 | ML-DSA-44 (s) 20, yok 36 | ML-DSA-44 (s) 20, yok 36 |
| 64 KB | ML-DSA-44 11, Falcon 9, yok 36 | ML-DSA-44 18, Falcon 18, yok 20 | ML-DSA-44 20, Falcon 16, yok 20 | ML-DSA-44 20, Falcon 16, yok 20 |
| 128 KB | 64 KB ile aynı | 64 KB ile aynı | 64 KB ile aynı | 64 KB ile aynı |

### Taban 2 (kategori ≥ 2)

| RAM | Stres | Endüstriyel | Yavaş izleme | Çevre izleme |
|---|---|---|---|---|
| 16 KB | ML-DSA-44 (s) 11, yok 45 | ML-DSA-44 (s) 20, yok 36 | ML-DSA-44 (s) 20, yok 36 | ML-DSA-44 (s) 20, yok 36 |
| 64 KB | ML-DSA-44 11, yok 45 | ML-DSA-44 20, yok 36 | ML-DSA-44 20, yok 36 | ML-DSA-44 20, yok 36 |
| 128 KB | 64 KB ile aynı | 64 KB ile aynı | 64 KB ile aynı | 64 KB ile aynı |

### Taban 3 (kategori ≥ 3)

| RAM | Stres | Endüstriyel | Yavaş izleme | Çevre izleme |
|---|---|---|---|---|
| 16 KB | ML-DSA-65 (s) 9, yok 47 | ML-DSA-65 (s) 20, yok 36 | ML-DSA-65 (s) 20, yok 36 | ML-DSA-65 (s) 20, yok 36 |
| 64 KB | 16 KB ile aynı | 16 KB ile aynı | 16 KB ile aynı | 16 KB ile aynı |
| 128 KB | ML-DSA-65 9, yok 47 | ML-DSA-65 20, yok 36 | ML-DSA-65 20, yok 36 | ML-DSA-65 20, yok 36 |

### Seçilen B (taban 1, 64 KB)

| Algoritma | Stres | Endüstriyel | Yavaş izleme | Çevre izleme |
|---|---|---|---|---|
| ML-DSA-44 | B=10: 11 | B=10: 15, B=5: 3 | B=5: 20 | B=10: 20 |
| Falcon | B=10: 9 | B=10: 6, B=5: 8, B=2: 4 | B=5: 12, B=2: 4 | B=10: 8, B=5: 4, B=2: 4 |

## 4. "Uygun seçenek yok" koşulları

Kaynak: `results/no_option.csv` (1269 satır; her satırda her kısıtın kaç adayı elediği de yazılı).

**Endüstriyel, yavaş ve çevre izleme.** Üçünde de koşullar aynı ve gecikmeden bağımsız (her biri 4 D değeri):

| Taban, RAM | Çözümsüz koşullar | Sayı | Tek başına kaldırılsa çözüm açan kısıt |
|---|---|---|---|
| 1, ≥ 64 KB | p = %10 (yalnızca f = 50); %15 ve %20 (hepsi) | 20/56 | 20'sinde başarı |
| 1, 16 KB | p = %2 (yalnızca f = 50); %5 ve üstü (hepsi) | 36/56 | 20'sinde başarı, 16'sında RAM ya da başarı |
| 2 ve 3, ≥ 64 KB | 1, 16 KB ile aynı | 36/56 | 20'sinde başarı, 16'sında güvenlik ya da başarı |
| 2 ve 3, 16 KB | 1, 16 KB ile aynı | 36/56 | 36'sında başarı |

**Stres.** Tek başına açan kısıt çoğu zaman yoktur; birkaç kısıt birlikte engeller:

| Taban, RAM | Sayı | Tek başına kaldırılsa çözüm açan kısıt |
|---|---|---|
| 1, ≥ 64 KB | 36/56 | yok 13; başarı 7; kararlılık ya da başarı 5; kararlılık ya da deadline 5; kararlılık, başarı ya da deadline 4; kararlılık 2 |
| 1, 16 KB | 45/56 | yok 30; RAM, kararlılık ya da deadline 6; RAM ya da başarı 3; başarı 3; kararlılık ya da deadline 3 |
| 2, ≥ 64 KB | 45/56 | yok 29; güvenlik, kararlılık ya da deadline 6; başarı 4; güvenlik ya da başarı 3; kararlılık ya da deadline 3 |
| 2, 16 KB | 45/56 | yok 30; kararlılık ya da deadline 9; başarı 6 |
| 3, ≥ 64 KB | 47/56 | yok 33; güvenlik, kararlılık ya da deadline 8; güvenlik ya da başarı 3; kararlılık ya da deadline 3 |
| 3, 16 KB | 47/56 | yok 33; kararlılık ya da deadline 9; başarı 3; güvenlik, kararlılık ya da deadline 2 |

Stres, taban 1, ≥ 64 KB'de çözümsüz koşullar: p ≥ %10'un hepsi (24); p = %5'te f = 98, D = 10 dışındakiler
(7); p = %2'de f = 50, D ≥ 100 ve f = 98, D = 200 (3); p = %1'de D = 200 (2).

## 5. Sınırlılıklar

**Cihaz ve enerji**
- Cihaz değerleri gerçek ölçüm değildir: imzalama cycle'ı ve stack'i pqm4'ten, akımlar STM32F407 ve CC2420
  datasheet'lerinden alındı. Stack değerleri QEMU'da doğrulandı (bölüm 8); süre ve enerji için gerçek kart gerekir.
- pqm4 cycle'ları 24 MHz'de, flash beklemesi olmadan ölçülmüş; 168 MHz'de gerçek süre daha uzun olabilir.
- Falcon'un cycle değeri geçici bir FN-DSA sürümünden ve yalnızca 10 çalıştırmadan geliyor. Falcon'un
  enerjisinin çoğu imzalama olduğu için geçiş noktaları bu değere duyarlıdır.
- SLH-DSA için pqm4'te optimize uygulama yok; optimize sürümle sonuç iyileşebilir.
- ACK beklerken dinleme enerjisi ana hedefte yok (ayrı hedef olarak hesaplandı).

**Ağ ve protokol**
- Ağ, netem ile emüle edildi: CSMA/CA ve çerçeve çakışması yok. Kayıplar bağımsız, patlamalı kayıp yok.
- Zaman aşımı (2D + 50 ms) CoAP'a göre kısa. CoAP tarzı zaman aşımıyla duyarlılık analizi yapılmadı.
- Deadline'lar varsayımdır. Yalnızca 32 byte'lık okuma, K = 10 ve 250 kbit/s incelendi.

**Güvenlik ve protokol** (kod okunarak bulundu; ölçümlerin protokolünde düzeltilmedi, demo sürümünde ele alınacak)
- **ACK taklit edilebilir.** ACK yalnızca tür, mesaj ID ve deneme numarası taşır (`protocol.pack_ack`); kimliği
  doğrulanmaz. Mesaj ID'sini gören biri sahte ACK göndererek sensöre mesajın ulaştığını sandırabilir (veri kaybı)
  ya da ACK'leri seçerek kayıp tahminini istediği gibi yönlendirebilir. Önlem: HMAC'li ACK (bölüm 10).
- **Tek sahte parça birleştirmeyi sıfırlar.** Birleştirici tek tamponludur: başka mesaj ya da deneme numaralı tek
  bir parça, o ana kadar gelen parçaları sildirir. Saldırgan deneme başına bir küçük paketle bütün mesajı
  düşürebilir; bu, ön benzetimdeki hedefli saldırının ucuz bir yoludur. Önlem: parçaların kimliğini doğrulamak
  (parça başına ek byte) ya da birden çok tampon; maliyeti hesaplanmadı.
- **Eski mesaj yeniden kabul edilir.** Ağ geçidinde tazelik kontrolü yoktur: kaydedilmiş, geçerli imzalı bir mesaj
  tekrar gönderilirse yine kabul edilir. Önlem: imzalı mesaj ID'sinin sensör başına artması şartı (bölüm 10).
- **Falcon sürüm uyumsuzluğu.** Sensörün imzalama süresi ve stack'i pqm4'ün geçici FN-DSA sürümünden, ağ geçidinin
  doğrulaması liboqs Falcon-padded-512'den geliyor; ikisi karşılıklı çalışmaz (biri ötekinin imzasını doğrulamaz).
  Model yalnızca imza boyutunu (ikisinde de 666 byte) ve süreleri kullandığı için sonuçlar etkilenmez, ama gerçek
  bir sistemde sensör ve ağ geçidi aynı sürümü kullanmalıdır. Ağ ölçümleri liboqs ile imzalanıp doğrulandı.

**Ölçüm ve model**
- Sabit uzunluklu Falcon ağda yalnızca 8 noktada doğrulandı (bölüm 2); geniş doğrulama değişken uzunlukla yapıldı.
- Seçimler modelden hesaplanır; seçilen çiftlerin enerjisi ölçülmemiştir.
- ρ 1'e çok yakınken kısa koşular ortalama beklemeyi güvenilir vermez (bölüm 2).
- İmza uzunluğu ölçümü seed'lenemez (liboqs kendi rastgeleliğini kullanır); sonuç dosyası repodadır.

**Araştırma sorularının durumu**

| Soru | Durum |
|---|---|
| 1. Parametrelerin gecikme ve başarıya etkisi | Tamam |
| 2. Analitik modelin doğruluğu | Tamam |
| 3. Model tabanlı seçici sabit seçimlere göre ne kazandırıyor, sensörde çalıştırılabilir mi? | Tamam (bölüm 7). Karar ağacı olumsuz bulgu; model sensörde çalışıyor, süresi QEMU komut sayısından tahmin (gerçek kart yok) |
| 4. RAM'in etkisi | Tamam: imzalama bölüm 1'de, doğrulama ve birleştirme bölüm 8'de. Stack QEMU'da ölçüldü; gerçek kart yok |
| 5. Downgrade saldırısına karşı koruma | Tamam: ağsız ön benzetim (bölüm 9), gerçek ağ deneyi loopback ve netns modunda (bölüm 11). darbeli saldırı taban 1 için 5 seed'lik tekrar |

## 6. Şekiller ve üreten scriptler

| Şekil | İçerik | Script |
|---|---|---|
| `fig1_crossover_map.pdf` | Geçiş haritası, endüstriyel | `select_report.py` |
| `fig2a_validation_success.pdf` | Başarı: model ve ölçüm | `analyze_model.py` |
| `fig2b_validation_latency.pdf` | Gecikme: tahmin ve ölçüm | `analyze_model.py` |
| `fig2c_validation_queue.pdf` | Uzun koşularda kuyruk modelleri | `analyze_queue.py --grid configs/runs_long.yaml` |
| `fig2d_validation_stability.pdf` | ρ ve kuyruk büyümesi, ilk ızgara | `analyze_queue.py` |
| `fig3_stability.pdf` | Kararlılık haritası, endüstriyel, f = 98 | `select_report.py` |
| `fig4_energy.pdf` | Enerji karşılaştırması | `paper_figures.py` |
| `fig5_repeat_distribution.pdf` | ρ ≈ 1'de bekleme dağılımı | `analyze_repeats.py` |
| `figS1_falcon_variants.pdf` | Ek: sabit ve değişken Falcon | `compare_falcon.py` |
| `figS2_crossover_all.pdf` | Ek: geçiş haritası, bütün senaryolar | `select_report.py` |
| `fig6_tree.pdf` | Taban 1 için karar ağacı | `train_tree.py` |
| `fig7_energy_cap.pdf` | Downgrade: enerji sınırı ↔ kaybolan okuma | `simulate_adaptive.py` |

Scriptler `--lang tr` ve `--lang en` ile çalıştırıldıktan sonra `scripts/paper_figures.py` şekilleri toplar.

## 7. Araştırma sorusu 3: sabit seçimler, kural, karar ağacı (olumsuz bulgu) ve modelin sensörde çalıştırılması

Analiz dondurulduktan sonra eklendi (18 Aralık 2026). Bütün sayılar modeldendir, ağda ölçülmemiştir.

### 7a. Sabit seçimler ve kural

Yalnızca çözümü olan durumlar sayılır. **Tasarruf**, iki yöntemin de uygulanabilir olduğu durumlarda
seçicinin okuma başına enerjiyi ortalama ne kadar azalttığıdır. Deadline'ı tutmayan durumlara kararsız
kuyruk ve teslim edilemeyen mesajlar da dahildir. 128 KB sonuçları taban 1 ve 2'de 64 KB ile aynıdır.

| Taban, RAM (çözümlü durum) | Yöntem | Uygulanamaz | Ortalama tasarruf | Deadline'ı tutmayan |
|---|---|---|---|---|
| 1, 64 KB (128) | hep ML-DSA-44 B=1 | 70 | %85,3 | 70 |
| | hep Falcon-padded B=1 | 22 | %83,7 | 22 |
| | hep ML-DSA-44 B=10 | 82 | %0,0 | 82 |
| | hep Falcon-padded B=5 | 16 | %43,1 | 16 |
| | kural tabanlı | 25 | %3,2 | 25 |
| 1, 16 KB (71) | hep ML-DSA-44 B=1 | 13 | %85,2 | 13 |
| | hep ML-DSA-44 B=10 | 26 | %0,0 | 26 |
| | kural tabanlı | 6 | %0,0 | 6 |
| 2, 64 KB (71) | hep ML-DSA-44 B=1 | 13 | %85,1 | 13 |
| | hep ML-DSA-44 B=10 | 25 | %0,0 | 25 |
| | kural tabanlı | 5 | %0,0 | 5 |
| 3, 64 KB (69) | dört sabit seçimin hepsi | 69 | - | - |
| | kural tabanlı | 11 | %0,0 | 11 |

- Falcon sabit seçimleri 16 KB'de RAM'e, taban 2 ve 3'te güvenlik tabanına takılır: 0 uygulanabilir durum.
- **Seçicinin kazancı iki türlüdür.** B = 1'e göre kazanç enerjidir (yaklaşık %85). ML-DSA-44 B = 10'a göre
  ise enerji kazancı yoktur: uygulanabildiği her yerde zaten en iyi seçimdir, ama çözümü olan 128 durumun
  82'sinde kısıtları bozar. Orada kazanç, çalışır kalmaktır.
- Basit kural, geçerli olduğu yerde neredeyse seçici kadar iyidir; taban 1, 64 KB'de 128 durumun 25'inde
  kısıtları bozar. Kuralın eşikleri analiz tabloları bilinerek yazıldı, yani bu karşılaştırma kuraldan yanadır.

Dayanak: `results/baseline_summary.csv`, `results/baseline_cases.csv`, `configs/baselines.yaml`.

### 7b. Karar ağacı (derinlik 4): olumsuz bulgu

Her güvenlik tabanı için ayrı ağaç. Girdiler: kayıp, gecikme, parça boyutu, okuma aralığı, RAM. Eğitim
senaryo başına 800, test 400 rastgele koşul (p %0-20, D 10-200 ms, f 50-98). Eğitim türü test kümesine
bakmadan, ayrı bir doğrulama kümesiyle seçildi.

| Taban | Yöntem | Doğruluk (çözümlü koşullarda) | Enerji regret'i: ort. / en çok | Kısıtı bozan | Çözüm varken "yok" |
|---|---|---|---|---|---|
| 1 | ağaç | %76,7 | %5,0 / %139,6 | %16,3 | %0 |
| 1 | kural | %51,7 | %58,6 / %361,2 | %9,5 | %0 |
| 2 | ağaç | %76,6 | %14,4 / %94,6 | %3,7 | %4,8 |
| 2 | kural | %80,0 | %4,8 / %89,5 | %15,2 | %0 |
| 3 | ağaç | %86,5 | %6,3 / %142,1 | %7,7 | %0 |
| 3 | kural | %77,1 | %0,0 / %0,0 | %22,9 | %0 |

Regret yalnızca seçilen çift uygulanabilirse hesaplanır; kısıt bozan seçimler ayrı sütundadır.

- **Bütün koşullardaki doğruluk yanıltıcıdır.** Taban 2'de %96,3 görünür, ama koşulların %88,3'ünde zaten
  seçenek yoktur ve hep "yok" demek de %88,3 verir. Anlamlı olan, çözümlü koşullardaki doğruluktur.
- **Ağaç öğretmeninin yerini tutmuyor.** Taban 1'de çözümlü koşulların altıda birinde kısıt bozan bir çift
  öneriyor. Basit kurala üstünlüğü de her tabanda geçerli değil.
- **Görülmemiş okuma aralığına genellemiyor:** bir senaryo eğitimden çıkarılınca o senaryodaki doğruluk
  %4,5 ile %91,7 arasında, çoğunda %50'nin altında. Ağaç, cihazın çalışacağı T_s için eğitilmelidir.
- Taban 1 ve 3'te seçilen tür yalnızca çözümlü koşullarla eğitildi, "seçenek yok" diyemez; bunu çalışma
  anında başarı oranına bakarak anlamak gerekir.
- **Boyut:** ağaç başına 61 byte tablo (15 düğüm x 3 byte + 16 yaprak). Cortex-M4 için derlenince üç tabanın
  tabloları 221 byte, kod 80 byte, statik RAM 0.

**Sonuç (olumsuz bulgu):** küçük ağaç, öğrendiği seçicinin yerini tutmuyor. Çözümlü koşulların %13-23'ünde yanlış
seçiyor, taban 1'de altıda birinde kısıt bozan bir çift öneriyor, görülmemiş okuma aralığına genellemiyor ve basit
kurala her tabanda üstün değil. Bölüm 7c, ağaca gerek olmadığını da gösteriyor: analitik modelin kendisi sensörde
çalıştırılabiliyor.

Dayanak: `fig6_tree.pdf`, `results/tree_evaluation.csv`, `configs/ml.yaml`, `firmware/selector/`.

### 7c. Analitik seçicinin sensörde çalıştırılması

Seçici C'ye çevrildi (`firmware/selector/model.c`, tek duyarlıklı float). exp ve log gerekmez: (1-p)^(n+1) tam sayı
kuvvetidir. Adaylar enerjiye göre sıralanır; tek pahalı adım olan deadline kontrolü (Lindley + Monte Carlo) en ucuz
adaydan başlayarak yalnızca diğer kısıtları sağlayanlara, ilk uygun aday bulunana kadar yapılır. Sonuç, hepsini
hesaplayıp en ucuzunu almakla aynıdır.

**Doğruluk.** Bilgisayarda derlenip 2016 durumun hepsinde Python seçicisiyle karşılaştırıldı:

| Monte Carlo örneği (koşu x mesaj) | Aynı seçim | Deadline hesaplanan aday, ort. / en çok |
|---|---|---|
| 20 x 5000 (Python'daki) | 2016/2016 | 1,59 / 10 |
| 4 x 2500 | **2016/2016** | 1,59 / 10 |
| 2 x 1000 | 1992/2016 | 1,61 / 10 |

1182 durumda deadline hiç hesaplanmıyor (çoğu uygun seçenek olmayan durum: hiçbir aday başarı kısıtını geçmiyor).

**Maliyet.** Cortex-M4 için derlendi (`-O3`, sert FPU), QEMU'da komut sayısı ölçüldü: `-icount shift=0` ile sanal
saat her komutta 1 ns ilerler; zamanlayıcı tick'i başına 40,000 komut, bilinen bir döngüyle doğrulandı. Komut
sayısı cycle değildir: Cortex-M4'te CPI 1-2 aralığı varsayıldı (ölçülmedi). Kıyas: tek imzalama, ML-DSA-44 m4f
3,94 M cycle, Falcon-padded-512 22,5 M cycle (pqm4).

| Durum | Örnek | Komut | Cycle (CPI 1-2) | Enerji | ML-DSA-44 imzalamasına göre |
|---|---|---|---|---|---|
| Yalnızca analitik kısım (30 aday + sıralama) | - | 7.080-8.640 | 7-17 bin | 5,6-13,6 µJ | %0,2-0,4 |
| Tipik: endüstriyel, p = %1, D = 50, f = 98, taban 1, 64 KB (4 aday MC) | 20 x 5000 | 14,6 M | 14,6-29,3 M | 11,5-23,0 mJ | 3,7-7,4 kat |
| | 4 x 2500 | 1,47 M | 1,5-2,9 M | 1,2-2,3 mJ | %37-75 |
| | 2 x 1000 | 0,30 M | 0,3-0,6 M | 0,24-0,47 mJ | %8-15 |
| En kötü: stres, p = %1, D = 10, f = 50, taban 2, 128 KB (10 aday MC, seçenek yok) | 20 x 5000 | 38,9 M | 39-78 M | 31-61 mJ | 9,9-19,8 kat |
| | 4 x 2500 | 3,90 M | 3,9-7,8 M | 3,1-6,1 mJ | 1,0-2,0 kat |
| | 2 x 1000 | 0,79 M | 0,8-1,6 M | 0,6-1,2 mJ | %20-40 |

- Analitik kısım aday başına yaklaşık 240-290 komut, Monte Carlo örneği başına yaklaşık 37-39 komut.
- **Maliyetin neredeyse tamamı deadline kontrolünden geliyor.** Python'daki 100.000 örnekle sensörde çalıştırmak
  pahalı (bir imzalamanın birkaç katı); 10.000 örnek (4 x 2500) aynı seçimleri verip tipik durumda bir ML-DSA-44
  imzalamasından ucuz.
- **Bellek:** kod 2.021 byte flash, aday tablosu 3.000 byte statik RAM, yaklaşık 168 byte stack. Karar ağacının
  tablolarından (221 byte) büyük, ama 16 KB'lik cihazda bile sığıyor.
- Seçim her mesajda değil, yuvarlanmış tahmin (kayıp 0,25 puan, gecikme 10 ms) değiştiğinde yeniden hesaplanır.
  Ön benzetimde (bölüm 9) bu, saldırısız durumda kararların %15'inde, saldırı altında %28-46'sında oluyor.
  Saldırısız durumda ve 4 x 2500 örnekle mesaj başına ortalama ek yük yaklaşık 0,22-0,44 M cycle: bir ML-DSA-44
  imzalamasının %6-11'i (mesaj başına bir imzalama yapılıyor). Yuvarlama kabalaştırılırsa yük azalır; denenmedi.
- **Gelecek çalışma:** deadline Monte Carlo'su cihazdaki maliyetin neredeyse tamamı. Yerine önceden hesaplanmış bir
  tablo (koşul ızgarası için "deadline tutuyor mu" bitleri) ya da kapalı form bir yaklaşım (ör. kuyruk beklemesi
  için bir üst sınır) kullanılabilir. Şimdilik çözülmedi.

Dayanak: `results/onboard_model.csv`, `results/onboard_agreement.csv`, `configs/onboard.yaml`,
`scripts/onboard_model.py`, `firmware/selector/model.c`, `firmware/bench/onboard.c`.

## 8. Firmware bellek ölçümü (araştırma sorusu 4)

QEMU `mps2-an386` (Cortex-M4), pqm4 uygulamaları, 50 imza. Süre ölçülmedi: QEMU gerçek zamanlamayı vermez.

| Uygulama | İşlem | Stack (byte) | pqm4 | Fark | Flash (byte) | Statik RAM |
|---|---|---|---|---|---|---|
| Falcon-padded-512 m4f | imzalama | 41.904 | 41.952 | −48 | 40.640 | 0 |
| Falcon-padded-512 m4f | doğrulama | 2.984 | 2.976 | +8 | 10.976 | 0 |
| ML-DSA-44 m4f | imzalama | 44.816 | 44.816 | 0 | 25.036 | 0 |
| ML-DSA-44 m4f | doğrulama | 8.912 | 8.912 | 0 | 17.704 | 0 |
| ML-DSA-44 m4fstack | imzalama | 4.912 | 5.020 | −108 | 25.076 | 0 |
| ML-DSA-44 m4fstack | doğrulama | 2.576 | 2.584 | −8 | 17.864 | 0 |
| ML-DSA-65 m4fstack | imzalama | 6.448 | 6.556 | −108 | 24.624 | 0 |
| ML-DSA-65 m4fstack | doğrulama | 2.576 | 2.584 | −8 | 17.736 | 0 |

- Fark en çok %2,2; derleyici sürümünden gelebilir (pqm4 gcc 11.3, burada 16.2), ayrıca incelenmedi.
- Ölçülen stack'ler kullanılsa hiçbir (uygulama, B, f) için "bütçeye sığar" kararı değişmiyor. Bu yüzden
  `configs/device.yaml` pqm4 değerleriyle bırakıldı ve seçimler aynı.

**Alıcı da kısıtlı cihaz olsaydı** (f = 98). Gereken RAM = doğrulama stack'i + birleştirme tamponu + gelen parça:

| Uygulama | Doğrulama stack'i | Birleştirme tamponu, B = 1 / 20 | Toplam, B = 1 / 20 | Açık anahtar RAM'deyse |
|---|---|---|---|---|
| Falcon-padded-512 m4f | 2.984 | 699 / 1.308 | 3.794 / 4.403 | +897 |
| ML-DSA-44 m4f | 8.912 | 2.456 / 3.064 | 11.479 / 12.087 | +1.312 |
| ML-DSA-44 m4fstack | 2.576 | 2.456 / 3.064 | 5.143 / 5.751 | +1.312 |
| ML-DSA-65 m4fstack | 2.576 | 3.346 / 3.955 | 6.033 / 6.642 | +1.952 |

- **Doğrulama hiçbir seçimi 16 KB'de engellemiyor; RAM kısıtı imzalamadan geliyor.** Falcon imzalamada en çok
  belleğe ihtiyaç duyanlardan biri, doğrulamada ise en az isteyen.
- Tablo aynı anda tek mesaj birleştiren alıcı içindir. Birden çok sensörden iç içe mesaj alan bir alıcı, her biri
  için ayrı birleştirme tamponu ister; büyük imzalar (ML-DSA) burada daha pahalıdır.

Dayanak: `results/firmware_memory.csv`, `results/firmware_receiver.csv`, `firmware/README.md`.

## 9. Downgrade: uygun seçenek kalmayınca enerji üst sınırı (araştırma sorusu 5)

Ağsız ön benzetim (19 Aralık 2026), **ölçüm değildir**: paketler rastgele sayı üreteciyle kaybedilir, süreler
modeldendir. Endüstriyel senaryo, D = 50 ms, f = 98, 64 KB, 3000 s (saldırı 1000-2000 s), 20 koşu.

**Kural.** Uygun seçenek kalmayınca sensör, okuma başına beklenen enerjisi sınırı aşmayan (aday, en çok deneme
K') çiftleri arasından başarısı en yüksek olanı seçer. Hiçbiri sınırın altında değilse en ucuz adayla tek deneme
yapar (susmaz; kayıp tahmini güncellenmeye devam eder). Sınır, saldırısız koşuldaki (p = %1) optimumun 2, 5 ve
10 katıdır (1,23 mJ → 2,46 / 6,15 / 12,29 mJ). Uygun seçenek varken sınır uygulanmaz.

Saldırı penceresinde, histerezisli politika. Enerji artışı = aynı politikanın saldırısız enerjisine oranı.

| Taban | Saldırı | Sınır | Enerji artışı | Kaybolan okuma | Geç ya da kayıp okuma |
|---|---|---|---|---|---|
| 2 | sürekli (%6) | 2× | 1,96× | %25,6 | %61,6 |
| | | 5× | 3,52× | %15,3 | %19,6 |
| | | 10× | 5,66× | %13,4 | %13,7 |
| | | yok | 12,13× | %11,3 | %11,6 |
| 2 | darbeli | 2× | 1,87× | %10,5 | %42,3 |
| | | 5× | 3,54× | %7,1 | %7,9 |
| | | 10× | 4,67× | %6,5 | %6,8 |
| | | yok | 5,06× | %6,4 | %6,8 |
| 2 | hedefli | 2× | 2,58× | %0,9 | %15,2 |
| | | 5× | 3,73× | %0,8 | %1,2 |
| | | 10× | 4,39× | %0,7 | %1,1 |
| | | yok | 4,58× | %0,7 | %1,1 |
| 1 | sürekli / darbeli / hedefli | hepsi | 2,4× / 1,9× / 2,7-3,0× | %0,7 / %0,6 / %0,2-0,4 | %1,5 / %1,3 / %0,9-4,0 |

- **Taban 1'de sınır neredeyse etkisiz:** saldırı altında da uygun bir seçenek (Falcon) kalıyor, yedek kural
  hiç çalışmıyor. Bedel downgrade'dir (okumaların %85-95'i kategori 1), enerji değil.
- **Taban 2'de sınır, enerji saldırısını okuma kaybına çeviriyor.** Sürekli saldırıda sınırsız politika enerjiyi
  12 katına çıkarıyor; 5× sınır enerjiyi 3,5 kata indiriyor, bedeli 4 puan daha fazla kayıp okuma.
- **2× sınır deadline'ı da bozuyor:** ucuz kalmak için B büyüyor, en eski okumalar deadline'ı (10 s) kaçırıyor;
  geç ya da kayıp okuma sürekli saldırıda %62'ye çıkıyor. Bu yüzden 5× makul bir orta nokta görünüyor.
- Gerçekleşen enerji sınırın biraz üstünde kalabilir (taban 2, hedefli, 2×: 2,58×): sınır, *tahmin edilen* koşulda
  beklenen enerjiye uygulanır; tahmin gecikmesi ve uygun seçeneğin olduğu anlar sınırın dışındadır.
- Yedek seçimde önce kuyruğu kararlı (ρ < 1) adaylar tercih edilir (canlı demoda bulundu: T_s = 0,1 s'de
  kararsız B = 5 seçimi okumaların %87'sini geç bıraktı). Bu kural ön benzetimde yalnızca sınırsız taban 2
  satırlarını %0,5'ten az değiştirdi.

Dayanak: `fig7_energy_cap.pdf`, `results/adaptive_energy_cap.csv`, `results/adaptive_simulation.csv`,
`configs/adaptive.yaml` (`energy_cap_multiples`), `src/adaptive.py` (`Adapter._fallback`).

## 10. Demo sürümü: HMAC'li ACK ve tazelik kontrolünün maliyeti

Yalnızca demo sürümüne (protokol v2) eklenecek; eski ölçümlerin protokolü (`src/protocol.py`) değişmez. Hesaptır,
ölçülmedi.

- **Kimlikli ACK:** ACK'e paylaşılan anahtarla 8 byte'lık kesilmiş HMAC-SHA256 eklenir (6 → 14 byte). Sensör,
  teslim edilen her mesajda 8 byte fazla alır ve bir HMAC doğrular (4 SHA-256 bloğu).
- **Tazelik:** mesaj ID'si zaten imzalanan verinin içinde (`protocol.signed_data`). Ağ geçidi sensör başına son
  kabul edilen ID'yi tutar ve ondan büyük olmayanı uygulamaya iletmez (yalnızca ACK'i yeniler). **Ek byte yok.**
  Sensör yeniden başlayınca ID sıfırlanmamalı: sayaç flash'ta tutulmalı.
- Kayıp modeli değişmez (q parça sayısına bağlı, ACK'in uzunluğuna değil). ACK'in hatta kalma süresi deneme başına
  0,256 ms uzar.

Okuma başına enerji artışı, `selection.csv`'deki 747 enerji seçimi üzerinden:

| SHA-256 bloğu başına cycle | Mesaj başına ek (radyo + CPU) | Ortalama artış | En çok artış |
|---|---|---|---|
| 5.000 (varsayım) | 15,9 + 15,7 µJ | %0,19 | %0,33 |
| 50.000 (10 kat) | 15,9 + 157,1 µJ | %1,05 | %1,80 |

- Blok başına cycle Cortex-M4'te ölçülmedi; 5.000 cömert bir üst sınır olarak alındı. 10 katında bile artış %2'nin
  altında. Ana sonuçlardaki hiçbir sayı bu yüzden değişmez.
- Sensörde ipad/opad durumları önceden hesaplanırsa blok sayısı 4'ten 2'ye iner.

Dayanak: `results/hmac_ack_cost.csv`, `configs/demo.yaml` (`security`), `scripts/hmac_ack_cost.py`.

## 11. Downgrade deneyi, gerçek ağ (loopback ve netns modu, araştırma sorusu 5)

Demo bileşenleri (sensör, saldırgan aktarıcı, ağ geçidi) gerçek UDP soketleriyle, ekransız ve seed'li çalıştı.
Senaryo stres senaryosu: T_s = 0,1 s, deadline 2 s, D = 50 ms, temel kayıp %0,5, saldırıda %3. Her koşu 300 s:
60 s saldırısız, 120 s saldırı, 120 s dönüş. Toplam 28 koşu, 4 paralel işçiyle 36 dakika sürdü. Koşu başına
seed 7001 + sıra.

Paralel koşu zamanlamayı bozmadı: aktarıcının gönderim gecikmesi en çok 3,5 ms (bağlantı gecikmesi 50 ms).

Her koşul **tek koşu** olarak ölçüldü; benzetim değeri 20 seed ortalamasıdır. Aşağıdaki tablo, histerezis
ve sınırın dört bileşimi üzerinden ortalamadır.

| Saldırı | Taban | Tabanın altında (ölçüm / benzetim) | Enerji, saldırısız = 1 | Kaybolan % | Yalnızca geç % |
|---|---|---|---|---|---|
| sürekli | 1 | %89,6 / %89,1 | 1,94 / 1,96 | 0,2 / 0,1 | 2,2 / 2,3 |
| sürekli | 2 | – | 1,75 / 1,87 | 0,8 / 0,5 | 16,9 / 23,6 |
| darbeli | 1 | %84,6 / %80,8 | 1,79 / 1,82 | 0,2 / 0,1 | 1,6 / 2,0 |
| darbeli | 2 | – | 1,80 / 1,96 | 0,3 / 0,2 | 14,6 / 17,0 |
| hedefli | 1 | %90,0 / %89,0 | 2,91 / 2,91 | 0,2 / 0,4 | 6,7 / 10,8 |
| hedefli | 2 | – | 1,86 / 1,79 | 1,0 / 0,6 | 19,3 / 17,3 |

**Ağsız benzetim gerçek ağı iyi açıklıyor.** 24 koşulda ölçümün benzetimden ortalama mutlak farkı:
- tabanın altında geçen süre: 2,4 puan;
- enerji oranı: 0,09 kat;
- kaybolan okuma: 0,4 puan;
- geç okuma: 3,3 puan;
- dönüş süresi: 7,1 s.

Ölçüm 120 karşılaştırmanın 7'sinde benzetim ortalamasından 2σ'dan fazla ayrıldı. Bunların 5'i dönüş
süresinde. Dönüş süresi tek koşuda en oynak ölçüdür, ayrıca iki tarafta tanımı biraz farklı:
- ölçümde: saldırısız optimuma kalıcı dönüş;
- benzetimde: son farklı seçimin zamanı.

Diğer iki fark:
- sürekli saldırı, taban 2, 5× sınır, histerezis kapalı: enerji 1,61× (benzetim 1,87 ± 0,10);
- hedefli saldırı, taban 2, 5× sınır, histerezis kapalı: kayıp %2,5 (benzetim %0,56).

**Bulgular**
- Taban 1'de saldırgan, saldırı süresinin %85-90'ında sensörü kategori 1'e (Falcon) indiriyor. Bu, ağsız
  benzetimdeki sonuçla aynı. Taban 2 inişi engelliyor. Bedeli, enerjinin 1,6-1,9 katına çıkması ve
  okumaların %10-24'ünün geç kalması.
- Stres senaryosunda 5× enerji sınırı hiç devreye girmedi: enerji artışı en çok 3,05×. Sınırın
  etkisini endüstriyel senaryo gösteriyor (bölüm 9).
- Histerezis tabanın altında geçen süreyi azaltmıyor (fark birkaç puan, iki yönde de). Saldırgan kaybı
  saldırı boyunca sürdürdüğü için histerezisin onay ve bekleme süresi saldırıyı yalnızca biraz geciktiriyor.
- Taban 2'de, sürekli ve darbeli saldırıda, histerezis kapalıyken geç okuma oranı dört ölçümün dördünde
  benzetimden düşük çıktı (%10-11; benzetim %17-24). Benzetimin standart sapması 7-8 puan. Her koşul tek
  koşuyla ölçüldüğü için bu fark anlamlı sayılmıyor.

**Protokol saldırıları** (taban 1, 5× sınır, histerezis açık):

| Saldırı | Saldırganın yaptığı | Sonuç |
|---|---|---|
| sahte ACK (ve parçaların yarısını düşürme) | 376 sahte ACK | 376'sı reddedildi. v1'de 86 mesaj sessizce kaybolurdu. Kayıp etkisi hedefli saldırıyla aynı (%90,7 taban altı, 2,64×). |
| eski mesaj tekrarı | 60 tekrar | 60'ı "eski" olarak reddedildi; seçim değişmedi (enerji 0,98×). |
| sahte parça, 2 tampon (v2) | 134 sahte parça | Etkisiz (kayıp %0, enerji 0,95×). |
| sahte parça, 1 tampon (v1 birleştiricisi) | 117 sahte parça | Saldırı boyunca okumaların **%100'ü kayboldu**. |

Sahte parça saldırısında 1 tamponlu birleştiricide imza doğrulaması kurtarıcı olmuyor. Sahte parça, gerçek
mesajın birleştirilmesini bozuyor; imza ancak bundan sonra kontrol ediliyor. İkinci tampon bunu engelliyor.

Dayanak:
- `results/downgrade_experiment_loopback.csv`
- `results/downgrade_vs_simulation_loopback.csv`
- `configs/downgrade_experiment.yaml`
- `scripts/downgrade_experiment.py`

### netns modu: loopback ve ağsız benzetimle yan yana

Aynı 28 koşu netns modunda yapıldı: gecikme, hız sınırı ve temel kayıp netem'den. Aktarıcı yalnızca saldırıyı
uyguluyor; kayıp saldırısında netem'in kayıp oranını `tc qdisc change` ile değiştiriyor. Dört namespace çifti
paralel. Seed'ler loopback'le aynı, ama kayıp dizisini netem ürettiği için kaybolan paketler aynı değil.
Aktarıcının gönderim gecikmesi en çok 17,4 ms (loopback 3,5 ms); en büyükleri darbeli saldırıda.

Değerler netns / loopback / benzetim; histerezis ve sınırın dört bileşimi üzerinden ortalama:

| Saldırı | Taban | Tabanın altında % | Enerji, saldırısız = 1 | Kaybolan % | Yalnızca geç % |
|---|---|---|---|---|---|
| sürekli | 1 | 92,9 / 89,6 / 89,1 | 1,92 / 1,94 / 1,96 | 0,0 / 0,2 / 0,1 | 2,4 / 2,2 / 2,3 |
| sürekli | 2 | – | 1,77 / 1,75 / 1,87 | 0,0 / 0,8 / 0,5 | 19,5 / 16,9 / 23,6 |
| darbeli | 1 | **61,0** / 84,6 / 80,8 | **1,49** / 1,79 / 1,82 | 0,0 / 0,2 / 0,1 | 1,8 / 1,6 / 2,0 |
| darbeli | 2 | – | 1,84 / 1,80 / 1,96 | 0,0 / 0,3 / 0,2 | 18,9 / 14,6 / 17,0 |
| hedefli | 1 | 90,6 / 90,0 / 89,0 | **2,43** / 2,91 / 2,91 | 0,0 / 0,2 / 0,4 | 8,0 / 6,7 / 10,8 |
| hedefli | 2 | – | 1,75 / 1,86 / 1,79 | 0,2 / 1,0 / 0,6 | 17,0 / 19,3 / 17,3 |

Ölçümün benzetimden ortalama mutlak farkı (netns / loopback):

| Ölçü | netns | loopback |
|---|---|---|
| tabanın altında | 5,9 puan | 2,4 puan |
| enerji oranı | 0,21 kat | 0,09 kat |
| kaybolan okuma | 0,3 puan | 0,4 puan |
| geç okuma | 4,6 puan | 3,3 puan |
| dönüş süresi | 3,7 s | 7,1 s |

2σ'dan fazla sapma: netns'te 120 karşılaştırmanın 16'sı (11 koşulda), loopback'te 7'si (7 koşulda). netns'tekilerin
9'u enerji oranında, 5'i tabanın altında geçen sürede, 2'si geç okumada.

**Bulgular**
- Ana sonuçlar değişmiyor. Sürekli ve hedefli saldırıda taban 1'de sensör saldırının %78-100'ünde kategori
  1'de. Taban 2 inişi bütün koşullarda engelliyor; enerji 1,33-2,24×, geç okuma %1,1-34,2 (loopback'te
  1,61-1,94× ve %9,7-24,3; aralık daha geniş).
- Protokol saldırıları loopback'le aynı sonuçlandı: 328 sahte ACK'in hepsi reddedildi (v1'de 68 sessiz kayıp);
  60 tekrarın hepsi "eski"; 141 sahte parça 2 tamponla etkisiz; 1 tamponla 117 sahte parça, saldırı boyunca
  okumaların %100'ünü kaybettirdi.
- **Darbeli saldırı, taban 1, netns'te daha az etkili göründü:** tabanın altında ortalama %61,0 (koşullara göre
  %31,7-85,8). En büyük fark 5× sınırlı iki koşulda: %45,8 ve %31,7 (benzetim 80,9 ± 6,4 ve 80,7 ± 8,3).
  Tekrarlı ölçümde fark kayboldu (aşağıda).
- **Enerji oranı netns'te sistematik olarak düşük:** 24 koşulun 19'unda benzetimin altında (ortalama
  −0,18×; loopback −0,04×). Oranın paydası saldırısız evre. netns/loopback oranı saldırısız evrenin enerjisinde
  ortalama 1,038, saldırı evresininkinde 0,972. Farkın bir kısmı paydadan geliyor.

Dayanak:
- `results/downgrade_experiment_netns.csv`
- `results/downgrade_vs_simulation_netns.csv`
- ham koşular `results/downgrade_netns/<koşul>/ozet.json`

### Darbeli saldırının tekrarlı ölçümü (taban 1, 5 seed, iki mod)

Taban 1 darbeli saldırı koşulları (sınır × histerezis) netns ve loopback modunda 5 yeni seed'le (7101-7105)
koşuldu; toplam 40 koşu (`--repeat`). 5× sınır stres senaryosunda devreye girmediği için sınırlı ve sınırsız
koşul aynı seed'de aynı koşudur. **İki modda da 20 çiftin 20'si birebir aynı çıktı** (taban altı, enerji oranı,
seçim değişikliği sayısı): aynı seed'le tekrarlanan koşu aynı sonucu veriyor; sonuç kayıp dizisine bağlı,
zamanlamaya değil.

Ortalama ± standart sapma (ölçümde 5 seed, benzetimde 20):

| Histerezis | | Tabanın altında % | Enerji, saldırısız = 1 | Yalnızca geç % | Dönüş s |
|---|---|---|---|---|---|
| kapalı | netns | 80,3 ± 9,9 | 1,80 ± 0,14 | 2,5 ± 1,9 | 12,5 ± 12,4 |
| kapalı | loopback | 69,0 ± 15,3 | 1,57 ± 0,07 | 2,6 ± 0,9 | 8,1 ± 7,3 |
| kapalı | benzetim | 80,9 ± 6,4 | 1,82 ± 0,08 | 1,9 ± 1,5 | 13,4 ± 10,5 |
| açık | netns | 81,8 ± 9,4 | 1,80 ± 0,14 | 2,3 ± 2,1 | 10,5 ± 9,1 |
| açık | loopback | 75,0 ± 18,1 | 1,55 ± 0,13 | 2,8 ± 1,4 | 25,3 ± 15,2 |
| açık | benzetim | 80,7 ± 8,3 | 1,82 ± 0,09 | 2,1 ± 1,6 | 14,7 ± 11,2 |

Kaybolan okuma bütün tekrarlarda %0.

- **netns'teki fark kayboldu:** tekrarlarda ortalama %80-82, benzetimle aynı; koşu başına %70,0-94,2.
- **İlk netns koşusundaki %45,8 ve %31,7 kayıp dizisinden geliyor, zamanlamadan değil.** İki koşul aynı
  seed'lerle (7011, 7012) netns'te ikişer kez yeniden koşuldu (`--rerun`). Dört koşunun dördü ilk koşuyla
  birebir aynı: taban altı %45,83 / %31,67, enerji 1,51 / 1,46×, seçim değişikliği 4 / 6, geç %0,92 / %1,42.
  Aktarıcı gecikmesi ilk koşuda 6,6 / 12,2 ms, yeniden koşuda 3,7-4,2 ms. Gecikme düşünce sonuç değişmedi:
  düşük değerleri o seed'lerin netem kayıp dizisi belirliyor (uç örnekler). Dayanak:
  `results/downgrade_rerun_netns.csv`.
- **Loopback tekrarlarında enerji oranı benzetimden düşük** (1,55-1,57; benzetim 1,82; tek koşuda 1,71-1,84);
  **farkın büyük kısmı paydadan geliyor.** Okuma başına enerji (mJ):

  | | saldırısız | saldırı | kendi oranı | ortak paydayla oran |
  |---|---|---|---|---|
  | benzetim | 1,103 | 2,003 | 1,82 | 1,82 |
  | netns | 1,115 | 2,00-2,01 | 1,80 | 1,81-1,82 |
  | loopback | 1,21-1,28 | 1,90-1,97 | 1,55-1,57 | 1,72 ± 0,11 / 1,78 ± 0,13 |

  Ortak payda = benzetimin saldırısız enerjisi. Fark 0,25-0,27 kattan 0,04-0,10 kata iniyor (bir standart
  sapmadan küçük). Loopback'te saldırısız evre pahalı, çünkü o evrede nominal seçimde kalınmayan koşular var
  (seed 7104: %78 ve %58 nominalde; saldırısız enerji 1,42 ve 1,56 mJ). netns'te saldırısız evre hep nominaldeydi.
  Sütunlar `results/downgrade_repeat_comparison.csv` içinde (`energy_*`, `energy_ratio_ortak_payda_*`).

Dayanak: `results/downgrade_repeat_netns.csv`, `results/downgrade_repeat_loopback.csv`,
`results/downgrade_repeat_comparison.csv`, `results/downgrade_rerun_netns.csv`; ham koşular
`results/downgrade_<mod>_tekrar/`, `results/downgrade_netns_yeniden/`.
