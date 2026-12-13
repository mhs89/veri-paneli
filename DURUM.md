# Proje durumu

**İşe başlamadan önce bunu oku, bitince güncelle.** Son güncelleme: 12.12.2026 (model testi sonuçları)

**Oturum kuralları `CLAUDE.md`'de (her oturumda kendiliğinden okunur). Değişiklikten önce MIMARI.md'ye bak, yalnızca ilgili dosyaları aç; mimari değişirse MIMARI.md'yi güncelle.** Aynı anda tek oturum çalışır; yeni küçük istekler çalışan oturuma eklenir.

Biten işler ve ayrıntılı bulgular `DURUM_ARSIV.md`'de (gerekmedikçe açma). Bir iş bitince bir satırını oraya ekle, burada yalnız açık işler kalsın.

## Geçerli durum (canlıda)
- Canlı skor değişmedi: ağırlık karışımları (M1/M2) beceri eşiğini geçemedi, M1 mevcut skordan geride.
- Takip listesi: skor >= 3,5, düşen bıçaklar hariç. **Model testi (12.12.2026): bıçak kuralı 2020 öncesi ayrı dönemde geçmedi** (12 ayda fark -%1,1, geride kalma %53, şart %60); filtrenin listeden çıkarması mı yoksa yalnız uyarı mı olacağı Mustafa'nın kararını bekliyor.
- Canlı skor 2015-2025 birebir geçmişte: yıllık %35,2 (BIST 100 %28,3), rastgele yüzdelik %83, beceri kanıtı yok; daha iyisi kanıtlanana kadar kalır.
- Dağılım: Özet'te tek talimat dağılım hedefi, kapı yalnız bilgi (#52). Kapı testi: kapısız kural eşit/iyi.
- Sepet: takip listesinden canlı skora göre 6 BIST 30 + 4 diğer, eşit ağırlık; getiri kaydı Ocak dengelemesinde yeni kurala geçer.
- Hisse raporunda sektör kıyası asıl işe göre (`config/alt_sektor.yaml`); puan BIST sektörünü kullanır.
- Dip kuralları (D1-D4) geçmedi, kullanılmıyor.
- Hacim sinyali (BIST 100 200g üstü + hacim 50g üstü) geçmedi: yalnız bilgi satırı olabilir.
- Özet'te canlı liste: "Şimdi yenile" tüm BIST'i tarar (5–15 dk, sunucuda); kayıtlı sepet ayrı etiketli, getiri onunla ölçülür (#46, 9eb7220).
- Hisse sayfasında son 1 yıl fiyat grafiği ve 200 günlük ortalama (#47); veri yoksa kısa not.
- Dokununca tarih+değer yazısı (parmak kalkınca kapanır) tüm grafiklerde ortak `dokun_katmanlari` ile: hisse fiyatı, Özet piyasa göstergeleri (gram altın, döviz, endeks...), kurum hedefi grafiği, gelir çubukları. Grafik yazısı koyu/açık temaya göre renk alır (#54, 78ed354).

## İzlemede (%90-95, kural donduruldu)
- **L2** canlı skor + düşük oynaklık bileşeni: sınav %94. **Q** istikrarlı kâr + düşen borç: sınav %92, ama ortalama 1,7 hisse ve 12 ayda reel %10+ hedefini tutmuyor. L2 ve Q 12.12.2026'dan aylık ileri kayıtta; Raporlar sayfasında "İzlemedeki kurallar" tablosu.
- **M2** (kâr yönü 0,7849 + momentum 0,2151; `agirlik_testi`): rastgele yüzdelik %92 (2019-2025). Kural değişmez; 10.12.2026 sonrası sonucu Aralık 2027'de mevcut skorla karşılaştırılır. İleri izleme hesabı henüz kurulmadı.

## Bekleyenler
- **Model doğrulama** main'de (#53, 7729a10): aylık ileri kayıt ayın 4'ünde main'den çalışır; Raporlar'da "İzlemedeki kurallar" tablosu ve aday kuralların hisseleri (M2, L2, Q izlemede; kâr sürprizi elendi, yalnız inceleme).
- **Dağılım testi (sıradaki büyük iş, ayrı oturumda):** varlıklar hisse (borsa), gram altın, gümüş, katılım fonu (Mustafa, 12.12.2026; dolar yok). Hedef ve kurallar önceki gibi: 6 ve 12 ayda enflasyonu açık farkla yenmek (12 ayda reel %10+), ön kayıt, son 10 yıl ana sonuç, üç sınıf karar.
- **Raporlar sayfası düzeni:** üstte özet kutusu + anahtar kutular, bölümler katlanır başlıklarda, yasal not en altta (`rapor_goster`). Dal `claude/raporlar-duzen`, testler geçti, birleştirme Mustafa'nın onayını bekliyor.
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

- Canlıda (13.12.2026): telefonda grafik baloncuğu kaydırınca ekranda kalıyordu; tüm Altair grafikleri `grafik_goster` ile çiziliyor, her işaretin tooltip'i kapalı. Değer grafik içi yazıyla (dokun_katmanlari). Telefonda kaydırma kontrolü Mustafa'da.
- **Canlıda (#55, 699e88e, 13.12.2026):** hareket analizinde tek makro cümlesi (Brent, dolar; faiz geçmiş serisi yok); iş alanına göre sektör ekranda ve sepetin sektör sınırında (puan ve sektör makro puanı BIST sektöründe kalır, değişmesi test ister); paralel test altyapısı (`.github/workflows/paralel.yml`, `src/paralel.py`); TTKOM analizinden rapor düzeltmeleri: 5'ten az şirketli grupta "sektöre göre ucuz" ve sıra yok, F/K ve FD/FAVÖK şirketin çok yıllık ortalamasıyla kıyaslanır; rapordaki oranlar taramayla aynı hattan (`sirket_raporu.tek_kaynak`); serbest nakit akışı, kâr kalitesi (<0,80 uyarı), esas faaliyet kârı, finansman + parasal etki satırları (İş Yatırım TMS 29 parasal kazancı ayrı vermiyor). Eksik başlığı paydadan çıkarma anahtarı (`skor.eksik_grup`) `notr` kalır (Mustafa, 13.12.2026): etkisi 53 hisseden 6'sında puan değişimi, 2'si 3,5'i geçerdi (ISDMR, ANHYT sigorta, bilanço başlığı boş diye); eksik veri öne geçirmesin.
- **Bilanço puanı testi (f) (ayrı oturum):** net borç/FAVÖK (1,5 / 3) + FAVÖK/net finansman gideri, cari oran ağırlığı az. Önce mali arşive finansal gelir/gider satırları eklenmeli (paralel altyapıyla), sonra ön kayıt ve model_testi'nde canlı A ile kıyas; bankalar/sigortalar hariç.

## Kararlar ve kurallar
Çalışma kuralları `CLAUDE.md`'de (her oturumda okunur). Burada tekrarlanmaz.
