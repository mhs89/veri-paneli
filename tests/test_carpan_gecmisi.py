"""src/carpan_gecmisi.py: haftalık F/K ve FD/FAVÖK geçmişi, 5 yıllık ortalama, evrene uygulama (ağsız)."""
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from src import adil_aralik as aa, carpan_gecmisi as cg


def _d(n=261, son="2026-12-25", **fk):
    h = [x.date().isoformat() for x in pd.date_range(end=son, periods=n, freq="W-FRI")]
    return {"surum": 1, "haftalar": h, "fk": {k: ([None] * (n - len(v)) + v)[-n:] for k, v in fk.items()}, "fd": {}}


def _o(**s):
    return pd.DataFrame.from_dict({k: {"son_ceyrek": "2026Q3", "veri_durumu": "tutuyor", "fk": f, "fd_favok": g} for k, (f, g) in s.items()}, orient="index")


def test_ilk_dosya_saglam():
    """Depodaki ilk geçmiş: 26.12.2026 denetiminin sayılarıyla aynı, sınır dışı değer yok, 100'e yakın hisse."""
    d = cg.oku(yol=cg.KOK / "yok.gz")
    o = cg.ortalamalar(d)
    assert o.loc["THYAO", "fk"] == pytest.approx(4.17, abs=.01) and o.loc["THYAO", "fd"] == pytest.approx(5.71, abs=.01)
    assert len(d["haftalar"]) == 261 and all(date.fromisoformat(h).weekday() == 4 for h in d["haftalar"])
    for a, u in cg.SINIR.items():
        assert len(d[a]) >= 90 and all(len(v) == 261 and all(x is None or 0 < x <= u for x in v) for v in d[a].values())


def test_ortalama_yalniz_son_bes_yil_ve_en_az_104_hafta():
    d = _d(300, A=[100.0 / 4] * 39 + [10.0] * 261, B=[8.0] * 103, C=[8.0] * 104)
    o = cg.ortalamalar(d)
    assert o.loc["A", "fk"] == 10.0 and "B" not in o.index and o.loc["C", "fk_hafta"] == 104
    assert o.loc["A", "fk_bas"] > "2021-12-25" and o.loc["A", "fk_son"] == "2026-12-25"


def test_hafta_eklenir_ayni_hafta_tazelenir_eskiye_yazilmaz():
    d = _d(261, A=[10.0] * 261, Z=[5.0] * 261, T=[6.0] * 261)
    o = _o(A=(12.0, 7.0), Z=(-3.0, 30.0), Y=(9.0, np.nan), T=(7.0, 7.0))
    o.loc["T", "veri_durumu"] = "tutmuyor"
    y = cg.ekle(d, o, date(2026, 12, 28))
    assert y["haftalar"][-1] == "2027-01-01" and y["fk"]["A"][-1] == 12.0 and y["fd"]["A"][-1] == 7.0 and y["fk"]["Y"][-1] == 9.0
    assert y["fk"]["Z"][-1] is None and "Z" not in y["fd"] and y["fk"]["T"][-1] is None          # zarar, sınır üstü, KAP'ı tutmayan
    y2 = cg.ekle(y, _o(A=(13.0, 7.0)), date(2026, 12, 30))
    assert len(y2["haftalar"]) == len(y["haftalar"]) and y2["fk"]["A"][-1] == 13.0
    assert cg.ekle(y2, _o(A=(1.0, 1.0)), date(2026, 12, 18)) is y2 and d["fk"]["A"][-1] == 10.0 and len(d["haftalar"]) == 261
    for i in range(5):
        y = cg.ekle(y, _o(A=(12.0, 7.0)), date(2027, 1, 4) + pd.Timedelta(days=7 * i).to_pytimedelta())
    assert len(y["haftalar"]) == 262 and all(len(v) == 262 for v in y["fk"].values())


