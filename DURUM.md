# Proje durumu

**İşe başlamadan önce bunu oku, bitince güncelle.** Son güncelleme: 13.12.2026 (dağılım 5 varlık testi, bilanço testi, EVDS verileri, hedef kaydı, küçük işler)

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

## 13.12.2026
- **Dal `claude/tek-oturum` (birleşme Mustafa'nın onayını bekliyor):** (1) finans sınıflandırması `temel_skor.finans_mi` (BIST sektör grubu esas, 78c71e7'den; `FINANS_GRUP_ESAS` anahtarı). Etki (puan_farki, 13.12.2026): 63 hisseden 4'ünün skoru değişti: TRGYO +0,36 (3,5'i geçer, izleme listesine girer), TAVHL +0,18, RYGYO -0,06, GLYHO -0,18; listeden çıkan yok; (2) hisse fiyat grafiğinin altında hacim çubukları + 20g ortalama; (3) "Borç durumu" satırına kısa vadeli finansal borç payı (bilgi); net döviz pozisyonu standart mali tablolarda yok (dipnotta), eklenmedi; (4) Sektör & haberler sekmesine sektör haber başlıkları (KAP ve hisse haberleri zaten vardı); (5) yeni üst sekme "💱 Emtia ve Döviz": emtia/döviz kutuları ve grafikleri (Özet'te artık yalnız endeks grafikleri), reel faiz, hedef altın payı, döviz kuralı izleme durumu. Hepsi yalnız gösterim. Eski iki kırmızı test (TMS29) 12.12'de #50 ile düzelmişti.
- **Sektör öncü göstergeleri:** ODMD otomobil, TÜRKBESD beyaz eşya ve elektrik tüketimi EVDS'de yok. EVDS `bie_kko2` sektör kapasite kullanımı (NACE 10-33, aylık, 2007'den) var; EVDS kodu `claude/faiz-bilanco` birleşince eklenebilir. Puandaki "makro_sektor" (ağırlık 0,10) aslında yalnız sektör endeksi trendi (40 hf ort.) ve BIST 100'e göre 3-6 ay gidişi (`sektor_durumu.puan_hesapla`); makro veri kullanmıyor.
- **Erken boğa B2 (ön kayıt erken_boga_b2): ELENDİ.** 3 koşulun 2'si (reel faiz düştü / yabancı akışı pozitife döndü, EVDS ödemeler dengesi aylık / piyasa F/K ucuz). Seçim 2010-07–2020 %12,9 vs taban %13,1 (✗), sınav 2021-2025 %57,8 vs %54,7 (✓), hedef 1-3 ✗, rastgele yüzdelik %98; sınav düşüşü %-15,1 (taban %-13,9). Sinyal 14 kez açıldı. Veri kontrolü: haftalık ve aylık yabancı akışı işaret uyumu %92, korelasyon 0,98. Kod `claude/erken-boga` (birleşmedi), özet gizli depoda. Kurtarma yapılmaz; dağılım kuralı değişmez.
- **Bilanço puanı testi (ön kayıt bilanco_testi): BIRAKILDI.** Sınav 2021-2025 B %54,6 / A (canlı) %56,1; 2015-2020 B %14,3 / A %18,2; rastgele yüzdelik B %90,6, A %92,2. Canlı bilanço formülü kalır. Kod ve mali arşiv sürüm 4 (finansman gideri satırları, 650 hisse) `claude/faiz-bilanco` dalında.
- **Finans sınıflandırması düzeltmesi** (`temel_skor.finans_mi`: BIST sektör grubu esas): canlıda GYO'lar ve TAVHL ham borsapy metni yüzünden finans sayılıp bilanço puanı almıyordu. `claude/faiz-bilanco` dalında; canlı puana etkisi ölçülmeden birleştirilmez.
- **EVDS verileri (yalnız kayıt, gizli depo, cumartesi otomatik):** `data/faiz_evds.csv` (politika/mevduat/ticari kredi faizi), `data/evds_ek.csv` (yabancı haftalık hisse akışı 2005-07 + 2020-09'dan, 12 ay enflasyon beklentisi 2001'den, beklenen reel faiz), `data/evds_makro.csv` (aylık: TÜFE 2003'ten zincirli, USD/EUR, ödemeler dengesi hisse akışı 2003'ten, banka kredisi 2005'ten zincirli, KKO ve reel kesim güveni 2007'den, brüt rezerv). Kod `src/evds.py`, iş `faiz_verisi.yml`; `claude/faiz-bilanco` dalında, birleşince main'den çalışır.
- **Canlıda (#56, 938735d):** kurum hedef fiyatı günlük kaydı (`src/hedef_gecmisi.py`, `hedef_kaydi.yml`, gizli depoda `data/hedef_gecmisi.csv`, puana girmez): ilk gün 80 hisse, hafta içi 18:30. 1-3 ay sonra revizyon yönüne bakılır.
- **Canlıda (#57, 7df72e0):** Zararda F/K, boş şirket adı, GYO'da F/K bilgi (puana girmez), Metal eşya-makine puanda Otomotiv / Beyaz eşya / Enerji ekipmanı / makine ve diğer. Etki: 60 hisseden 6'sının skoru değişti, izleme listesi aynı. 5'ten az hisseli alt grupta puan tüm evren sırasına düşer (kendi 3 yıllık medyanı puanda kullanmak ayrı test ister).

## İzlemede (%90-95, kural donduruldu)
- **Dağılım 5 varlık testi (ön kayıt dagilim_5varlik, kod `claude/dagilim-5varlik`, birleşmedi):** D (reel faiz < 0 iken fonun yarısı %50 USD + %50 EUR dövize) İZLEMEDE: seçim %13,7 / T %13,5, sınav %56,7 / %54,9, rastgele yüzdelik %93, ama sınavda en büyük düşüş %-17,3 / %-14,0; haftaların %67'sinde açık. K (ons kırpma) ELENDİ: rastgele %5, 15 yılda 4 kez açıldı. G (gümüş %5) ELENDİ: 12 ay reel %10+ oranı %31 / T %33, gümüş verisi yalnız 2018-08'den. Taban T sınavda 12 ay reel %10+ hedefini haftaların yalnız %33'ünde tuttu. D izlemede (Mustafa 13.12.2026 'İzlemeye al', 'Canlıya al'; 6ae8f72): `src/dagilim_izleme.py` ileri kayıtta D ve canlı dağılımı 13.12.2026'dan simüle eder (hisse ayağı BIST 100 fiyatı), Raporlar tablosunda satır; ilk rakam Ocak koşusunda. Canlı dağılım değişmedi.
- **L2** canlı skor + düşük oynaklık bileşeni: sınav %94. **Q** istikrarlı kâr + düşen borç: sınav %92, ama ortalama 1,7 hisse ve 12 ayda reel %10+ hedefini tutmuyor. L2 ve Q 12.12.2026'dan aylık ileri kayıtta; Raporlar sayfasında "İzlemedeki kurallar" tablosu.
- **M2** (kâr yönü 0,7849 + momentum 0,2151; `agirlik_testi`): rastgele yüzdelik %92 (2019-2025). Kural değişmez; 10.12.2026 sonrası sonucu Aralık 2027'de mevcut skorla karşılaştırılır. İleri izleme hesabı henüz kurulmadı.

## Bekleyenler
- **Model doğrulama** main'de (#53, 7729a10): aylık ileri kayıt ayın 4'ünde main'den çalışır; Raporlar'da "İzlemedeki kurallar" tablosu ve aday kuralların hisseleri (M2, L2, Q izlemede; kâr sürprizi elendi, yalnız inceleme).
- **Raporlar sayfası düzeni:** üstte özet kutusu + anahtar kutular, bölümler katlanır başlıklarda, yasal not en altta (`rapor_goster`). Dal `claude/raporlar-duzen`, testler geçti, birleştirme Mustafa'nın onayını bekliyor.
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

- Canlıda (13.12.2026): telefonda grafik baloncuğu kaydırınca ekranda kalıyordu; tüm Altair grafikleri `grafik_goster` ile çiziliyor, her işaretin tooltip'i kapalı. Değer grafik içi yazıyla (dokun_katmanlari). Telefonda kaydırma kontrolü Mustafa'da.
- **Canlıda (#55, 699e88e, 13.12.2026):** hareket analizinde tek makro cümlesi (Brent, dolar; faiz geçmiş serisi yok); iş alanına göre sektör ekranda ve sepetin sektör sınırında (puan ve sektör makro puanı BIST sektöründe kalır, değişmesi test ister); paralel test altyapısı (`.github/workflows/paralel.yml`, `src/paralel.py`); TTKOM analizinden rapor düzeltmeleri: 5'ten az şirketli grupta "sektöre göre ucuz" ve sıra yok, F/K ve FD/FAVÖK şirketin çok yıllık ortalamasıyla kıyaslanır; rapordaki oranlar taramayla aynı hattan (`sirket_raporu.tek_kaynak`); serbest nakit akışı, kâr kalitesi (<0,80 uyarı), esas faaliyet kârı, finansman + parasal etki satırları (İş Yatırım TMS 29 parasal kazancı ayrı vermiyor). Eksik başlığı paydadan çıkarma anahtarı (`skor.eksik_grup`) `notr` kalır (Mustafa, 13.12.2026): etkisi 53 hisseden 6'sında puan değişimi, 2'si 3,5'i geçerdi (ISDMR, ANHYT sigorta, bilanço başlığı boş diye); eksik veri öne geçirmesin.
- **Bilanço puanı testi (f) (ayrı oturum):** net borç/FAVÖK (1,5 / 3) + FAVÖK/net finansman gideri, cari oran ağırlığı az. Önce mali arşive finansal gelir/gider satırları eklenmeli (paralel altyapıyla), sonra ön kayıt ve model_testi'nde canlı A ile kıyas; bankalar/sigortalar hariç.

## Kararlar ve kurallar
Çalışma kuralları `CLAUDE.md`'de (her oturumda okunur). Burada tekrarlanmaz.
