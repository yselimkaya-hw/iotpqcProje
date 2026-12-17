# Gece günlüğü (18 Aralık 2026)

## Sabah özeti

**Dal:** `gece-calismasi`. Push edilmedi, sudo kullanılmadı, ağ koşusu yapılmadı. 126 test geçiyor.

### Bitenler
| Madde | Durum | Nerede |
|---|---|---|
| 1a. Sabit seçimler ve kural | bitti | `results/SUMMARY.md` bölüm 7a |
| 1b. Karar ağacı | bitti | `results/SUMMARY.md` bölüm 7b, `fig6_tree.pdf` |
| 2. Firmware bellek ölçümü | bitti, dört uygulama da çalıştı | `results/SUMMARY.md` bölüm 8, `firmware/README.md` |
| 3. Sabit Falcon ağ doğrulaması | hazır, **sen başlatacaksın** | aşağıdaki komut |
| 4. Demo ve downgrade tasarımı | doküman ve ağsız ön benzetim bitti | `docs/demo_downgrade_plan.md` |

### Yarım kalan
- Sensör ve ağ geçidinin demo sürümü, saldırgan programı ve canlı ekran yazılmadı: önce aşağıdaki kararlar gerekiyor.
- Gerçek kartta süre ölçümü yok; QEMU süre ölçemez.

### Senin başlatacağın komut (yaklaşık 10 dakika, bilgisayar prizde olsun)
```bash
cd ~/local/projects/iotpqcProje
sudo systemd-inhibit --what=sleep:idle:handle-lid-switch .venv/bin/python scripts/run_grid.py \
    --grid configs/runs_falcon_padded.yaml --workers 8
.venv/bin/python scripts/analyze_falcon_padded.py
```

### Öne çıkan sonuçlar
1. **Seçici B = 1'e göre yaklaşık %85 enerji kazandırıyor.** "Hep ML-DSA-44 B = 10"a göre enerji kazancı ise %0: uygulanabildiği
   her yerde zaten en iyi seçim o. Fark, taban 1 ve 64 KB'de çözümlü 128 durumun 82'sinde kısıtları bozması.
2. **Karar ağacı küçük (61 byte) ama modelin yerini tutmuyor.** Taban 1'de çözümlü koşullarda doğruluk %77, seçimlerin %16'sı
   kısıt bozuyor. Görülmemiş okuma aralığına genellemiyor. Bütün koşullardaki %96 gibi doğruluklar yanıltıcı.
3. **Stack değerleri pqm4 ile en çok %2,2 farklı**, hiçbir RAM kararı değişmiyor. RAM kısıtı imzalamadan geliyor; doğrulama
   bütün uygulamalarda 16 KB'ye rahat sığıyor.
4. **Downgrade'i histerezis değil, güvenlik tabanı engelliyor** (ön benzetim). Bedeli: taban 2'de sürekli saldırı enerjiyi
   yaklaşık 12 katına çıkarıyor.

### Verdiğim önemli kararlar (gerekçeleri aşağıda)
- Her güvenlik tabanı için ayrı ağaç; eğitim ızgarayla değil rastgele koşullarla.
- Kural tabanlı seçicinin eşikleri sonuçlara göre ayarlanmadı, ama analiz tabloları bilinerek yazıldı.
- `newlib` olmadığı için pqm4'ün test düzeni yerine kendi küçük düzeneğim; algoritma koduna dokunulmadı.
- `device.yaml` pqm4 değerleriyle kaldı.

### Senden beklenen kararlar
1. Uygun seçenek yokken sensör ne yapsın? (Önerim: okuma başına enerjiye üst sınır.)
2. Demo sürümünde ACK'e kimlik doğrulama ve tazelik kontrolü eklensin mi? (Önerim: evet, yalnızca demo sürümüne.) Kodu
   okurken şu anki protokolde üç açık buldum: ACK taklit edilebiliyor, tek sahte parça birleştirmeyi sıfırlıyor, eski
   mesaj yeniden kabul ediliyor. Ölçümleri etkilemez; makalede yazılmalı.
3. Sensör firmware'i ile ağ geçidi aynı Falcon sürümünü kullanmalı: pqm4'ün FN-DSA'sı liboqs'un Falcon'u ile uyumlu değil.

## Ayrıntılı günlük

### 0. Başlangıç (00:05)
- `gece-calismasi` dalı `falcon-uzunluk`'un son commit'inden (`e59d42d`) açıldı. 103 test geçti.
- **Pil:** bilgisayar prizde değildi, %48. Karar: her adımdan sonra commit, uzun hesap yok.
- Araçlar: arm-none-eabi-gcc 16.2.0 ve qemu-system-arm 11.1.4 kurulu.

### 1. Araştırma sorusu 3 (00:05-00:15)
Sonuçlar: `results/SUMMARY.md` bölüm 7. Kararlar:
- **Uygulama seçimi:** sabit yöntemler de RAM'e sığan en ucuz uygulamayı (m4f / m4fstack) kullanır. Yoksa 16
  KB'de haksız yere hepsi elenirdi.
