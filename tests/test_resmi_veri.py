"""Kaynak susunca politika faizi ve enflasyon: EVDS, sonra son resmi kayıt; eski sayı güncel gibi geçmez (24.12.2026)."""
import json
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from src import birlesik_strateji as bs
from src import evds, getiri, prova
from src import giris_isaretleri as gi
from src import ileri_kayit as ik
from src import resmi_veri as rv
from tests.test_ileri_kayit import _donem_veri, _kayit
from tests.test_ocak_kaydi import _borsapy, _gun, kayit_ortami, ortam  # noqa: F401

AYLAR = pd.period_range("2005-01", "2026-11", freq="M")
ORAN = pd.Series(np.round(1.5 + np.sin(np.arange(len(AYLAR))), 2), index=AYLAR)
HAZIR = rv.duzeltme_hazir
AN = datetime(2026, 12, 24, 9, 0, tzinfo=rv.TR)


def _an(*a):
    return datetime(*a, tzinfo=rv.TR)


def _endeks():
    s = pd.Series(100.0, index=pd.period_range("2003-12", "2026-11", freq="M"))
    for i in range(1, len(s)):
        s.iloc[i] = s.iloc[i - 1] * (1 + (ORAN.get(s.index[i], 1.0)) / 100)
    return s


def _evds(son="2026-11", eksik=None):
    """2003=100 serisi 2025 sonunda biter, 2025=100 serisi 2025 başından sürer."""
    s = _endeks()
    s = s[s.index <= pd.Period(son)]

    def indir(url, k):
        if "TP.FG.J0" in url:
            ad, v = "TP_FG_J0", s[s.index <= pd.Period("2025-12")].round(4)
        else:
            ad, v = "TP_TUKFIY2025_GENEL", (s[s.index >= pd.Period("2025-01")] / s["2025-01"] * 90).round(4)
        return {"items": [{"Tarih": f"{p.year}-{p.month}", ad: None if str(p) == eksik else str(x)} for p, x in v.items()]}
    return indir


@pytest.fixture
def kayitli(tmp_path, monkeypatch):
    """Canlı kaynaklar kapalı; elde yalnız bu kayıt var."""
    _borsapy(monkeypatch, faiz=None, tufe=None)
    monkeypatch.delenv("EVDS_API_KEY", raising=False)

    def yaz(tufe_son="2026-11", politika="2026-12-23", fonlama="2026-12-23"):
        e = _endeks()
        yil = (e.pct_change(12) * 100).round(2)
        aylar = {str(p): [float(ORAN[p]), float(yil[p])] for p in AYLAR if p <= pd.Period(tufe_son)}
        aylar["2026-10"], aylar["2026-11"] = [2.58, 29.77], [1.11, 30.08]
        aylar = {k: v for k, v in aylar.items() if k <= tufe_son}
        d = {"tufe": {"gozlem": tufe_son, "aylar": aylar},
             "politika": {"gozlem": politika, "seri": [["2026-01-22", 37.0], ["2026-10-22", 36.0]]},
             "fonlama": {"gozlem": fonlama, "seri": [["2026-10-26", 36.0], ["2026-12-03", 39.0]]}}
        (tmp_path / "k.json").write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(rv, "ILK", tmp_path / "k.json")
    monkeypatch.setattr(rv, "DOSYA", tmp_path / "yok.json")
    yaz()
    return yaz


def test_evds_tcmb_tablosuyla_ayni_bicimde():
    d = rv.evds_tufe(indir=_evds())
    assert list(d.index) == list(AYLAR.to_timestamp()) and list(d["MonthlyInflation"]) == list(ORAN)
    e = _endeks()
    assert d["YearlyInflation"].iloc[-1] == pytest.approx(round((e.iloc[-1] / e.iloc[-13] - 1) * 100, 2), abs=.011)


@pytest.mark.parametrize("ay", ["2012-05", "2026-05"])
def test_ortasinda_ay_eksik_evds_kullanilmaz(ay):
    assert rv.evds_tufe(indir=_evds(eksik=ay)) is None


