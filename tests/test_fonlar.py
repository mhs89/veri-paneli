"""src/fonlar.py: aday süzme, ölçümler, sabit ölçekli puan, eleme, lider koruma, eksik veri (ağsız)."""
import copy

import numpy as np
import pandas as pd
import pytest

from src import fonlar as fn

AYAR = fn.ayar_oku()
K = AYAR["kovalar"]


def _seri(yillik, gun=800, bas="2023-01-02"):
    idx = pd.bdate_range(bas, periods=gun)
    g = (1 + yillik) ** (1 / 252) - 1
    return pd.Series(100 * (1 + g) ** np.arange(gun), index=idx)


def _u(*adlar):
    return [{"fund_code": f"F{i}", "name": a, "applied_fee": 1.0} for i, a in enumerate(adlar)]


def _kodlar(kova, *adlar):
    return [u["name"] for u in fn.adaylar(_u(*adlar), K[kova], AYAR)]


def test_ayar_tutarli_ve_altin_yok():
    assert list(K) == ["kira", "katilim", "yabanci", "hisse_endeks", "hisse_aktif", "bist30", "coklu_katilim", "degisken", "sepet"]
    for k in K.values():
        assert sum(k["agirlik"].values()) == 100 and set(k["agirlik"]) == set(k["olcek"])
        assert k["ad"] and k["aciklama"] and k["pay_notu"]


def test_adaylar_dogru_kovaya():
    assert _kodlar("bist30", "İş Portföy BIST 30 Endeksi Hisse Senedi Fonu", "GARANTİ PORTFÖY BİST30 ENDEKSİ HİSSE SENEDİ FONU",
                   "X PORTFÖY BIST 30 DIŞI ŞİRKETLER ENDEKSİ FONU", "Y BIST 30 ENDEKSİ SERBEST FON",
                   "O BIST 30 KALDIRAÇLI 2X ENDEKSİ BYF", "Z PORTFÖY BIST 100 ENDEKSİ FONU")[1:] \
        == ["GARANTİ PORTFÖY BİST30 ENDEKSİ HİSSE SENEDİ FONU"]
    ks, pp = "KUVEYT TÜRK PORTFÖY KISA VADELİ KİRA SERTİFİKALARI KATILIM (TL) FONU", "A PORTFÖY PARA PİYASASI KATILIM (TL) FONU"
    assert _kodlar("kira", ks, pp) == [ks] and _kodlar("katilim", ks, pp) == [pp]
    assert _kodlar("yabanci", "AK PORTFÖY AMERİKA YABANCI HİSSE SENEDİ FONU", "AK YENİ TEKNOLOJİLER YABANCI HİSSE SENEDİ FONU",
                   "GLOBAL MD PORTFÖY BİRİNCİ HİSSE SENEDİ FONU") == ["AK PORTFÖY AMERİKA YABANCI HİSSE SENEDİ FONU"]
    assert _kodlar("hisse_aktif", "B PORTFÖY KATILIM HİSSE SENEDİ FONU", "B PORTFÖY BIST 100 DIŞI ŞİRKETLER HİSSE SENEDİ FONU") \
        == ["B PORTFÖY KATILIM HİSSE SENEDİ FONU"]


def test_fon_krizindeki_sirketler_alinmaz():
    # SPK 17.09.2026: yedi şirketin fonları kapatıldı; TEFAS "CAPİTAL" yazıyor (İ/I farkı elemeyi delmesin)
    for s in ("TERA PORTFÖY", "PUSULA PORTFÖY", "HEDEF PORTFÖY", "ATLAS PORTFÖY", "A1 CAPİTAL PORTFÖY", "PARDUS PORTFÖY",
              "BULLS PORTFÖY"):
        assert _kodlar("hisse_aktif", f"{s} BİRİNCİ HİSSE SENEDİ FONU") == []
        assert _kodlar("katilim", f"{s} PARA PİYASASI KATILIM FONU") == []


def test_endeks_kodu():
    assert fn.endeks_kodu("DENİZ PORTFÖY BİST TEMETTÜ 25 ENDEKSİ HİSSE SENEDİ FONU", K["hisse_endeks"]) == "XTM25"
    assert fn.endeks_kodu("ZİRAAT PORTFÖY BIST KATILIM 30 ENDEKSİ", K["hisse_endeks"]) == "XK030"
    assert fn.endeks_kodu("DENİZ PORTFÖY BIST 100 ENDEKSİ", K["hisse_endeks"]) == "XU100"


