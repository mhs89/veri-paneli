"""Canlıdaki kod (main) açık kaynak verisiyle bu hisselere kaç puan veriyor, TAVHL ilk 40 adayda mı? Gizli depo okunmaz; çıktı şifreli."""
import os, sys
sys.path.insert(0, os.getcwd())
import pandas as pd
from src import tarama, temel_skor
KOD = "TAVHL PGSUS THYAO ISDMR ENKAI BMSTL TRALT SDTTR EREGL".split()
asil, aday = tarama.puanla, []
def az(kodlar, evren_df=None, **k):   # aday seçimi aynen; ayrıntılı puan yalnız bu hisselere (dakikalar yerine saniyeler)
    aday.extend(kodlar)
    return asil(KOD, evren_df, **k)
tarama.puanla = az
df, likit = tarama.evren_taramasi(temel_skor.kurallari_oku())
o = pd.read_csv("data/oranlar.csv", index_col="kod")
df["aday"] = df["kod"].isin(aday)
open(sys.argv[1], "w").write(df[["kod", "skor", "aday"]].to_string() + f"\naday {len(aday)}\n" + " ".join(aday) + "\n" + o.to_csv())
