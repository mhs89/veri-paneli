import pandas as pd
import pytest

from src import tarama, temel_skor


def test_goreli_degisim_yuzde_puana_cevrilir():
    # MPARK 09.12.2026: pay %51,8, kaynak "+1,35" (göreli %) -> yaklaşık +0,69 yüzde puan
    assert tarama.yabanci_degisim_puan(0.518, 1.35) == pytest.approx(0.518 - 0.518 / 1.0135)
    assert 0.0068 < tarama.yabanci_degisim_puan(0.518, 1.35) < 0.0070
    # Küçük paylı hisse: düşüş payın tamamını aşamaz (ADEL: pay %0,12, -0,37)
    d = tarama.yabanci_degisim_puan(0.0012, -0.37)
    assert -0.0012 < d < 0


@pytest.mark.parametrize("pay,r", [(None, 1.0), (0.5, None), (float("nan"), 1.0), (0.5, -100), ("x", 1)])
def test_eksik_veride_cevrilmez(pay, r):
    assert tarama.yabanci_degisim_puan(pay, r) is None


def test_evrenle_birlestir_ve_puan():
    satir = pd.Series({"yabanci_payi": 0.518, "yabanci_degisim_1a_puan": 1.35})
    m = tarama._evrenle_birlestir({}, satir)
    assert m["yabanci_payi_degisim_1ay"] == pytest.approx(0.0069, abs=1e-4)
    # +0,69 puan: eski hesapta 5 (yüzde puan sanılıyordu), şimdi 4
    assert temel_skor.grup_puanlari(m)["fon_yabanci_akisi"] == 4
