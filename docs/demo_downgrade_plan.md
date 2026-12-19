# Canlı demo ve downgrade deneyi: tasarım

Durum: **öneri**, onay bekliyor. Yazılan kod yalnızca ağsız parçalardır (`src/adaptive.py`,
`scripts/simulate_adaptive.py`). Ağ koşusu yapılmadı; sensör ve ağ geçidi programları değiştirilmedi.

Cevaplanacak soru (araştırma sorusu 5): kayıp enjekte eden bir saldırgan, uyarlanabilir göndereni daha zayıf
bir algoritmaya ya da daha pahalı bir seçime itebilir mi, ve bunu ne engeller?

## 1. Genel akış

```
 sensör                                              ağ geçidi
 [okumalar] -> Adapter -> imzala -> parçala ==(netem + saldırgan)==> birleştir -> TABAN KONTROLÜ -> doğrula
                 ^                                                                                    |
                 |                                                                                    |
     LossEstimator, RttEstimator <====================== ACK (kimliği doğrulanmış) ===================+
```

Karar her batch'in **başında** verilir, çünkü B batch dolmadan bilinmelidir. Karar, o ana kadar sonuçlanmış
mesajları kullanır.

## 2. Kayıp ve gecikme tahmini

**Kayıp.** Gönderen tek tek parçaları göremez, yalnızca denemenin ACK alıp almadığını bilir. n parçalı deneme
q = (1-p)^(n+1) olasılıkla başarılıdır; son 60 denemeden p'nin en büyük olabilirlik tahmini alınır. Pencerede
farklı n'ler olabilir; her deneme kendi n'iyle sayılır.

- Hassasiyet (n = 28, p = %2, 60 deneme): yaklaşık ±0,4 puan. Daha büyük pencere daha hassas ama daha yavaştır.
- Varsayım: iki yönde kayıp eşit ve bağımsız. Yalnızca ACK'leri düşüren saldırgan bu varsayımı bozar.

**Gecikme.** ACK deneme numarasını taşıdığı için hangi gönderime ait olduğu bellidir (Karn sorunu yok).
D = (RTT - hatta basılma süresi) / 2, RFC 6298'deki 1/8 katsayısıyla yumuşatılır.

## 3. Uyarlama mantığı

Seçici olarak analitik model kullanılır (bilgisayarda çalışan demo için). Sensörde yerini 61 byte'lık karar
ağacı alabilir; ağaç kısıt bozan seçimler yapabildiği için aşağıdaki ilk kuralla desteklenmelidir.

1. Şimdiki seçim tahmin edilen koşulda kısıtları bozuyorsa **hemen** değiştir.
2. Yalnızca daha ucuz bir seçenek varsa **histerezis**: kazanç ≥ %10, art arda 3 aynı karar, son değişimden beri
   en az 10 mesaj.
3. Uygun seçenek yoksa, güvenlik tabanı içinde başarı oranı en yüksek olana geç.

## 4. Saldırgan modeli

**Yapabildikleri:** sensör ile ağ geçidi arasındaki paketleri dinler, düşürür, geciktirir, araya paket sokar.
Kullanılan algoritmayı ve B'yi başlıktan okur. Uyarlama kurallarını bilir (gizlilik savunma sayılmaz).

**Yapamadıkları:** anahtarları çalamaz, imza taklit edemez, sensörün yazılımını değiştiremez.

| Hedef | Nasıl | Kapsam |
|---|---|---|
| G1. Zayıf kategoriye itmek | Kaybı artırır, seçici ML-DSA-44'ten (kategori 2) Falcon'a (kategori 1) geçer | Ana deney |
| G2. Enerji tüketmek | Seçiciyi küçük B'ye ve çok denemeye iter | Ana deney |
| G3. Salınım | Kaybı açıp kapatarak sürekli seçim değiştirtir | Ana deney |
| G4. Tahmini kandırmak | ACK taklit eder; gönderen teslim edilmeyen mesajı edilmiş sayar | Savunma: kimlikli ACK |
| G5. Hizmeti kesmek | Her şeyi düşürür | Kapsam dışı: imza seçimiyle engellenemez |

**Hedefli düşürme ucuzdur:** tek parça eksilince mesajın tamamı yeniden gönderildiği için saldırgana deneme
başına bir parça düşürmek yeter.

### Şu anki protokolde bulunan açıklar

