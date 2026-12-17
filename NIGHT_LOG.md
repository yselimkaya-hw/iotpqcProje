# Gece günlüğü (18 Aralık 2026)

## Sabah özeti (geçici; bilgisayar kapanırsa burası okunur)
- Bitti: 0, 1 (baseline + ağaç), 2 (firmware bellek), 3 (hazırlık). 4 (demo/downgrade) sürüyordu.
- Başlatman gereken: aşağıda "3." başlığındaki komut (yaklaşık 10 dakika).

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
