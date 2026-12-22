"""Canlıdaki kod (main) açık kaynak verisiyle bu hisselere kaç puan veriyor? Gizli depo okunmaz; çıktı şifreli."""
import os, sys, json
sys.path.insert(0, os.getcwd())
import pandas as pd
from src import tarama, temel_skor, evren, nominal
KOD = "TAVHL PGSUS THYAO ISDMR ENKAI BMSTL TRALT SDTTR EREGL".split()
ev = evren.evren_verisi()
df = tarama.puanla(KOD, ev)
o = pd.read_csv("data/oranlar.csv", index_col="kod")
c = [k for k in ("fk", "pddd", "fd_favok", "roe") if k in o.columns]
open(sys.argv[1], "w").write(df[["kod", "skor"]].to_string() + "\n" + o.reindex(KOD)[c].to_string())