def test_ilk_kayit_gercek_ve_eksiksiz(monkeypatch):
    """Kodla gelen kayıt: 24.12.2026'da TCMB tablosuyla ay ay karşılaştırıldı (Ocak 2024 - Kasım 2026, 35 ay aynı)."""
    monkeypatch.setattr(rv, "DOSYA", rv.KOK / "yok.json")
    t = rv._kayit_tufe()
    assert t.index[0] == pd.Timestamp("2005-01-01") and t.notna().all().all()
    assert len(t) == (t.index[-1].to_period("M") - pd.Period("2005-01")).n + 1
    assert list(t.loc["2026-11-01"]) == [1.11, 30.08] and list(t.loc["2024-01-01"]) == [6.7, 64.86]
    s, g = rv._kayit_seri("politika")
    assert s.iloc[-1] == 36.0 and s.index[-1] == pd.Timestamp("2026-10-22") and g == date(2026, 12, 23)


def test_kaynak_sirasi(kayitli, monkeypatch):
    t = rv.tufe()
    assert t.attrs["kaynak"] == rv.KAYIT and rv.politika().iloc[-1] == 36.0
    monkeypatch.setenv("EVDS_API_KEY", "x")
    monkeypatch.setattr(evds, "_indir", _evds())
    rv._BELLEK.clear()
    assert rv.tufe().attrs["kaynak"] == rv.EVDS
    _borsapy(monkeypatch)            # TCMB tablosu geri geldi (Aralık da açıklanmış)
    assert rv.tufe().attrs["kaynak"] == rv.TABLO and rv.politika().attrs["kaynak"] == rv.TABLO


def test_yanit_vermeyen_kaynak_her_seferinde_beklenmez(kayitli, monkeypatch):
    import borsapy as bp

    sayi = []

    class E:
        def tufe(self, *a, **k):
            sayi.append(1)
            raise ConnectionError("yok")
    monkeypatch.setattr(bp, "Inflation", E)
    for _ in range(5):
        rv.tufe()
    assert len(sayi) == 1


def test_guncel_kayit_ekranda_tarihiyle(kayitli):
    d = rv.durum(AN)
    assert (d["politika"]["deger"], d["politika"]["tarih"], d["politika"]["hal"]) == (36.0, date(2026, 12, 23), "guncel")
    assert (d["tufe"]["deger"], d["tufe"]["tarih"], d["tufe"]["hal"]) == (30.08, "2026-11", "guncel")
    n, uyari = rv.ekran_notu(d)
    assert "son resmi sayılar" in n and not uyari
    v = gi.veri_al(AN)
    h = gi.hesapla(v["politika"], v["fonlama"], v["tufe"], AN.date(), durum=v["durum"])
    assert h["reel"] == pytest.approx(.0592) and [x["geldi"] for x in h["isaretler"]] == [False] * 3
    assert h["fonlama_tarihi"] == date(2026, 12, 23) and h["politika_tarihi"] == date(2026, 12, 23)     # hafta sonu etiketi değil


@pytest.mark.parametrize("an,hal", [
    (_an(2027, 1, 21, 13, 0), "guncel"), (_an(2027, 1, 21, 14, 1), "eski"), (_an(2027, 2, 1, 9, 0), "eski"),
    (_an(2027, 3, 19, 9, 0), "kullanilmaz")])
def test_faiz_karari_ciktiysa_eski(kayitli, an, hal):
    kayitli(tufe_son="2026-11")
    assert rv.durum(an)["politika"]["hal"] == hal


def test_karar_gununun_gozlemi_yeni_sayidir(kayitli):
    kayitli(politika="2027-01-21")
    assert rv.durum(_an(2027, 1, 22, 9, 0))["politika"]["hal"] == "guncel"


@pytest.mark.parametrize("an,hal", [
    (_an(2027, 1, 4, 9, 59), "guncel"), (_an(2027, 1, 4, 10, 1), "eski"), (_an(2027, 2, 6, 9, 0), "kullanilmaz")])
def test_enflasyon_aciklandiysa_eski(kayitli, an, hal):
    d = rv.durum(an)["tufe"]
    assert d["hal"] == hal
    if hal == "eski":
        assert d["not"] == "Aralık 2026 enflasyonu açıklandı, bu sayı Kasım 2026 ayının"