def test_faizli_pay_taahhutlu_islemi_saymaz():
    # KTV, 22.12.2026: %20,9 BİST Taahhütlü İşlem (dayanağı Hazine kira sertifikası), repo/mevduat/tahvil yok
    for k in ("kira", "katilim"):
        assert "btas" not in K[k]["faizli"] and {"r", "tr", "tpp", "bpp", "vmtl", "dt"} <= set(K[k]["faizli"])


def test_dagilim_paylari_son_gun():
    p = fn.dagilim_paylari([{"fonKodu": "KTV", "tarih": "2026-12-21", "osks": 60},
                            {"fonKodu": "KTV", "tarih": "2026-12-22", "osks": 62.17, "btas": 20.93, "hs": None, "bilFiyat": "1"}])
    assert p == {"KTV": {"osks": pytest.approx(0.6217), "btas": pytest.approx(0.2093)}}


def test_gecikme_bulunur_ve_hizalanir():
    r = np.random.default_rng(0).normal(0.001, 0.015, 800)
    k = pd.Series(100 * np.cumprod(1 + r), index=pd.bdate_range("2023-01-02", periods=800))
    f = k.shift(1).dropna() * 0.5                         # TEFAS fiyatı önceki günün kapanışı
    assert fn.gecikme(f, k) == 1 and fn.gecikme(k, k) == 0
    d = fn.hizala(f, k, 3)
    assert abs(fn.yillik(d["f"]) - fn.yillik(d["k"])) < 1e-9


def test_net_ve_reel_getiri():
    f = _seri(0.40, gun=760)
    assert fn.net_getiri(f, 0.0, 1) == pytest.approx(0.40, abs=0.02)
    assert fn.net_getiri(f, 0.175, 1) == pytest.approx(0.40 * 0.825, abs=0.02)
    assert fn.net_getiri(f, 0.0, 3) is None               # geçmiş 3 yıldan kısa
    tufe = pd.Series(1.02 ** np.arange(40), index=pd.date_range("2022-12-31", periods=40, freq="ME"))
    assert fn.reel_net(f, tufe, 0.0) == pytest.approx(1.40 / 1.02 ** 12 - 1, abs=0.03)
    assert fn.reel_net(f, tufe, 0.175) < fn.reel_net(f, tufe, 0.0)


def test_sicrama_ve_dusus():
    k = _seri(0.3)
    f = k.copy()
    f.iloc[400:] *= 1.10
    assert fn.sicrama(f, k) > 0.09 and fn.sicrama(k * 0.99, k) < 1e-9
    assert fn.en_buyuk_dusus(pd.Series([100, 120, 90, 130.0], index=pd.bdate_range("2024-01-01", periods=4))) == pytest.approx(-0.25)


def test_aktif_olcum_kotu_ayda_az_dusen():
    idx = pd.bdate_range("2021-12-01", periods=1250)
    ay = (idx.year * 12 + idx.month) % 2
    rk = np.where(ay == 0, 0.004, -0.002)
    k = pd.Series(100 * np.cumprod(1 + rk), index=idx)
    f = pd.Series(100 * np.cumprod(1 + np.where(ay == 0, 0.004, -0.001)), index=idx)
    o = fn.aktif_olcum(pd.DataFrame({"f": f, "k": k}))
    assert o["kotu_donem"] > 0.01 and o["tutarlilik"] == 1.0 and o["dusus"] > o["kiyas_dusus"] and o["kotu_ay"] >= 25


def test_olcek_sabit_ve_kirpilir():
    assert fn.olcekle(0.5, [0.5, 2.0]) == 1 and fn.olcekle(3, [0.5, 2.0]) == 0 and fn.olcekle(1.25, [0.5, 2.0]) == 0.5
    assert fn.olcekle(2e9, [2e10, 2e8], log=True) == pytest.approx(0.5) and fn.olcekle(None, [1, 0]) is None


def _endeks(kod, **d):
    return {"kod": kod, "ucret": 1.5, "buyukluk": 2e9, "takip_fark": -0.01, "gun": 800, "ana_pay": 0.95, "sicrama": 0.01, **d}


def test_puan_endeksten_sapmayi_odullendirmez():
    k = K["bist30"]
    yakin, gecen, kalan = (fn.puan(_endeks("X", takip_fark=f), k) for f in (-0.005, 0.03, -0.03))
    assert yakin > gecen == kalan