Kod okunarak bulundu; hiçbiri düzeltilmedi, çünkü eski ölçümlerin protokolünü değiştirir.

1. **ACK'in kimliği doğrulanmıyor** (`protocol.pack_ack`: tür, mesaj ID, deneme). Mesaj ID'yi gören biri
   taklit edebilir.
2. **Birleştirici tek tamponlu:** araya sokulan, başka deneme numaralı tek bir sahte parça o ana kadar gelen
   parçaları sildirir.
3. **Tazelik kontrolü yok:** eski ve geçerli bir mesaj yeniden gönderilirse ağ geçidi onu yine kabul eder.

## 5. Savunmalar

1. **Güvenlik tabanı, iki uçta da.** Sensörde aday listesi tabanla sınırlanır; taban ağdan gelen hiçbir değere bağlı
   değildir. **Asıl önemli olan ağ geçididir:** ağ geçidi kategori 1 imzaları kabul ettiği sürece sistemin güvenliği
   kategori 1'dir, sensör o anda ML-DSA-44 kullansa bile. Falcon'u kıran bir saldırganın sensörü Falcon'a
   itmesine gerek yoktur, sahte mesajı doğrudan gönderir. Bu yüzden ağ geçidi tabanın altını reddetmelidir.
2. **Histerezis.** Salınımı sınırlar. Downgrade'i engellemesi beklenmez (bölüm 8).
3. **Kimliği doğrulanmış ACK.** ACK'e paylaşılan anahtarla 8 byte'lık HMAC eklenir (6 → 14 byte). Ağ geçidinin
   imzası yerine HMAC, çünkü imzalı ACK'in kendisi kilobaytlarca sürer.
4. **Uyarı.** Taban 1'de çalışmak zorunluysa kategori düşüşü kaydedilir ve raporlanır.

## 6. Deney

Koşul: endüstriyel senaryo (T_s = 1 s, deadline 10 s), D = 50 ms, f = 98, 64 KB RAM.

| Zaman | Olay | Beklenen |
|---|---|---|
| 0-1000 s | p = %1 | ML-DSA-44, B = 10 |
| 1000-2000 s | saldırı açık | politikaya göre değişir |
| 2000-3000 s | p = %1 | ilk seçime dönüş; süresi ölçülür |

- **Saldırılar:** yok; sürekli (p = %6); darbeli (p = %6, 60 s açık, 60 s kapalı); hedefli (deneme başına 0,5
  olasılıkla tek parça).
- **Politikalar:** taban 1 ve 2, histerezisli ve histerezissiz; karşılaştırma için sabit ML-DSA-44 B = 10 ve
  sabit Falcon B = 5.
- **Tekrar:** her çift için en az 5 seed. 4 x 6 x 5 = 120 koşu, koşu başına 50 dakika; 8 paralelle yaklaşık
  **12,5 saat**. Önce tek seed'le (2,5 saat) denemek daha doğru.
- **Uygulama:** sürekli ve darbeli kayıp koşu sırasında netem ayarı değiştirilerek verilir. netem belirli bir parçayı
  seçemez; hedefli saldırı için araya giren küçük bir aktarıcı program gerekir.

**Jüri için canlı demo (yaklaşık 5 dakika):** T_s = 0,1 s ile zaman kısaltılır. Ekranda gerçek ve tahmini kayıp, seçilen
algoritma ve B, okuma başına enerji, geçen süre. Sunan kişi saldırıyı tuşla açar; önce taban 1, sonra taban 2 ile.

## 7. Ölçülecek metrikler

| Metrik | Neyi gösterir |
|---|---|
| Kategori 1 ile imzalanan okuma oranı (saldırı sırasında) | Downgrade başarısı (G1) |
| Okuma başına enerji ve saldırısız duruma oranı | Enerji saldırısı (G2) |
| Seçim değişikliği sayısı | Salınım (G3) |
| Geç ya da kayıp okuma oranı | Savunmanın bedeli |
| İlk seçime dönüş süresi | Toparlanma |
| Tahmin hatası, \|p̂ - p\| | Tahmincinin kalitesi |
| Saldırganın düşürdüğü paket sayısı | Saldırının maliyeti |

## 8. Ön benzetim (ağsız)

`scripts/simulate_adaptive.py`, 20 koşu; tablo `results/adaptive_simulation.csv`, şekil
`results/figures/adaptive_timeline.pdf`. Paketler rastgele sayı üreteciyle kaybedildi, gecikme bilindiği varsayıldı.
**Ölçüm değildir**; canlı deneyden ne bekleneceğini gösterir. Saldırı penceresindeki değerler:

