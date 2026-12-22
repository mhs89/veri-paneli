"""Bütün XI_29 hisseleri: son KAP raporundaki yıl sonu özkaynağı / İş Yatırım'ın yıl sonu sütunu. 1,00 = TMS 29; 1,24 = nominal."""
import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import tms29, evren, oranlar as o, sirket_raporu as sr, kap_bilanco as kb, kap_sinyalleri as ks
tms29.yukle(); par, n = int(sys.argv[1]), int(sys.argv[2])
ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
kodlar = sorted(set(map(str, ev.index)))[par::n]
print("EVREN", len(ev), "parca", len(kodlar), flush=True)
def dene(fn, k=4):
    for i in range(k):
        try: return fn()
        except Exception as e: son = e; time.sleep(3 * (i + 1))
    raise son
def bir(k):
    try:
        try: d = sr.uzun_ceyrekler(k, "XI_29", 8)
        except Exception as e: return k, "isy-yok", repr(e)[:40]
        if d is None or d.empty: return k, "xi29-degil", ""
        ky = o.kalemleri_ayikla(d, "sanayi"); q4 = (ky.get("ozkaynak_ana") or ky.get("ozkaynak") or {}).get("2025Q4"); tq = (ky.get("ozkaynak") or {}).get("2025Q4")
        L = max(d.columns)
        fr = kb.finansal_raporlar(dene(lambda: ks.bildirimler(k, limit=1000)))
        if not fr: return k, "kap-yok", L
        s = dene(lambda: kb._donem_raporu([x for x in fr if (fr[0]["tarih"] - x["tarih"]).days <= 10], kb.indir))
        if not s or not s[1].get("bil0"): return k, "kap-okunamadi", L
        b = s[1]["bil0"]; r = [x for x in ((q4 or 0) / b["ozkaynak"], (tq or 0) / (b["ozkaynak_toplam"] or b["ozkaynak"]))]
        en = min(r, key=lambda x: min(abs(x - 1), abs(x - 1.2432)))
        t = "TMS29" if abs(en - 1) < .003 else "NOMINAL" if abs(en - 1.2432) < .003 else "BASKA"
        return k, t, f"{en:.4f} {L} {s[1]['bitis']} {s[1]['nitelik'][:12]}"
    except Exception as e: return k, "hata", repr(e)[:60]
g = {}
with ThreadPoolExecutor(2) as h:
    for k, t, a in h.map(bir, kodlar): g.setdefault(t, []).append((k, a))
for t, l in g.items(): print("SONUC", t, len(l), " ; ".join(f"{k} {a}" for k, a in l) if t not in ("TMS29",) else "", flush=True)
