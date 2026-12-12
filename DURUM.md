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

## Aday (%95+, canlıya Mustafa'nın onayıyla)
- **P kâr sürprizi, 13 hafta tut** (`model_testi`, ön kayıt `model_testi_ek`): sınav 2021-2025 yıllık %103 (canlı kural %55,9), rastgele yüzdelik %100 (eşik %99), 12 ayda reel %10+ dönemlerin %62'si, en büyük düşüş -%25,6. Seçim döneminde (2010-2020) canlı kuraldan zayıftı (%20,8 vs %23,7); canlıya almadan önce açıklama tarihi sızıntısı kontrolü önerildi.

## İzlemede (%90-95, kural donduruldu)
- **L2** canlı skor + düşük oynaklık bileşeni: sınav %94. **Q** istikrarlı kâr + düşen borç: sınav %92, ama ortalama 1,7 hisse ve 12 ayda reel %10+ hedefini tutmuyor.
- **M2** (kâr yönü 0,7849 + momentum 0,2151; `agirlik_testi`): rastgele yüzdelik %92 (2019-2025). Kural değişmez; 10.12.2026 sonrası sonucu Aralık 2027'de mevcut skorla karşılaştırılır. İleri izleme hesabı henüz kurulmadı.

## Bekleyenler
- **Model doğrulama kodu** dal `claude/model-dogrulama`: PR açık, birleştirme Mustafa'nın onayıyla; aylık ileri kayıt zamanlayıcısı ancak main'e girince çalışır.
- **Dağılım testi (sıradaki büyük iş, ayrı oturumda):** varlıklar hisse (borsa), gram altın, gümüş, katılım fonu (Mustafa, 12.12.2026; dolar yok). Hedef ve kurallar önceki gibi: 6 ve 12 ayda enflasyonu açık farkla yenmek (12 ayda reel %10+), ön kayıt, son 10 yıl ana sonuç, üç sınıf karar.
- **Raporlar sayfası düzeni:** üstte özet kutusu + anahtar kutular, bölümler katlanır başlıklarda, yasal not en altta (`rapor_goster`). Dal `claude/raporlar-duzen`, testler geçti, birleştirme Mustafa'nın onayını bekliyor.
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

## Kararlar ve kurallar
Çalışma kuralları `CLAUDE.md`'de (her oturumda okunur). Burada tekrarlanmaz.
