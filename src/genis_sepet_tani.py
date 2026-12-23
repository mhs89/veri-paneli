"""Veri tanısı 8: iki kaynağın ayrıştığı raporlarda kâr tablosu, aynı raporun bilanço ve özkaynak değişim tablosuyla tutuyor mu. (birleştirilmez)"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd
from src import genis_kur as gk, kap_anlasma as ka, kap_bilanco as kb, oranlar as orn

v = gk.Veri()
isler, gor = {}, set()
for t in v.ev:
    for k in v.ev[t]:
        q = gk.gv.aciklanan(v.yayin(k), t)
        if q is None or (k, q) in gor or k in gk.PAY_GRUBU:
            continue
        gor.add((k, q))
        a, i = v._kap(k, q), v._isy(k, q)
        if a[0] is not None and i[0] is None:         # ikinci kaynağı olmayanlar
            r = v.rapor(k, q)
            if r and r.get("no") and not r.get("eski"):
                isler[(k, q)] = 0
        continue
        g, f = v.tablo(k)[0], abs(i[0] / a[0] - 1)
        for x, w in ((q, "bu"), ((q[0] - 1, 4), "yıl")) if q[1] != 4 else ((q, "bu"),):
            r = v.rapor(k, x)
            if not r or not r.get("no") or r.get("eski"):
                continue
            b = g["net"].get(gk.AN(x))
            b0 = g["net"].get(gk.AN((x[0] - 1, x[1]))) if w == "bu" and q[1] != 4 else None
            uy = lambda m, n: m is None or n is None or abs(m - n) <= 0.01 * max(abs(m), abs(n), 1)
            if uy(b, r["kum"]["net"]) and uy(b0, (r.get("kum0") or {}).get("net")):
                continue
            isler[(k, x)] = max(isler.get((k, x), 0), f)
sira = sorted(isler, key=lambda z: -isler[z])[int(os.environ["PARCA"])::6]
print("ayrışan dönem", len(gor), "bakılacak rapor", len(sira))
basla = time.monotonic()
if os.environ["PARCA"] == "0":
    for q in ((2024, 2), (2024, 4), (2025, 2)):
        r = v.rapor("GSRAY", q)
        print("  GSRAY| tani", q, r and (r["bitis"], round(r["kum"]["net"] / 1e6, 1), round((r.get("kum0") or {}).get("net", 0) / 1e6, 1)))


def bak(a):
    if time.monotonic() - basla > 540:
        return a, "süre"
    k, q = a
    r = v.rapor(k, q)
    for d in range(3):
        try:
            time.sleep(2.0)
            h = httpx.get(kb.URL.format(no=r["no"]), headers=ka.BASLIK, timeout=30, follow_redirects=True)
            h.raise_for_status()
            break
        except Exception:
            time.sleep(10)
    else:
        return a, "hata"
    x = kb.ayristir(h.text)
    c = x["carpan"] or 1
    bil, ozk = {}, []
    for rol, t in x["tablolar"].items():
        for alan, d in t["satirlar"].items():
            if rol.startswith("210") and "Profit" in alan and ("Period" in alan or "Current" in alan):
                bil[alan] = [z * c if z is not None else None for z in d[:2]]
            if rol.startswith("61") and "ProfitLoss" in alan:
                ozk += [z * c for z in d if z]
    return a, {"bil": bil, "ozk": ozk}


with ThreadPoolExecutor(2) as h:
    son = list(h.map(bak, sira))
say = {"uyumlu": 0, "bilanço yok": 0, "özkaynak tablosu yok": 0}
for (k, q), s in son:
    if isinstance(s, str):
        say[s] = say.get(s, 0) + 1
        continue
    r = v.rapor(k, q)
    n, n0, nt, nt0 = r["kum"]["net"], (r.get("kum0") or {}).get("net"), r["kum"].get("net_toplam"), (r.get("kum0") or {}).get("net_toplam")
    yakin = lambda m, l: m is None or any(abs(m - z) <= 0.01 * max(abs(m), 1) + 2000 for z in l)
    b = [d[0] for d in s["bil"].values() if d and d[0] is not None]
    sorun = []
    if not b:
        say["bilanço yok"] += 1
    elif not yakin(n, b):
        sorun.append("bilanço " + ",".join(f"{z/1e6:.1f}" for z in b))
    if not s["ozk"]:
        say["özkaynak tablosu yok"] += 1
    else:
        if not yakin(n0, s["ozk"]) and not yakin(nt0, s["ozk"]):
            sorun.append("özk geçen " + ",".join(sorted({f"{z/1e6:.1f}" for z in s["ozk"]})[:8]))
    if sorun:
        print(f"  {k}|{gk.AN(q)} fark {isler[(k, q)]:.2f} net {n/1e6:.1f} geçen {(n0 or 0)/1e6:.1f} | " + " | ".join(sorun) + f" | İşY {[round(x / 1e6, 1) if x is not None else None for x in v._isy(k, q)[:2]]} ham {round((v.tablo(k)[0]['net'].get(gk.AN((q[0] - 1, q[1]))) or 0) / 1e6, 1)} özk {[round((r.get('bil') or {}).get(z, 0) / 1e6, 1) for z in ('ozkaynak', 'azinlik')]} top {(nt or 0) / 1e6:.1f}/{(nt0 or 0) / 1e6:.1f}")
    else:
        say["uyumlu"] += 1
print(say)
