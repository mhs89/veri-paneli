from datetime import date

import pandas as pd

from src import beklenti_takvimi as bt

ANKET = {"anket": "2026-12",
         "tufe": {"yil_sonu": 29.93, "12_ay": 24.11, "gelecek_yil_sonu": 24.11, "24_ay": 18.58},
         "faiz": {"ilk_toplanti": 36.0, "ikinci_toplanti": 36.0, "ucuncu_toplanti": 34.82, "yil_sonu": 36.0,
                  "12_ay": 29.23, "gelecek_yil_sonu": 29.23, "24_ay": 23.11}}
PPK = [date(2026, 12, 10), date(2027, 1, 21), date(2027, 3, 18), date(2027, 4, 22), date(2027, 6, 10)]
BUGUN = date(2026, 12, 16)
FT = (0.36, (pd.Timestamp("2026-11-01"), 0.3008))


def test_toplanti_beklentileri_gecmisi_atlar():
    t = bt.toplanti_beklentileri(ANKET, PPK, BUGUN)
    assert [(d["tarih"], d["beklenti"]) for d in t] == [(date(2027, 1, 21), 36.0), (date(2027, 3, 18), 34.82)]


def test_beklenen_yol_tanim_ve_ara_deger():
    yol = bt.beklenen_yol(ANKET, FT[0], FT[1], PPK, BUGUN)
    assert [n["tarih"] for n in yol] == [date(2027, 1, 1), date(2027, 7, 1), date(2028, 1, 1), date(2028, 7, 1)]
    assert abs(yol[0]["reel"] - (0.36 - 0.2993)) < 1e-9          # Ocak: Aralık TÜFE beklentisi
    assert abs(yol[1]["tufe"] - (0.2993 + 0.2411) / 2) < 2e-3     # Haziran: yıl sonu ile 12 ay arası
    assert yol[2]["reel"] > 0.05 > yol[3]["reel"]
    g = bt.esik_gecisi(yol, FT[0] - FT[1][1])
    assert g["tarih"] == date(2028, 7, 1) and (g["eski"], g["yeni"]) == ("yuksek", "normal")


def test_ufuk_disi_tahmin_yok():
    a = {"anket": "2026-12", "tufe": {"yil_sonu": 29.93, "12_ay": 24.11}, "faiz": {"yil_sonu": 36.0, "12_ay": 29.23}}
    yol = bt.beklenen_yol(a, FT[0], FT[1], PPK, BUGUN)
    assert [n["tarih"] for n in yol] == [date(2027, 1, 1), date(2027, 7, 1)]


def test_anket_evds_son_satir():
    df = pd.DataFrame({k: [1.0, v] for k, v in [("tufe_12a", 24.11), ("faiz_12a", 29.23)]},
                      index=pd.to_datetime(["2026-11-01", "2026-12-01"]))
    a = bt.anket_evds(df)
    assert a["anket"] == "2026-12" and a["tufe"]["12_ay"] == 24.11 and a["faiz"]["12_ay"] == 29.23
    assert a["faiz"]["ilk_toplanti"] is None
    assert bt.anket_evds(None) is None


def test_metin_ve_ppk_dosyasi():
    ppk = bt.ppk_takvimi()
    assert ppk["kararlar"] == sorted(ppk["kararlar"]) and date(2027, 1, 21) in ppk["kararlar"]
    m = "\n".join(bt.metin(ANKET, FT, ppk, BUGUN))
    assert "21.01.2027 (anket beklentisi %36,00)" in m
    assert "Temmuz 2028" in m and "%5,9" in m and "henüz açıklamadı" in m
    assert "okunamadı" in "\n".join(bt.metin(None, FT, ppk, BUGUN))
