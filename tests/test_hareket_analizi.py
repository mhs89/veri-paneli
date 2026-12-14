import numpy as np
import pandas as pd

from src import hareket_analizi as ha

GUNLER = pd.bdate_range("2025-11-01", periods=260)


def _seri(getiriler):
    return pd.Series(100 * np.cumprod(1 + np.asarray(getiriler)), index=GUNLER[:len(getiriler)])


def _df(seri, hacim=None):
    return pd.DataFrame({"Close": seri, "Volume": hacim if hacim is not None else 1e6})


rng = np.random.default_rng(0)
PIYASA = rng.normal(0, 0.01, 260)


def test_piyasa_kaynakli_dusus():
    m = PIYASA.copy(); m[-1] = -0.04
    h = PIYASA * 1.0 + rng.normal(0, 0.002, 260); h[-1] = -0.042
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), gun=1)
    assert "piyasa kaynaklı" in s["ozet"] and s["toplam"] < 0
    assert s["parcalar"][0]["ad"] == "Piyasa"


def test_sirkete_ozel_dusus_olayla():
    m = PIYASA.copy(); m[-1] = 0.002
    h = PIYASA + rng.normal(0, 0.002, 260); h[-1] = -0.08
    olay = [{"tarih": GUNLER[259], "baslik": "KAP: Özel Durum Açıklaması (Genel)", "tur": "kap"}]
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), olaylar=olay, gun=1)
    assert "şirkete özel" in s["ozet"] and "Özel Durum Açıklaması" in s["ozet"]


def test_kurum_hedefi_neden_sayilmaz():
    # MPARK 1 yıllık (09.12.2026): yükselişin "önemli olayları" yalnızca aynı günkü 3 kurum hedefiydi
    m = PIYASA.copy(); m[-1] = 0.002
    h = PIYASA + rng.normal(0, 0.002, 260); h[-1] = 0.08
    olay = [{"tarih": GUNLER[259], "baslik": f"{k}: hedef 645,00 TL, Al", "tur": "kurum"} for k in ("A", "B", "C")]
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), olaylar=olay, gun=1)
    assert s["onemli"] == []
    assert "hedef 645" not in s["ozet"] and "3 hedef fiyat" in s["ozet"] and "sonucu olabilir" in s["ozet"]
    assert all(o["etiket"] == "Kurum hedefi" for o in s["olaylar"])


def test_az_emsalde_sektor_payi_hesaplanmaz():
    m = PIYASA.copy(); m[-1] = 0.0
    h = PIYASA.copy(); h[-1] = 0.05
    dusen = _seri(np.r_[PIYASA[:-1], -0.05])
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), emsaller={"A": dusen, "B": dusen}, gun=1)
    sektor = next(p for p in s["parcalar"] if p["ad"] == "Sektör")
    assert sektor["deger"] == 0.0 and "Yalnızca 2" in sektor["aciklama"]


def test_sektor_kaynakli_ve_dis_etken():
    m = PIYASA.copy(); m[-5:] = 0.0
    sektor = PIYASA.copy(); sektor[-5:] = -0.02
    h = sektor + rng.normal(0, 0.001, 260)
    brent = np.zeros(260); brent[-5:] = 0.03
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), emsaller={"PGSUS": _seri(sektor), "TAVHL": _seri(sektor), "CLEBI": _seri(sektor)},
                  dis_etkenler={"Brent petrol": _seri(brent)}, gun=5, sektor="Ulaştırma")
    assert "sektör kaynaklı" in s["ozet"] and "Brent petrol" in s["ozet"]
    assert s["dis"][0]["etki"] == "olumsuz"


def test_belirgin_hareket_yok_ve_hacim():
    m = PIYASA.copy(); m[-1] = 0.001
    h = PIYASA.copy(); h[-1] = 0.002
    hacim = np.full(260, 1e6); hacim[-1] = 3e6
    s = ha.analiz(_df(_seri(h), hacim), _df(_seri(m)), gun=1)
    assert s["ozet"].startswith("Belirgin bir hareket yok") and "Hacim ortalamanın 3,0 katı" in s["ozet"]


