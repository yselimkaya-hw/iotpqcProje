# firmware/

Cortex-M4 tarafı. Şimdilik gerçek kart yok; bellek ölçümü QEMU'da (`mps2-an386`) yapılır.

| Klasör | İçerik |
|---|---|
| `bench/` | İmzalama ve doğrulama için stack, flash ve statik RAM ölçümü |
| `selector/` | Karar ağacı seçicisi (`select.c`, olumsuz bulgu; tabloları `scripts/train_tree.py` üretir) ve analitik seçici (`model.c`; `model_data.h`'yi `scripts/onboard_model.py` üretir) |
| `bench/onboard.c` | Analitik seçicinin QEMU'da komut sayısı (`-icount`); `make onboard` |

## Bellek ölçümü

Gerekenler: `arm-none-eabi-gcc`, `qemu-system-arm`, `make`, `curl`. `newlib` gerekmez.

```bash
firmware/bench/fetch.sh                       # pqm4 kaynakları, sabit commit (bir kez)
.venv/bin/python scripts/measure_firmware.py  # derler, QEMU'da çalıştırır, CSV yazar
```

- **Stack:** işlemden önce stack'in altındaki 256 KB bilinen bir değerle boyanır, sonra boyanın nereye kadar
  bozulduğuna bakılır (stack painting). 10 anahtar x 5 mesaj boyu (B = 1, 2, 5, 10, 20) içinde en büyüğü alınır.
- **Flash ve statik RAM:** yalnızca imzalayan ve yalnızca doğrulayan iki ayrı programın linker map'inden,
  algoritmanın ve SHA-3'ün payı. Anahtar üretimi ve yardımcı kod dahil değildir.
- **Doğruluk:** her imza cihaz kodunda doğrulanır, bir biti bozulan mesajın reddedildiği de kontrol edilir.
  ML-DSA imzası ayrıca bilgisayarda liboqs ile doğrulanır.
- Derleme ayarları pqm4'ünkiyle aynıdır (`-O3`, sert FPU); derleyici sürümü farklıdır.

### QEMU ile ZAMAN ÖLÇÜLMEZ

QEMU komutların sonucunu doğru üretir, süresini değil: komut başına cycle'ı, flash beklemesini ve
önbelleği modellemez. Çalışma süresi bilgisayarın hızına bağlıdır. Bu yüzden burada süre raporlanmaz;
`configs/device.yaml` içindeki imzalama cycle'ları pqm4'ün gerçek kart ölçümleridir. Süre için gerçek bir
kart (ör. STM32F407) gerekir. Stack, flash ve statik RAM ise zamanlamaya bağlı değildir, QEMU'da geçerlidir.

### Dikkat

- Ölçümdeki rastgele sayı üreteci (`start.c`) tekrarlanabilirlik içindir ve **güvenli değildir**; üründe
  donanım üreteci kullanılmalıdır.
- "Falcon-padded-512" satırları pqm4'ün geçici FN-DSA sürümüdür. liboqs'un Falcon'u ile karşılıklı çalışması
  beklenmez, bu yüzden liboqs kontrolü ona uygulanmaz.
