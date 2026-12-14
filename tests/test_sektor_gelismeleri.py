from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from src import sektor_gelismeleri as sg


def _rss(ogeler):
    govde = "".join(
        f"<item><title>{b}</title><link>{l}</link><pubDate>{format_datetime(t)}</pubDate>"
        f"<source url='https://k'>{k}</source></item>" for b, l, t, k in ogeler)
    return f"<?xml version='1.0'?><rss><channel>{govde}</channel></rss>"


def test_rss_ayristir_kaynak_ekini_atar():
    t = datetime(2026, 12, 7, 9, 30, tzinfo=timezone.utc)
    k = sg.rss_ayristir(_rss([("Bankalarda kredi büyümesi hızlandı - Örnek Haber", "https://n/1", t, "Örnek Haber")]))
    assert k == [{"baslik": "Bankalarda kredi büyümesi hızlandı", "link": "https://n/1", "kaynak": "Örnek Haber",
                  "tarih": t}]


def test_bozuk_rss_bos_doner():
    assert sg.rss_ayristir("<rss><channel><item>") == []


def test_haberler_eski_ve_tekrarlari_atar(monkeypatch):
    simdi = datetime.now(timezone.utc)
    monkeypatch.setattr(sg, "_getir", lambda sorgu, gun: [
        {"baslik": "Yeni", "link": "https://n/1", "kaynak": "A", "tarih": simdi - timedelta(hours=2)},
        {"baslik": "yeni", "link": "https://n/2", "kaynak": "B", "tarih": simdi - timedelta(hours=3)},
        {"baslik": "Eski", "link": "https://n/3", "kaynak": "C", "tarih": simdi - timedelta(days=30)},
    ])
    h = sg.haberler("Banka", gun=7)
    assert [x["baslik"] for x in h] == ["Yeni"] and h[0]["tur"] == "haber"


def test_duzenleyici_sektore_gore(monkeypatch):
    sorgular = []
    monkeypatch.setattr(sg, "_getir", lambda sorgu, gun: sorgular.append(sorgu) or [])
    sg.duzenleyici("Banka")
    assert any("BDDK" in s for s in sorgular) and any("Merkez Bankası" in s for s in sorgular)
    sorgular.clear()
    sg.duzenleyici("Tekstil")
    assert len(sorgular) == 1 and "Merkez Bankası" in sorgular[0]


def test_her_sektorun_aramasi_var():
    from src.evren import SEKTOR_ENDEKSLERI
    assert set(SEKTOR_ENDEKSLERI.values()) <= set(sg.SEKTOR_ARAMA)


def test_hisse_haberi_basliginda_sirket_gecmeli():
    from src import sektor_gelismeleri as sg

    assert sg.baslikta_geciyor("Turkcell (TCELL) yüzde 400 oranında temettü dağıtacak", "TCELL", "Turkcell")
    assert sg.baslikta_geciyor("Turkcell'in yatırımcılarına temettü", "TCELL", "Turkcell")
    assert sg.baslikta_geciyor("BIST 30'da satışlar: TTKOM ve TCELL sert geriledi", "TCELL", "Turkcell")
    assert not sg.baslikta_geciyor("BofA temettü hissesinde alımları artırdı", "TCELL", "Turkcell")


def test_uzun_donemde_after_kisa_donemde_when():
    import urllib.parse
    from src import sektor_gelismeleri as sg
    assert "when%3A14d" in sg._url("TUPRS", 14)
    uzun = urllib.parse.unquote(sg._url("TUPRS", 366))
    assert "after:" in uzun and "when:" not in uzun


def test_dogrudan_rss_kelimeyle_suzulur_ve_kategoriye_eklenir(monkeypatch):
    from datetime import datetime, timezone
    from src import sektor_gelismeleri as sg
    simdi = datetime.now(timezone.utc)
    akis = [{"baslik": "Brent petrol 90 doların altında", "link": "https://a/1", "kaynak": "–", "tarih": simdi},
            {"baslik": "Dijital avro sınırı", "link": "https://a/2", "kaynak": "–", "tarih": simdi}]
    secilen = sg.dogrudan(("petrol",), gun=2, okuyucu=lambda url: akis)
    assert [k["baslik"] for k in secilen] == ["Brent petrol 90 doların altında"]
    assert secilen[0]["kaynak"] in sg.DOGRUDAN_RSS
    monkeypatch.setattr(sg, "_getir", lambda sorgu, gun: [{"baslik": "OPEC üretimi", "link": "https://g/1",
                                                           "kaynak": "Örnek", "tarih": simdi}])
    monkeypatch.setattr(sg, "_oku", lambda url: akis)
    basliklar = {k["baslik"] for k in sg.kategori("Emtia")}
    assert basliklar == {"OPEC üretimi", "Brent petrol 90 doların altında"}
    assert sg.faktor_haberleri(["brent", "yok"], gun=30)[0]["tur"] == "baglam"
    assert sg.faktor_haberleri(["yok"]) == []


def test_hisse_haberleri_ek_rss_ve_araci_sorgusu(monkeypatch):
    from datetime import datetime, timezone
    from src import sektor_gelismeleri as sg
    simdi = datetime.now(timezone.utc)
    sorgular = []
    monkeypatch.setattr(sg, "_getir", lambda sorgu, gun: sorgular.append(sorgu) or [
        {"baslik": "THYAO'da BofA alımı", "link": "https://g/1", "kaynak": "G", "tarih": simdi}])
    sg._RSS_ONBELLEK.clear()
    monkeypatch.setattr(sg, "_oku", lambda url: [
        {"baslik": "THYAO en çok alan kurumlar", "link": url, "kaynak": "–", "tarih": simdi},
        {"baslik": "Altın rekor kırdı", "link": url, "kaynak": "–", "tarih": simdi}])
    sonuc = sg.hisse("THYAO", "Türk Hava Yolları", gun=7)
    assert any("BofA" in q for q in sorgular)
    basliklar = [k["baslik"] for k in sonuc]
    assert "Altın rekor kırdı" not in basliklar
    assert "THYAO en çok alan kurumlar" in basliklar and len(basliklar) == 2   # üç akışta aynı başlık bir kez
    assert {k["kaynak"] for k in sonuc} >= {"G"}
    sg._RSS_ONBELLEK.clear()
