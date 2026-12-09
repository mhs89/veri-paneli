import pandas as pd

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
    assert kap_akisi.kategori("Finansal Rapor") == "Finansal rapor"
    assert kap_akisi.kategori("Özel Durum Açıklaması (Genel)") == "Diğer"
    assert set(kap_akisi.KATEGORILER) >= {kap_akisi.kategori(x) for x in ["a", "Finansal Rapor"]}


def test_ayristir_kacisli_ve_duz():
    kacisli = ('{\\"stockCodes\\":\\"THYAO\\",\\"kapTitle\\":\\"TÜRK HAVA YOLLARI A.O.\\",'
               '\\"publishDate\\":\\"07.12.2026 18:30:00\\",\\"disclosureIndex\\":1600001,'
               '\\"title\\":\\"Yeni İş İlişkisi\\",\\"summary\\":\\"Uçak siparişi\\"}')
    duz = ('{"stockCodes":"ASELS","kapTitle":"ASELSAN","publishDate":"07.12.2026 10:00:00",'
           '"disclosureIndex":1600002,"title":"Finansal Rapor","summary":""}')
    for metin, kod, baslik in [(kacisli, "THYAO", "Yeni İş İlişkisi"), (duz, "ASELS", "Finansal Rapor")]:
        k = kap_akisi.ayristir(metin)
        assert len(k) == 1 and k[0]["kod"] == kod and k[0]["baslik"] == baslik
        assert k[0]["url"].endswith("160000" + ("1" if kod == "THYAO" else "2"))
    k = kap_akisi.ayristir(kacisli)[0]
    assert k["sirket"].startswith("TÜRK") and k["ozet"] == "Uçak siparişi"


def test_son_hisse_yedegi(monkeypatch):
    from datetime import datetime
    simdi = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    monkeypatch.setattr(kap_akisi, "_hisse", lambda kod: [{"kod": kod, "sirket": "", "tarih_saat": simdi,
                                                          "baslik": "Finansal Rapor", "ozet": "", "url": "u"}])
    s = kap_akisi.son(3, kodlar=["THYAO"])
    assert s[0]["kod"] == "THYAO" and s[0]["kategori"] == "Finansal rapor" and "_t" not in s[0]


def test_ayristir_iki_kayit_karismaz():
    m = ('[{"stockCodes":"AAA","kapTitle":"A","publishDate":"07.12.2026 10:00:00","disclosureIndex":1,"title":"T1"},'
         '{"stockCodes":"BBB","kapTitle":"B","publishDate":"07.12.2026 11:00:00","disclosureIndex":2,"title":"T2"}]')
    k = kap_akisi.ayristir(m)
    assert [x["kod"] for x in k] == ["AAA", "BBB"]
