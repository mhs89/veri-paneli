import sys, time, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import kap_bilanco as kb, bilanco_analisti as ba, kap_sinyalleri as ks, tms29, evren, oranlar as o, sirket_raporu as sr
tms29.yukle(); h_ = evren.sektor_haritasi()
KOD = (Path(__file__).parent / "kodlar.txt").read_text().split() + "ALBRK GARAN AKBNK YKBNK ANSGR ANHYT TURSG ISFIN GARFA QNBFK BIMAS TUPRS KCHOL".split()
def f(v): return "-" if v is None else f"{v/1e6:.1f}"
def d(a, b): return f"{f(a)}/{f(b)}" + ("" if not a or b is None else f"={b/a:.4f}")
def dene(fn, k=5):
    for i in range(k):
        try: return fn()
        except Exception as e: son = e; time.sleep(4 * (i + 1))
    raise son
def bir(k):
    try:
        b = dene(lambda: ks.bildirimler(k, limit=1000)); x = dene(lambda: kb.topla(b)); s, y = x["son"], x["yil"]
        sek = h_.get(k); df, g = o.tablo_al(k, sek or ("banka" if s["bicim"] in ("banka", "sigorta") else "faktoring" if s["bicim"] == "finansman" else None)); t = o.tablo_turu(df, g); ky = o.kalemleri_ayikla(df, t); nom = bool(df.attrs.get("nominal"))
        L = o.son_ceyrek(ky); r = o.hesapla(ky, t, None, sek, nominal=nom)
        tek = sr.ceyreklestir([ky["ana_net"].get(c) for c in df.columns], df.columns, nom)[0]
        top = lambda ad: None if not (y and s["kum0"] and y["kum"]) or None in (s["kum"].get(ad), y["kum"].get(ad), s["kum0"].get(ad)) else s["kum"][ad] + y["kum"][ad] - s["kum0"][ad]
        ana = lambda q: ba.ana_is(q) + abs(q["amortisman"]) if q and ba.ana_is(q) is not None and q.get("amortisman") is not None else None
        fv = None if not y or None in (ana(s["kum"]), ana(y["kum"]), ana(s["kum0"])) else ana(s["kum"]) + ana(y["kum"]) - ana(s["kum0"])
        return f"SON {k} {g} nom={nom} {L} | net12 {d(top('net'), r.get('net_soy'))} | favok12 {d(fv, r.get('favok_soy'))} | satis12 {d(top('satis'), r.get('satis_soy'))} | tek net {d((s['ceyrek'] or {}).get('net'), tek)} | ozk {d(s['bil']['ozkaynak'], r.get('ozkaynak'))}"
    except Exception: return f"SON {k} HATA " + traceback.format_exc()[-200:].replace("\n", " ")
with ThreadPoolExecutor(2) as h:
    for r in h.map(bir, KOD): print(r, flush=True)