def test_puan_diger_fonlara_bagli_degil():
    """22.12.2026: birkaç fonun verisi gelmeyince öne çıkan bir gecede değişmişti."""
    s = [_endeks("A"), _endeks("B", ucret=1.0), _endeks("C", ucret=2.0)]
    tam = {f["kod"]: f["puan"] for f in fn.kova_sirala(copy.deepcopy(s), K["bist30"], AYAR)["fonlar"]}
    eksik = {f["kod"]: f["puan"] for f in fn.kova_sirala(copy.deepcopy(s[:2]), K["bist30"], AYAR)["fonlar"]}
    assert eksik == {k: tam[k] for k in "AB"}


def test_eleme_nedenleri():
    b = K["bist30"]
    out = {f["kod"]: f["neden"] for f in fn.kova_sirala(
        [_endeks("A"), _endeks("K", buyukluk=5e7), _endeks("E", farkli_endeks=True), _endeks("G", gun=100),
         _endeks("V", ana_pay=None), _endeks("U", ucret=None), _endeks("S", takip_fark=0.12), _endeks("P", ucret=2.9),
         _endeks("J", sicrama=0.09), _endeks("D", gun=None)], b, AYAR)["fonlar"]}
    assert out["A"] == "" and out["K"] == "fon küçük" and "eşit" in out["E"] and "3 yıldan kısa" in out["G"]
    assert "dağılımı" in out["V"] and "doğrulanamadı" in out["U"] and "sapıyor" in out["S"] and "ücreti" in out["P"]
    assert "sıçrama" in out["J"] and "alınamadı" in out["D"]
    a = {"kod": "H", "ucret": 2.0, "buyukluk": 1e9, "gun": 1250, "ana_pay": 0.95, "kotu_donem": 0.0, "tutarlilik": 0.5,
         "puan": 50, "dusus": -0.3, "kiyas_dusus": -0.3, "oynaklik_kat": 1.0}
    h = K["hisse_aktif"]
    assert fn.eleme(a, h) == ""
    assert "fazla düştü" in fn.eleme({**a, "dusus": -0.45}, h) and "oynak" in fn.eleme({**a, "oynaklik_kat": 1.4}, h)
    assert "okunamadı" in fn.eleme({**a, "icerik_bakildi": True}, h)
    assert "BIST 100 dışı" in fn.eleme({**a, "icerik_bakildi": True, "bist100_pay": 0.4, "tek_hisse": 0.1}, h)
    assert "tek hisse" in fn.eleme({**a, "icerik_bakildi": True, "bist100_pay": 0.9, "tek_hisse": 0.2}, h)


def test_lider_iki_kosu_ust_uste_gecilmeden_degismez():
    u = [{"kod": "YENI", "puan": 80}, {"kod": "ESKI", "puan": 70}]
    assert fn.lider_sec(u, None, AYAR) == ("YENI", None)
    lider, b = fn.lider_sec(u, {"lider": "ESKI"}, AYAR)
    assert lider == "ESKI" and b == {"kod": "YENI", "kosu": 1}
    assert fn.lider_sec(u, {"lider": "ESKI", "bekleyen": b}, AYAR) == ("YENI", None)
    assert fn.lider_sec([{"kod": "YENI", "puan": 74}, u[1]], {"lider": "ESKI", "bekleyen": b}, AYAR) == ("ESKI", None)
    assert fn.lider_sec(u[:1], {"lider": "ESKI"}, AYAR) == ("YENI", None)      # eski lider elendi


def test_elindeki_kiyas_ek_riskle_kazanani_saymaz():
    ben = {"kod": "KTV", "uygun": True, "neden": "", "ucret": 1.5, "net_1y": 0.33, "net_3y": 0.35, "kotu_hafta": 0.004,
           "ozel_ks_pay": 0.62, "buyukluk": 4e10}
    iyi = {**ben, "ucret": 1.0, "net_1y": 0.36, "net_3y": 0.36, "ozel_ks_pay": 0.5}
    kira = [ben, {**iyi, "kod": "IYI"}, {**iyi, "kod": "RISK", "ozel_ks_pay": 0.95}, {**iyi, "kod": "PAHALI", "ucret": 1.8},
            {**iyi, "kod": "ELENEN", "uygun": False}, {**iyi, "kod": "OYNAK", "kotu_hafta": -0.01}]
    k = {"kira": {"tur": "akran", "fonlar": kira},
         "katilim": {"tur": "akran", "fonlar": [{**iyi, "kod": "UCUZ", "ucret": 0.4, "net_3y": None, "ozel_ks_pay": 0.0}]},
         "bist30": {"tur": "endeks", "fonlar": [{**iyi, "kod": "HISSE", "ucret": 0.2}]}}
    assert fn.elindeki_kiyas(k, "KTV")["daha_iyi"] == ["UCUZ", "IYI"] and fn.elindeki_kiyas(k, "YOK") is None