def test_eski_sayiyla_isaret_gelmedi_denmez(kayitli):
    an = _an(2027, 1, 22, 9, 0)
    v = gi.veri_al(an)
    h = gi.hesapla(v["politika"], v["fonlama"], v["tufe"], an.date(), durum=v["durum"])
    assert [x["geldi"] for x in h["isaretler"]] == [None] * 3 and all(x["eski"] for x in h["isaretler"])
    n, uyari = rv.ekran_notu(v["durum"])
    assert uyari and "21.01.2027 faiz kararı" in n and "Aralık 2026 enflasyonu açıklandı" in n
    assert gi.veri_al(_an(2027, 3, 19, 9, 0))["politika"] is None        # iki karar geride: hesapta kullanılmaz


def test_gelen_isaret_eski_veriyle_silinmez():
    f = pd.Series([.36, .30], index=pd.to_datetime(["2026-10-22", "2027-01-21"]))
    t = pd.Series([.30, .3008], index=pd.to_datetime(["2026-10-01", "2026-11-01"]))
    hal = {k: {"hal": "eski", "tarih": None} for k in ("politika", "tufe", "fonlama")}
    h = gi.hesapla(f, f, t, date(2027, 1, 25), durum=hal)
    assert h["isaretler"][0]["geldi"] is True and h["isaretler"][2]["geldi"] is True and h["isaretler"][1]["geldi"] is None


def test_ortak_kullanicilar_son_kayda_duser(kayitli, monkeypatch):
    from src import emtia, fonlar, kuresel

    monkeypatch.setattr(rv, "simdi", lambda: AN)
    assert getiri.son_yillik_tufe() == pytest.approx(.3008) and emtia._enflasyon_12ay() == pytest.approx(.3008)
    a = getiri.aylik_tufe("2015-01-01")
    assert a.index[0] == pd.Timestamp("2015-01-01") and a.iloc[-1] == pytest.approx(.0111)
    assert kuresel._politika() == 36.0 and fonlar.tufe_endeksi().index[0] == pd.Timestamp("2018-01-01")
    assert bs._reel_faiz() == pytest.approx(.0592)
    monkeypatch.setattr(rv, "simdi", lambda: _an(2027, 3, 19, 9, 0))
    assert getiri.son_yillik_tufe() is None and bs.faiz_ve_tufe() is None


def test_dengeleme_eski_kayitla_hedef_yazmaz(kayitli):
    assert bs.dengeleme_verisi(date(2027, 1, 4))["tufe_ay"] is None


def test_duzeltme_icin_yeterli_mi(kayitli):
    assert rv.duzeltme_hazir(AN) and rv.duzeltme_hazir(_an(2027, 1, 5, 9, 0))
    assert not rv.duzeltme_hazir(_an(2027, 2, 8, 9, 0))


def test_guncelle_tutmayan_ya_da_kisalan_veriyi_yazmaz(kayitli, monkeypatch, tmp_path):
    monkeypatch.setenv("EVDS_API_KEY", "x")
    seri = {"TP.PY.P02.1H": [("22-10-2026", "36.0"), ("24-12-2026", "36.0")], "TP.APIFON4": [("23-12-2026", "39.0"), ("24-12-2026", "38.5")]}

    def indir(url, k, tufe=None):
        for kod, v in seri.items():
            if kod in url:
                return {"items": [{"Tarih": t, kod.replace(".", "_"): x} for t, x in v]}
        return tufe(url, k)
    asil = json.loads(rv.ILK.read_text(encoding="utf-8"))["tufe"]["aylar"]
    # kayıttaki sayılar EVDS sahtesinden farklı (Ekim, Kasım elle yazıldı): yenilenmez, sebebi yazılır
    monkeypatch.setattr(evds, "_indir", lambda u, k: indir(u, k, _evds()))
    sat = rv.guncelle(AN)
    d = json.loads(rv.DOSYA.read_text(encoding="utf-8"))
    assert any("TÜFE kaydı yenilenmedi" in s for s in sat) and d["tufe"]["aylar"] == asil
    assert d["politika"]["gozlem"] == "2026-12-24" and d["fonlama"]["seri"][-1] == ["2026-12-24", 38.5]
    monkeypatch.setattr(evds, "_indir", lambda u, k: (_ for _ in ()).throw(OSError()))
    rv._BELLEK.clear()
    assert rv.main() in (0, 1) and json.loads(rv.DOSYA.read_text(encoding="utf-8"))["politika"]["gozlem"] == "2026-12-24"


