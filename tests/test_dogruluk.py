from datetime import date

import numpy as np
import pandas as pd
import pytest

from src import dogruluk as dg


def test_rastgele_kiyas_iyi_secim_gecer_kotu_gecmez():
    rng = np.random.default_rng(1)
    evren, iyi, kotu = {}, {}, {}
    for i in range(12):
        t = pd.Timestamp("2020-01-01") + pd.DateOffset(months=6 * i)
        r = pd.Series(rng.normal(0.1, 0.3, 100), index=[f"H{k}" for k in range(100)])
        evren[t] = r
        iyi[t] = float(r.nlargest(10).mean())
        kotu[t] = float(r.nsmallest(10).mean())
    a = dg.rastgele_kiyas(iyi, evren, n=10, adet=300)
    b = dg.rastgele_kiyas(kotu, evren, n=10, adet=300)
    assert a["gecti"] and a["yuzdelik"] > 0.99 and a["donem"] == 12
    assert not b["gecti"] and b["yuzdelik"] < 0.01
    assert "geçti" in dg.rastgele_md("İyi", "6 ay", a)


def test_rastgele_kiyas_veri_yoksa_none():
    assert dg.rastgele_kiyas({pd.Timestamp("2020-01-01"): 0.1}, {}, n=10) is None
    assert "yeterli" in dg.rastgele_md("X", "6 ay", None)


def test_beklenen_en_iyi_sharpe_deneme_arttikca_artar():
    v = 0.04
    assert dg.beklenen_en_iyi_sharpe(1, v) == 0.0
    assert 0 < dg.beklenen_en_iyi_sharpe(10, v) < dg.beklenen_en_iyi_sharpe(100, v) < dg.beklenen_en_iyi_sharpe(1000, v)
    # Bilinen değer: N=100, V=1 için yaklaşık 2.53
    assert dg.beklenen_en_iyi_sharpe(100, 1.0) == pytest.approx(2.53, abs=0.02)


def test_deflated_sharpe_deneme_cezasi():
    rng = np.random.default_rng(3)
    x = rng.normal(0.05, 0.1, 12)
    tek = dg.deflated_sharpe(x, 1)
    cok = dg.deflated_sharpe(x, 200)
    assert tek["dsr"] == pytest.approx(tek["psr"])
    assert cok["dsr"] < tek["dsr"]
    assert cok["sr0"] > 0
    assert "deneme" in dg.dsr_md("A", cok)
    assert dg.deflated_sharpe([0.1, 0.1], 5) is None


def test_deneme_kaydi_ve_sayisi(tmp_path):
    kayit, on = tmp_path / "deneme.csv", tmp_path / "on.yaml"
    on.write_text("deneme:\n  kayit_oncesi_tahmini: 10\n", encoding="utf-8")
    dg.deneme_kaydet("t", "A", "6 ay", [0.1, 0.2, -0.1], yol=kayit, bugun=date(2026, 1, 1))
    dg.deneme_kaydet("t", "A", "6 ay", [0.1, 0.2, -0.1, 0.3], yol=kayit, bugun=date(2026, 2, 1))
    dg.deneme_kaydet("t", "B", "6 ay", [0.0, 0.1, 0.05], yol=kayit)
    assert dg.deneme_sayisi(kayit, on) == 12
    satir = [r for r in dg._oku(kayit) if r["varyant"] == "A"][0]
    assert satir["calistirma"] == "2" and satir["ilk_tarih"] == "2026-01-01" and satir["gozlem"] == "4"
    assert dg.sharpe_varyansi("6 ay", kayit) is None          # 5'ten az deneme
    assert dg.sharpe_varyansi("6 ay", kayit, en_az=2) > 0


def test_kilit_on_kayit_olmadan_acilmaz(tmp_path):
    on = tmp_path / "on.yaml"
    on.write_text("kilitli_donem:\n  baslangic: 2026-01-01\nkayitlar:\n"
                  "  - {tarih: 2026-12-09, test: temel_test}\n", encoding="utf-8")
    assert dg.kilit_tarihi(on) == pd.Timestamp("2026-01-01")
    assert not dg.kilit_acik_mi("temel_test", on, ortam={})
    assert dg.kilit_acik_mi("temel_test", on, ortam={"KILIDI_AC": "temel_test,fikir_testi"})
    assert not dg.kilit_acik_mi("fikir_testi", on, ortam={"KILIDI_AC": "fikir_testi"})   # ön kayıt yok
    assert not dg.kayitli_mi("temel_test", on, bugun=date(2026, 12, 1))                 # kayıt gelecekte


def test_kilit_acilis_sayaci(tmp_path):
    yol = tmp_path / "acilis.csv"
    assert dg.kilit_acilisi_kaydet("x", yol, bugun=date(2026, 1, 1)) >= 1
    n = dg.kilit_acilisi_kaydet("x", yol, bugun=date(2026, 1, 1))          # aynı gün tekrar sayılmaz
    assert dg.kilit_acilisi_kaydet("x", yol, bugun=date(2026, 1, 2)) == n + 1


