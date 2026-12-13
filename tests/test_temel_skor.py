import pytest
import pandas as pd

from src import temel_skor as ts

KURALLAR = ts.kurallari_oku()

UCUZ_SAGLAM = {
    "fk": 3.75, "sektor_fk_medyan": 9.75, "pddd": 0.8, "fd_favok": 4, "temettu_verimi": 0.06,
    "net_borc_favok": -0.5, "cari_oran": 1.6, "goreceli_guc_26h": 0.08, "ema40h_ustunde": True,
    "yillik_oynaklik": 0.35, "hedef_dagilimi": 0.3, "yabanci_payi_degisim_3ay": 0.01, "hedef_revizyon": 1,
    "ortalama_hacim_tl": 300e6, "faaliyet_kari_son4": [10, 12, 9, 11], "altman_z": 3.1,
    "roe": 0.35, "favok_marji": 0.20, "nakit_donusumu": 1.1,
}
PAHALI_ZAYIF = {
    "fk": 25, "sektor_fk_medyan": 9.75, "pddd": 3, "fd_favok": 12, "temettu_verimi": 0.0,
    "net_borc_favok": 4, "cari_oran": 0.7, "goreceli_guc_26h": -0.2, "ema40h_ustunde": False,
    "yillik_oynaklik": 0.7, "hedef_dagilimi": 0.8, "yabanci_payi_degisim_3ay": -0.03, "hedef_revizyon": -1,
    "ortalama_hacim_tl": 300e6, "faaliyet_kari_son4": [5, 3, 2, 1], "altman_z": 2.5,
    "roe": 0.05, "favok_marji": 0.03, "nakit_donusumu": 0.3,
}


def test_agirliklar_toplami_1():
    assert sum(KURALLAR["agirliklar"].values()) == pytest.approx(1.0)


def test_ucuz_saglam_yuksek_skor():
    s = ts.degerlendir("X", UCUZ_SAGLAM, KURALLAR)
    assert s["on_filtre"] and s["skor"] >= 4.0 and s["veri_kapsami"] == pytest.approx(0.9)  # makro yok


def test_pahali_zayif_dusuk_skor():
    s = ts.degerlendir("Y", PAHALI_ZAYIF, KURALLAR)
    assert s["skor"] <= 1.8


def test_eksik_veri_kapsami_dusurur_skoru_bozmaz():
    eksik = {k: v for k, v in UCUZ_SAGLAM.items() if k not in {"yabanci_payi_degisim_3ay", "hedef_revizyon"}}
    s = ts.degerlendir("X", eksik, KURALLAR)
    assert s["veri_kapsami"] == pytest.approx(0.8)
    assert 3.7 <= s["skor"] < ts.degerlendir("X", UCUZ_SAGLAM, KURALLAR)["skor"]  # eksik veri öne geçirmez


def test_negatif_fk_en_dusuk_puan():
    p = ts.grup_puanlari({"fk": -5})
    assert p["degerleme"] == 1


def test_on_filtre_likidite_ve_zarar():
    m = dict(UCUZ_SAGLAM, ortalama_hacim_tl=10e6, faaliyet_kari_son4=[5, -1, 3, 4])
    s = ts.degerlendir("Z", m, KURALLAR)
    assert not s["on_filtre"] and s["skor"] is None
    assert "likidite" in s["elenme_nedeni"] and "faaliyet zararı" in s["elenme_nedeni"]


def test_banka_altman_uygulanmaz():
    m = {"banka": True, "altman_z": 0.5, "sermaye_yeterlilik": 0.17, "takipteki_kredi_orani": 0.042,
         "ortalama_hacim_tl": 1e9}
    s = ts.degerlendir("B", m, KURALLAR)
    assert s["on_filtre"] and s["p_bilanco"] == pytest.approx(3.0)


def test_rapor_aciklamasi():
    import pandas as pd
    from src import tarama

    satirlar = [ts.degerlendir("THYAO", UCUZ_SAGLAM, KURALLAR), ts.degerlendir("LILAK", dict(UCUZ_SAGLAM, ortalama_hacim_tl=1e6), KURALLAR)]
    df = pd.DataFrame(satirlar)
    df["hedef_potansiyel"] = [0.42, None]
    df["kapanis"] = [310.5, 16.9]
    metin = tarama.aciklama_bolumu(df)
    assert "THYAO" in metin and "Güçlü yanı" in metin and "+42%" in metin
    assert "LILAK:** Puanlanmadı" in metin and "Tablo nasıl okunur" in metin
    assert len(tarama.okunur_tablo(df)) == 2