def test_kisa_veri():
    s = ha.analiz(_df(pd.Series([1.0])), None, gun=5)
    assert s["toplam"] is None


def test_uc_aylik_donem():
    assert ha.DONEMLER["3 Aylık"] == 63 and 63 in ha.ESIK
    m = PIYASA.copy(); m[-63:] = -0.002
    h = m + rng.normal(0, 0.001, 260); h[-63:] = -0.004
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), gun=63)
    assert s["toplam"] is not None and s["toplam"] < -0.15
    assert s["parcalar"] and s["ozet"]


def test_alti_aylik_ve_bir_yillik_donem():
    for ad, gun in (("6 Aylık", 126), ("1 Yıllık", 250)):
        assert ha.DONEMLER[ad] == gun and gun in ha.ESIK
    m = PIYASA.copy(); m[-126:] = -0.002
    h = m + rng.normal(0, 0.001, 260); h[-126:] = -0.004
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), gun=126)
    assert s["toplam"] is not None and s["toplam"] < -0.3 and s["ozet"]
    # 1 yıllık veri 250 günden biraz kısa olsa da (tatiller) ilk günden hesaplanır
    kisa = _seri(h)[-245:]
    s = ha.analiz(_df(kisa), _df(_seri(m)[-245:]), gun=250)
    assert s["toplam"] is not None
    assert abs(s["toplam"] - (kisa.iloc[-1] / kisa.iloc[0] - 1)) < 1e-9
    # çok kısa veride yine sonuç yok
    assert ha.analiz(_df(_seri(h)[-150:]), None, gun=250)["toplam"] is None


def test_sektor_payi_ortanca_ile_asiri_emsal_carpitmaz():
    m = PIYASA.copy(); m[-1] = 0.0
    h = PIYASA.copy(); h[-1] = -0.02
    normal = _seri(np.r_[PIYASA[:-1], -0.02])
    asiri = _seri(np.r_[PIYASA[:-1], -0.09])
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), emsaller={"A": normal, "B": normal, "C": asiri}, gun=1)
    sektor = next(p for p in s["parcalar"] if p["ad"] == "Sektör")
    assert "ortancası" in sektor["aciklama"]
    assert abs(sektor["deger"] - (-0.02)) < 0.005  # ortalama olsaydı ≈ -0,043



def test_olay_onemi_genel_kural_devre_kesici_sonuc_sayilir():
    m = PIYASA.copy(); m[-21:] = 0.0
    h = PIYASA.copy(); h[-21:] = 0.02
    olay = [{"tarih": GUNLER[258], "baslik": "KAP: Pay Bazında Devre Kesici Bildirimi", "tur": "kap"},
            {"tarih": GUNLER[255], "baslik": "KAP: Özel Durum Açıklaması (Genel)", "tur": "kap"},
            {"tarih": GUNLER[250], "baslik": "KAP: Finansal Rapor", "tur": "kap"},
            {"tarih": GUNLER[252], "baslik": "Y kurumu hedef 50 TL", "tur": "kurum"},
            {"tarih": GUNLER[257], "baslik": "KAP: Pay Bazında Devre Kesici Bildirimi", "tur": "kap"}]
    s = ha.analiz(_df(_seri(h)), _df(_seri(m)), olaylar=olay, gun=21)
    assert [o["etiket"] for o in s["olaylar"]][:2] == ["Finansal rapor", "Özel durum açıklaması"]
    assert s["olaylar"][-1]["sonuc"] and "Devre" not in s["ozet"].split("önemli olaylar:")[1].split(".")[0]
    assert "Finansal Rapor" in s["ozet"] and "2 kez devre kesiciyle durdu" in s["ozet"]
    assert [o["etiket"] for o in s["onemli"]] == ["Finansal rapor", "Özel durum açıklaması"]


