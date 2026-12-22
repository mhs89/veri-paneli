import json
from datetime import datetime

import pytest

from src import bildirim as b
from src import portfoy_kayit as pk

SEANS = datetime(2026, 12, 22, 11, 0, tzinfo=b.TR)
AKSAM = datetime(2026, 12, 22, 18, 45, tzinfo=b.TR)
G = SEANS.date()


def _f(deg, gun=G):
    return {"fiyat": 1234.5, "degisim": deg, "islem_tl": 1e6, "gun": gun}


def _k(no, baslik="Özel Durum Açıklaması", tarih="22.12.2026"):
    return {"tarih": tarih, "saat": "10:15", "baslik": baslik, "url": f"https://www.kap.org.tr/tr/Bildirim/{no}"}


def _ayar(*kod, esik=5.0, acik=True):
    return {"acik": acik, "esik": esik, "hisseler": list(kod), "kod": None}


def _tur(simdi, ayar, durum, fiyat=None, kap=None, liste=None, bozuk=False):
    giden = []

    def gonder(m, s=False):
        if bozuk:
            raise RuntimeError("x")
        giden.append(m)
    say = b.tur(simdi, ayar, durum, gonder, lambda: fiyat or {}, lambda ks: {k: (kap or {}).get(k) for k in ks}, lambda: liste or {})
    return giden, say


def test_sert_hareket_gunde_bir_kez_ve_her_yon():
    d = {}
    g, _ = _tur(SEANS, _ayar("AAA", "BBB", "ESK"), d, {"AAA": _f(0.0512), "BBB": _f(0.049), "ESK": _f(0.09, datetime(2026, 12, 21).date())})
    assert len(g) == 1 and "AAA bugün %+5,1 yükseldi" in g[0] and "1.234,50 TL" in g[0] and "sinyali değildir" in g[0]
    assert _tur(SEANS, _ayar("AAA"), d, {"AAA": _f(0.08)})[0] == []
    assert len(_tur(SEANS, _ayar("AAA"), d, {"AAA": _f(-0.06)})[0]) == 1
    ertesi = SEANS.replace(day=23)
    assert len(_tur(ertesi, _ayar("AAA"), d, {"AAA": _f(0.06, ertesi.date())})[0]) == 1
    assert list(d["fiyat"]) == ["2026-12-23"]


def test_kap_ilk_gorulen_gonderilmez_yenisi_gider():
    d = {}
    assert _tur(SEANS, _ayar("AAA"), d, kap={"AAA": [_k(2), _k(1)]})[0] == []
    g, say = _tur(SEANS, _ayar("AAA"), d, kap={"AAA": [_k(4, "Yeni İş İlişkisi"), _k(3), _k(2), _k(1)]})
    assert len(g) == 1 and say["kap"] == 2 and "2 yeni KAP bildirimi" in g[0] and "Bildirim/4" in g[0] and "Bildirim/1\n" not in g[0]
    assert _tur(SEANS, _ayar("AAA"), d, kap={"AAA": [_k(4), _k(3)]})[0] == []


def test_kap_alinamazsa_eski_bildirimler_yeni_sayilmaz():
    d = {}
    _tur(SEANS, _ayar("AAA"), d, kap={"AAA": None})
    assert "AAA" not in d["kap"]
    assert _tur(SEANS, _ayar("AAA"), d, kap={"AAA": [_k(1)]})[0] == []
    # son 7 günde bildirimi olmayan hisse de izlenmeye başlar: sonraki ilk bildirim gider
    _tur(SEANS, _ayar("BBB"), d, kap={"BBB": []})
    assert len(_tur(SEANS, _ayar("BBB"), d, kap={"BBB": [_k(9)]})[0]) == 1
    assert "AAA" not in d["kap"]     # listeden çıkan unutulur


def test_mesaj_gitmezse_kayda_islenmez():
    d = {"kap": {"AAA": []}}
    _, say = _tur(SEANS, _ayar("AAA"), d, {"AAA": _f(0.07)}, {"AAA": [_k(1)]}, bozuk=True)
    assert say["mesaj_hatasi"] == 2 and not d.get("fiyat") and d["kap"]["AAA"] == []
    assert len(_tur(SEANS, _ayar("AAA"), d, {"AAA": _f(0.07)}, {"AAA": [_k(1)]})[0]) == 2


def test_gece_ve_kapaliyken_mesaj_yok():
    d = {}
    for simdi, ayar in ((SEANS.replace(hour=23, minute=30), _ayar("AAA")), (SEANS.replace(hour=7), _ayar("AAA")), (SEANS, _ayar("AAA", acik=False))):
        assert _tur(simdi, ayar, d, {"AAA": _f(0.09)}, {"AAA": [_k(1)]})[0] == [] and d == {}


