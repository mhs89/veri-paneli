import pandas as pd

from src import secim_farki as s


def test_ozet_yan_yana():
    e = pd.DataFrame({"skor": [3.55, 3.6, 3.0], "p_degerleme": [5, 4, 3], "p_kalite": [4, None, 3],
                      "fk": [2.3, 8, 10], "net_kar_buyume_reel": [-0.48, 0.1, 0.0]}, index=["ALBRK", "THYAO", "EREGL"])
    y = e.copy()
    y.loc["ALBRK", ["skor", "fk"]] = [3.30, 1.8]
    sat = s.ozet(e, y, ["THYAO", "ALBRK"], ["THYAO"], ["THYAO", "ALBRK"], ["THYAO"], ["ALBRK"])
    metin = "\n".join(sat)
    assert "ALBRK -0.25" in metin and "çıkan: ALBRK" in metin
    assert "ALBRK: 3.55" in metin and "-> 3.30" in metin and "kâr büyümesi -48%" in metin
    assert metin.endswith("Yatırım tavsiyesi değildir.")


def test_bos_bilesen_notr():
    e = pd.DataFrame({"skor": [3.6], "p_kalite": [None], "p_degerleme": [4]}, index=["THYAO"])
    assert "boş=kal nötr 3" in s.banka_satiri("THYAO", e, e)