def test_eksik_fiyat_gunu_sahte_sicrama_uretmez():
    r = np.random.default_rng(1).normal(0, 0.03, 400)
    k = pd.Series(100 * np.cumprod(1 + r), index=pd.bdate_range("2025-01-01", periods=400))
    f = k.shift(1).dropna().drop(k.index[[100, 200, 300]])       # fon önceki kapanışı taşır, üç günün fiyatı yok
    assert fn.sicrama(f, k) < 1e-9


def test_borsa_fonunda_geri_donen_sapma_sicrama_degil():
    r = np.random.default_rng(2).normal(0, 0.002, 300)
    k = pd.Series(100 * np.cumprod(1 + r), index=pd.bdate_range("2025-01-01", periods=300))
    f = k.copy()
    f.iloc[150] *= 1.055                 # bir gün pahalı kapandı, ertesi gün geri döndü
    assert fn.sicrama(f, k) > 0.04 and fn.borsa_sicramasi(f, k) < 0.005
    f = k.copy()
    f.iloc[150:] *= 0.92                 # geri dönmeyen kayıp
    assert fn.borsa_sicramasi(f, k) > 0.07


def test_kiyasinin_cok_gerisindeki_yonetilen_fon_elenir():
    a = {"kod": "G", "ucret": 2.0, "buyukluk": 1e9, "gun": 1250, "ana_pay": 0.95, "puan": 50}
    assert fn.eleme({**a, "takip_fark": -0.04}, K["yabanci"]) == ""
    assert "gerisinde" in fn.eleme({**a, "takip_fark": -0.08}, K["yabanci"])


def _ortak(monkeypatch, bozuk=()):
    adlar = [f"P{i} PORTFÖY PARA PİYASASI KATILIM (TL) FONU" for i in range(10)]
    u = _u(*adlar)
    monkeypatch.setattr(fn, "fon_gecmis", lambda k: None if k in bozuk else _seri(0.40 + int(k[1:]) / 1000, 800))
    monkeypatch.setattr(fn, "fon_buyuklugu", lambda k: 5e9)
    return {"ucretler": u, "byfler": [], "gecmis": {}, "dagilim": {x["fund_code"]: {"khtl": 0.8, "btas": 0.2} for x in u},
            "tufe": None, "kap": None, "bas": "2021-12-01"}


def test_eksik_fon_onceki_satirla_kova_eksikse_bekletilir(monkeypatch):
    ilk = fn.kova_hesapla(K["katilim"], AYAR, _ortak(monkeypatch))
    assert ilk["taze"] == "10/10" and ilk["lider"]
    p0 = {f["kod"]: f["puan"] for f in ilk["fonlar"]}
    r = fn.kova_hesapla(K["katilim"], AYAR, _ortak(monkeypatch, bozuk=("F3",)), ilk)
    f3 = next(f for f in r["fonlar"] if f["kod"] == "F3")
    assert r["taze"] == "9/10" and f3["uygun"] and f3["puan"] == p0["F3"] and r["lider"] == ilk["lider"]
    f3 = next(f for f in fn.kova_hesapla(K["katilim"], AYAR, _ortak(monkeypatch, bozuk=("F3",)))["fonlar"] if f["kod"] == "F3")
    assert f3["neden"] == "verisi alınamadı"
    assert "hata" in fn.kova_hesapla(K["katilim"], AYAR, _ortak(monkeypatch, bozuk=("F1", "F2", "F3")), ilk)