def test_sert_dususten_toparlanma_baglami():
    g = np.zeros(260); g[100:140] = 0.02; g[140:200] = -0.04; g[-21:] = 0.04
    s = ha.analiz(_df(_seri(g)), _df(_seri(np.zeros(260))), gun=21)
    assert s["baglam"] and "toparlanma" in s["baglam"] and "toparlanma" in s["ozet"]
    s2 = ha.analiz(_df(_seri(np.full(260, 0.001))), _df(_seri(np.zeros(260))), gun=21)
    assert s2["baglam"] is None


def test_genel_duyurular_ve_yanlis_eslesmeler_neden_sayilmaz():
    s = ha.olay_siniflandir
    k = lambda b: s({"tur": "kap", "baslik": f"KAP: {b}"})
    assert k("SPK İşlem Yasağı Nedeniyle Pay Duyurusu")["sonuc"]
    assert k("Finansal Rapor Ek Süre Taleplerine İlişkin SPK Değerlendirmesi")["sonuc"]
    assert k("Borsada İşlem Gören Tipe Dönüşüm Duyurusu")["sonuc"]
    assert k("Esas Sözleşme Tadili")["etiket"] == "Esas sözleşme değişikliği"
    assert k("Borçlanma Araçları, Yatırım Fonları ve Varant İtfa/Kupon/Getiri Ödemesi")["etiket"] == "Borçlanma aracı"
    assert k("Kurumsal Yönetim İlkelerine Uyum Derecelendirmesi")["etiket"] == "Kurumsal yönetim"
    assert k("Faaliyet Raporu (Konsolide)")["etiket"] == "Finansal rapor"
    assert k("Volatilite Bazlı Tedbir Sistemi (VBTS) Kapsamında Tedbir Uygulanması")["etiket"] == "Borsa tedbiri"

    assert k("Payların Geri Alınmasına İlişkin Bildirim")["etiket"] == "Pay geri alımı"
    assert k("VİOP İşlem İptali Duyuruları")["sonuc"]
    assert k("Pay Mali Hak Kullanım İşlemi - Nakit Ödeme")["etiket"] == "Kâr payı"


def test_dis_etken_nedeni_yazilir():
    d = {"ad": "Brent petrol", "degisim": -0.183, "etki": "olumlu", "neden": "yakıt maliyeti düşer"}
    assert ha.dis_etken_metni(d) == "Brent petrol -%18,3 (şirkete olumlu: yakıt maliyeti düşer)"
    assert ha.dis_etken_metni({"ad": "Gram altın", "degisim": -0.076, "etki": None}) == "Gram altın -%7,6"
    for (ad, yon), (artinca, dusunce) in ha.DIS_ETKEN_NEDENI.items():
        assert artinca and dusunce


def test_piyasa_duserken_yerinde_duran_hisse_goreli_guc_olarak_yazilir():
    parcalar = [{"ad": "Piyasa", "deger": -0.254, "aciklama": "BIST 100 -%26,5"},
                {"ad": "Sektör", "deger": -0.144, "aciklama": "x"},
                {"ad": "Şirkete özel", "deger": 0.428, "aciklama": ""}]
    dis = [{"ad": "Brent petrol", "degisim": -0.183, "etki": "olumlu", "neden": "yakıt maliyeti düşer"}]
    cumle = ha.ozet_cumlesi(0.029, parcalar, dis, None, [], 63, None, -0.265)
    assert "Belirgin bir hareket yok" not in cumle
    assert cumle.startswith("Piyasa %26,5 düşerken hisse yerinde durdu (+%2,9)")
    assert "Şirkete özel güç +%42,8" in cumle
    assert "yakıt maliyeti düşer" in cumle
    # Piyasa da yerindeyse eski cümle
    assert ha.ozet_cumlesi(0.029, parcalar, [], None, [], 63, None, 0.01).startswith("Belirgin bir hareket yok")
    # Piyasa yükselirken geride kalan
    assert "yerinde saydı" in ha.ozet_cumlesi(0.01, parcalar, [], None, [], 63, None, 0.15)