def test_aksam_ozeti_tek_mesaj_secilenler_haric():
    d = {"kap": {"AAA": []}}
    listeler = {"Takip listesi": ["AAA", "BBB", "CCC"], "Sepet": ["BBB", "DDD"]}
    fiyat = {"AAA": _f(0.01), "BBB": _f(0.061), "CCC": _f(0.01), "DDD": _f(-0.02)}
    kap = {"AAA": [], "BBB": [], "CCC": [_k(5, "Pay Geri Alım")], "DDD": [_k(6, tarih="21.12.2026")]}
    g, say = _tur(AKSAM, _ayar("AAA"), d, fiyat, kap, listeler)
    assert say["ozet"] == 1 and len(g) == 1
    assert "BBB (Takip listesi, Sepet): %+6,1" in g[0] and "1 KAP: Pay Geri Alım" in g[0]
    assert "AAA" not in g[0] and "DDD" not in g[0] and "3 hisse" in g[0]
    assert _tur(AKSAM, _ayar("AAA"), d, fiyat, kap, listeler)[0] == []
    # tatil: bugün işlem yoksa özet yok
    d2 = {}
    assert _tur(AKSAM, _ayar(), d2, {"BBB": _f(0.06, datetime(2026, 12, 21).date())}, {}, listeler)[0] == []
    assert d2["aksam"] == "2026-12-22"


def test_ozet_uzunlugu_telegram_sinirinda():
    m = b.ozet_mesaji(G, [f"• K{i:03d} (Takip listesi): %+6,1 · 1 KAP: " + "x" * 60 for i in range(200)], 200, 5.0)
    assert len(m) <= 4096 and "hisse daha" in m and m.endswith(b.NOT)


def test_eslesme_kodu_yalniz_ozel_sohbette():
    kod = pk.bildirim_kodu()
    assert len(kod) == 8 and kod != pk.bildirim_kodu()
    g = [{"message": {"text": kod, "chat": {"id": 1, "type": "group"}}}, {"message": {"text": "merhaba", "chat": {"id": 2, "type": "private"}}}]
    assert b.kod_bul(g, kod) is None and b.kod_bul(g, "") is None
    assert b.kod_bul(g + [{"message": {"text": f"/start {kod.lower()}", "chat": {"id": 3, "type": "private"}}}], kod) == 3


def test_ayar_yazilip_okunur_ve_dogrulanir():
    a = pk.bildirim_ayristir(None)
    assert a == {"acik": True, "esik": 5.0, "hisseler": [], "kod": None}
    a = pk.bildirim_ayristir(pk.bildirim_metni({**a, "hisseler": ["thyao", "THYAO", "ASELS"], "esik": 7, "acik": False, "kod": "ABCD2345"}))
    assert a == {"acik": False, "esik": 7.0, "hisseler": ["THYAO", "ASELS"], "kod": "ABCD2345"}
    for kotu in ({"esik": 50}, {"hisseler": ["../x"]}, {"hisseler": [f"AA{i:02d}" for i in range(60)]}):
        with pytest.raises(ValueError):
            pk.bildirim_dogrula(kotu)


def test_acik_kayda_kisisel_bilgi_dusmez(monkeypatch, capfd):
    """Repo açık: hisse kodu, sohbet kimliği, anahtar ve hata metni iş kaydına yazılmaz."""
    class Sahte:
        def __init__(self, token):
            self.yazilan = {}

        def ayar(self):
            print("GIZLIKOD modül uyarısı")
            return _ayar("GIZLIKOD")

        def json_oku(self, yol):
            return ({"sohbet": 987654321} if yol == b.SOHBET_YOL else {}), None

        def json_yaz(self, *a):
            raise RuntimeError("GIZLIKOD 987654321 ANAHTAR")
    monkeypatch.setattr(b, "Dosyalar", Sahte)
    monkeypatch.setattr(b, "Telegram", lambda anahtar: type("T", (), {"gonder": lambda *a, **k: None})())
    monkeypatch.setattr(b, "tur", lambda s, a, durum, g: durum.update(x=1) or {"fiyat": 0, "kap": 0, "ozet": 0, "veri_hatasi": 0, "mesaj_hatasi": 0})
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "ANAHTAR")
    monkeypatch.setenv("KISISEL_TOKEN", "t")
    assert b.main([]) == 1
    cikti = "".join(capfd.readouterr())
    assert "bildirim işi durdu: RuntimeError" in cikti
    assert not any(x in cikti for x in ("GIZLIKOD", "987654321", "ANAHTAR"))


def test_kurulmadiysa_sessizce_cikar(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert b.main([]) == 0 and b.main(["--bagla"]) == 1


def test_baglama_sohbeti_gizli_dosyaya_yazar():
    yazilan, giden = {}, []

    class D:
        def ayar(self):
            return {**_ayar(), "kod": "ABCD2345"}

        def json_oku(self, yol):
            return {}, "s"

        def json_yaz(self, yol, veri, sha):
            yazilan[yol] = json.dumps(veri)

    class T:
        def guncellemeler(self):
            return [{"message": {"text": "ABCD2345", "chat": {"id": 7, "type": "private"}}}]

        def gonder(self, sohbet, metin, sessiz=False):
            giden.append((sohbet, metin))
    assert b.bagla(D(), T()) == 0
    assert json.loads(yazilan[b.SOHBET_YOL])["sohbet"] == 7 and giden[0][0] == 7
