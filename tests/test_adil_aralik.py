import pandas as pd

from src import adil_aralik as aa


def _evren():
    satirlar = {
        # Havalimanı: TAVHL ve CLEBI (alt sektör), havayolları ayrı
        "TAVHL": dict(sektor="Ulaştırma", fk=11.3, fd_favok=5.0, fk_tarihsel_ort=12.3, fd_favok_tarihsel_ort=8.1,
                      favok_marji=0.35, piyasa_degeri_mn_tl=100000, hacim_3a_mn_usd=18),
        "CLEBI": dict(sektor="Ulaştırma", fk=9.4, fd_favok=6.0, fk_tarihsel_ort=13.0, fd_favok_tarihsel_ort=7.5,
                      favok_marji=0.25, piyasa_degeri_mn_tl=30000, hacim_3a_mn_usd=3),
        "THYAO": dict(sektor="Ulaştırma", fk=3.0, fd_favok=4.0, fk_tarihsel_ort=5.4, fd_favok_tarihsel_ort=5.0,
                      favok_marji=0.2, piyasa_degeri_mn_tl=400000, hacim_3a_mn_usd=200),
        "PGSUS": dict(sektor="Ulaştırma", fk=8.0, fd_favok=6.0, fk_tarihsel_ort=7.5, fd_favok_tarihsel_ort=6.0,
                      favok_marji=0.22, piyasa_degeri_mn_tl=100000, hacim_3a_mn_usd=60),
    }
    for i, (fk, tar) in enumerate([(6, 8), (8, 10), (10, 12), (12, 14), (9, 11)]):
        satirlar[f"GRP{i}"] = dict(sektor="Gıda, içecek", fk=fk, fd_favok=fk * 0.7, fk_tarihsel_ort=tar,
                                   fd_favok_tarihsel_ort=tar * 0.7, favok_marji=0.10, piyasa_degeri_mn_tl=1000 * (i + 1),
                                   hacim_3a_mn_usd=5)
    return pd.DataFrame(satirlar).T.infer_objects()


ALT = {"THYAO": "Havayolu", "PGSUS": "Havayolu", "TAVHL": "Havalimanı ve yer hizmetleri",
       "CLEBI": "Havalimanı ve yer hizmetleri"}


def test_havalimani_havayolu_ile_karsilastirilmaz():
    grup, uyeler = aa.grup_uyeleri("TAVHL", _evren(), ALT)
    assert grup == "Havalimanı ve yer hizmetleri" and set(uyeler) == {"TAVHL", "CLEBI"}
    s = aa.hesapla("TAVHL", _evren(), 285.0, net_borc_tl=20e9, alt=ALT)
    # 2 şirket < 3: kendi geçmişi kullanılır, havayolunun düşük F/K'sı (5,4) değil
    fk = next(m for m in s["modeller"] if m["model"] == "F/K")
    assert "kendi" in fk["kaynak"] and abs(fk["bant"][1] - 12.3) < 1e-9
    # F/K (kendi geçmişi) ile FD/FAVÖK birbirinden fiyatın %50'sinden fazla uzak: aralık verilmez
    assert s["alt"] is None and s["belirsizlik"] == "çok yüksek" and "çok uzak" in s["neden"]
    ev = _evren()
    ev.loc["TAVHL", "fd_favok_tarihsel_ort"] = 6.0     # modeller yakınsa aralık ve "yüksek" belirsizlik
    s = aa.hesapla("TAVHL", ev, 285.0, net_borc_tl=20e9, alt=ALT)
    assert s["alt"] < s["orta"] < s["ust"] and s["orta"] > 285.0 * 0.9
    assert s["belirsizlik"] == "yüksek"
    metin = aa.ozet_metni(s, 285.0)
    assert "TAVHL yıllardır ortalama 12,3 F/K" in metin and "Adil aralık" in metin and "TL" in metin


