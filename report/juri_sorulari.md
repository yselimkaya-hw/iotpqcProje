# Jürinin sorabileceği sorular ve kısa cevaplar

Sayılar `results/SUMMARY.md` dosyasından alındı. Cevaplar kısa tutuldu; ayrıntı için ilgili bölüm belirtildi.

## Motivasyon ve tasarım

**1. Neden MAC değil de imza? HMAC çok daha ucuz.**
Evet, HMAC çok daha ucuz. Tek alıcılı, kapalı bir sistemde yeterli de olur. İmza üç durumda gerekir:
- Veriyi birden çok taraf doğruluyorsa (ağ geçidi, bulut, denetçi): MAC'te anahtarı bilen herkes sahte mesaj da üretebilir.
- Ağ geçidi ele geçirilirse: MAC'te saldırgan sensör adına mesaj üretebilir, imzada yalnızca açık anahtarı elde eder.
- Veri yıllar sonra üçüncü bir tarafça doğrulanacaksa.

Biz de ACK için HMAC kullandık, çünkü imzalı bir ACK kilobaytlarca yer tutardı. (Rapor: Giriş)

**2. Kuantum bilgisayar henüz yokken bu neden bugünün sorunu?**
Sahadaki IoT cihazları uzun yıllar çalışır ve yazılımlarını ya da anahtarlarını değiştirmek zordur. Bugün kurulan bir cihaz, tehdidin gerçekleşebileceği dönemde hâlâ çalışıyor olabilir. İmzada "şimdi kaydet, sonra çöz" sorunu yoktur. Sorun, o dönemde sahte imza üretilebilmesidir. Bu yüzden cihaz baştan PQC ile tasarlanmalıdır.

**3. Neden parça bazında yeniden gönderim yok? Bu en kötü durumu modellemek değil mi?**
Evet, bilerek en kötü durumu, yani klasik 6LoWPAN davranışını modelledik (RFC 4944). Parça bazında kurtarma standart 6LoWPAN'da yok. Onun kazancı gelecek çalışma olarak bırakıldı. Parça bazında tekrar olsaydı büyük imzanın cezası azalır ve geçiş noktaları ML-DSA lehine kayardı. Bunu ölçmedik.

**4. Neden batch? Her okumayı ayrı imzalamak daha basit.**
PQC'de imzalama enerjisi ve imza byte'ları çok yüksek. Batch bu maliyeti B'ye bölüyor. Seçici, B = 1'e göre okuma başına enerjiyi yaklaşık %85 azaltıyor. Bedeli batch bekleme süresi ve büyüyen mesaj. Bu yüzden B, algoritmayla birlikte seçiliyor.

## Yöntem

**5. Neden gerçek kart değil de QEMU kullandınız? QEMU süreyi doğru vermez.**
Doğru, QEMU'yu süre için kullanmadık. QEMU'da yalnızca zamanlamadan bağımsız büyüklükleri ölçtük: stack, flash ve statik RAM. Bunlar QEMU'da geçerlidir ve pqm4 değerleriyle en çok %2,2 farkla uyuştu.
- İmzalama süreleri pqm4'ün gerçek kart ölçümlerinden alındı.
- Sensördeki seçicinin maliyeti için süre değil, komut sayısı ölçüldü. Cycle'a çevirirken CPI'nın 1-2 olduğunu varsaydık ve bunu açıkça belirttik.
- Gerçek kart bulamadık. Süre ve enerji için kart gerektiğini sınırlılıklarda yazdık.

**6. Ağ emüle edildi. Gerçek 802.15.4 sonuçları değişmez mi?**
Değişebilir. netem'de CSMA/CA, çakışma ve patlamalı kayıp yok. Kayıplar bağımsız. Gerçek bağlantıda kayıplar çoğu zaman ilişkili olur. Bu durumda aynı ortalama kayıpta, bir denemede tüm parçaların ulaşma olasılığı modeldekinden farklı çıkar. Modelin bu yapısı (q = (1-p)^(n+1)), kaybı bağımsız olan bir bağlantı için doğrulandı. Patlamalı kayıp gelecek çalışmadır.

