import pandas as pd
import pytest

from src import temel_ozet as to

DONEMLER = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4"]


def _birikimli(ceyreklik: list[float], donemler: list[str], yil_basi_oncesi: float = 70.0) -> list[float]:
    """Çeyrek tutarlarını İş Yatırım'daki gibi yıl başından birikimli hale getirir.
    Tabloda olmayan önceki çeyrekler `yil_basi_oncesi` kabul edilir."""
    sonuc = []
    for i, d in enumerate(donemler):
        yil, q = d.split("Q")
        toplam = 0.0
        for k in range(1, int(q) + 1):
            ad = f"{yil}Q{k}"
            toplam += ceyreklik[donemler.index(ad)] if ad in donemler else yil_basi_oncesi
        sonuc.append(toplam)
    return sonuc


def _gelir():
    # en yeni ilk sütunda; çeyrek tutarları — tabloya kaynaktaki gibi birikimli yazılır
    satis = _birikimli([130, 120, 110, 100, 90, 85, 80, 75], DONEMLER)
    return pd.DataFrame({
        d: {"Satış Gelirleri": s, "Satışların Maliyeti (-)": -s * 0.7,
            "Ticari Faaliyetlerden Brüt Kar (Zarar)": s * 0.3,
            "Pazarlama, Satış ve Dağıtım Giderleri (-)": -s * 0.05, "Genel Yönetim Giderleri (-)": -s * 0.05,
            "FAALİYET KARI (ZARARI)": s * 0.21, "Net Faaliyet Kar/Zararı": s * 0.2,
            "Amortisman Giderleri": -s * 0.05, "Ana Ortaklık Payları": s * 0.12}
        for d, s in zip(DONEMLER, satis)})


def _bilanco(borc=100.0):
    sutun = {"Dönen Varlıklar": 400.0, "Nakit ve Nakit Benzerleri": 150.0, "Finansal Yatırımlar": 0.0,
             "Şerefiye": 20.0, "Maddi Olmayan Duran Varlıklar": 30.0, "TOPLAM VARLIKLAR": 1000.0,
             "Kısa Vadeli Yükümlülükler": 250.0, "Finansal Borçlar": borc,
             "Özkaynaklar": 500.0, "Ana Ortaklığa Ait Özkaynaklar": 480.0, "Ödenmiş Sermaye": 40.0}
    eski = {**sutun, "Özkaynaklar": 380.0, "Ana Ortaklığa Ait Özkaynaklar": 360.0}
    return pd.DataFrame({d: (sutun if i < 4 else eski) for i, d in enumerate(DONEMLER[:5])})


def test_gelir_serileri_yillik_toplam_ve_sira():
    g = to.gelir_serileri(_gelir())
    # eskiden yeniye; 2024Q4'ün önceki çeyreği tabloda olmadığı için çeyrek tutarı bilinmez, atılır
    assert list(g.index)[-1] == "2026Q3" and list(g.index)[0] == "2025Q1"
    assert list(g["satis"]) == [80, 85, 90, 100, 110, 120, 130]  # birikimliden çeyreğe çevrildi
    assert g["satis_yillik"].iloc[-1] == 130 + 120 + 110 + 100
    assert pd.isna(g["satis_yillik"].iloc[0])
    assert g["favok"].iloc[-1] == pytest.approx(130 * 0.25)  # net faaliyet + amortisman


def test_akis_hasilattan_net_kara():
    a = to.akis(_gelir())
    adlar = [x["ad"] for x in a]
    assert adlar[0] == "Hasılat" and adlar[-1] == "Net kâr"
    toplamlar = {x["ad"]: x["deger"] for x in a}
    assert toplamlar["Hasılat"] == 460 and toplamlar["Net kâr"] == pytest.approx(460 * 0.12)
    # adımlar tutarlı: hasılat + değişimler = net kâr
    degisim = sum(x["deger"] for x in a if x["tur"] != "toplam")
    assert toplamlar["Hasılat"] + degisim == pytest.approx(toplamlar["Net kâr"])


def test_ozet_kart():
    info = {"trailingPE": 6.9, "priceToBook": 1.15, "enterpriseToEbitda": 10.07, "marketCap": 224.4e9,
            "floatShares": 17.47}
    o = to.ozet(info, _bilanco(), _gelir())
    assert o["fk"] == 6.9 and o["odenmis_sermaye"] == 40.0
    assert o["defter_degeri_hisse"] == pytest.approx(480 / 40)
    assert o["fiili_dolasim"] == pytest.approx(0.1747)
    assert o["hbk"] == pytest.approx(460 * 0.12 / 40)


def test_karne_alti_baslik_ve_puanlar():
    k = to.karne(_bilanco(), _gelir())
    assert [m["ad"] for m in k] == ["Kârlılık", "Büyüme", "Nakit akışı", "Borçluluk / likidite", "Verimlilik",
                                     "Varlık kalitesi"]
    p = {m["ad"]: m["puan"] for m in k}
    assert p["Borçluluk / likidite"] == pytest.approx((5 + 4) / 2)  # net nakit (5), cari oran 1,6 (4)
    assert p["Nakit akışı"] is None  # nakit tablosu yok
    assert p["Varlık kalitesi"] == 5  # soyut varlık payı %5 (sınırda en iyi kademe)
    assert 1 <= p["Kârlılık"] <= 5 and 1 <= p["Büyüme"] <= 5
    assert to.genel_karne_puani(k) is not None