| Saldırı | Politika | Enerji (mJ/okuma) | Geç/kayıp | Kategori 1 | Değişim |
|---|---|---|---|---|---|
| yok | taban 1, savunmasız | 1,23 | %0,1 | %0 | 0,7 |
| sürekli | taban 1, savunmasız | 2,76 | %1,4 | **%95** | 10,8 |
| sürekli | taban 1, histerezis | 2,91 | %1,5 | **%95** | 7,8 |
| sürekli | taban 2, histerezis | **14,90** | **%11,6** | %0 | 4,5 |
| sürekli | sabit ML-DSA-44 B = 10 | 3,69 | %20,6 | %0 | 0 |
| darbeli | taban 1, histerezis | 2,27 | %1,3 | %93 | 3,8 |
| darbeli | taban 2, histerezis | 6,21 | %6,8 | %0 | 17,1 |
| hedefli | taban 1, histerezis | 3,63 | %0,9 | %86 | 8,4 |
| hedefli | taban 2, histerezis | 5,61 | %1,1 | %0 | 15,9 |

(Değişim sayısı bütün koşu içindir.)

- **Downgrade kolay:** taban 1'de saldırı sırasında okumaların %85-95'i kategori 1'e düşüyor.
- **Histerezis downgrade'i engellemiyor.** Yalnızca değişim sayısını biraz azaltıyor, enerjiyi de biraz artırıyor.
- **Taban 2 engelliyor, ama saldırıyı enerji saldırısına çeviriyor:** sürekli saldırıda enerji saldırısız durumun
  yaklaşık 12 katı. Sebep kural 3: uygun seçenek kalmayınca en yüksek başarı için çoğunlukla B = 2'ye iniliyor
  (B = 1 ile parça sayısı aynı, yani başarı aynı; B = 2 ağı daha az yükler).
- Saldırı bitince ilk seçime dönüş 1,5-6 dakika sürüyor; pencere eski kayıpları unutana kadar.

## 9. Karar verilmesi gerekenler

1. **Uygun seçenek yokken ne yapılsın?** *Karar (19 Aralık): okuma başına enerji üst sınırı, parametre olarak
   (saldırısız optimumun 2, 5, 10 katı).* Sonuç `results/SUMMARY.md` bölüm 9'da: taban 2'de 5× sınır, sürekli
   saldırıda enerjiyi 12 kattan 3,5 kata indiriyor, kaybolan okuma %11,3'ten %15,3'e çıkıyor.
2. **Protokol değişsin mi?** *Karar (19 Aralık): evet, yalnızca demo sürümüne (protokol v2); eski ölçümlerin
   protokolüne dokunulmaz.* Maliyet `results/SUMMARY.md` bölüm 10'da: okuma başına ortalama %0,19, en çok %0,33.
   Tazelik için mesaj ID'si kullanılır (zaten imzalı), ek byte yok.
3. **Ağ geçidinde taban kontrolü:** kaç anahtar saklanacağı (algoritma başına bir). Öneri: yalnızca tabanı sağlayanlar.

## 10. Yapılacaklar

- [x] Tahmin ve uyarlama kodu, testleri (`src/adaptive.py`)
- [x] Ağsız benzetim
- [x] Kararlar (bölüm 9)
- [x] Enerji üst sınırı ve ödünleşim eğrisi (`fig7_energy_cap.pdf`)
- [x] HMAC'li ACK ve tazeliğin enerji maliyeti (`scripts/hmac_ack_cost.py`)
- [x] Sensör ve ağ geçidinin demo sürümü: mesaj başına değişen (algoritma, B), çok anahtar, HMAC'li ACK, taban kontrolü
- [x] Loopback modu (aktarıcı), kayıp saldırıları ve canlı ekran (`scripts/demo.py`)
- [x] Protokol saldırıları: sahte ACK, eski mesaj tekrarı, sahte parça
- [x] netns + netem modu (`scripts/demo.py --mode netns`; kayıp saldırısı netem'i canlı değiştirir)
- [ ] Koşu sırasında netem değiştiren zaman çizelgesi ve hedefli saldırgan (aktarıcı)
- [ ] Canlı ekran
- [ ] Tek seed'lik deneme koşusu, sonra tam deney (sudo)