**7. Model ölçüme uydurulmadı mı? R² = 0,992 fazla iyi görünüyor.**
Modelde gecikme ya da başarı verisine uydurulmuş parametre yok. Girdileri imza boyutları, ölçülen doğrulama süreleri, pqm4 cycle'ları ve ağ ayarları. Yüksek R²'nin nedeni, kaybın netem'de gerçekten bağımsız olması. Model de tam bu varsayımla kuruldu. Sapmalar rastlantıyla uyumlu: |z| > 2 oranı %4-5,3; beklenen yaklaşık %5. Gerçek radyoda bu kadar iyi uyum beklenmemeli.

**8. Uygulanabilirlik sınırında model iyimser çıktı (z = −2,8). Neden güvenlik payı eklemediniz?**
Çekirdeğin kayıp üretecini 400 başka seed'le yeniden hesapladık. Ortalama %99,1202 çıktı, yani model yanlı değil. Bizim seed'imiz, 400 seed içinde 1'e denk gelen bir rastlantıydı. Eşik %99,5 olsaydı 2016 seçimin 48'inin değişeceğini de raporladık.

**9. Neden üç kuyruk modeli? Hangisi doğru?**
Kingman ve KLB, kararlı durum (sonsuz süre) için yaklaşık formüller. Lindley ise sonlu bir koşuyu doğrudan benzetiyor. Uzun koşularda Lindley en iyi sonucu verdi (R² 0,947; KLB 0,898; Kingman 0,841). Seçici bu yüzden Lindley'i kullanıyor. Kingman hafif yükte bir üst sınırdır.

**10. ρ ≈ 0,98'deki tekrar deneyinde ortalama testi geçmedi. Model yanlış mı?**
Dağılım testi geçti, ama ortalama testi geçmedi (modelde %0,6 olasılık). Fark, seed'lere düşen kayıplardan geliyor. Aynı seed'lerin kayıplarıyla yapılan hesap, her koşuyu %1,1-2,5 farkla tutturuyor. Asıl ders şu: ρ 1'e bu kadar yakınken 300 mesajlık tek bir koşu ortalamayı güvenilir vermiyor; aynı ayarda 2,1 ile 15,2 s arası ölçtük. Ölçümün küçük ama sistematik olarak yukarıda kalmasının sebebini incelemedik; bunu söyleyeceğim.

**11. Cihaz değerleri literatürden. Sonuçlar bu değerlere ne kadar duyarlı?**
Geçiş haritasının dikey ekseni tam bu duyarlılığı gösteriyor: radyo byte'ı ile CPU cycle'ının enerji oranı (Şekil 1). Bu oran değiştikçe geçiş noktası kayıyor. En kritik değer, Falcon'un imzalama cycle'ı: geçici bir FN-DSA sürümünden ve yalnızca 10 çalıştırmadan geliyor. Falcon'un enerjisinin çoğu imzalama olduğu için geçiş noktaları bu değere duyarlı.

## Makine öğrenmesi ve sensörde seçim

**12. Neden makine öğrenmesi kullanmadınız?**
Kullandık ve olumsuz sonuç aldık. Derinliği 4 olan bir karar ağacı (61 byte) eğittik:
- Çözümlü koşulların %13-23'ünde yanlış seçti.
- Taban 1'de yaklaşık altıda birinde kısıt bozan bir çift önerdi.
- Görülmemiş okuma aralığına genellemedi.
- Basit kurala her tabanda üstün değildi.

Ayrıca gerek de yok: analitik model 2 KB kodla sensörde çalışıyor ve Python ile aynı seçimleri yapıyor. Öğrenilmiş bir yaklaşım, doğru ve ucuz olan modelin yerine kısıt bozma riski getiriyor.

**13. Daha büyük bir model (derin ağaç, sinir ağı) daha iyi olmaz mıydı?**
Muhtemelen doğruluk artardı. Ama karşılaştırma noktası analitik modelin kendisi. O zaten sensöre sığıyor ve hatasız. Daha büyük bir öğrenilmiş model hem daha fazla bellek ister hem de kısıt bozmama garantisi vermez. Seçicinin cihazdaki asıl maliyeti modelin kendisi değil, deadline için yapılan Monte Carlo hesabı. Onu ucuzlatmak için önceden hesaplanmış tablo ya da kapalı biçimli bir sınır daha mantıklı.

