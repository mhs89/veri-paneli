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
- Özet'te canlı liste: "Şimdi yenile" tüm BIST'i tarar (5–15 dk, sunucuda); kayıtlı sepet ayrı etiketli, getiri onunla ölçülür (#46, 9eb7220).
- Hisse sayfasında son 1 yıl fiyat grafiği ve 200 günlük ortalama (#47); veri yoksa kısa not.

## Bekleyenler
- **Hacim sinyali testi (12.12.2026):** S1 = BIST 100 200g ortalama üstünde VE hacim 50g ortalama üstünde; S0 = yalnız 200g; al-tut; 2015-2025. Ölçüt (`config/on_kayit.yaml`, `hacim_sinyali`): S1 rastgele zamanlamaların %95'ini ve S0'ı geçmeli; geçmezse hacim yalnız bilgi satırı, kurtarma yok. Dal `claude/hacim-sinyali-testi`, Actions'ta koşuyor.
- **Raporlar sayfası düzeni:** üstte özet kutusu + anahtar kutular, bölümler katlanır başlıklarda, yasal not en altta (`rapor_goster`). Dal `claude/raporlar-duzen`, testler geçti, birleştirme Mustafa'nın onayını bekliyor.
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

## Kararlar ve kurallar
Çalışma kuralları `CLAUDE.md`'de (her oturumda okunur). Burada tekrarlanmaz.