def test_grup_bandi_ceyreklik_ve_marj_trend_ayari():
    ev = _evren()
    s0 = aa.hesapla("GRP2", ev, 100.0, alt={})
    fk = s0["modeller"][0]
    assert fk["bant"] == (10.0, 11.0, 12.0) and "5 şirketin" in fk["kaynak"]
    assert abs(fk["fiyatlar"][1] - 100.0 * 11.0 / 10) < 1e-9
    ev.loc["GRP2", "favok_marji"] = 0.20  # benzerlerinden iyi marj -> bandın üst kısmı
    trend = {"marj_simdi": 0.12, "marj_once": 0.08, "degisim": 0.04, "kar_degisim": 0.5}
    s1 = aa.hesapla("GRP2", ev, 100.0, trend=trend, alt={})
    assert s1["modeller"][0]["hedef"] > fk["hedef"]
    assert any("benzerlerinden" in g and "iyi" in g for g in s1["gerekceler"])
    assert any("iyileşiyor" in g for g in s1["gerekceler"])
    assert "Gıda, içecek grubundaki şirketler genelde 10,0–12,0 F/K" in aa.ozet_metni(s1, 100.0)


def test_zarar_eden_sirkette_aralik_yok():
    ev = _evren()
    ev.loc["GRP1", ["fk", "fd_favok"]] = [-5.0, -3.0]
    s = aa.hesapla("GRP1", ev, 50.0, alt={})
    assert not s["modeller"] and s["neden"]


def test_marj_trendi_son_uc_bilanco():
    gs = pd.DataFrame({"net_kar_yillik": [10, 11, 12, 16.0], "satis_yillik": [100, 100, 100, 100.0]})
    t = aa.marj_trendi(gs)
    assert abs(t["degisim"] - 0.06) < 1e-9 and abs(t["kar_degisim"] - 0.6) < 1e-9
    assert aa.marj_trendi(gs.head(3)) is None


def test_alt_sektor_dosyasi_okunur():
    alt = aa.alt_sektor_haritasi()
    assert alt["TAVHL"] != alt["THYAO"] and alt["THYAO"] == alt["PGSUS"]


def test_pddd_roe_modeli_bankada():
    satirlar = {f"BNK{i}": dict(sektor="Banka", fk=5.0, pddd=p, roe=r, fk_tarihsel_ort=5.0, net_marj=0.3,
                                piyasa_degeri_mn_tl=1e5, hacim_3a_mn_usd=50)
                for i, (p, r) in enumerate([(0.8, 0.30), (1.0, 0.40), (0.6, 0.20), (0.9, 0.30), (0.75, 0.30)])}
    satirlar["HEDEF"] = dict(sektor="Banka", fk=4.0, pddd=0.7, roe=0.40, fk_tarihsel_ort=5.0, net_marj=0.3,
                             piyasa_degeri_mn_tl=1e5, hacim_3a_mn_usd=50)
    ev = pd.DataFrame(satirlar).T.infer_objects()
    s = aa.hesapla("HEDEF", ev, 10.0, alt={})
    m = next(x for x in s["modeller"] if x["model"] == "PD/DD–ROE")
    # PD/DD ÷ ROE ≈ 2,5–3 -> ROE %40 için hedef PD/DD ≈ 1,0–1,2; şu an 0,7 -> yukarı
    assert 0.95 <= m["bant"][1] <= 1.25 and m["fiyatlar"][1] > 10.0
    assert "Özkaynak kârlılığı %40" in aa.ozet_metni(s, 10.0)


def test_asiri_uc_modeller_kullanilmaz_hepsi_uctaysa_belirsiz():
    ev = _evren()
    ev.loc["GRP2", "fk"] = 2.0          # F/K çok düşük: tarihsel bant 10–12 -> +%450
    ev.loc["GRP2", "fd_favok"] = 30.0   # makul üstü -> model yok
    s = aa.hesapla("GRP2", ev, 100.0, alt={})
    assert s["modeller"] and not any(m["kullanildi"] for m in s["modeller"])
    assert s["alt"] is None and s["belirsizlik"] == "çok yüksek" and "aşırı uçta" in s["neden"]


def test_gyo_yalnizca_pddd_holdingde_favok_yok():
    satirlar = {f"G{i}": dict(sektor="GYO", fk=3.0, fd_favok=4.0, pddd=p, roe=0.3, fk_tarihsel_ort=6.0,
                              fd_favok_tarihsel_ort=8.0, piyasa_degeri_mn_tl=1e4, hacim_3a_mn_usd=5)
                for i, p in enumerate([0.4, 0.5, 0.6, 0.7, 0.55])}
    ev = pd.DataFrame(satirlar).T.infer_objects()
    s = aa.hesapla("G1", ev, 10.0, net_borc_tl=0.0, alt={})
    assert [m["model"] for m in s["modeller"]] == ["PD/DD"]
    ev["sektor"] = "Holding"
    s = aa.hesapla("G1", ev, 10.0, net_borc_tl=0.0, alt={})
    assert "FD/FAVÖK" not in [m["model"] for m in s["modeller"]] and "F/K" in [m["model"] for m in s["modeller"]]


