"""Yalnız test dalı: yeni kuralla son 35 gün (KAP'ın herkese açık metni) ve bir yıllık listenin sayısı."""
import sys, time
from collections import Counter
sys.path.insert(0, ".")
from src import kap_anlasma as ka
if "yil" in sys.argv:
    t = time.time(); h = ka._liste(365); a = [x for x in h if ka.tur(x["baslik"])]
    print("YIL", len(h), "anlasma", len(a), "ay", sorted(Counter(x["tarih_saat"][6:10] + x["tarih_saat"][3:5] for x in a).items()), f"{time.time()-t:.0f}sn"); sys.exit()
metin = {}; asil = ka._getir
def getir(no, *a, **k):
    m = asil(no, *a, **k); metin[str(no)] = ka.bildirim_metni(m); return m
ka._getir = getir
ka.calistir(gun=35)
df = ka.oku()
print("KONTROL", df["kontrol"].value_counts(dropna=False).to_dict(), df["asama"].value_counts(dropna=False).to_dict(), df["durum"].value_counts().to_dict())
t, k, n = ka.buyukler(df)
for ad, x in (("TEMIZ", t), ("KUSKU", k)):
    for r in x.to_dict("records"):
        print(ad, r["kod"], r["no"], r["tarih"], f"{r['oran']:.3f}", ka.tutar_metni(r["tutar"], r["para"]), f"{r['tutar_tl']/1e6:.0f}mn", r["piyasa_degeri_mn_tl"], r["kapanis_once"], r["kapanis_tarihi"], r["asama"], r["kontrol"])
print("OKUNAMAYAN", n)
gor = set(t["no"]) | set(k["no"])
for r in df.to_dict("records"):
    if r["no"] in gor: continue
    if r["durum"] != "tamam" or r["kontrol"] != "temiz":
        print("DIGER", r["durum"], r["kontrol"], r["kod"], r["no"], r["oran"], "|", ka.aciklama(metin.get(r["no"], ""))[:330])
for no in ("1716812", "1714462"):
    print("CWENE", no, ka.aciklama(metin.get(no, ""))[:1500])
for r in t.to_dict("records"):
    print("METIN", r["kod"], ka.aciklama(metin.get(r["no"], ""))[:420])
df.to_csv("kayit.csv", index=False)