def test_fiyat_gunu():
    g = lambda *x: cg.fiyat_gunu(datetime(*x))  # noqa: E731
    assert g(2026, 12, 28, 6) == date(2026, 12, 25) and g(2026, 12, 29, 6) == date(2026, 12, 28)
    assert g(2026, 12, 28, 19) == date(2026, 12, 28) and g(2026, 12, 27, 12) == date(2026, 12, 25)
    assert cg.hafta(date(2026, 12, 28)) == "2027-01-01" and cg.hafta(date(2026, 12, 25)) == "2026-12-25"


def test_bozuk_ya_da_eski_dosyada_ilk_gecmis(tmp_path):
    a, b = tmp_path / "a.gz", tmp_path / "b.gz"
    cg.yaz(_d(A=[10.0] * 261), b)
    a.write_bytes(b"bozuk")
    assert cg.oku(a, b)["fk"]["A"][-1] == 10.0
    cg.yaz(_d(son="2027-01-01", A=[11.0] * 261), a)
    assert cg.oku(a, b)["fk"]["A"][-1] == 11.0
    cg.yaz(_d(son="2026-12-18", A=[11.0] * 261), a)
    assert cg.oku(a, b)["fk"]["A"][-1] == 10.0 and cg.oku(tmp_path / "x", tmp_path / "y") is None


def test_evrende_is_yatirim_ortalamasi_kalmaz():
    ev = pd.DataFrame({"fk_tarihsel_ort": [5.4, 9.0], "fd_favok_tarihsel_ort": [6.9, 7.0], "fk": [4.0, 4.0]}, index=["A", "B"])
    e = cg.evrene_uygula(ev, _d(A=[10.0] * 200))
    assert e.loc["A", "fk_tarihsel_ort"] == 10.0 and pd.isna(e.loc["B", "fk_tarihsel_ort"]) and pd.isna(e.loc["A", "fd_favok_tarihsel_ort"])
    assert list(e["fk_tarihsel_ort_isy"]) == [5.4, 9.0] and cg.donem_metni(e.loc["A", "fk_tarihsel_ort_bas"], e.loc["A", "fk_tarihsel_ort_son"]).endswith("Ara 2026")
    assert cg.donem_metni(None, float("nan")) == ""


def test_puan_iki_sutunu_okumaz():
    """Puan, liste ve sepet zinciri çok yıllık ortalamaya bakmaz."""
    for f in ("temel_skor", "tarama", "metrikler", "etiketler", "birlesik_strateji", "canli_takip", "ileri_kayit"):
        assert "tarihsel_ort" not in (cg.KOK / "src" / f"{f}.py").read_text(encoding="utf-8")


def _havayolu():
    ortak = dict(sektor="Havayolu", favok_marji=.15, net_marj=.12, favok_soy=1e8, net_borc=2e8, azinlik=0.0, piyasa_degeri_mn_tl=1000.0, hacim_3a_mn_usd=50,
                 fk_tarihsel_ort_bas="2021-12-31", fk_tarihsel_ort_son="2026-12-25", fd_favok_tarihsel_ort_bas="2021-12-31", fd_favok_tarihsel_ort_son="2026-12-25")
    return pd.DataFrame.from_dict({"AAA": dict(ortak, fk=10.0, fd_favok=12.0, fk_tarihsel_ort=10.5, fd_favok_tarihsel_ort=5.0),
                                   "BBB": dict(ortak, fk=8.0, fd_favok=6.0, fk_tarihsel_ort=7.5, fd_favok_tarihsel_ort=6.0)}, orient="index")


def test_aralik_varken_ucta_kalan_sonuc_bildirilir_ve_donem_yazar():
    s = aa.hesapla("AAA", _havayolu(), 100.0, alt={})
    assert s["alt"] is not None and s["belirsizlik"] == "yüksek"
    x = aa.sayilmayanlar(s)
    assert [y["oran"] for y in x] == ["FD/FAVÖK"] and x[0]["orta"] == pytest.approx(30.0) and x[0]["fark"] == pytest.approx(-.7)
    assert all("Ara 2021 – Ara 2026" in m["kaynak"] for m in s["modeller"]) and "AAA Ara 2021 – Ara 2026 arasında ortalama 10,5 F/K" in aa.ozet_metni(s, 100.0)
    assert aa.sayilmayanlar({"alt": None, "modeller": s["modeller"]}) == []
