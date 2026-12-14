import pandas as pd
import yaml

from src import bist_baglam as bb


def test_yabanci_payi_agirlikli_ve_aylik_degisim():
    ev = pd.DataFrame({"yabanci_payi": [0.5] * 60 + [0.2] * 40, "piyasa_degeri_mn_tl": [100.0] * 100,
                       "yabanci_degisim_1a_puan": [0.0] * 100, "bist100": [True] * 100})
    y = bb.yabanci_payi(ev)
    assert abs(y["simdi"] - 0.38) < 1e-9 and abs(y["degisim_puan"]) < 1e-9
    assert "%38,0" in bb.yabanci_payi_metni(y)
    assert bb.yabanci_payi(None) is None


def test_bist100_faktor_ayari():
    d = yaml.safe_load(open("config/faktorler.yaml", encoding="utf-8"))
    t = d["emtia"]["BIST 100"]
    assert t["hedef"] == "xu100" and all(f in d["seriler"] for f in t["faktorler"])
    assert "ertesi sabah" in t["not"]
