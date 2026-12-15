import numpy as np
import pandas as pd

from src import geri_alim_testi as ga


def test_geri_alim_mi():
    assert ga.geri_alim_mi("Payların Geri Alınmasına İlişkin Bildirim", None)
    assert ga.geri_alim_mi("Özel Durum Açıklaması (Genel)", "Hisse Geri Alımı")
    assert not ga.geri_alim_mi("Özel Durum Açıklaması (Genel)", "Borçlanma aracı geri alımı")
    assert not ga.geri_alim_mi("Finansal Rapor", "Yıllık rapor")


def test_ayikla_cok_kod():
    x = [{"subject": "Pay Alım Satım Bildirimi", "summary": "Hisse Geri Alımı", "stockCodes": "AAA, BBB",
          "publishDate": "22.07.2016 19:49:29", "disclosureIndex": 1}]
    assert [r["kod"] for r in ga.kayitlari_ayikla(x)] == ["AAA", "BBB"]


def test_olaylar_180_gun():
    df = pd.DataFrame({"kod": ["A", "A", "A"], "no": [1, 2, 3],
                       "tarih": ["01.01.2016 10:00:00", "10.02.2016 10:00:00", "01.12.2016 10:00:00"]})
    o = ga.olaylar(df)
    assert list(o["no"]) == [1, 3]


def test_giris_ve_ileri_getiri():
    idx = pd.date_range("2016-01-01", periods=10, freq="W-FRI")
    assert ga.giris_indeksi(idx, idx[2]) == 3            # aynı gün kapanışı kullanılmaz
    assert ga.giris_indeksi(idx, idx[2] - pd.Timedelta(days=1)) == 2
    R = pd.DataFrame({"A": [0.1] * 10}, index=idx)
    F = ga.ileri_getiri(R, 2)
    assert abs(F["A"].iloc[0] - (1.1 ** 2 - 1)) < 1e-9 and np.isnan(F["A"].iloc[-1])
