# Proje durumu

**İşe başlamadan önce bunu oku, bitince güncelle.** Son güncelleme: 12.12.2026

**Değişiklikten önce MIMARI.md'ye bak, yalnızca ilgili dosyaları aç; mimari değişirse MIMARI.md'yi güncelle.** Aynı anda tek oturum çalışır; yeni küçük istekler çalışan oturuma eklenir.

## Biten işler
- **#33** (6a9a2fc): Dip bilanço testi boş kıyas serisinde çökmüyor, TÜFE yoksa erken duruyor.
- **#34** (ea90b52): Uygulama yedeği oranları ve denetimi de sırayla başlatıyor.
- **#35** (a989e83): Özet kendiliğinden tazeleniyor, tarama arka planda sürüyor.
- **#36** (32d4d34): Özette altın, döviz, Brent canlı kaynaktan; sayfa altında sürüm satırı.
- **#37** (973d14c): Adil yeniden test: temettü dahil getiri, ortak ön kayıtlı ölçüt, iki katman.
- **#38** (362028a): Raporlar ve testler de canlı kaynaktan; makro eski veriyle alarm vermiyor.
- **#39** (f090cf9): Tarama takılmıyor: hisse başına süre sınırı, gerçek ilerleme.
- **#40** (44f9436): Açılış ekranı: tek karar kartı, sade renkler, hisse sepeti.
- **Düşen bıçak filtresi canlıda (12.12.2026):** takip listesi (skor ≥3,5) düşen bıçakları almaz; çıkanlar Tarama sekmesinde "Çıkarıldı (düşen bıçak)" satırında görünür, haftalık taramalarda da uygulanır. 8 Aralık listesinden çıkanlar: ISMEN, MAVI, AEFES, MGROS, ISGSY (15'ten 10 kaldı). Kontrol: `python -m src.canli_takip --bicak`.
- **#41** (12f055b): Her hisseye tek ad: Potansiyelli, Sabır isteyen, Düşen bıçak, İzlemede (bilgi; skoru ve listeyi değiştirmez). Düşen bıçak geçmiş testi kodu da bununla geldi.

- **#43** (979db47): **Sepet takip listesine bağlandı (12.12.2026, canlıda, kullanıcı: "Sepeti listeye bağla", "Canlıya al"):** hisse sepeti artık takip listesinden (canlı skor ≥3,5, düşen bıçak hariç) canlı skora göre seçilir: 6 BIST 30 + 4 diğer, eşit ağırlık; listede 10'dan az hisse varsa o kadar hisse. Eski faktör puanının (momentum, temettü verimi, esas faaliyet kârı payı sıralarının ortalaması) ilk 10'u ayrı bölümde bilgi olarak durur ("Faktör puanı yüksek, sepette olmayanlar"). Getiri kaydı (data/birlesik) bir sonraki dengelemede (Ocak) yeni kurala geçer; o zamana kadar 8 Aralık kaydındaki eski 10 hisseyle sayılır. 8 Aralık listesine göre sepet: CCOLA, TAVHL, TUPRS, MPARK, THYAO, KCHOL, ALARK, ANHYT, TABGD, RYGYO. Testler artık her PR'da `Testler` iş akışında koşar.

- **#44** (cdd76d6): **Arama listesinden işlem görmeyenler çıktı (12.12.2026, canlıda, kullanıcı: "İşlem görmeyen şirketleri çıkar", "Canlıya al"):** KAP listesi yalnız tahvil ihraç eden ya da payları borsada işlem görmeyen şirketleri de içeriyordu (ör. ADBNK Anadolubank; seçilince TradingView "invalid symbol"). Hisse/Özet/KAP arama kutuları artık yalnız İş Yatırım tarama ekranında (ortak_evren) ya da endeks üyeliğinde (XU030, XU100, XYLDZ, XUTUM) olan kodları gösterir. 12.12 verisi: 804 şirketten 177'si çıktı, 627 kaldı; BIST Tüm üyelerinden hiçbiri çıkmadı. Evren yoksa ya da işlem gören küme 300'den küçükse süzme yapılmaz. Taramalar, takip listesi ve sepet etkilenmez (onlar `hazir_veri.hisse_listesi` ve evren kullanır). Hazır pakete `ortak_endeks_XUTUM` eklendi.
- **#45** (fe9bec8): **Asıl işe göre sektör kıyası (12.12.2026, canlıda; kullanıcı: "Bunu yap", "Canlıya al"):** hisse raporundaki oran kıyası, sektör tablosu ve sektör içi sıra artık `config/alt_sektor.yaml` alt grubuyla yapılır (22 grup, 90 hisse; grupta oranı olan emsal yoksa BIST sektörü; tek emsalde uyarı). ASTOR emsalleri: BETAE, EUPWR, GEREL, SARAE, ALVES. TABGD (BIST: Turizm) yeni "Restoran zincirleri" grubunda BIGCH ile. Başlıkta kısa alt grup adı, özet cümlede BIST sınıfı da görünür. Veri kaynaklarında (İş Yatırım, BIST endeksleri) alt sektör alanı yok; mevcut elle tutulan dosya kullanıldı. Puan, tarama, takip listesi ve sepet BIST sektörünü kullanmaya devam eder; değişmedi.
- **#48** (73dfd03): **Eski rapor uyumu (12.12.2026, canlıda, kullanıcı: "Canlıya al"):** #45 canlıya çıkınca Hisse sayfası AttributeError verdi (KTLEV'de görüldü, hisseye özgü değil). Neden: bellekteki hazır veri paketi (30 dk) eski Rapor sınıfının nesnelerini tutuyor, yeni `alt_sektor` alanı onlarda yok. `sirket_raporu.rapor_guncelle` eski nesneyi yeni sınıfa taşır. Kural: Rapor'a alan eklerken okuyan kod eski nesneyle de çalışmalı.

- **Hisse sayfasında 1 yıllık fiyat grafiği (#47, 12.12.2026, canlıda; kullanıcı: "son 1 yıllık grafiksel olarak fiyatını da görebileyim", "Düzeltmeden sonra al"):** başlık ve düğmelerin hemen altında son 1 yıl kapanış (mavi) ve 200 günlük ortalama (turuncu kesikli). Veri `veri.fiyat_gecmisi(kod, "2y")` (borsapy), ortalama son 1 yılın her günü dolu olsun diye 2 yıl çekilir. Altında son kapanışın ortalamanın üstünde/altında olduğu yazar. Veri yoksa kısa not, hata yok. Skor, tarama, takip listesi ve sepet değişmedi.

## Önemli bulgular
- **Dip kuralları (D1-D4):** önceden yazılan ölçütleri geçmedi, hepsi BIST 100'ün gerisinde. Hacimle kurtarma denenmedi.
- **Adil yeniden test (2010-2025, temettülü):** temettü verimi ve birleşik puan geçti; düşük oynaklık, sabit karışım ve reel faiz rejimi geçmedi; geniş sepet ve Kuzey hedefe uygun ama beceri kanıtı yok.
- **Mevcut skor:** rastgele portföylerden ayırt edilemiyor; kârın yönüne bakmıyor (MAVI örneği).
- **Uzun dönem faktör testi (JKP Türkiye, 1990-2025):** son 10 yılda en güçlü ölçüt kârın yönü. Kalite, borç, oynaklık ve FD/FAVÖK için kanıt yok. Temettü 2016-2021'de güçlü, 2022-2025'te eksi.
- **Ağırlık karışımı:** 2016-2021 verisiyle bulunan karışım (temettü %41, kârın yönü %41, momentum %19) 2022-2025 kontrolünü geçti. Son 10 yılın tamamıyla bulunsa kârın yönü %78, momentum %22, temettü %0 olur (kontrol dönemi kalmaz). Momentumun en kötü 12 ayı -%54.
- **Ağırlık testi (M1/M2), bizim BIST verimiz 2019-2025 (12.12.2026, dal `claude/project-thread-ruyox5`, rapor gizli depoda):** ikisi de hedefi geçti (enflasyon, BIST 100, karışık sepet), ikisi de beceri eşiğini geçemedi: M1 rastgelelerin %88'inden, M2 %92'sinden iyi, eşik %95. Yıllık M1 %55,7, M2 %58,4, BIST 100 toplam %46,1. Karar: bir karışım kullanılacaksa M1 (2022-2025 bağımsız dönemde geçti, en büyük düşüş %35'e karşı %42); M2'nin üstünlüğü büyük olasılıkla ağırlıklarının aynı dönemde bulunmasından. Hiçbiri geçmediği için canlı skor ve takip listesi değişmedi.
- **M1 ile mevcut skor yan yana (12.12.2026, ön kayıt m1_kiyas, `src/m1_kiyas.py`, 2019-2025):** M1 üç maddenin üçünde de geride: yıllık %53,4'e karşı %60,0, en büyük düşüş %-35,1'e karşı %-31,9, 12 aylık pencerelerin yalnız %51'inde önde. Bilgi: mevcut skor bu düzende rastgelelerin %97'sinden iyi (eşik %95), M1 %78. Uyarı: sınanan C, canlı 1-5 skorun geçmişte kurulabilen karşılığı (adil_test.sec_birlesik), birebir aynısı değil. Karar: mevcut skor kalır, M1'e geçilmez.
- **Şu ana kadar ölçütü geçen tek kural düşen bıçak.** Takip listesi yeniden kurulursa yalnız bu kullanılır.
- **Düşen bıçak kuralı** (fiyat 6 ayda endeksin gerisinde, 200 günlük ortalamanın altında, reel kâr düşüyor): geçti. Bu hisseler sonraki 12 ayda diğerlerinin ortalama 12 puan gerisinde, dönemlerin %65'inde.

## Bekleyenler
- **Uzun dönem faktör testi kodu:** `claude/uzun-donem-testi` dalında, PR yok, main'de değil. Raporu gizli depoda.
- **İki katmanlı sistemin kalanı** ve açılış ekranında verisi eksik kalan kutular.

## Kararlar ve kurallar
- Not dosyaları ve yalnız test dalları sormadan yüklenebilir; main'e birleştirme ve canlıya alma için kullanıcıya sor.
- Ağır iş (hesap, test) GitHub Actions'ta koşar; her test yaklaşık 10 satırlık bir özet dosyası yazar, uzun kayıtlar okunmaz.
- Birkaç iş tek mesajda gelirse sırayla tek oturumda yapılır; bir iş, önce DURUM.md'yi okuyan yeni bir oturumla başlar.
- Aynı anda tek oturum çalışır; yeni küçük istekler çalışan oturuma eklenir (kullanıcı onayı 12.12.2026).
- Kapsam dar tutulur: projenin tamamı değil, işin gerektirdiği dosyalar okunur.
- Birleştirmeden önce bütün testler ve sayfa duman testi geçmeli.
- Ölçütler sonuçlara bakmadan önce `config/on_kayit.yaml`'a yazılır; sonradan değiştirilmez.
- Geçmeyen kural ek göstergeyle kurtarılmaz.
- Son 10 yıl ana sonuçtur; uzun geçmiş arka plan bilgisidir.
- Her sonuç notunda: "Yatırım tavsiyesi değildir."
