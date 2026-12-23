"""Veri tanısı 9: hazır temettü serisi olmayan (borsadan çıkmış) hisselerin ödediği temettü, KAP yıl sonu nakit akışından. (birleştirilmez)"""
import time

import httpx
import pandas as pd
from src import genis_kur as gk, genis_veri as gv, kap_anlasma as ka, kap_bilanco as kb

v = gk.Veri()
yok = [k for k in v.kodlar if v.f["temettu"].get(gk.yeni_ad(k)) is None]
print("temettü serisi yok", yok)
for k in yok:
    y = v.yayin(k)
    son = v.hk[k].last_valid_index()
    kac = [t.date().isoformat() for t in v.ev if k in v.ev[t]]
    print(k, "son işlem", son.date(), "havuzda", len(kac), kac[:1], kac[-1:])
    for yil in range(2016, son.year + 1):
        r = gv.raporlar_q(y, (yil, 4)) or gv.raporlar_q(y, (yil, 3)) or gv.raporlar_q(y, (yil, 2))
        for g, no in r[:3]:
            try:
                time.sleep(1.5)
                x = kb.ayristir(httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True).text)
            except Exception as e:
                print("   ", yil, type(e).__name__)
                continue
            d = {a: [z * (x["carpan"] or 1) / 1e6 if z else z for z in b[:2]] for rol, t in x["tablolar"].items() if rol.startswith(("51", "52", "61")) for a, b in t["satirlar"].items() if "Dividend" in a and "Paid" in a}
            if d or x["nitelik"] == "Konsolide":
                t = pd.Timestamp(f"{yil}-05-31")
                t = v.hk.index[min(v.hk.index.searchsorted(t), len(v.hk) - 1)]
                p = v.piyasa_degeri(k, t) if pd.notna(v.hk.at[t, k]) else None
                print("   ", yil, x["nitelik"], x["bicim"], {a[-45:]: b for a, b in d.items()}, "PD", p and round(p / 1e6))
                break
