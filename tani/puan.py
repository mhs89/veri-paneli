"""Puan, liste ve sepet: çalıştırıldığı klasördeki kodla (eski = main, yeni = düzeltme). Yalnız herkese açık veri; çıktı şifreli."""
import os, pickle, sys, time
from pathlib import Path
sys.path.insert(0, os.getcwd())
import pandas as pd
bas = time.time(); out = {}
def an(m):
    print(f"[{(time.time() - bas) / 60:.1f} dk] {m}", flush=True)
    if out: Path(sys.argv[1]).write_bytes(pickle.dumps(out))   # her adımda kaydet: süre dolarsa eldeki kalsın
from src import tarama, temel_skor, tms29, secim_farki as sf, etiketler, evren, oranlar, metrikler
tarama.ES_ZAMANLI.sayi = 4; tarama.HISSE_SURE_SN = 1500   # uygulamadaki eşzamanlı tarama; atlanan olmasın
tms29.yukle(); kodlar = Path(sys.argv[2]).read_text().split()
df, likit = tarama.evren_taramasi(temel_skor.kurallari_oku()); an(f"tarama {len(df)} atlanan {df.attrs.get('atlanan')}")
out["tarama"], out["likit"] = df, likit; out["oranlar"] = pd.read_csv("data/oranlar.csv", index_col="kod")
from src import canli_takip
bul, adlar = canli_takip.etiket_bulucu()
t = df.drop_duplicates("kod")
out["kalan"], out["cikan"] = canli_takip.canli_secim(t.copy(), bul); out["adlar"] = adlar; an("liste")
out["b30"] = evren.endeks_uyeleri("XU030"); out["sepet"] = sf.sepet(out["kalan"]); an("sepet")
eksik = [k for k in "THYAO EREGL ENKAI PGSUS TAVHL BRSAN BRYAT ISDMR HUNER BESTE MARTI MEGMT BIGEN BMSTL ODINE DOFRB KLYPV EGEEN SDTTR CLEBI".split() + ["AKBNK", "GARAN", "YKBNK", "ISCTR", "HALKB", "VAKBN", "TSKB", "ALBRK", "ANSGR", "TURSG", "ANHYT", "AGESA"] if k not in set(t["kod"])]
out["ek"] = tarama.puanla(eksik, likit); an(f"ek {len(eksik)}")
out["etiket"] = {k: metrikler._guvenli(lambda k=k: etiketler.temel_canli(k)) for k in sorted(set(t["kod"]))}; an("etiket")
out["oranlar"] = pd.read_csv("data/oranlar.csv", index_col="kod")
Path(sys.argv[1]).write_bytes(pickle.dumps(out)); an("bitti")
