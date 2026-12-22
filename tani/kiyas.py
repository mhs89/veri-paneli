import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import kap_bilanco as kb, bilanco_analisti as ba, kap_sinyalleri as ks, tms29, evren, oranlar as o, sirket_raporu as sr, metrikler
tms29.yukle(); h_ = evren.sektor_haritasi()
KOD = "THYAO LINK ALBRK GARAN KCHOL TUPRS EREGL EKGYO ANSGR ISMEN PETKM BIMAS ASELS SASA FROTO TCELL KRDMD SOKM ISGYO".split()
def f(v): return "-" if v is None else f"{v/1e6:.0f}"
def bir(k):
    try:
        x = kb.topla(ks.bildirimler(k, limit=1000)); a = ba.analiz(k, x, h_.get(k), tms29.carpan); s = x["son"]
        g, grup, _ = None, None, None
        for gr in sr._grup_sirasi(k in metrikler.BANKALAR):
            try: g = sr.uzun_ceyrekler(k, gr, 8)
            except Exception: continue
            if g is not None and not g.empty: grup = gr; break
        ky = o.kalemleri_ayikla(g, o.tablo_turu(g, grup)); L = o.son_ceyrek(ky)
        def tek(ad, q): 
            v, w = o._deger(ky, ad, q, L, L), o._deger(ky, ad, (q[0], q[1]-1), L, L)
            return None if v is None or w is None else v - w
        def kum(ad, q): return o._deger(ky, ad, q, L, L)
        sat = "satis" if "satis" in ky else "vergi_oncesi"; ks_ = "satis" if "satis" in s["kum"] else "vergi_oncesi"
        d = o.hesapla(ky, o.tablo_turu(g, grup), None, h_.get(k)); fk, _ = ba._favok_12ay({"son": s, "k": x, "carpan": ba.endeksleme(x, k)[1]}) if s["bicim"] == "genel" else (None, None)
        p = (L[0]-1, L[1])
        return (f"KIYAS {k:6s} {grup} {x['son']['nitelik'][:12]} | 9A {ks_[:5]} {f(s['kum'][ks_])}/{f(kum(sat, L))} | 9A net {f(s['kum']['net'])}/{f(kum('ana_net', L))} | 9A25 net {f(s['kum0']['net'])}/{f(kum('ana_net', p))}"
                f" | C {f(s['ceyrek'][ks_])}/{f(tek(sat, L))} | C25 {f(s['ceyrek0'][ks_])}/{f(tek(sat, p))} | Cnet {f(s['ceyrek']['net'])}/{f(tek('ana_net', L))} | Cnet25 {f(s['ceyrek0']['net'])}/{f(tek('ana_net', p))}"
                f" | NB {f(a['olculer'].get('net_borc'))}/{f(d.get('net_borc'))} | FAVOK12 {f(fk)}/{f(d.get('favok_soy'))} | ozk {f(s['bil']['ozkaynak'])}/{f((ky.get('ozkaynak_ana') or {}).get('2026Q3'))}")
    except Exception as e:
        import traceback; return f"KIYAS {k} HATA " + traceback.format_exc()[-400:].replace("\n", " ")
with ThreadPoolExecutor(3) as h:
    for r in h.map(bir, KOD): print(r, flush=True)
