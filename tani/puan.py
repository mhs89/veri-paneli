"""Puan, liste ve sepet: çalıştırıldığı klasördeki kodla (eski = main, yeni = düzeltme). Yalnız herkese açık veri; çıktı şifreli."""
import os, pickle, sys, time
from pathlib import Path
sys.path.insert(0, os.getcwd())
import pandas as pd
bas = time.time(); out = {}
def an(m):
    print(f"[{(time.time() - bas) / 60:.1f} dk] {m}", flush=True)
    if out: Path(sys.argv[1]).write_bytes(pickle.dumps(out))
from src import tarama, temel_skor, tms29, secim_farki as sf, evren, canli_takip
tarama.ES_ZAMANLI.sayi = 4; tarama.HISSE_SURE_SN = 1500
tms29.yukle()
out["oranlar"] = pd.read_csv("data/oranlar.csv", index_col="kod")
KOD = "TAVHL PGSUS THYAO ISDMR ENKAI BMSTL TRALT SDTTR EREGL".split()
aday = []; asil = tarama.puanla
def kaydet(kodlar, *a, **k): aday.append(list(kodlar)); return asil(kodlar, *a, **k)
tarama.puanla = kaydet
df, likit = tarama.evren_taramasi(temel_skor.kurallari_oku()); tarama.puanla = asil
out["tarama"], out["likit"], out["aday"] = df, likit, aday[0]; an(f"tarama {len(df)} atlanan {len(df.attrs.get('atlanan') or [])}")
bul, adlar = canli_takip.etiket_bulucu()
t = df.drop_duplicates("kod")
out["kalan"], out["cikan"] = canli_takip.canli_secim(t.copy(), bul); out["adlar"] = adlar; an("liste")
out["b30"] = evren.endeks_uyeleri("XU030"); out["sepet"] = sf.sepet(out["kalan"]); an("sepet")
out["dokuz"] = asil(KOD, likit); an("dokuz")
ek = [k for k in "EKGYO TRGYO AYGAZ ALBTN GRSEL TAVHL ATATR TCELL KCHOL DOHOL ASELS TUPRS FROTO TTKOM ARCLK MGROS BIMAS SAHOL PETKM TOASO SISE AKSEN ENJSA CCOLA ULKER AEFES MAVI".split() if k not in set(t["kod"])]
out["ek"] = asil(ek, likit); an(f"ek {len(ek)}")
