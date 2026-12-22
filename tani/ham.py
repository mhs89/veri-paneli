import sys, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd, yaml
from src import tms29, oranlar as o, sirket_raporu as sr, kap_bilanco as kb, kap_sinyalleri as ks
tms29.yukle()
Q = [(y, c) for y in range(2023, 2027) for c in range(1, 5)][:15]
E = tms29._ENDEKS
print("ENDEKS", {tms29.anahtar(*q): round(E.get(tms29.anahtar(*q), 0) / E["2026Q3"], 5) for q in Q})
def f(v): return "-" if v is None or pd.isna(v) else f"{v/1e6:.1f}"
SATIR = ("ödenmiş sermaye", "hisse senedi ihraç primleri", "kardan ayrılan kısıtlanmış yedekler", "satış gelirleri", "özkaynaklar", "ana ortaklık payları", "nakit ve nakit benzerleri")
for kod, g in [("THYAO","XI_29"),("EREGL","XI_29"),("ENKAI","XI_29"),("LXGYO","XI_29"),("BIMAS","XI_29"),("TUPRS","XI_29"),("KTLEV","XI_29K"),("GARAN","UFRS_K"),("ANSGR","UFRS_K"),("ALBRK","UFRS_K"),("ISMEN","XI_29")]:
    try:
        d = sr.uzun_ceyrekler(kod, g, 12); ad = [o._norm(i) for i in d.index]
        for s in SATIR:
            i = [k for k, a in enumerate(ad) if a.startswith(o._norm(s))][:1]
            if i:
                v = pd.to_numeric(d.iloc[i[0]], errors="coerce"); print("HAM", kod, s[:16], " ".join(f"{c[2:]}={f(x)}" for c, x in v.items()), flush=True)
        ky = o.kalemleri_ayikla(d, o.tablo_turu(d, g)); print("KALEM", kod, o.tablo_turu(d, g), {a: f(b.get("2025Q4")) for a, b in ky.items()}, flush=True)
    except Exception as e: print("HAM", kod, repr(e)[:200])
L38 = yaml.safe_load(open("config/enflasyon_muhasebesi_yok.yaml"))["kodlar"]
EK = "KTLEV GARFA LIDFA ISFIN SEKFK QNBFK VAKFN ULUFA CRDFA AKBNK GARAN YKBNK ISCTR HALKB VAKBN TSKB SKBNK ALBRK QNBTR ICBCT KLNMA AKGRT ANSGR ANHYT AGESA TURSG RAYSG BIMAS TUPRS ISMEN".split()
def bir(k):
    try:
        x = kb.topla(ks.bildirimler(k, limit=1000)); s, y = x["son"], x["yil"]
        for g in (("XI_29", "XI_29K", "UFRS_K", "UFRS")):
            try: d = sr.uzun_ceyrekler(k, g, 12)
            except Exception: continue
            if d is not None and not d.empty: break
        t = o.tablo_turu(d, g); ky = o.kalemleri_ayikla(d, t)
        def i(a, q): return (ky.get(a) or {}).get(q)
        sr_ = [f"KIYAS {k} {g} {s['nitelik'][:6]} son {s['bitis']}"]
        for ad, kk, kaynak, q in [("26Q3 net", "net", s["kum"], "2026Q3"), ("26Q3 sat", "satis", s["kum"], "2026Q3"), ("25Q3 net", "net", s["kum0"], "2025Q3"), ("25Q3 sat", "satis", s["kum0"], "2025Q3"),
              ("25Q4 net", "net", (y or {}).get("kum"), "2025Q4"), ("25Q4 sat", "satis", (y or {}).get("kum"), "2025Q4"), ("25Q4 cfo", "cfo", (y or {}).get("kum"), "2025Q4"), ("24Q4 net", "net", (y or {}).get("kum0"), "2024Q4"), ("24Q4 sat", "satis", (y or {}).get("kum0"), "2024Q4"),
              ("25Q4 ozk", "ozkaynak", (y or {}).get("bil"), "2025Q4"), ("26Q3r25Q4 ozk", "ozkaynak", s["bil0"], "2025Q4"), ("24Q4 ozk", "ozkaynak", (y or {}).get("bil0"), "2024Q4"), ("26Q3 ozk", "ozkaynak", s["bil"], "2026Q3")]:
            a = (kaynak or {}).get(kk); b = i({"net": "ana_net", "ozkaynak": "ozkaynak_ana"}.get(kk, kk), q)
            if a and b: sr_.append(f"{ad} {f(a)}/{f(b)}={b/a:.4f}")
        return " | ".join(sr_)
    except Exception as e: return f"KIYAS {k} HATA {traceback.format_exc()[-250:]!r}"
with ThreadPoolExecutor(4) as h:
    for r in h.map(bir, L38 + EK): print(r, flush=True)