def test_sise_cam_grubunda():
    assert aa.alt_sektor_haritasi()["SISE"] == "Cam"


def test_ayrisan_modellerde_aralik_verilmez_nedeni_yazilir():
    """ASTOR (10.12.2026): F/K ve FD/FAVÖK modelleri fiyattan çok farklı yerlere düşünce en uçtaki iki model
    birleştirilip 77–247 TL gibi kullanılamaz bir aralık çıkıyordu. Artık "belirsiz" ve nedeni."""
    satirlar = {}
    for i, fk in enumerate([18, 20, 22, 24, 26]):
        satirlar[f"E{i}"] = dict(sektor="Metal eşya, makine", fk=fk, fd_favok=8.0, fk_tarihsel_ort=20.0,
                                 fd_favok_tarihsel_ort=8.0, favok_marji=0.15, net_marj=0.08,
                                 piyasa_degeri_mn_tl=1000 * (i + 1), hacim_3a_mn_usd=5)
    # FAVÖK'e göre ucuz (FD/FAVÖK 5 < 8), net kâra göre pahalı (F/K 30 > 20): FAVÖK net kâra dönmüyor
    satirlar["HEDEF"] = dict(sektor="Metal eşya, makine", fk=30.0, fd_favok=5.0, fk_tarihsel_ort=20.0,
                             fd_favok_tarihsel_ort=8.0, favok_marji=0.33, net_marj=0.10, favok_soy=8e8,
                             net_borc=0.0, azinlik=0.0, piyasa_degeri_mn_tl=4000, hacim_3a_mn_usd=20)
    ev = pd.DataFrame(satirlar).T.infer_objects()
    s = aa.hesapla("HEDEF", ev, 100.0, alt={})
    kullanilan = [m for m in s["modeller"] if m["kullanildi"]]
    assert {m["model"] for m in kullanilan} >= {"F/K", "FD/FAVÖK"}
    assert s["ayrisma"] > aa.AYRISMA_MAX
    assert s["alt"] is None and s["orta"] is None and s["ust"] is None and s["belirsizlik"] == "çok yüksek"
    assert "FAVÖK'üne göre ucuz, net kârına göre pahalı" in s["neden"] and "%33" in s["neden"]


def test_tek_model_aralikta_uclar_birlesmez():
    s = aa.hesapla("TAVHL", _evren(), 285.0, net_borc_tl=20e9, alt=ALT)
    kullanilan = [m for m in s["modeller"] if m["kullanildi"]]
    if s["alt"] is not None:
        assert (s["ust"] - s["alt"]) / 285.0 <= aa.GENISLIK_MAX
        assert s["alt"] >= min(m["fiyatlar"][0] for m in kullanilan)


def test_yeni_emsal_gruplari():
    alt = aa.alt_sektor_haritasi()
    assert alt["ASTOR"] == alt["EUPWR"] == alt["GEREL"]
    assert alt.get("BVSAN") != alt["ASTOR"]


def thyao_canli():
    """THYAO'nun 25.12.2026 rakamları (KAP ile tutan): havayolunda emsal az, iki yöntem de kendi geçmişine göre."""
    ortak = dict(sektor="Havayolu", favok_marji=0.1225, net_marj=0.0943, hacim_3a_mn_usd=200)
    ev = pd.DataFrame({
        "THYAO": dict(ortak, fk=4.0, fd_favok=7.65, pddd=0.41, roe=0.1187, fk_tarihsel_ort=5.43, fd_favok_tarihsel_ort=6.87,
                      favok_soy=152581862310.0, net_borc=697273e6, azinlik=0.0, piyasa_degeri_mn_tl=465405.0),
        "PGSUS": dict(ortak, fk=8.0, fd_favok=6.0, fk_tarihsel_ort=7.5, fd_favok_tarihsel_ort=6.0,
                      piyasa_degeri_mn_tl=1e5)}).T.infer_objects()
    trend = {"marj_once": 0.12, "marj_simdi": 0.09, "degisim": -0.03}
    return aa.hesapla("THYAO", ev, 337.25, trend=trend, alt={})


