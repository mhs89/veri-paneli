import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import kap_bilanco as kb, bilanco_analisti as ba, kap_sinyalleri as ks, tms29, evren
B0 = time.time(); tms29.yukle(); h_ = evren.sektor_haritasi(); print("hazir", round(time.time() - B0))
KOD = sys.argv[1:] or "THYAO LINK ALBRK GARAN KCHOL TUPRS EREGL EKGYO ANSGR KTLEV ISMEN PETKM BIMAS ASELS SASA VESTL FROTO SAHOL AKGRT TCELL".split()
def bir(k):
    t = time.time(); s = [f"##### {k} · {h_.get(k)}"]
    try:
        x = kb.topla(ks.bildirimler(k, limit=1000)); a = ba.analiz(k, x, h_.get(k), tms29.carpan)
        s.append(f"{a['durum']} {a['donem']} no {a['no']} {a['tarih']:%d.%m.%Y} sure {time.time()-t:.1f}")
        if x and x["son"]: s.append(f"tms/carpan {ba.endeksleme(x, k)} yil {bool(x['yil'])} {x['son']['nitelik']}")
        s.append("SONUC: " + a["sonuc"])
        for m in a["maddeler"]: s.append(f"  [{m['durum']}] {m['baslik']}: {m['metin']}")
        for n in a["notlar"]: s.append("  not: " + n)
        s.append("  + " + " | ".join(g["kisa"] for g in a["arti"])); s.append("  - " + " | ".join(g["kisa"] for g in a["eksi"]))
        s.append("  " + str({q: (round(v, 3) if isinstance(v, float) and abs(v) < 1e4 else v) for q, v in a["olculer"].items()}))
    except Exception as e:
        import traceback; s.append("HATA " + traceback.format_exc()[-700:])
    return "\n".join(s)
with ThreadPoolExecutor(6) as h:
    for r in h.map(bir, KOD): print(r, flush=True)
