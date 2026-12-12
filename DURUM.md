# Proje durumu

**İşe başlamadan önce bunu oku, bitince güncelle.** Son güncelleme: 12.12.2026

**Oturum kuralları `CLAUDE.md`'de (her oturumda kendiliğinden okunur). Değişiklikten önce MIMARI.md'ye bak, yalnızca ilgili dosyaları aç; mimari değişirse MIMARI.md'yi güncelle.** Aynı anda tek oturum çalışır; yeni küçük istekler çalışan oturuma eklenir.

Biten işler ve ayrıntılı bulgular `DURUM_ARSIV.md`'de (gerekmedikçe açma). Bir iş bitince bir satırını oraya ekle, burada yalnız açık işler kalsın.

## Geçerli durum (canlıda)
- Canlı skor değişmedi: ağırlık karışımları (M1/M2) beceri eşiğini geçemedi, M1 mevcut skordan geride.
- Takip listesi: skor >= 3,5, düşen bıçaklar hariç (ölçütü geçen tek kural düşen bıçak).
- Sepet: takip listesinden canlı skora göre 6 BIST 30 + 4 diğer, eşit ağırlık; getiri kaydı Ocak dengelemesinde yeni kurala geçer.
- Hisse raporunda sektör kıyası asıl işe göre (`config/alt_sektor.yaml`); puan BIST sektörünü kullanır.
- Dip kuralları (D1-D4) geçmedi, kullanılmıyor.
- Hacim sinyali (BIST 100 200g üstü + hacim 50g üstü) geçmedi: yalnız bilgi satırı olabilir.
- Özet'te canlı liste: "Şimdi yenile" tüm BIST'i tarar (5–15 dk, sunucuda); kayıtlı sepet ayrı etiketli, getiri onunla ölçülür (#46, 9eb7220).
- Hisse sayfasında son 1 yıl fiyat grafiği ve 200 günlük ortalama (#47); veri yoksa kısa not.

## Bekleyenler
- **Model doğrulama (12.12.2026, dal `claude/model-dogrulama`):** ön kayıt `model_testi` ve `banka_verisi` (`config/on_kayit.yaml`). A canlı skor birebir geçmişte, B düşen bıçak 2020 öncesi, C ayar seçimi (seçim 2021 öncesi, sınav 2021-2025, eşik %99), D sektör rotasyonu (E1 hedef, E2 sektör çıkışı), banka/sigorta verisi, aylık ileri kayıt. Hiçbiri canlıya onaysız girmez.
- **Raporlar sayfası düzeni:** üstte özet kutusu + anahtar kutular, bölümler katlanır başlıklarda, yasal not en altta (`rapor_goster`). Dal `claude/raporlar-duzen`, testler geçti, birleştirme Mustafa'nın onayını bekliyor.
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

## Kararlar ve kurallar
Çalışma kuralları `CLAUDE.md`'de (her oturumda okunur). Burada tekrarlanmaz.
