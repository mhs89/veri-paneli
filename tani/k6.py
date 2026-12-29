"""Test dalı: BOYP 2018 bedellisi çevresinde günlük fiyat (İş Yatırım ham/düzeltilmiş, bülten)."""
from pathlib import Path
from datetime import date
import pandas as pd
from src import evren_gecmisi as eg
P = pd.concat([pd.read_parquet(f) for f in sorted(Path("cikti").rglob("isy_*.parquet"))]).drop_duplicates(["kod", "gun"])
f = P[P.kod == "BOYP"].set_index("gun").sort_index().loc["2018-10-15":"2018-12-28"]
print(f[["ham", "duz", "sermaye"]].assign(kat=f.duz / f.ham).round(4).to_string())
for g in ("2018-12-04", "2018-12-05"):
    for _ in range(4):
        try: x = eg.bulten_indir(date.fromisoformat(g)); print(g, x[x.kod.str.startswith("BOYP")].to_string()); break
        except Exception as e: print(type(e).__name__)
