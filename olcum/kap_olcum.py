import sys, time
sys.path.insert(0, ".")
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from src import kap_akisi as k, kap_anlasma as ka
from src.evren import endeks_uyeleri
print("genel sayfa:")
p = set(ka._piyasa_degerleri()); yuz = sorted(endeks_uyeleri("XU100"))
with ThreadPoolExecutor(max_workers=8) as h: l = dict(zip(yuz, h.map(k._hisse, yuz)))
sinir = datetime.now() - timedelta(days=3)
eski = {b["url"].rsplit("/", 1)[1] for v in l.values() for b in (k._bicimle(z, sinir) for z in v) if b}
s = {b["url"].rsplit("/", 1)[1]: b for b in k.son(3, paylar=p)}
ana = {n for n, b in s.items() if b["kategori"] != k.DEVRE}
print("BIST100 listesi bos donen hisse", sum(not v for v in l.values()), "/", len(l), "eski ekran", len(eski), "yeni", len(s), "devre haric yeni", len(ana), "eskide var", len(ana & eski), "eksikti", len(ana - eski), "yeni is iliskisi", sum(s[n]["kategori"] == "Yeni iş ilişkisi" for n in ana - eski), "/", sum(s[n]["kategori"] == "Yeni iş ilişkisi" for n in ana), "yenide olmayan eski", len(eski - set(s)))
print("yenide yok:", [(b["kod"], b["baslik"], b["tarih"], b["saat"]) for v in l.values() for b in (k._bicimle(z, sinir) for z in v) if b and b["url"].rsplit("/", 1)[1] not in s], "yeni sinir", datetime.now(k.TR) - timedelta(days=3))