def test_tavan_kurali():
    m = dict(UCUZ_SAGLAM, net_borc_favok=5, cari_oran=0.5)  # bilanço 1 puan
    assert ts.degerlendir("X", m, KURALLAR)["skor"] <= 3.0


def test_veri_yetersiz():
    s = ts.degerlendir("X", {"fk": 4, "ortalama_hacim_tl": 1e9}, KURALLAR)
    assert s["skor"] is None and "Veri yetersiz" in s["elenme_nedeni"]


def test_deger_tuzagi():
    m = dict(UCUZ_SAGLAM, roe=0.02, favok_marji=0.02, nakit_donusumu=0.2)
    assert ts.degerlendir("X", m, KURALLAR)["deger_tuzagi"]
    assert not ts.degerlendir("X", UCUZ_SAGLAM, KURALLAR)["deger_tuzagi"]


def test_kirmizi_bayrak_kaliteyi_dusurur():
    temiz = ts.grup_puanlari(UCUZ_SAGLAM)["kalite"]
    bayrakli = ts.grup_puanlari(dict(UCUZ_SAGLAM, kirmizi_bayraklar=["a", "b"]))["kalite"]
    assert bayrakli == pytest.approx(temiz - 2)


def test_sektor_ici_puan():
    import pandas as pd
    df = pd.DataFrame({
        "sektor_grubu": ["Banka"] * 5 + ["Holding"] * 2,
        "fk": [3, 4, 5, 6, 7, 2, 20],
        "pddd": [0.5, 0.6, 0.7, 0.8, 0.9, 1, 2],
    }, index=list("ABCDEFG"))
    gp = ts.goreceli_puanlar(df, min_grup=5)
    assert gp.loc["A", "fk"] == 5 and gp.loc["E", "fk"] == 1   # banka içinde sıralama
    assert gp.loc["F", "fk"] == 5                              # holding grubu küçük: tüm evrende sıra
    s = ts.degerlendir("A", dict(UCUZ_SAGLAM, fk=3, pddd=0.5), KURALLAR, gp.loc["A"].to_dict())
    assert s["p_degerleme"] >= 4


def test_spekulatif_mi():
    import pandas as pd
    from src import tarama
    df = pd.DataFrame({"kod": ["GUCLU", "SPEK", "NORMAL"], "goreceli_guc_26h": [1.5, 1.5, 0.2],
                       "skor": [4.2, 2.4, 2.0], "deger_tuzagi": [False, False, False]})
    assert tarama.spekulatif_mi(df).tolist() == [False, True, False]


def test_tavan_kucuk_gruplara_uygulanmaz():
    p = {"degerleme": 4.5, "kalite": 5, "bilanco": 5, "trend_goreceli_guc": 4.5, "asagi_yon_riski": 4,
         "fon_yabanci_akisi": 1, "kurum_hedef_revizyon": 3, "makro_sektor": 4}
    skor, _ = ts.toplam_skor(p, KURALLAR["agirliklar"])
    assert skor > 3.0   # yalnız yabancı akışı 1: tavan yok (denetim Y5)
    skor2, _ = ts.toplam_skor({**p, "kalite": 1}, KURALLAR["agirliklar"])
    assert skor2 <= 3.0


def test_zirve_kirilimi_trendi_artirir():
    m = dict(UCUZ_SAGLAM, goreceli_guc_26h=0.0, ema40h_ustunde=True)
    a = ts.grup_puanlari(m)["trend_goreceli_guc"]
    b = ts.grup_puanlari(dict(m, zirve_kirilimi=True))["trend_goreceli_guc"]
    assert b == a + 0.5


def test_rapor_nan_kurum_ve_tam_sayi_skor():
    import pandas as pd
    from src import tarama
    df = pd.DataFrame([{"kod": "AKFYE", "skor": 3, "veri_kapsami": 0.8, "on_filtre": True, "hedef_potansiyel": None,
                        "konsensus": float("nan"), "kurum_dagilim": float("nan"), "elenme_nedeni": "",
                        **{k: 3.0 for k in tarama.GRUP_ADLARI}}])
    t = tarama.okunur_tablo(df)
    assert t["Skor (1-5)"].iloc[0] == "3.00"
    assert "nan" not in tarama.hisse_yorumu(df.iloc[0])