def test_proje_on_kayit_dosyasi_gecerli():
    k = dg.on_kayit_oku()
    assert dg.kilit_tarihi() == pd.Timestamp("2026-01-01")
    assert dg.gelistirme_donemi()[1] < dg.kilit_tarihi()
    assert {"temel_test", "adil_deger"} <= {x["test"] for x in k["kayitlar"]}
    assert k["deneme"]["kayit_oncesi_tahmini"] > 0


def test_temel_test_durustluk_bolumu(tmp_path, monkeypatch):
    from src import temel_test as tt

    monkeypatch.setattr(dg, "DENEME_KAYDI", tmp_path / "d.csv")
    tarihler = [pd.Timestamp("2020-06-15"), pd.Timestamp("2020-12-15"), pd.Timestamp("2021-06-15"),
                pd.Timestamp("2021-12-15")]
    idx = pd.bdate_range("2020-01-01", "2023-06-30")
    gunluk, kesitler = {}, {}
    rng = np.random.default_rng(0)
    for k in range(30):
        f = 100 * np.cumprod(1 + rng.normal(0.0005 * (k / 10), 0.01, len(idx)))
        gunluk[f"H{k}"] = pd.DataFrame({"Open": f, "Close": f}, index=idx)
    for t in tarihler:
        kesitler[t] = pd.DataFrame(index=list(gunluk))
    donem = pd.DataFrame({"Tarih": [t.date() for t in tarihler],
                          **{f"{a} {u}": [0.2] * 4 for a in tt.SKORLAR for u in ("6 ay", "12 ay")},
                          "TÜFE 6 ay": [0.1, 0.12, 0.08, 0.15]})
    md = tt.durustluk(kesitler, donem, gunluk, test="deneme_test")
    assert "rastgele" in md and "Deflated Sharpe" in md
    assert len(dg._oku(tmp_path / "d.csv")) == len(tt.SKORLAR)


# ----------------------------------------------------------------- veri güvenilirliği
def test_v1_faaliyet_disi_kar_fk_roe_puanlanmaz():
    from src import veri_guvenilirligi as vg

    m, notlar, veto = vg.uygula({"fk": 3.0, "roe": 0.6, "esas_faaliyet_payi": 0.2})
    assert m["fk"] is None and m["roe"] is None and not veto and notlar
    m, notlar, _ = vg.uygula({"fk": 3.0, "roe": 0.6, "esas_faaliyet_payi": 0.2}, v1="uyari")
    assert m["fk"] == 3.0 and "yanıltıcı" in notlar[0]
    assert vg.v1_modu() == "uyari"
    m, notlar, _ = vg.uygula({"fk": 3.0, "roe": 0.6, "esas_faaliyet_payi": 0.2}, finans=True)
    assert m["fk"] == 3.0 and not notlar


def test_v2_v3_negatif_ozkaynak_ve_favok_veto():
    from src import veri_guvenilirligi as vg

    m, notlar, veto = vg.uygula({"pddd": -1.2, "fd_favok": -4.0, "net_borc_favok": -2.0})
    assert veto and m["pddd"] is None and m["fd_favok"] is None and m["net_borc_favok"] is None
    assert len(notlar) == 2


def test_skor_negatif_ozkaynak_en_ucuz_sayilmaz_ve_tavan():
    from src import temel_skor as ts

    kur = ts.kurallari_oku()
    iyi = {"fk": 5.0, "pddd": 0.5, "fd_favok": 3.0, "roe": 0.45, "favok_marji": 0.3, "nakit_donusumu": 1.3,
           "net_borc_favok": -0.5, "cari_oran": 2.0, "goreceli_guc_26h": 0.2, "ema40h_ustunde": True,
           "yillik_oynaklik": 0.25, "temettu_verimi": 0.09}
    normal = ts.degerlendir("X", iyi, kur)
    bozuk = ts.degerlendir("Y", {**iyi, "pddd": -0.8}, kur)
    assert normal["skor"] > 3
    assert bozuk["skor"] <= 3.0 and "Negatif özkaynak" in bozuk["veri_notlari"]


def test_goreceli_puan_negatif_pddd_bos():
    from src import temel_skor as ts

    df = pd.DataFrame({"pddd": [-1.0, 0.5, 1.0, 2.0, 3.0, 4.0], "sektor_grubu": ["a"] * 6})
    gp = ts.goreceli_puanlar(df, min_grup=3)
    assert pd.isna(gp["pddd"].iloc[0]) and gp["pddd"].iloc[1] == 5


def test_bilanco_esas_faaliyet_payi():
    from src import bilanco

    gelir = pd.DataFrame({"2026Q2": [100.0, 30.0, 10.0, 40.0, 35.0]},
                         index=["Satış Gelirleri", "Brüt Kar (Zarar)", "Esas Faaliyet Karı (Zararı)",
                                "SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ KARI (ZARARI)", "Dönem Net Kar"])
    s = bilanco.kalite_ve_bayraklar(gelir, None, None)
    assert s["esas_faaliyet_payi"] == pytest.approx(0.25)
