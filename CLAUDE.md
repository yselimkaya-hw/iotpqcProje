# Proje: Kayıplı IoT bağlantılarında PQC imzalı veri iletimi

## Amaç
Bitirme projesi + dergi makalesi. Bir IoT sensörü B adet okumayı (her biri d byte) tek bir
post-kuantum imzayla (s byte) imzalayıp gönderiyor. Mesaj, f byte'lık parçalara bölünüyor
(802.15.4/6LoWPAN emülasyonu). Tek bir parça kaybolursa mesajın TAMAMI tekrar gönderiliyor
(klasik 6LoWPAN davranışı, parça bazında tekrar yok). Alıcı mesajı birleştirip imzayı
doğruluyor ve ACK gönderiyor.

## Araştırma soruları
1. İmza algoritması × batch boyutu × kayıp oranı × gecikme, teslim gecikmesini ve
   başarı oranını nasıl etkiliyor?
2. Analitik model: n = ceil((B*d + s)/f), q = (1-p)^(n+1), beklenen deneme = 1/q.
   Bu model ölçümleri ne kadar iyi açıklıyor?
3. Analitik model tabanlı (algoritma, B) seçici, sabit seçimlere ve elle yazılmış basit bir
   kurala göre ne kazandırıyor? Bu seçici sensörde doğrudan çalıştırılabilir mi: bütün adaylar
   için optimumu hesaplamak kaç işlem, Cortex-M4'te kaç cycle ve kaç µJ tutar, pqm4 imzalama
   maliyetine göre ne kadardır? (Seçimleri öğrenen küçük karar ağacı denendi; olumsuz bulgu
   olarak raporlanır.)
4. Cihaz RAM'i (doğrulama stack'i + birleştirme tamponu) seçimi nasıl kısıtlıyor?
5. Adaptif seçici, kayıp enjekte eden bir saldırgana karşı (downgrade) nasıl korunur?

## Algoritmalar
Falcon-512, ML-DSA-44, ML-DSA-65, SLH-DSA-SHA2-128s; referans olarak Ed25519.
liboqs (Python: liboqs-python) kullanılacak.

## Teknik kurallar
- Python 3, tek bir repo, modüler yapı (src/, scripts/, data/, results/, firmware/).
- Ağ emülasyonu: Linux network namespace + veth + tc netem (kayıp her iki yöne).
- Her deney yapılandırması bir config dosyasından okunur, sonuçlar CSV'ye yazılır.
- Rastgelelik için seed sabitlenir, deneyler tekrarlanabilir olmalı.
- Her modül için basit testler yazılır.
- Kod sade ve yorumlu olmalı; kullanıcı kodun her parçasını jüriye açıklayabilmeli.
- Büyük bir değişiklikten önce plan çıkar ve onay bekle.