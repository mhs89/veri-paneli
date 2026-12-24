"""İnmeyen enflasyon verisi ileri kaydı durdurmaz (24.12.2026, config/ileri_kayit_2027_tufe.yaml)."""
import json

import numpy as np
import pandas as pd
import pytest

from src import prova, tufe_yedek
from src import ileri_kayit as ik
from src import sinyal_testi as st
from tests.test_ileri_kayit import _donem_veri, _kayit
from tests.test_ocak_kaydi import _gun, kayit_ortami, ortam  # noqa: F401

AYLAR = pd.date_range("2024-01-01", "2026-11-01", freq="MS")
ORAN = pd.Series(np.round(1.5 + np.sin(np.arange(len(AYLAR))), 2), index=AYLAR)


def _evds(son="2026-11", eksik=None):
    """2003=100 serisi 2025 sonunda biter, 2025=100 serisi 2025 başından sürer; iki haneli endeks."""
    ay = pd.period_range("2023-11", "2026-11", freq="M")
    s = [2000.0, 2030.0]
    for v in ORAN:
        s.append(s[-1] * (1 + v / 100))
    s = pd.Series(s, index=ay)
    s = s[s.index <= pd.Period(son)]

    def indir(url, k):
        if "TP.FG.J0" in url:
            ad, v = "TP_FG_J0", s[s.index <= pd.Period("2025-12")].round(2)
        else:
            ad, v = "TP_TUKFIY2025_GENEL", (s[s.index >= pd.Period("2025-01")] / s["2025-01"] * 90).round(4)
        return {"items": [{"Tarih": f"{p.year}-{p.month}", ad: None if str(p) == eksik else str(x)} for p, x in v.items()]}
    return indir


def _normal(monkeypatch, cevap):
    import borsapy as bp

    sayi = []

    class E:
        def tufe(self, start=None, **k):
            sayi.append(start)
            return cevap()
    monkeypatch.setattr(bp, "Inflation", E)
    monkeypatch.setattr(tufe_yedek.time, "sleep", lambda s: None)
    return sayi


def _yok():
    raise ConnectionError("yok")


def _tablo():
    return pd.DataFrame({"MonthlyInflation": ORAN.iloc[::-1]})      # tablo yeniden eskiye sıralı gelir


def test_evds_ayni_bicimde_ayni_sayilari_verir():
    d = tufe_yedek.evds_aylik("2024-01-01", indir=_evds(), bugun=pd.Timestamp("2027-01-04"))
    assert list(d.index) == list(AYLAR) and list(d["MonthlyInflation"]) == list(ORAN)


@pytest.mark.parametrize("kw,gun", [({"eksik": "2025-06"}, "2027-01-04"), ({"eksik": "2026-05"}, "2027-01-04"),
                                    ({"son": "2026-09"}, "2027-01-04"), ({}, "2027-02-04")])
def test_eksik_ayli_ya_da_eski_evds_kullanilmaz(kw, gun):
    assert tufe_yedek.evds_aylik("2024-01-01", indir=_evds(**kw), bugun=pd.Timestamp(gun)) is None


def _seri():
    """toplam_getiri.uzun_veri_toplam'ın TÜFE adımı."""
    import borsapy as bp

    def al():
        t = bp.Inflation().tufe(start="2024-01-01")
        t.index = pd.to_datetime(t.index).tz_localize(None)
        return t
    t = st.tam_seri(al, "2024-01-01", "TÜFE")
    return (1 + t["MonthlyInflation"].sort_index() / 100).cumprod().resample("W-FRI").last().ffill()


def test_kaynak_sirasi(monkeypatch):
    import borsapy as bp

    asil = tufe_yedek.evds_aylik("2024-01-01", indir=_evds(), bugun=pd.Timestamp("2026-12-24"))
    monkeypatch.setattr(tufe_yedek, "evds_aylik", lambda s: asil)
    sayi = _normal(monkeypatch, _tablo)
    sinif = bp.Inflation
    with tufe_yedek.yedekli() as b:
        normal = _seri()
    assert b == {"kaynak": tufe_yedek.NORMAL, "son_ay": "2026-11"} and len(sayi) == 1 and bp.Inflation is sinif
    sayi = _normal(monkeypatch, _yok)
    with tufe_yedek.yedekli() as b:
        yedek = _seri()
    assert b == {"kaynak": "EVDS", "son_ay": "2026-11"} and len(sayi) == 3
    pd.testing.assert_series_equal(normal, yedek, check_freq=False, check_names=False)
    assert "EVDS (yedek), son ay Kasım 2026" in tufe_yedek.satir(b)
    monkeypatch.setattr(tufe_yedek, "evds_aylik", lambda s: _yok())
    with tufe_yedek.yedekli() as b:
        bos = _seri()
    assert b == {"kaynak": None, "son_ay": None} and bos.isna().all() and "inmedi" in tufe_yedek.satir(b)