def test_tarama_duzeltme_yoksa_yapilmaz(monkeypatch):
    from src import tarama

    monkeypatch.setattr(tarama, "evren_taramasi", lambda: pytest.fail("düzeltmesiz tarama"))
    assert tarama.main(["tarama"]) == 1


def test_ileri_kayit_duzeltme_yoksa_yazilmaz_15inden_sonra_da(kayit_ortami, monkeypatch):  # noqa: F811
    from src import tms29

    _borsapy(monkeypatch)
    bs.main()
    monkeypatch.setattr(ik, "veri_al", lambda: pytest.fail("seçim başlamamalı"))
    monkeypatch.setattr(rv, "duzeltme_hazir", lambda *a: False)
    for g in (4, 16):
        monkeypatch.setattr(ik, "date", _gun(2027, 1, g))
        assert ik.main() == 1 and not list(kayit_ortami.glob("kayit_2027*"))
    monkeypatch.setattr(rv, "duzeltme_hazir", lambda *a: True)
    monkeypatch.setattr(tms29, "yukle", lambda *a: False)
    assert ik.main() == 1


def test_kaynak_kapaliyken_kayit_son_resmi_sayiyla_yazilir(kayit_ortami, kayitli, monkeypatch):  # noqa: F811
    from src import tms29
    from src import toplam_getiri as tg

    _borsapy(monkeypatch)
    bs.main()
    _borsapy(monkeypatch, faiz=None, tufe=None)
    monkeypatch.setattr(rv, "simdi", lambda: _an(2027, 1, 4, 11, 0))
    monkeypatch.setattr(rv, "duzeltme_hazir", HAZIR)
    asil, gorulen = tg.uzun_veri_toplam, []

    def uzun(*a):
        import borsapy as bp
        t = bp.Inflation().tufe(start="2024-01-01")
        gorulen.append((len(t), t.index[0]))
        return asil()
    monkeypatch.setattr(tg, "uzun_veri_toplam", uzun)
    monkeypatch.setattr(ik, "m2_sec", lambda *a: ["B"] if tms29.yuklu_mu() else pytest.fail("düzeltme yüklenmeden seçim"))
    assert ik.main() == 0
    k = json.loads((kayit_ortami / "kayit_2027-01-04.json").read_text(encoding="utf-8"))
    assert k["tufe_verisi"] == {"kaynak": rv.KAYIT, "son_ay": "2026-11"} and gorulen == [(35, pd.Timestamp("2024-01-01"))]
    assert "Enflasyon: son kayıt, son ay Kasım 2026." in (
        kayit_ortami.parent.parent / "raporlar" / "ileri_kayit_ozet.txt").read_text(encoding="utf-8")


def test_yerine_gec_hatada_geri_alir(kayitli):
    import borsapy as bp

    asil = bp.Inflation
    with pytest.raises(RuntimeError):
        with rv.yerine_gec():
            assert bp.Inflation is not asil
            raise RuntimeError
    assert bp.Inflation is asil


def test_enflasyon_yoksa_yil_sonu_karari_verilmez():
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


def test_prova_kiyas_satiri():
    s, e = prova.tufe_kiyas_satiri({"ay": 263, "fark": 0.0, "son": ("2026-11", "2026-11")}, 0.02)
    assert "263 ay" in s and not e
    assert prova.tufe_kiyas_satiri({"ay": 263, "fark": 0.3, "son": ("2026-11", "2026-11")}, 0.02)[1]
    assert prova.tufe_kiyas_satiri(None, 0.02)[1] == []


def test_is_akislari_puandan_once_enflasyona_bakar():
    import yaml
    for dosya, is_, adim in (("haftalik.yml", "tarama", "src.tarama"), ("oranlar.yml", None, "src.oranlar"),
                             ("hazir_veri.yml", "hazir", "src.hazir_veri"), ("ileri_kayit.yml", "ileri-kayit", "src.tarama")):
        jobs = yaml.safe_load((rv.KOK / ".github/workflows" / dosya).read_text(encoding="utf-8"))["jobs"]
        run = [str(a.get("run", "")).strip() for a in jobs[is_ or next(iter(jobs))]["steps"]]
        assert run.index("python -m src.resmi_veri") < run.index(f"python -m {adim}"), dosya