def test_analiz_dis_etkene_neden_ekler():
    import pandas as pd
    gun = pd.bdate_range("2026-01-01", periods=120)
    hisse = pd.DataFrame({"Close": [100.0] * 119 + [103.0], "Volume": [1e6] * 120}, index=gun)
    endeks = pd.DataFrame({"Close": [100.0] * 57 + [100.0 - i * 0.45 for i in range(63)]}, index=gun)
    brent = pd.Series([80.0] * 57 + [80.0 - i * 0.25 for i in range(63)], index=gun)
    s = ha.analiz(hisse, endeks, dis_etkenler={"Brent petrol": brent}, gun=63, sektor="Ulaştırma")
    assert s["dis"][0]["etki"] == "olumlu" and s["dis"][0]["neden"] == "yakıt maliyeti düşer"
    assert "düşerken hisse yerinde durdu" in s["ozet"]


def test_kimya_sektorunde_brent_tek_yonlu_yorumlanmaz():
    assert "Kimya, petrol, plastik" not in ha.SEKTOR_DIS_ETKEN


def test_uzun_donemde_reel_getiri_ve_yerinde_ifadesi_yok():
    parcalar = [{"ad": "Piyasa", "deger": -0.30, "aciklama": ""}, {"ad": "Sektör", "deger": 0.0, "aciklama": ""},
                {"ad": "Şirkete özel", "deger": 0.45, "aciklama": ""}]
    c = ha.ozet_cumlesi(0.15, parcalar, [], None, [], 250, None, -0.30, enflasyon=0.30)
    assert "yerinde" not in c and "yalnızca +%15,0 değişti" in c
    assert "Enflasyondan arındırınca yaklaşık -%11,5" in c
    assert ha.reel_getiri(0.15, 0.30, 21) is None


def test_makro_duyarlilik_tek_cumle():
    """Hisse haftalık olarak Brent'in tersine hareket ediyorsa: 'Brent %10 düşünce ... +%' cümlesi; ilişki yoksa None."""
    rng = np.random.default_rng(1)
    gun = pd.bdate_range("2025-12-01", periods=260)
    brent_g = rng.normal(0, 0.02, len(gun))
    endeks_g = rng.normal(0, 0.01, len(gun))
    brent = pd.Series(80 * np.cumprod(1 + brent_g), index=gun)
    endeks = pd.Series(10000 * np.cumprod(1 + endeks_g), index=gun)
    hisse = pd.Series(100 * np.cumprod(1 + endeks_g - 0.5 * brent_g + rng.normal(0, 0.003, len(gun))), index=gun)
    cumle = ha.makro_duyarlilik(hisse, endeks, {"Brent petrol": brent})
    assert cumle and "Brent %10 düşünce ortalama +%" in cumle and "dolar" not in cumle and cumle.count(".") <= 3
    ilgisiz = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.02, len(gun))), index=gun)
    assert ha.makro_duyarlilik(ilgisiz, endeks, {"Brent petrol": brent}) is None
    assert ha.makro_duyarlilik(hisse.tail(60), endeks, {"Brent petrol": brent}) is None  # 40 haftadan az
    # analiz özetine tek cümle olarak eklenir
    s = ha.analiz(pd.DataFrame({"Close": hisse}), pd.DataFrame({"Close": endeks}),
                  dis_etkenler={"Brent petrol": brent}, gun=21)
    assert "Makro duyarlılık:" in s["ozet"]


def test_araci_kurum_basligi_kisa_vade_etiketi():
    from src import hareket_analizi as ha
    assert ha.araci_kurum_basligi_mi("BofA, KTLEV'de 5 milyon lot aldı")
    assert ha.araci_kurum_basligi_mi("Bugün THYAO'yu en çok alan kurumlar")
    assert not ha.araci_kurum_basligi_mi("BofA hedef fiyatı yükseltti")
    o = ha.olay_siniflandir({"tur": "haber", "baslik": "Yabancı kurum ASELS'te net alıcı oldu"})
    assert o["kisa_vade"] and "kısa vadeli işlem olabilir" in ha._olay_metni(o)
    assert ha.kisa_vade_notu([o], 0.10)
    assert ha.kisa_vade_notu([o], -0.10) == ""
    assert not ha.olay_siniflandir({"tur": "kap", "baslik": "BofA aldı"}).get("kisa_vade")
