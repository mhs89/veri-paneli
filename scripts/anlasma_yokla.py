"""Yalnız test dalı: son 31 günün anlaşma bildirimlerini KAP'tan (herkese açık) okuyup büyükleri metniyle yazar."""
import re, sys
from collections import Counter
sys.path.insert(0, ".")
from src import kap_anlasma as ka
metinler = {}
asil = ka._getir
def getir(no, *a, **k):
    m = asil(no, *a, **k); metinler[str(no)] = ka.bildirim_metni(m); return m
ka._getir = getir
from datetime import date, timedelta
ham = ka._liste_gunluk(31)
print("LISTE", len(ham), Counter(x["baslik"] for x in ham if ka.tur(x["baslik"])))
print("BENZER", Counter(x["baslik"] for x in ham if not ka.tur(x["baslik"]) and re.search("iş|ihale|sözle|sipariş", ka._kucuk(x["baslik"]))).most_common(12))
ka.calistir(gun=31)
df = ka.oku()
print("DURUM", df["durum"].value_counts().to_dict(), "gunler", df["tarih"].min(), df["tarih"].max())
print("SAAT", df.groupby("tarih").size().to_dict())
def tum(m):
    t = [(x.start(), x.group(0)) for d in (ka._ONCE_SAYI, ka._ONCE_PARA) for x in d.finditer(m)]
    return [y for _, y in sorted(t)][:8]
b = df[df["oran"] >= 0.03].sort_values("oran", ascending=False)
for r in b.to_dict("records"):
    m = metinler.get(str(r["no"]), "")
    i = m.find(str(r["baglam"])[:30])
    print(f"## {r['kod']} {r['no']} {r['tarih']} {r['tur']} oran={r['oran']:.3f} {r['tutar']:.0f}{r['para']} pd={r['piyasa_degeri_mn_tl']}mn\n   TUTARLAR {tum(m)}\n   {m[max(0, i-450):i+500]}")
for r in df[~df["durum"].isin(["tamam"])].to_dict("records"):
    m = metinler.get(str(r["no"]), "")
    i = max(m.find("xplanationTextBlock"), 0)
    print(f"-- {r['durum']} {r['kod']} {r['no']} {r['tarih']} {r['baslik']} {tum(m)[:3]} | {m[i:i+260]}")
