"""Hangi dosya var, hangi sütun ve tarih: değer yazmaz."""
import subprocess
from pathlib import Path
import pandas as pd

D = Path("data")
for p in sorted(D.iterdir()):
    print(p.name + ("/ %d" % len(list(p.iterdir())) if p.is_dir() else " %dk" % (p.stat().st_size // 1024)), end="; ")
print()
g = pd.read_csv(D / "skor_gecmisi.csv")
print("skor", g.groupby("tarih").size().to_dict())
for y in sorted((D / "takip").glob("liste_*.csv")):
    print(y.name, len(pd.read_csv(y)), list(pd.read_csv(y).columns))
o = pd.read_csv(D / "oranlar.csv")
print("oranlar", len(o), list(o.columns))
for yol in ("data/oranlar.csv", "data/skor_gecmisi.csv"):
    print(yol, subprocess.run(["git", "-C", "_kisisel", "log", "-12", "--format=%cd", "--date=iso", "--", yol], capture_output=True, text=True).stdout.split("\n"))
from src import evren_gecmisi as eg
a = eg.arsiv_oku()
print("arsiv", a.shape, list(a.columns), a.iloc[:, 0].dtype)
print(a.head(2).to_string())
t = [c for c in a.columns if "tarih" in c.lower()][0]
print(a[t].min(), a[t].max(), a.groupby(t).size().tail(8).to_dict())
for p in sorted(Path("raporlar").iterdir()):
    print(p.name, end="; ")
print()
t = sorted(Path("raporlar").glob("tarama_*.md"))
print(t[-1].name, sum(1 for _ in open(t[-1])))
