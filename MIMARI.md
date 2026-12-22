# Uygulama mimarisi (kısa harita)

Değişiklikten önce buraya bak; yalnızca işin dosyalarını aç. Mimari değişirse bu dosyayı güncelle. Son güncelleme: 22.12.2026

## Arayüz: `streamlit_app.py` (~4800 satır, tek dosya)
- Açılışta `src_modullerini_tazele()` (satır ~30-70): kod güncellenince `src` modüllerini yeniden yükler.
- `main()` (sonda): sayfa seçimi -> `sekme_ozet`, `sekme_hisse`, `sekme_emtia_doviz` (altın/gümüş/döviz/Brent kutuları ve grafikleri `EMTIA_DOVIZ`, dağılım bilgisi `emtia_dagilim_bilgisi`), `sekme_tarama`, `sekme_sektorler`, `sekme_haberler`, `sekme_raporlar`, `sekme_fonlar` (Fonlar: `raporlar/fonlar.json`, hesap `src/fonlar.py` + `config/fonlar.yaml`, hisse içeriği `src/fon_icerik.py` KAP aylık portföy raporu, cumartesi `fonlar.yml`; yalnız bilgi), `sekme_dayananlar` (Düşüşte dayananlar: `raporlar/dusus_dayanim.json`'u gösterir, hesap `src/dusus_dayanim.py`, cumartesi `dusus_dayanim.yml`; puana girmez).
- Bildirimler sayfası `sekme_bildirimler` (yalnız sahip; hisse sayfasında `bildirim_dugmesi`): ayar gizli repoda `portfoy/bildirim.yaml` (`portfoy_kayit.bildirim_*`), gönderim `src/bildirim.py` + `bildirim.yml` (Telegram; mod `bagla` sohbeti eşler, `tani` kaynak denemesi). İş kaydına kişisel bilgi yazılmaz: çıktı yalnız `_yaz` ile.
- Özet'te `veri_sagligi_satiri` (`src/veri_sagligi.py`, yeni kaynak eklenince `KAYNAKLAR`'a satır) ve `gun_hareketleri_bolumu` (`src/gun_hareketleri.py`, TradingView taraması; bildirimler de bunu kullanır).
- Hisse sayfası: `sekme_hisse` -> hazır rapor ya da canlı rapor -> `hisse_raporu_goster` (başlık `hisse_basligi`, sekmeler, `sektor_tablosu_goster`, düğmelerin altında `fiyat_grafigi_bolumu`: son 1 yıl fiyat + 200 günlük ortalama, veri `fiyat_gecmisi_2y`; altında `hacim_grafigi`: son 3 ay günlük hacim + 20g ortalama, %95 tavan, altında `hacim_yorumu` tek satır). "Sektör & haberler" sekmesi: sektör uyarıları + son KAP (`sektor_haber_bolumu`), hisse haberleri, sektör başlıkları (`sektor_basliklari_bolumu`); bilgi satırları `src/sektor_bilgi.py` (kapasite kullanımı, öncü gösterge `oncu_satiri`: üretim endeksi / elektrik tüketimi `data/evds_oncu.csv`, yabancı akışı).
- Raporlar sayfası: `sekme_raporlar` -> `rapor_secici` -> `rapor_goster` (`rapor_ayristir`: özet, `**Ad:** değer` kutuları, `## ` bölümleri katlanır, yasal not).
- Özet sayfası: `sekme_ozet` (telefon sırası 15.12.2026): `canli_ozet` (karar kartı `karar_karti` + `piyasa_kutulari(ana=OZET_ANA_KUTULAR)`), `piyasa_degerleme_bolumu`, `sepet_bolumu`, sonra Ayrıntılar: `karar_ayrintilari` (reel faiz paneli, beklenti takvimi `beklenti_takvimi_paneli` -> `src/beklenti_takvimi.py`: PPK tarihleri `config/ppk_takvimi.yaml`, PKA `data/evds_beklenti.csv` ya da PKA raporu, beklenen reel faiz yolu; piyasa sinyalleri + ekonomi nabzı, BIST 100 nedeni, kapı), `canli_liste_bolumu` (açılır), favoriler, küresel, makro. Önemli satır üstte, gerisi açılır bölümde. İşlem görmeyen kod hisse sayfasında açıklama gösterir (`islem_gormeyen`).
- Yazı: uygulama başında st.markdown/caption/expander vb. `dolar_kacir` ile sarılır ($ LaTeX sayılmasın; HTML'de &#36;). Hisse sayfası bilgi satırına faiz duyarlılık notu `sektor_bilgi.faiz_satiri` (`config/faiz_duyarlilik.yaml`).
- Grafikler (altair): dokununca seçim yazısı ortak `dokun_katmanlari` (veride `etiket` sütunu), yazı rengi `_grafik_yazi_rengi` (tema). Yeni grafik eklerken bunu kullan, tooltip kullanma (telefonda takılı kalıyor).
- Önbellek: `hazir_paket()` / `hazir_kayit()` hazır veri paketini `st.cache_resource` ile **30 dk** tutar. Bellekteki rapor nesneleri eski sınıftan kalabilir: Rapor'a alan eklenirse okuyan kod `sr.rapor_guncelle` ya da `getattr` ile eski nesneye dayanıklı olmalı.

## Puan, tarama, takip listesi, sepet (canlı karar zinciri; değişiklik test ve onay ister)
- `src/temel_skor.py`: skor kartı, ön filtre, sektör içi sıralama (BIST sektörü). Ayarlar `config/kurallar.yaml`.
- `src/metrikler.py`: borsapy'den skor metrikleri. `src/veri_guvenilirligi.py`: veto bantları.
- `src/tarama.py`: `puanla` (tek skor kaynağı), tüm BIST taraması, takip listesi (`config/takip_listesi.yaml`, skor >= 3,5).
- `src/etiketler.py`: Potansiyelli / Sabır isteyen / Düşen bıçak / İzlemede (bilgi). Düşen bıçak filtresi takip listesinde uygulanır. `src/etiket_denetimi.py`: etiketleri bağımsız veriyle yeniden kurar (Actions, haftalık).
- `src/veri_kopyasi.py`: testler için sabit veri kopyası (`config/veri_kopyasi.yaml`). `src/dolar_trend_testi.py`: ön kayıtlı dolar bazlı trend çıkışı testi.
- `src/canli_takip.py`: haftalık listeyi dondurur, sonucu izler (`--bicak` kontrolü); ayrıca Özet'teki canlı listeyi kurar ve saklar (`canli_secim`, `canli_kaydet`, `canli_oku`).
- `src/birlesik_strateji.py`: `sepet_sec` (takip listesinden 6 BIST 30 + 4 diğer), dengeleme, getiri kaydı.
- `src/dengeleme_kosulu.py`: zincirin sırası ve veri şartı (tarama -> dengeleme -> aylık kayıt; önceki ayın TÜFE'si beklenir, veri yoksa eski hedef kalır; `config/tufe_takvimi.yaml`). İş akışı ön kontrolü de bu dosya (yalnız standart kütüphane). `src/prova.py`: kayda yazmayan prova (`ileri_kayit.yml`, prova = evet).
- `src/skor_gecmisi.py`: skor geçmişi CSV.

## Hisse raporu ve bilgi ekranları (puanı etkilemez)
- `src/sirket_raporu.py`: `Rapor` sınıfı, `olustur`, sektör kıyası (oranlar, medyan, sektör tablosu, sıra), özet cümle.
- `src/oranlar.py`: oranları mali tablolardan kendimiz hesaplar; Temel kartı da bunları kullanır (`temel_ozet.kendi_hesabimizla`). Denetim: `src/oran_denetimi.py` (kaynaklarla fark), `src/temel_bos_denetimi.py` (kartta boş alan), `src/secim_farki.py` (seçimlere etkisi); iş `oran_denetimi.yml`, `secim_farki.yml`. `src/tms29.py`, `src/birim_kesfi.py`: enflasyon muhasebesi.
- `src/adil_deger.py`, `src/adil_aralik.py`: adil değer ve aralığı. Finans şirketleri (banka, sigorta, kiralama/faktoring/tasarruf finansman, aracı kurum) `src/finans_adil.py`: birleşik likit finans havuzu, tekrarlayan kârla PD/DD–ROE ve F/K, tek seferlik çeyrek ayıklama (kıyas son 4 çeyrek; tekrarlayan ROE bugünkü özkaynakla), gerekçeli PD/DD için olağan özkaynak maliyeti (enf. bekl. + %5 reel + 5 puan) (tanı `finans_adil_tani.py`, `adil_yanlilik_tani.py`). Aracı kurumlarda reel gerekçeli PD/DD (TMS 29). `src/fiyat_olcek.py`: çarpanları başlıktaki anlık fiyata ölçekler (tarama ve oranlar fiyatından); denetim `src/eder_denetimi.py`. `src/piyasa_degerleme.py`: en likit 100 hissenin toplam F/K ve PD/DD'si son 10 yıla göre (Özet > BIST 100 bağlam satırı, `raporlar/piyasa_degerleme.json`); aynı dosyada kâr verimi (1/F/K) ile EVDS fonlama faizi farkı ve reel fark (`kar_verimi_satiri`), 10Y tahvil yalnız bugünkü bilgi; TÜFE borsapy'den inmezse EVDS yedeği, o da yoksa yazmaz. Raporda son 1 ay yorumu ("Aralığa yaklaşıyor / Spekülatif olabilir / Belirsiz") `src/hareket_yorumu.py` + `hareket_yorumu_satiri` (adil aralık bölümünde). `src/bilanco.py`: kalite ölçütleri.
- `src/temel_ozet.py`: karne, sektör içi sıra ekranı. `src/seviyeler.py`, `src/teknik*.py`: teknik.
- `src/hareket_analizi.py`, `src/faktor_ayristirma.py`: "neden düştü/yükseldi" (Yahoo/FRED toplam 25 sn sınır, `seriler_getir`). BIST 100 için Özet'te `emtia_neden_bolumu(["BIST 100"], anahtar="bist")` + `bist_baglam_bolumu` (`src/bist_baglam.py`: yabancı payı, TR tahvil satırı, MKK pay senedi yatırımcı sayısı `yatirimci_oku` (İngilizce System Statistics PDF), CDS notu). Aracı kurum alımı başlıkları `hareket_analizi.araci_kurum_basligi_mi` ile "kısa vadeli işlem olabilir" etiketi alır. Emtia sayfasında `PETROL_NOTU`.
- `src/getiri.py`, `src/kurum_tahmin.py`, `src/kurum_raporlari.py`: kurum hedefleri.
- `src/sirket_kutusu.py`: hisse sayfasındaki "Şirket ne iş yapıyor" kutusu (KAP faaliyet konusu, tek çeyrek satış ve brüt kâr yönü, brüt marj, aracı kurum kapsamı; elle doğrulanmış şirket notu `config/sirket_notlari.yaml`). Yalnız bilgi. Tek hisse veri tanısı: `src/hisse_veri_tani.py` (`hisse_veri_tani.yml`, elle, KOD girdisi; çeyrek ayrımı, bedelsiz düzeltmesi, ön eleme, KAP dipnot alıntıları).

## Sektör grupları (üç katman)
- Resmi: `src/evren.py` (`SEKTOR_ENDEKSLERI`, `sektor_haritasi`) + `config/sektor_eslesme.yaml` + `src/sektor_eslesme.py`. Puan bunu kullanır.
- Asıl işe göre alt grup: `config/alt_sektor.yaml` (`adil_aralik.alt_sektor_haritasi`). Hisse raporu kıyası, adil değer ve hareket emsalleri kullanır; puan kullanmaz.
- Sektör sayfası ve akışlar: `src/sektor_durumu.py`, `sektor_gelismeleri.py`, `sektor_senaryo.py`, `sektor_takip.py`.

## Piyasa, makro, haber
- `src/piyasa.py` (özet), `kuresel.py` (küresel kart; `risk_havasi` genel hava cümlesi; TR tahvil borsapy boşsa `src/tahvil.py` doviz.com okuyucusu), `emtia.py`, `makro.py`, `beklentiler.py`, `siyasi_takvim.py`, `fon_akisi.py`, `katilim_fonu.py`.
- `src/kap_akisi.py`, `kap_sinyalleri.py`: KAP bildirimleri. `src/kap_anlasma.py`: yeni iş ilişkisi / sözleşme / ihale bildirimindeki ilk tutar → TL (Yahoo kuru) → bildirimden önceki kapanıştaki piyasa değerine oran; günlük kayıt `data/kap_anlasma.csv` (gizli repo, `kap_anlasma.yml`: hafta içi son 3 gün, cumartesi tüm BIST ~1 yıl). Uygulamada `kap_anlasmalari` (kayıt + son 10 günü canlı), hisse sayfası `kap_anlasma_bolumu`, Neden kutusunda olay etiketi ve satır. Puana girmez. Hisse haberleri `sektor_gelismeleri.hisse`: Google Haberler (genel + aracı kurum araması) + `HISSE_RSS` (Borsagündem, Rotaborsa, Foreks).
- `src/evds.py` (EVDS, cumartesi `faiz_verisi.yml`): faiz, yabancı akışı, makro, sektör kapasite kullanımı, PKA beklentileri (`BEKLENTI_TAKVIM` -> `data/evds_beklenti.csv`) -> gizli depoda `data/evds_*.csv`. `src/sektor_bilgi.py`: hisse sayfasında kapasite ve yabancı akışı bilgi satırları (puana girmez).

## Veri kaynakları
- borsapy (`vendor/`, `scripts/borsapy_guncelle.py`): fiyat, mali tablo, İş Yatırım tarama. İş Yatırım formatları: XI_29 sanayi (konsolide, 'Ana Ortaklık Payları' satırı var), UFRS_K banka/sigorta konsolide, UFRS banka/sigorta solo (yalnız konsolide yoksa), XI_29K faktoring/leasing (`sirket_raporu._grup_sirasi`, `oranlar._grup_sirasi`, `temel_test.mali_veri`). `src/veri.py`: fiyat geçmişi ve önbellek.
- `src/evren.py`: tüm BIST temel oranları. `src/evren_gecmisi.py`: borsadan çıkanlar dahil hisse listesi.
- yfinance ve diğerleri yalnız çapraz kontrol: `src/capraz_kontrol.py`, `dogrulama.py`.
- `src/hazir_veri.py`: günde 2 kez Actions'ta hazırlanan paket (`hazir-veri` dalı). `src/kisisel_senkron.py`: gizli depodan çıktı indirir (arşivde olmayan `raporlar/ALARM.md` silinir). Gizli depoya kayıt (`.github/actions/kisisel-kaydet`) kopyalar; silinmesi gereken dosyalar `sil:` ile verilir. Özet/Raporlar'daki "Sert hareket" uyarısı yalnız ALARM.md tarihi `makro_son.md` ile aynıysa görünür (`streamlit_app.alarm_guncel_mi`).
- `src/portfoy*.py`: kişisel portföy (gizli depo).

## Geçmiş testleri (Actions'ta koşar, ~10 satırlık özet yazar)
- Ön kayıt: `config/on_kayit.yaml` (sonuçtan önce yazılır). Ortak araç: `src/dogruluk.py`, `endeks_kiyasi.py`, `toplam_getiri.py`, `vergi.py`.
- Test modülleri: `*_testi.py`, `geri_test.py`, `adil_test.py`, `temel_test.py`, `m1_kiyas.py`, `agirlik_testi.py`, `dagilim_kapi_testi.py` (dağılım kapılı ve kapısız), `model_testi.py` (canlı skor geçmişte, bıçak, ayar seçimi, sektör rotasyonu; mali arşiv 2009+, banka kalemleri `temel_test.FINANS_KALEMLER`), `zaman_yolculugu.py`, `kazanan_analizi.py`. Her biri `.github/workflows/<ad>.yml` ile.
- İleri kayıt: `ileri_kayit.py` her ay (zamanlayıcı, ayın 4-16'sı 10:30, `ileri_kayit.yml` zinciri; kayıt tamamsa hemen çıkar) takip listesi, sepet ve izlemedeki kurallar (M2 ilk 10; L2 ve Q 12.12.2026'dan; Y düşüşte dayananlar 13.12.2026'dan, seçimi yalnız toparlanma tetiğinde `dusus_dayanim` yazar (`data/ileri_kayit/dusus_<tarih>.json`), satırı `y_satiri`; `liste_hafta` kendi giriş haftası) `data/ileri_kayit/kayit_<tarih>.json` olarak dondurur; ilk kayıt 10.12.2026. 2027 karar ölçümü kilitli `config/ileri_kayit_2027.yaml`'a göre `donem_degerlendir` (çeyreklik zincir, rastgele + sektör eşli rastgele; yeni kayıtlar `sektor` haritası taşır); kilit testi `tests/test_on_kayit_kilidi.py`. Puansız kıyas çizgisi `src/esit_agirlik.py` (kilitli `config/ileri_kayit_2027_esit.yaml`, kayıtta `esit_havuz`; karara girmez). Özet `raporlar/ileri_kayit_ozet.txt`; Raporlar sayfasındaki "İzlemedeki kurallar" tablosu `raporlar/izleme.json`'dan (`izleme_bolumu`); altında aday kuralların son kayıttaki hisseleri, rapor düğmesiyle (`aday_hisseleri_bolumu`; elenen kâr sürprizi de yalnız inceleme için).

## Testler ve iş akışları
- `tests/`: modül başına `test_<modul>.py`; sayfa duman testi `tests/test_arayuz_duman.py`. `Testler` iş akışı (`testler.yml`) her PR'da `pytest -q`.
- `hazir_veri.yml` (paket), `haftalik.yml` (tarama), `zamanlayici.yml`, `makro.yml`, `denetim.yml` (akıl sağlığı, `src/akil_sagligi.py`).

## Tipik değişiklik -> dosyalar
- Hisse sayfası görünümü: `streamlit_app.py` (`hisse_raporu_goster`) + `src/sirket_raporu.py` + `tests/test_sirket_raporu.py`, duman testi.
- Skor ölçütü: `src/temel_skor.py`, `config/kurallar.yaml`, `src/tarama.py` + ön kayıtlı test + onay.
- Takip listesi / sepet: `src/tarama.py`, `src/etiketler.py`, `src/birlesik_strateji.py`, `sepet_bolumu`.
- Sektör grubu ekleme: `config/alt_sektor.yaml` (bilgi) ya da `config/sektor_eslesme.yaml` (puanı etkiler).
- Yeni veri kaynağı: `src/veri.py` / `src/evren.py` + `hazir_veri.py` paketine ekleme.
- Paralel test: `src/paralel.py` (`calistir(ogeler, isle, birlestir)`; `--parca i --parca-sayisi N`, `--birlestir`) + yeniden kullanılabilir `.github/workflows/paralel.yml` (girdi `modul`, `parca_sayisi`; çağıran iş `permissions: {contents: write, actions: write}` ve `secrets: inherit` vermeli). Örnek: `src/paralel_deneme.py`.
- Hisse raporu (`src/sirket_raporu.py`): oranlar `tek_kaynak` ile evrenden (taramayla aynı); grupta 5'ten az şirket varsa `kendi_gecmisi_yorumu`; nakit/faaliyet satırları `nakit_ve_faaliyet_maddeleri` (`src/oranlar.py` fcf_soy, esas_soy, fin_parasal_soy, favok_fin_karsilama).
- Makro duyarlılık cümlesi: `src/hareket_analizi.makro_duyarlilik` (haftalık, piyasa etkisi ayrılmış, |t| ≥ 2).
