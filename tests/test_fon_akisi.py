from datetime import date

import pandas as pd

from src import fon_akisi as fa


def test_net_akis_fiyat_etkisini_ayiklar():
    t = pd.bdate_range("2026-01-05", periods=10)
    # Fiyat %10 artıyor, büyüklük de %10 artıyor -> akış 0; sonra 50 TL giriş
    d = pd.DataFrame({"tarih": t, "kod": "A", "fiyat": [1.0] * 4 + [1.1] * 6,
                      "buyukluk": [1000.0] * 4 + [1100.0] * 3 + [1150.0] * 3})
    h = fa.net_akis(d)
    assert abs(h.sum() - 50) < 1e-6


def test_kaydet_gunluk_ekler_hafta_sonu_atlar(tmp_path):
    yol = tmp_path / "f.csv"
    boy = {"A": 1000.0}

    def bilgi(kod):
        return {"price": 1.0, "fund_size": boy[kod]}
    fa.kaydet(["A"], yol, bilgi=bilgi, bugun=date(2026, 12, 7))      # pazartesi
    boy["A"] = 1100.0
    fa.kaydet(["A"], yol, bilgi=bilgi, bugun=date(2026, 12, 8))
    fa.kaydet(["A"], yol, bilgi=bilgi, bugun=date(2026, 12, 8))      # aynı gün tekrar: üzerine yazar
    fa.kaydet(["A"], yol, bilgi=bilgi, bugun=date(2026, 12, 12))     # cumartesi: eklemez
    d = pd.read_csv(yol)
    assert len(d) == 2
    assert abs(fa.haftalik(yol=yol).sum() - 100) < 1e-6
    assert fa.kayit_baslangici(yol) == pd.Timestamp("2026-12-07")
    assert fa.hisse_fonlari(2, yol) == ["A"]   # kayıttaki fonlar izlenmeye devam eder


def test_bos_kayit(tmp_path):
    assert fa.haftalik(yol=tmp_path / "yok.csv").empty
    assert fa.kayit_baslangici(tmp_path / "yok.csv") is None


def test_hisse_fonlari_dataframe_listesi(monkeypatch, tmp_path):
    import borsapy as bp
    monkeypatch.setattr(bp, "screen_funds", lambda **k: pd.DataFrame(
        [{"fund_code": "H1", "name": "X Portföy Hisse Senedi Fonu", "fund_type": ""},
         {"fund_code": "P1", "name": "Para Piyasası Fonu", "fund_type": ""}]))
    assert fa.hisse_fonlari(5, tmp_path / "yok.csv", bilgi=lambda k: {"fund_size": 10.0}) == ["H1"]
