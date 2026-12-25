from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from src import kap_akisi, piyasa


def test_piyasa_satir():
    idx = pd.to_datetime(["2026-12-04", "2026-12-07"])
    r = piyasa.satir("BIST 100", "Borsa", pd.Series([100.0, 98.0], idx))
    assert r["degisim_gun"] == -0.02 or abs(r["degisim_gun"] + 0.02) < 1e-12
    assert r["grup"] == "Borsa" and r["deger"] == 98.0
    assert piyasa.satir("X", "Borsa", pd.Series([], dtype=float)) is None


def test_kategori():
    assert kap_akisi.kategori("Yeni İş İlişkisi") == "Yeni iş ilişkisi"
    assert kap_akisi.kategori("Pay Bazında Tedbir Uygulaması (VBTS)") == "Tedbir / VBTS"
    assert kap_akisi.kategori("Kar Payı Dağıtım İşlemlerine İlişkin Bildirim") == "Temettü / sermaye"
    assert kap_akisi.kategori("Payların Geri Alınmasına İlişkin Bildirim") == "Pay alım satım"
    assert kap_akisi.kategori("Pay Bazında Devre Kesici Bildirimi") == "Devre kesici"
    assert kap_akisi.kategori("Finansal Rapor") == "Finansal rapor"
    assert kap_akisi.kategori("Özel Durum Açıklaması (Genel)") == "Diğer"
    assert set(kap_akisi.KATEGORILER) >= {kap_akisi.kategori(x) for x in ["a", "Finansal Rapor"]}


def _b(no, zaman, kodlar="", konu="Finansal Rapor", ilgili=None):
    return {"disclosureIndex": no, "publishDate": zaman.strftime("%d.%m.%Y %H:%M:%S"), "stockCodes": kodlar, "relatedStocks": ilgili,
            "kapTitle": "ŞİRKET", "subject": konu, "summary": None}


@pytest.fixture
def simdi(monkeypatch):
    monkeypatch.setattr(kap_akisi, "_HATA", {"an": 0.0})
    monkeypatch.setattr(kap_akisi.time, "sleep", lambda s: None)
    return datetime.now(kap_akisi.TR).replace(tzinfo=None) - timedelta(minutes=5)


def test_son_kendi_ve_ilgili_bildirimler(monkeypatch, simdi):
    ham = [_b(1, simdi, "ISATR, ISBTR, ISCTR"), _b(2, simdi - timedelta(hours=1), "", "Pay Bazında Devre Kesici Bildirimi", "THYAO"),
           _b(3, simdi, "TMKS", ilgili="GARAN, THYAO"), _b(4, simdi, "JCRAV"), _b(5, simdi, ""), _b(6, simdi - timedelta(days=4), "THYAO"),
           _b(1, simdi, "ISATR, ISBTR, ISCTR")]   # aynı bildirim iki parçada
    monkeypatch.setattr(kap_akisi, "_sor", lambda a, b: ham)
    s = kap_akisi.son(3, paylar={"ISATR", "ISBTR", "ISCTR", "THYAO", "GARAN"}, oncelik={"ISCTR"})
    assert [(x["kod"], x["kategori"]) for x in s] == [("ISCTR", "Finansal rapor"), ("GARAN +1", "Finansal rapor"), ("THYAO", "Devre kesici")]
    assert s[0]["kodlar"] == ["ISATR", "ISBTR", "ISCTR"] and s[0]["url"].endswith("/Bildirim/1") and "_t" not in s[0]
    assert len(kap_akisi.son(3)) == 4   # hisse listesi yoksa kodu olan her bildirim


def test_son_kap_kapaliysa_eksik_liste_yerine_hata(monkeypatch, simdi):
    n = []

    def kapali(a, b):
        n.append(1)
        raise ConnectionError("kapalı")
    monkeypatch.setattr(kap_akisi, "_sor", kapali)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="yanıt vermiyor"):
            kap_akisi.son(3)
    assert len(n) == 1   # bir dakika içinde yeniden beklenmez


def test_sorgu_sinira_dayaninca_bolunur(monkeypatch, simdi):
    import httpx
    monkeypatch.setattr(kap_akisi, "SINIR", 4)
    tum = [(g, sinif) for g in ("2026-12-01", "2026-12-02") for sinif in ("ODA", "ODA", "FR", "DUY")] + [("2026-12-02", "DG")]

    class Yanit:
        def __init__(self, j):
            self.j = j

        def raise_for_status(self):
            pass

        def json(self):
            return self.j

    def post(url, json, **k):
        u = [x for x in tum if json["fromDate"] <= x[0] <= json["toDate"] and json["disclosureClass"] in ("", x[1])]
        return Yanit(u[:4])
    monkeypatch.setattr(httpx, "post", post)
    assert sorted(kap_akisi._sor(date(2026, 12, 1), date(2026, 12, 2))) == sorted(tum)
    tum += [("2026-12-02", "FR")] * 4
    with pytest.raises(ValueError, match="sınırını aşıyor"):
        kap_akisi._sor(date(2026, 12, 1), date(2026, 12, 2))