def test_grupta_tek_degerli_metrik_otomatik_5_almaz():
    # net borç/FAVÖK yalnızca taranan hisselerde var; sektöründe tek kalan hisse eskiden hep 5 alıyordu
    satirlar = [{"kod": f"E{i}", "sektor_grubu": "İnşaat" if i < 8 else "X", "fk": 5 + i, "net_borc_favok": None}
                for i in range(30)]
    satirlar += [{"kod": "BORCLU", "sektor_grubu": "İnşaat", "fk": 7, "net_borc_favok": 3.5}]
    satirlar += [{"kod": f"S{i}", "sektor_grubu": "Y", "fk": 7, "net_borc_favok": v}
                 for i, v in enumerate([-2.0, 0.5, 1.0, 2.0, 4.0])]
    gp = ts.goreceli_puanlar(pd.DataFrame(satirlar).set_index("kod"), min_grup=5)
    # BORCLU sektöründe tek: grup içi sıra yerine tüm taranan hisseler içindeki sıra (6 hissenin 2. kötüsü)
    assert gp.at["BORCLU", "net_borc_favok"] < 5
    assert gp.at["S0", "net_borc_favok"] == 5 and gp.at["S4", "net_borc_favok"] < gp.at["S0", "net_borc_favok"]


def test_az_degerde_goreceli_puan_yok_sabit_esik_kullanilir():
    satirlar = [{"kod": f"E{i}", "sektor_grubu": "X", "fk": 5 + i, "net_borc_favok": None} for i in range(30)]
    satirlar += [{"kod": "TEK", "sektor_grubu": "X", "fk": 7, "net_borc_favok": 3.5}]
    gp = ts.goreceli_puanlar(pd.DataFrame(satirlar).set_index("kod"), min_grup=5)
    assert pd.isna(gp.at["TEK", "net_borc_favok"])
    assert ts.grup_puanlari({"net_borc_favok": 3.5}, gp.loc["TEK"].to_dict())["bilanco"] == 1


def test_finans_sirketinde_sanayi_bilanco_olcutleri_uygulanmaz():
    m = {"sektor_grubu": "Aracı kurum", "net_borc_favok": -3.0, "cari_oran": 2.5, "roe": 0.45, "nakit_donusumu": 2.0}
    p = ts.grup_puanlari(m)
    assert p["bilanco"] is None
    assert p["kalite"] == ts.grup_puanlari({"roe": 0.45})["kalite"]   # nakit dönüşümü dahil değil
    assert ts.grup_puanlari({"sektor_grubu": "Sigorta", "net_borc_favok": -1})["bilanco"] is None
    assert ts.grup_puanlari({"sektor_grubu": "Holding", "net_borc_favok": -1})["bilanco"] is not None
    assert ts.finans_grubu_mu("MALİ KURULUŞLAR") and not ts.finans_grubu_mu("Ulaştırma")


def test_araci_kurum_finansal_sayilir():
    from src import bilanco
    assert bilanco.finansal_mi({"sektor_grubu": "Aracı kurum"})
    assert not bilanco.finansal_mi({"sektor_grubu": "Ulaştırma"})


def test_eksik_grup_paydadan_cikar():
    """Canlıda eksik başlık 3 sayılır; paydadan_cikar seçilirse yalnız dolu başlıklar ortalanır."""
    from src import temel_skor as ts
    a = {"x": 0.5, "y": 0.3, "z": 0.2}
    p = {"x": 5.0, "y": 4.0, "z": None}
    assert ts.toplam_skor(p, a, 0.6, 3.0)[0] == pytest.approx((5 * 0.5 + 4 * 0.3 + 3 * 0.2), abs=0.01)
    assert ts.toplam_skor(p, a, 0.6, 3.0, "paydadan_cikar")[0] == pytest.approx((5 * 0.5 + 4 * 0.3) / 0.8, abs=0.01)


def test_finans_mi_bist_grubu_esas():
    from src.temel_skor import finans_mi
    assert not finans_mi({"sektor_grubu": "GYO", "sektor": "Gayrimenkul yatırım ortaklığı"})
    assert not finans_mi({"sektor_grubu": "Ulaştırma", "sektor": "Holding ve yatırım ortaklığı"})
    assert not finans_mi({"sektor_grubu": "Holding"})   # holdingler sanayi gibi puanlanır (mevcut kural)
    assert finans_mi({"sektor_grubu": "Sigorta"})
    assert finans_mi({"sektor_grubu": "diğer", "sektor": "Finansal kiralama"})
    assert finans_mi({"banka": True, "sektor_grubu": "GYO"})