def test_karne_borclu_sirket_dusuk_puan():
    k = {m["ad"]: m for m in to.karne(_bilanco(borc=900.0), _gelir())}
    assert k["Borçluluk / likidite"]["puan"] < 3 and "Net borç/FAVÖK" in k["Borçluluk / likidite"]["aciklama"]


def test_bos_veride_cokmez():
    assert to.gelir_serileri(None).empty and to.akis(None) == []
    k = to.karne(None, None)
    assert len(k) == 6 and all(m["puan"] is None for m in k)


def test_sektor_sirasi():
    evren = pd.DataFrame({"sektor_grubu": ["Ulaştırma"] * 6 + ["Banka"],
                          "roe": [0.30, 0.10, 0.20, 0.05, 0.02, 0.01, 0.5],
                          "fk": [5.0, -3.0, 8.0, 12.0, 9.0, 7.0, 4.0]},
                         index=["THYAO", "AAAA", "BBBB", "CCCC", "DDDD", "EEEE", "AKBNK"])
    s = to.sektor_sirasi("THYAO", evren)
    o = {x["ad"]: x for x in s["olcular"]}
    assert s["sektor"] == "Ulaştırma"
    assert (o["Özkaynak kârlılığı"]["sira"], o["Özkaynak kârlılığı"]["toplam"]) == (1, 6)
    assert (o["F/K (düşük iyi)"]["sira"], o["F/K (düşük iyi)"]["toplam"]) == (1, 5)  # negatif F/K hariç


def test_banka_tablosu_numarali_kalemler():
    donemler = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3"]
    gelir = pd.DataFrame({d: {"VIII. FAALİYET GELİRLERİ/GİDERLERİ TOPLAMI (III+IV+V+VI+VII)": v * 4,
                              "XXIII. NET DÖNEM KARI/ZARARI (XVII+XXII)": v}
                          for d, v in zip(donemler, [46.0, 34.4, 19.2, 57.2, 38.9])})
    bilanco = pd.DataFrame({d: {"AKTİF TOPLAMI": 3800.0, "XVI. ÖZKAYNAKLAR": 330.0, "16.1 Ödenmiş Sermaye": 5.2}
                            for d in donemler})
    o = to.ozet({}, bilanco, gelir)
    assert o["odenmis_sermaye"] == 5.2
    assert o["defter_degeri_hisse"] == pytest.approx(330 / 5.2)
    # son 4 çeyrek net kâr = 2026 9 aylık + 2025 yılı − 2025 9 aylık
    assert o["hbk"] == pytest.approx((46.0 + 57.2 - 38.9) / 5.2)
    k = {m["ad"]: m for m in to.karne(bilanco, gelir, None, banka=True)}
    assert k["Kârlılık"]["puan"] is not None


def test_finans_ve_sigorta_kalem_adlari():
    d = ["2026Q2", "2026Q1"]
    ktlev = pd.DataFrame({c: {"I. ESAS FAALİYET GELİRLERİ": v, "VII. NET FAALİYET K/Z (I+…+VI)": v / 2,
                              "NET DÖNEM KARI (ZARARI)": v / 3} for c, v in zip(d, [9.2, 4.0])})
    g = to.gelir_serileri(ktlev)
    assert g["satis"].iloc[-1] == pytest.approx(5.2) and g["esas_faaliyet"].notna().all()
    sigorta = pd.DataFrame({c: {"  1- Kazanılmış Primler (Reasürör Payı Düşülmüş Olarak)": v,
                                " J- Genel Teknik Bölüm Dengesi": v / 4, " N- Dönem Net Karı veya Zararı": v / 5,
                                " Özsermaye Toplamı": 49.0, "  A- Ödenmiş Sermaye ": 2.0}
                            for c, v in zip(d, [61.5, 19.2])})
    g = to.gelir_serileri(sigorta)
    assert g["satis"].iloc[-1] == pytest.approx(61.5 - 19.2)
    assert g["net_kar"].iloc[-1] == pytest.approx((61.5 - 19.2) / 5)
    o = to.ozet({}, sigorta, sigorta)
    assert o["odenmis_sermaye"] == 2.0 and o["defter_degeri_hisse"] == pytest.approx(49 / 2)


def test_eksik_veriyle_genel_puan_verilmez():
    iki = [{"ad": "a", "puan": 5}, {"ad": "b", "puan": 5}] + [{"ad": str(i), "puan": None} for i in range(4)]
    assert to.genel_karne_puani(iki) is None and to.hesaplanan_baslik(iki) == 2
    uc = [{"ad": "a", "puan": 5}, {"ad": "b", "puan": 3}, {"ad": "c", "puan": 4}]
    assert to.genel_karne_puani(uc) == 4.0