def test_ayrisan_hissede_her_yontemin_fiyati_ve_kisa_neden():
    s = thyao_canli()
    assert s["durum"] == aa.AYRISIK and s["alt"] is None
    y = aa.yontem_fiyatlari(s)
    assert [(x["oran"], round(x["orta"] / 10) * 10, x["sayildi"]) for x in y] == [("FD/FAVÖK", 220, True), ("F/K", 440, True)]
    assert y[0]["fark"] < 0 < y[1]["fark"]
    n = aa.kisa_neden(s)
    assert n.startswith("Net kâra göre ucuz, faaliyet kârı ve borca göre pahalı") and "piyasa değerinden büyük" in n
    assert not any(k.isdigit() for k in n)          # fiyatlar tabloda, nedende yinelenmez


def _sonuc(fiyat, *modeller, taban=None):
    m = [{"model": ad, "fiyatlar": list(f), "simdi": 1.0, "bant": (1, 1, 1), "hedef": 1.0, "kaynak": "grup"} for ad, f in modeller]
    return aa._topla({"kod": "X", "modeller": m, "alt": None, "orta": None, "ust": None, "neden": None, "belirsizlik": None}, fiyat, {})


def test_genis_aralikta_yontemler_uzak_denmez():
    s = _sonuc(100, ("PD/DD–ROE", (60, 95, 130)), ("F/K (tekrarlayan kâr)", (65, 98, 135)))
    assert s["durum"] == aa.GENIS and s["neden"] == aa.kisa_neden(s) == aa.GENIS_NEDEN and "uzak" not in s["neden"]
    assert [(x["alt"], x["ust"]) for x in aa.yontem_fiyatlari(s)] == [(60, 130), (65, 135)]


def test_uctaki_yontem_sayilmadi_diye_ayrilir():
    s = _sonuc(100, ("F/K", (240, 250, 260)), ("FD/FAVÖK", (210, 220, 230)))
    assert s["durum"] == aa.UCTA and not any(x["sayildi"] for x in aa.yontem_fiyatlari(s))
    assert aa.kisa_neden(s).startswith("Bütün sonuçlar") and "bu fiyatları adil değer sayma" in aa.kisa_neden(s)
    assert aa.kisa_neden(_sonuc(100, ("F/K", (240, 250, 260)))).startswith("Sonuç bugünkü")
    s = _sonuc(100, ("PD/DD–ROE", (290, 300, 310)), ("F/K", (55, 60, 65)), ("FD/FAVÖK", (110, 120, 130)))
    y = aa.yontem_fiyatlari(s)
    assert s["durum"] == aa.AYRISIK and [x["orta"] for x in y] == [60, 120, 300] and not y[-1]["sayildi"]
    assert aa.kisa_neden(s).startswith("Faaliyet kârı ve borca göre ucuz, net kâra göre pahalı")   # uçtaki yöntem anılmaz
    s = _sonuc(100, ("F/K", (105, 110, 115)), ("FD/FAVÖK", (170, 175, 180)))
    assert aa.kisa_neden(s).startswith("Yöntemlerin verdiği fiyatlar birbirinden çok uzak")        # ikisi de fiyatın üstünde


def test_aralik_varsa_ya_da_yontem_yoksa_tablo_yok():
    s = _sonuc(100, ("F/K", (100, 110, 120)), ("FD/FAVÖK", (110, 120, 130)))
    assert s["alt"] is not None and aa.yontem_fiyatlari(s) == [] and aa.kisa_neden(s) == ""
    assert aa.yontem_fiyatlari(_sonuc(100)) == []


def test_butun_yontemlerin_sade_adi_var():
    kaynak = (aa.KOK / "src" / "finans_adil.py").read_text(encoding="utf-8")
    import re
    assert set(re.findall(r'"model": "([^"]+)"', kaynak)) <= set(aa.YONTEM_ADI)
    assert {m[0] for m in aa.MODELLER} <= set(aa.YONTEM_ADI)