**14. Sensörde seçim yapmak imzalamaktan pahalı değil mi?**
Örnek sayısına bağlı:
- 100.000 Monte Carlo örneğiyle pahalı; bir imzalamanın 3,7-7,4 katı.
- 10.000 örnekle 2016 durumun hepsinde aynı seçimi veriyor ve tipik durumda bir ML-DSA-44 imzalamasının %37-75'i.

Seçim her mesajda değil, yalnızca yuvarlanmış tahmin değiştiğinde yeniden hesaplanıyor. Saldırısız durumda bu, mesaj başına bir imzalamanın %6-11'i kadar ek yük demek.

## Güvenlik

**15. Falcon da NIST kategori 1. Ona inmek neden saldırı sayılıyor?**
Falcon kırık değil. Ama sistem kategori 2 için tasarlandıysa, saldırgan onu kendi isteğiyle daha düşük bir güvenlik düzeyine çekmiş olur. Daha önemlisi: ağ geçidi kategori 1 imzayı kabul ettiği sürece sistemin güvenliği kategori 1'dir. Bu yüzden asıl savunma, ağ geçidinin tabanın altını reddetmesidir.

**16. Histerezis downgrade'i neden engellemiyor?**
Histerezis salınım için tasarlandı: daha ucuz seçime geçmeyi geciktirir. Sürekli bir saldırıda, şimdiki seçim kısıtları bozduğu için geçiş hemen yapılır. Histerezis yalnızca birkaç kararlık gecikme ekler. Gerçek ağda tabanın altında geçen süre histerezisle değişmedi. Fark birkaç puan, iki yönde de.

**17. Enerji sınırını neden 5× seçtiniz?**
Benzetimde 2×, 5× ve 10× denendi:
- 2× deadline'ı bozdu: geç ya da kayıp okuma %62.
- Sınırsız politika enerjiyi 12 katına çıkardı.
- 5×, enerjiyi 3,5 kata indirirken kaybolan okumayı yalnızca 4 puan artırdı.

Bu bir tasarım seçimi, optimum değil. Gerçek ağ deneyindeki stres senaryosunda sınır hiç devreye girmedi.

**18. Gerçek ağ deneyinde her koşul tek koşu. Sonuçlara güvenilebilir mi?**
Tek tek koşullar için sınırlı. Bu yüzden ölçümü 20 seed'lik benzetimle karşılaştırdık ve ana eğilimlere baktık. Ortalama mutlak fark küçük: taban altı süre 2,4 puan, enerji 0,09 kat. 120 karşılaştırmanın 7'si 2σ dışında; 5'i dönüş süresinde ve o ölçünün tanımı iki tarafta biraz farklı. Tekrarlı koşular ve netns modu gelecek çalışma. Seed değiştirip "iyi" sonuç seçmedik.

## Genellenebilirlik

**19. Sonuçlar başka cihazlara ve ağlara genellenebilir mi?**
Nicel sonuçlar bu cihaz modeline bağlı. Geçiş noktaları radyo ve CPU enerjisinin oranına, imzalama cycle'larına, kayıp modeline ve deadline'lara bağlı. Örneğin Falcon'un imzalaması hızlanırsa geçiş noktası düşer. Genellenebilen yanlar şunlar:
- Yöntem: model, kısıtlar ve seçici.
- Nitel bulgular: düşük kayıpta imzalaması ucuz olan (büyük imzalı) algoritma, yüksek kayıpta kısa imzalı algoritma kazanır; batch PQC'de büyük tasarruf sağlar.
- Güvenlik ilkesi: uyarlama bir saldırı yüzeyi açar, savunma tabandan gelmelidir.

Model, başka bir cihazın değerleri config'e yazılarak yeniden çalıştırılabilir.

**20. En büyük sınırlılık nedir? Bir yıl daha olsa ne yapardınız?**
En büyüğü gerçek donanım olmaması. Cihaz değerleri literatürden, ağ emülasyon, kayıplar bağımsız. Bir yıl daha olsa sırasıyla şunları yapardım:
1. Bir STM32F407 ve 802.15.4 radyosuyla imzalama süresini, enerjiyi ve seçici maliyetini ölçmek.
2. Gerçek ya da patlamalı kayıplı bir bağlantıda modeli yeniden doğrulamak.
3. Parça bazında yeniden gönderimin etkisini incelemek.
4. Downgrade deneyini tekrarlı ve netns modunda koşmak.
