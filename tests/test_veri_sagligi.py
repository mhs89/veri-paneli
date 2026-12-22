import json
from datetime import date, datetime

from src import veri_sagligi as vs


def _yaz(kok, yol, metin):
    p = kok / yol
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(metin, encoding="utf-8")


def test_tarih_icerikten_okunur(tmp_path):
    _yaz(tmp_path, "raporlar/makro_son.md", "# Günlük makro kontrol – 2026-12-21\n")
    _yaz(tmp_path, "data/oranlar.csv", "kod,tarih\nA,2026-12-20\nB,2026-12-21\n")
    _yaz(tmp_path, "data/faiz_evds.csv", ",politika\n2026-12-11,36\n2026-12-18,36\n")
    _yaz(tmp_path, "raporlar/fonlar.json", json.dumps({"tarih": "2026-12-01"}))
    _yaz(tmp_path, "raporlar/piyasa_degerleme.json", json.dumps({"tarih": "2026-12-21 18:40"}))
    _yaz(tmp_path, "data/takip/liste_2026-12-14.csv", "kod\nA\n")
    _yaz(tmp_path, "data/takip/liste_2026-12-21.csv", "kod\nA\n")
    d = {x["ad"]: x for x in vs.durum(date(2026, 12, 22), tmp_path, ek=[("Paket", datetime(2026, 12, 22, 1), 4, "")])}
    assert d["Paket"]["gun"] == 0 and d["Makro ve risk kontrolü"]["tarih"] == date(2026, 12, 21)
    assert d["Mali oranlar"]["tarih"] == date(2026, 12, 21) and d["Faiz (EVDS)"]["tarih"] == date(2026, 12, 18)
    assert d["Haftalık tarama (takip listesi)"]["tarih"] == date(2026, 12, 21) and d["Piyasa değerlemesi"]["durum"] == "güncel"
    assert d["Fonlar"]["durum"] == "gecikti" and d["İleri kayıt"]["durum"] == "okunamadı"
    s = vs.satir(list(d.values()))
    assert s.startswith("⚠️") and "Fonlar (01.12.2026)" in s


def test_satir_hepsi_guncel():
    d = [{"ad": "A", "tarih": date(2026, 12, 21), "gun": 1, "durum": "güncel"}, {"ad": "B", "tarih": date(2026, 12, 18), "gun": 4, "durum": "güncel"}]
    assert vs.satir(d) == "✅ 2 veri kaynağının hepsi güncel (en eskisi B, 18.12.2026)"