def test_hata_olsa_da_asil_kaynak_geri_gelir(monkeypatch):
    import borsapy as bp

    _normal(monkeypatch, _tablo)
    sinif = bp.Inflation
    with pytest.raises(RuntimeError):
        with tufe_yedek.yedekli():
            raise RuntimeError
    assert bp.Inflation is sinif


def test_enflasyonsuz_kayit_yazilir_sonra_dolar_secim_degismez(kayit_ortami, monkeypatch):  # noqa: F811
    from src import birlesik_strateji as bs
    from src import toplam_getiri as tg

    class T:
        def history(self, *a, **k):
            return pd.DataFrame({"lending": [36.0]}, index=[pd.Timestamp("2026-12-10")])
    import borsapy as bp
    monkeypatch.setattr(bp, "TCMB", T)
    _normal(monkeypatch, lambda: pd.DataFrame({"YearlyInflation": [30.0]}, index=pd.to_datetime(["2026-12-01"])))
    bs.main()
    asil = tg.uzun_veri_toplam

    def uzun(*a):
        f, e, _, k, b = asil()
        return f, e, _seri(), k, b
    monkeypatch.setattr(tg, "uzun_veri_toplam", uzun)
    monkeypatch.setattr(tufe_yedek, "evds_aylik", lambda s: None)
    _normal(monkeypatch, _yok)
    assert ik.main() == 0
    yol = kayit_ortami / "kayit_2027-01-04.json"
    k = json.loads(yol.read_text(encoding="utf-8"))
    assert k["tufe_verisi"] == {"kaynak": None, "son_ay": None} and k["listeler"][ik.LISTELER[2]] == ["B"]
    ozet = kayit_ortami.parent.parent / "raporlar" / "ileri_kayit_ozet.txt"
    assert "Enflasyon verisi inmedi" in ozet.read_text(encoding="utf-8")
    once = yol.read_bytes()
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 6))
    _normal(monkeypatch, _tablo)
    tufeler = []
    asil_d = ik.degerlendir
    monkeypatch.setattr(ik, "degerlendir", lambda k, kap, e, t, r: tufeler.append(t) or asil_d(k, kap, e, t, r))
    assert ik.main() == 0
    assert yol.read_bytes() == once and "TCMB tablosu, son ay Kasım 2026" in ozet.read_text(encoding="utf-8")
    assert tufeler[-1].notna().all()


def test_enflasyon_yoksa_karar_verilmez():
    kap, endeks, tufe = _donem_veri()
    ok = ik._on_kayit()
    aylar = [*ok["karar_penceresi"]["ceyrek_aylari"], ok["karar_penceresi"]["bitis_ayi"]]
    haftalar = ["2027-01-01", "2027-04-02", "2027-07-02", "2027-10-01", "2027-12-31"]
    ks = [_kayit(f"{a}-04", h, kap, ["K", "L"]) for a, h in zip(aylar, haftalar)]

    def kademe(t):
        return {d["kural"]: d["kademe"] for d in ik.donem_degerlendir(ks, kap, endeks, t, rng=np.random.default_rng(0))}
    dolu, bos = kademe(tufe), kademe(tufe * float("nan"))
    assert dolu["M2 ilk 10"] == "Canlıya aday" and bos["M2 ilk 10"] == "Enflasyon verisi bekleniyor"
    assert {k: v for k, v in dolu.items() if k != "M2 ilk 10"} == {k: v for k, v in bos.items() if k != "M2 ilk 10"}


def test_karsilastirma(monkeypatch):
    yedek = tufe_yedek.evds_aylik("2024-01-01", indir=_evds(), bugun=pd.Timestamp("2026-12-24"))
    monkeypatch.setattr(tufe_yedek, "evds_aylik", lambda s: yedek.copy())
    _normal(monkeypatch, _tablo)
    k = tufe_yedek.karsilastir()
    assert k["ay"] == 35 and k["farkli"] == 0 and k["son"] == ("2026-11", "2026-11")
    s, e = prova.tufe_kiyas_satiri(k, 0.02)
    assert "35 ay, farklı 0 ay" in s and e == []
    yedek.iloc[5] += 0.3
    s, e = prova.tufe_kiyas_satiri(tufe_yedek.karsilastir(), 0.02)
    assert "0,30 puan" in s and e == ["TÜFE iki kaynakta farklı"]
    _normal(monkeypatch, _yok)
    assert prova.tufe_kiyas_satiri(tufe_yedek.karsilastir(), 0.02)[1] == []
