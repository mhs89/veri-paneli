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