- **Yalnızca çözümü olan durumlar sayılır.** Çözümsüz durum hiçbir yöntemin suçu değildir.
- **Deadline:** kararsız kuyrukta zamanında oranı 0 sayılır, teslim edilmeyen okuma geç sayılır.
- **Kural bir kez yazıldı, sonuçlara göre ayarlanmadı.** Ama eşikleri (%2, %5) seçim tablolarını bilerek
  yazdım; SUMMARY'de belirtildi.
- **Her güvenlik tabanına ayrı ağaç:** taban bir politikadır, öğrenilen bir değere bağlı olmamalı. Bu, 5.
  soru (downgrade) için de gerekli.
- **Eğitim verisi ızgara değil rastgele koşullar:** ızgara p = 5, 10, 15 gibi seyrek noktalar içeriyor, eşik
  öğrenmeye yetmiyor. Yalnızca ızgarayla eğitilen ağaç da tabloda.
- **İki eğitim türü denendi** (bütün koşullar / yalnızca çözümlüler); seçim ayrı doğrulama kümesiyle yapıldı,
  test kümesine bakılmadı.
- `scikit-learn` `.venv` içine kuruldu ve `requirements.txt`'ye eklendi (sudo gerekmedi).
- `src/selector.py`'de küçük bir yeniden düzenleme var; ana seçimlerin 2016'sı da birebir aynı çıktı.

### 3. Sabit uzunluklu Falcon'un ağ doğrulaması (hazır, ÇALIŞTIRILMADI)
Sıra değişikliği: pqm4 kaynakları inerken bu adımı 2'den önce bitirdim.

```bash
cd ~/local/projects/iotpqcProje
sudo systemd-inhibit --what=sleep:idle:handle-lid-switch .venv/bin/python scripts/run_grid.py \
    --grid configs/runs_falcon_padded.yaml --workers 8
.venv/bin/python scripts/analyze_falcon_padded.py
```

**Tahmini süre: yaklaşık 10 dakika** (8 koşul paralel; en uzunu 10,1 dakika). 500'er mesaj, toplam 4000.

Kararlar:
- **8 koşul**, seçicinin taban 1 ve 64 KB'de Falcon'u aynı B ile seçtiği durumlardan: B = 10, 5, 2; f = 50 ve 98;
  kayıp %1, 2, 5, 10; D = 10-200 ms. Bir test her koşulun gerçekten seçildiğini kontrol ediyor.
- B = 10, p = %5, f = 98 iki gecikmeyle var: sabit uzunluğun 10 yerine 11 parça ettiği tek bölge burası.
- Mesajlar arka arkaya gönderildiği için kuyruk ölçülmez; başarı, deneme sayısı ve servis süresi ölçülür.
- Izgara dosyalarına `points` (tek tek koşul listesi) desteği eklendi. Eski kampanyalar hâlâ "0 bekliyor".
- **Koşudan önceki öngörü** (netem'in aynı seed'lerdeki kayıplarıyla): teslim 500, 500, 500, 498, 499, 499, 498,
  495. Son koşulda deneme sayısı modelden biraz yüksek çıkmalı (2,72'ye karşı 2,56); seed'den geliyor.
  Tekrar görmek için: `scripts/analyze_falcon_padded.py --predict`.

### 2. Firmware bellek ölçümü (00:15-00:25)
Dört uygulamanın dördü de derlendi ve çalıştı; atlanan yok. Sonuçlar: `results/SUMMARY.md` bölüm 8. Kararlar:
- **`newlib` kurulu değil** (kurmak sudo ister). pqm4'ün kendi test düzeni onu gerektirdiği için küçük bir
  düzenek yazdım: başlangıç kodu, linker script ve dört `string.h` fonksiyonu. Algoritma kodu değiştirilmedi.
- **pqm4 kaynakları repoya konmadı**; `firmware/bench/fetch.sh` sabit commit'ten indirir (bu gece indi).
- Falcon için pqm4'ün `fndsa_provisional-512` uygulaması: cihaz modelindeki değerlerin kaynağı da o.
- İmzalama ve doğrulama için ayrı programlar derlendi; flash, sensör ve alıcı rolleri için ayrı okunabiliyor.
- **`device.yaml` değiştirilmedi:** fark en çok 108 byte ve hiçbir RAM kararını değiştirmiyor.
- QEMU'da süre ölçülmedi; nedeni `firmware/README.md`'de.

### 4. Demo ve downgrade (00:25-00:30)
- Doküman: `docs/demo_downgrade_plan.md`. Yazılan kod: `src/adaptive.py` (kayıp ve gecikme tahmini, histerezis) ve
  `scripts/simulate_adaptive.py` (ağsız benzetim).
- **Sensör ve ağ geçidi programlarına dokunulmadı:** eski ölçümlerin protokolü değişmesin.
- **Uygulanamaz seçimden çıkış histerezis beklemez;** beklemesi deadline kaçırmak demek olurdu.
- Benzetim parametreleri (%6 kayıp, 60 s darbe, pencere 60 deneme) bir kez yazıldı, sonuca göre ayarlanmadı.
- Benzetimde gecikme biliniyor varsayıldı; gecikme tahmini canlı deneyde sınanacak.
