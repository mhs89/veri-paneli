"""Test dalı: üç hissenin son 2 yılda büyük temettüden önce anlaşma bildirimi var mı (kayıttaki oranı etkileyebilir)."""
from src import kap_anlasma as ka
from collections import Counter
h = ka._liste(365); a = [x for x in ka.adaylar([{**x, "kod": k} for x in h for k in x["kodlar"]], set()) if x["kod"] in ("ISMEN", "NUHCM", "BASCM")]
t = f"liste {len(h)} | " + str([(x["kod"], x["zaman"].date().isoformat(), x["baslik"]) for x in a])
print(t); open("tani/kap.txt", "w").write(t)