def test_hesapla_bozuk_kovada_onceki_kalir(monkeypatch):
    for ad in ("ucret_listesi", "bes_yillik_kodlar", "toplu_dagilim", "tufe_endeksi", "_bp"):
        monkeypatch.setattr(fn, ad, lambda *a, **k: None)
    monkeypatch.setattr("time.sleep", lambda s: None)
    v = fn.hesapla(AYAR, {"surum": 2, "kovalar": {"kira": {"lider": "KTV", "fonlar": []}}})
    assert v["kovalar"] == {"kira": {"lider": "KTV", "fonlar": []}} and len(v["bekletilen"]) == 9


def test_ozet_satirlari_kisa(monkeypatch):
    k = fn.kova_hesapla(K["katilim"], AYAR, _ortak(monkeypatch))
    sat = fn.ozet_satirlari({"tarih": "2026-12-22", "yil": 3, "kovalar": {"katilim": k}, "bekletilen": {"kira": "x"}})
    assert len(sat) <= 5 and "BEKLETİLDİ kira" in sat[-1]


def test_dene_dataframe_ve_bos(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    df = pd.DataFrame({"Price": [1.0, 2.0]})
    assert fn._dene(lambda: df, "x") is df
    say = []
    assert fn._dene(lambda: say.append(1) or {}, "y") is None and len(say) == 3


# ------------------------------------------------------------------ 27.12.2026: karışık fonlar ve kodla arama

def _tur(kova, *ciftler):
    u = [{"fund_code": f"F{i}", "name": a, "applied_fee": 1.0, "fund_category": t} for i, (a, t) in enumerate(ciftler)]
    return [x["name"] for x in fn.adaylar(u, K[kova], AYAR)]


def test_karisik_adaylar_tek_konu_ve_serbest_almaz():
    d, s, k = "Değişken Şemsiye Fonu", "Fon Sepeti Şemsiye Fonu", "Katılım Şemsiye Fonu"
    assert _tur("degisken", ("İŞ PORTFÖY TEMKİNLİ DEĞİŞKEN FON", d), ("AK PORTFÖY ROBOTİK TEKNOLOJİLER DEĞİŞKEN FON", d), ("X PORTFÖY SERBEST (DEĞİŞKEN) FON", d),
                ("TERA PORTFÖY BİRİNCİ DEĞİŞKEN FON", d), ("YAPI KREDİ PORTFÖY KARMA FON", "Karma Şemsiye Fonu"), ("KARE PORTFÖY DEĞİŞKEN (DÖVİZ) FONU", d)) \
        == ["İŞ PORTFÖY TEMKİNLİ DEĞİŞKEN FON", "YAPI KREDİ PORTFÖY KARMA FON"]
    assert _tur("sepet", ("HSBC PORTFÖY BİRİNCİ FON SEPETİ FONU", s), ("İŞ PORTFÖY GÜMÜŞ FON SEPETİ FONU", s)) == ["HSBC PORTFÖY BİRİNCİ FON SEPETİ FONU"]
    ka = "KUVEYT TÜRK PORTFÖY BİRİNCİ KATILIM (TL) FONU"
    assert _tur("coklu_katilim", (ka, k), ("KUVEYT TÜRK PORTFÖY ALTIN KATILIM FONU", k), ("A PORTFÖY PARA PİYASASI KATILIM (TL) FONU", k),
                ("B KATILIM HİSSE SENEDİ FONU", "Hisse Senedi Şemsiye Fonu")) == [ka]


def _parcalar(gun=780, tohum=5):
    r, idx = np.random.default_rng(tohum), pd.bdate_range("2023-12-01", periods=gun)
    ey = {"hisse": (.0010, .016), "dunya": (.0012, .010), "altin": (.0014, .011), "dolar": (.0006, .003), "kira": (.0014, .0006), "para": (.0015, .0002)}
    return {a: pd.Series(100 * np.cumprod(1 + r.normal(m, s, gun)), index=idx) for a, (m, s) in ey.items()}


def _karma(p, pay, fark=0.0, gurultu=0.0005, tohum=9):
    d = pd.concat({a: p[a].pct_change().fillna(0) * w for a, w in pay.items()}, axis=1).sum(axis=1)
    g = np.random.default_rng(tohum).normal(0, gurultu, len(d))
    return (1 + d + fark / 252 + g).cumprod() * 10


def test_karisim_bulunur_ve_gecikmeye_dayanir():
    p = _parcalar()
    f = _karma(p, {"hisse": .5, "altin": .2, "para": .3})
    for seri in (f, f.shift(1).dropna()):               # TEFAS fiyatı bir gün geriden gelir
        b = fn.karisim_bul(seri, p)
        assert b["pay"]["hisse"] == pytest.approx(.5, abs=.03) and b["pay"]["altin"] == pytest.approx(.2, abs=.03)
        assert sum(b["pay"].values()) == pytest.approx(1, abs=.01) and b["aciklama"] > .95 and min(b["pay"].values()) > 0


def test_katkisi_kucuk_parca_atilir():
    """Dövizi olmayan sakin fonda dolar payı çıkmaz; gerçekten dolar tutan fonda kalır."""
    p = _parcalar()
    assert "dolar" not in fn.karisim_bul(_karma(p, {"hisse": .3, "kira": .7}, gurultu=.002), p)["pay"]
    assert fn.karisim_bul(_karma(p, {"dolar": .7, "para": .3}, gurultu=.0005), p)["pay"]["dolar"] == pytest.approx(.7, abs=.05)


def test_parada_duran_kisim_atilmaz():
    """%87'si hisse olan fonun kıyası %100 hisse olmaz; olursa her zayıf ayda haksız yere iyi görünür."""
    p = _parcalar()
    f = _karma(p, {"hisse": .87, "para": .13}, gurultu=.004)
    b = fn.karisim_bul(f, p)
    assert b["pay"]["hisse"] == pytest.approx(.87, abs=.03) and sum(b["pay"].get(k, 0) for k in fn.SAKIN) > .08
    assert abs(fn.aktif_olcum(fn.hizala(f, fn.karisim_serisi(b["pay"], p), 3), en_zayif=1 / 3)["kotu_donem"]) < .01


def test_karisim_kiyasi_geride_kalmayi_ortmez():
    """Yılda 6 puan geride kalan fonun farkı karışıma yedirilmez (ortalama getiri karışımı seçerken kullanılmaz)."""
    p = _parcalar()
    pay = {"hisse": .4, "para": .6}
    for fark in (0.0, -0.06):
        f = _karma(p, pay, fark)
        b = fn.karisim_bul(f, p)
        d = fn.hizala(f, fn.karisim_serisi(b["pay"], p), 3)
        assert (fn.yillik(d["f"]) - fn.yillik(d["k"])) / (1 + fn.yillik(d["k"])) == pytest.approx(fark, abs=.02)


def test_aciklanamayan_fon_elenir_sakin_fon_elenmez():
    p = _parcalar()
    r = np.random.default_rng(3).normal(.001, .02, 780)
    b = fn.karisim_bul(pd.Series(np.cumprod(1 + r), index=p["para"].index), p)
    s = {"kod": "X", "ucret": 2.0, "buyukluk": 1e9, "gun": 780, "hisse_pay": .1, "faizli_pay": .5, "puan": 50}
    assert "açıklanamıyor" in fn.eleme({**s, "aciklama": b["aciklama"], "artik": b["artik"]}, K["degisken"])
    assert fn.eleme({**s, "aciklama": .2, "artik": .01}, K["degisken"]) == ""     # faizde duran fon: oynama zaten çok küçük


def test_en_zayif_aylar_faiz_agirlikli_fonda_da_olculur():
    p = _parcalar()
    d = pd.concat([p["para"] * 1.0, p["para"]], axis=1, keys=["f", "k"])
    assert fn.aktif_olcum(d)["kotu_donem"] is None and fn.aktif_olcum(d, en_zayif=1 / 3)["kotu_ay"] in (11, 12)


def test_karisik_fon_guvenlik_elemeleri():
    s = {"kod": "X", "ucret": 2.0, "buyukluk": 1e9, "gun": 780, "faizli_pay": .5, "puan": 50, "aciklama": .9, "artik": .02}
    k = K["degisken"]
    assert fn.eleme(s, k) == "" and fn.eleme({**s, "faizli_pay": 1.0}, k) == ""     # faizli pay yalnız bilgi
    assert "zor satılan" in fn.eleme({**s, "zor_satilan_pay": .58}, k) and "vadeli" in fn.eleme({**s, "vadeli_pay": .64}, k)
    assert "faizli" in fn.eleme({**s, "faizli_pay": .3}, K["coklu_katilim"]) and "gerisinde" in fn.eleme({**s, "takip_fark": -.07}, k)
    assert fn.eleme({**s, "ucret": 2.3}, K["sepet"]) == "ücreti yüksek"


def test_karisim_parcasi_eksikse_kiyas_kurulmaz(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    p = _parcalar(1200)
    monkeypatch.setattr(fn, "endeks_serisi", lambda k, b: p["hisse"])
    monkeypatch.setattr(fn, "dunya_serisi", lambda k, b: p["dunya"])
    monkeypatch.setattr(fn, "dolar_serisi", lambda b: p["dolar"])
    assert "para" in fn.karisim_parcalari(AYAR, {"bas": "2021-12-01", "akran": {"kira": p["kira"]}})
    tam = fn.karisim_parcalari(AYAR, {"bas": "2021-12-01", "akran": {"kira": p["kira"], "katilim": p["para"]}})
    assert list(tam) == list(AYAR["karisim_parcalari"])


def test_karisik_kova_uctan_uca(monkeypatch):
    p = _parcalar(1200)
    fonlar = {"IYI": _karma(p, {"hisse": .3, "para": .7}, 0.02), "KOTU": _karma(p, {"hisse": .3, "para": .7}, -0.12), "TAHVIL": p["kira"]}
    monkeypatch.setattr(fn, "fon_gecmis", lambda k: fonlar[k])
    monkeypatch.setattr(fn, "fon_buyuklugu", lambda k: 3e9)
    u = [{"fund_code": k, "name": f"{k} PORTFÖY BİRİNCİ DEĞİŞKEN FON", "applied_fee": 2.0, "fund_category": "Değişken Şemsiye Fonu"} for k in fonlar]
    ortak = {"ucretler": u, "byfler": [], "gecmis": {}, "dagilim": {k: {"hs": .1, "dt": .9} for k in fonlar}, "tufe": None, "kap": None,
             "bas": "2021-12-01", "parcalar": p, "anahtar": "degisken"}
    r = fn.kova_hesapla({**K["degisken"], "taze_en_az": 1}, AYAR, ortak)
    f = {x["kod"]: x for x in r["fonlar"]}
    assert r["lider"] in ("IYI", "TAHVIL") and f["IYI"]["uygun"] and f["IYI"]["takip_fark"] > 0 and f["IYI"]["faizli_pay"] == .9
    assert f["KOTU"]["neden"] == "aynı karışımın çok gerisinde kaldı" and f["TAHVIL"]["uygun"] and "karisim" in f["TAHVIL"]
    assert any("[" in x for x in fn.tani_satirlari({"kovalar": {"degisken": r}}))


def _dizin():
    u = [{"fund_code": k, "name": a, "applied_fee": 1.5, "fund_category": t} for k, a, t in [
        ("SER", "A PORTFÖY X SERBEST FON", "Serbest Şemsiye Fonu"), ("TRA", "TERA PORTFÖY BİRİNCİ DEĞİŞKEN FON", "Değişken Şemsiye Fonu"),
        ("ALT", "A PORTFÖY ALTIN KATILIM FONU", "Katılım Şemsiye Fonu"), ("DOV", "KARE PORTFÖY DEĞİŞKEN (DÖVİZ) FONU", "Değişken Şemsiye Fonu"),
        ("PRP", "İŞ PORTFÖY PARA PİYASASI (TL) FONU", "Para Piyasası Şemsiye Fonu"), ("BRC", "A PORTFÖY BORÇLANMA ARAÇLARI FONU", "Borçlanma Araçları Şemsiye Fonu"),
        ("TEK", "AK PORTFÖY ROBOTİK TEKNOLOJİLER DEĞİŞKEN FON", "Değişken Şemsiye Fonu"), ("KCK", "İŞ PORTFÖY BIST 100 DIŞI ŞİRKETLER HİSSE SENEDİ (TL) FONU", "Hisse Senedi Şemsiye Fonu"),
        ("KTV", "KUVEYT TÜRK KİRA SERTİFİKALARI FONU", "Katılım Şemsiye Fonu")]]
    kova = {"kira": {"fonlar": [{"kod": "KTV", "tefas": "KTV"}]}}
    return fn.dizin_kur(u, [], [{"fund_code": "EMK"}], {"PRP": {"r": .6, "vmtl": .395, "kkstl": .005}}, kova, AYAR)


def test_dizin_nedenleri_ve_kapsanan_fon_tekrarlanmaz():
    d = _dizin()
    assert {k: x["n"] for k, x in d.items()} == {"EMK": "emeklilik", "SER": "serbest", "TRA": "kriz", "ALT": "maden", "DOV": "doviz", "PRP": "para",
                                                 "BRC": "borc", "TEK": "konu", "KCK": "kucuk"}
    assert d["PRP"]["v"] == [["faizli araçlar", 100]] and "ad" not in d["SER"]


def test_kodla_arama():
    f = {"kod": "ABC", "tefas": "ABC", "uygun": True, "puan": 60, "ucret": 2.0, "kotu_donem": 0.0, "tutarlilik": .5, "buyukluk": 2e9}
    e = {**f, "kod": "PHL", "tefas": "PHL", "uygun": False, "ucret": 3.2, "neden": "ücreti yüksek"}
    v = {"kovalar": {"degisken": {"tur": "karisim", "fonlar": [{**f, "kod": "UST", "tefas": "UST", "puan": 70}, f, e]}}, "dizin": {"tarih": "2026-12-27", "fonlar": _dizin()}}
    a = fn.fon_ara(v, " abc ", AYAR)
    assert (a["durum"], a["sira"], a["uygun"]) == ("puanli", 2, 2)
    a = fn.fon_ara(v, "phl", AYAR)
    assert a["durum"] == "elendi" and fn.eleme_rakami(a["fon"], K["degisken"]) == "%3,20, sınır %3,00"
    assert "emeklilik" in fn.fon_ara(v, "emk", AYAR)["metin"] and "Serbest" in fn.fon_ara(v, "SER", AYAR)["metin"]
    assert fn.fon_ara(v, "ZZZ", AYAR)["durum"] == "yok" and fn.fon_ara({}, "ABC", AYAR)["durum"] == "yok"


def test_harfle_baslayanlar():
    k = [{"kod": x, "tefas": t, "uygun": u} for x, t, u in (("AIS", "AIS", True), ("AFA", "AFA", True), ("APX30", "APX", False), ("KAI", "KAI", True))]
    v = {"kovalar": {"katilim": {"fonlar": k}, "eski_tur": {"fonlar": [{"kod": "AZZ", "uygun": True}]}}, "dizin": {"fonlar": {"AVJ": {"n": "emeklilik"}, "BAA": {"n": "para"}}}}
    a = fn.fon_listele(v, "a", AYAR)
    assert a == {"gecen": {"AFA": "Katılım para piyasası", "AIS": "Katılım para piyasası"}, "elenen": {"APX30": "Katılım para piyasası"}, "puansiz": {"AVJ": ""}}
    for yazi in ("aı", "Aİ", " ai "):                                            # Türkçe klavyede ı ve İ de I sayılır
        assert list(fn.fon_listele(v, yazi, AYAR)["gecen"]) == ["AIS"]
    assert not any(fn.fon_listele(v, "", AYAR).values()) and not any(fn.fon_listele({}, "A", AYAR).values())
    adlar = {a: fn.fon_listele({"kovalar": {a: {"fonlar": [{"kod": "X"}]}}}, "X", AYAR)["elenen"]["X"] for a in K}
    assert adlar["hisse_endeks"] == "Diğer endeks" and adlar["hisse_aktif"] == "Hisse seçen" and adlar["degisken"] == "Değişken ve karma" and adlar["sepet"] == "Fon sepeti"


def test_puan_dokumu_puanla_ayni_ve_zayif_yan():
    f = {"kod": "A", "ucret": 3.0, "kotu_donem": 0.004, "tutarlilik": .7, "buyukluk": 5e9}
    k = K["degisken"]
    p = fn.puan_parcalari(f, k)
    assert sum(x["alinan"] for x in p) == pytest.approx(fn.puan(f, k), abs=.3) and sum(x["en_cok"] for x in p) == 100
    assert fn.zayif_yan(f, k)["olcut"] == "ucret"


def test_yarim_liste_dizini_ezmez(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    for ad in ("bes_yillik_kodlar", "toplu_dagilim", "tufe_endeksi", "_bp"):
        monkeypatch.setattr(fn, ad, lambda *a, **k: None)
    monkeypatch.setattr(fn, "ucret_listesi", lambda tip="YAT": [{"fund_code": "A", "name": "X", "applied_fee": 1, "fund_category": ""}])
    eski = {"tarih": "2026-12-20", "fonlar": {"B": {"n": "serbest"}}}
    assert fn.hesapla(AYAR, {"surum": 2, "kovalar": {}, "dizin": eski})["dizin"] == eski
