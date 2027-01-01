"""Test dalı: fiyat düzeltmesinin bölünme saydığı günlerin hangisi temettü; bugünkü ölçülere ve 4 Ocak havuzuna etkisi."""
import json, sys, traceback
from datetime import date
import numpy as np, pandas as pd, borsapy as bp
from src import veri, teknik, toplam_getiri as tg, ileri_kayit as ik, metrikler, etiketler, seviyeler
import importlib.util as iu
_s = iu.spec_from_file_location('eski_veri', 'tani/eski_veri.py'); eski = iu.module_from_spec(_s); _s.loader.exec_module(eski)
S = []
def y(*a): S.append(" ".join(str(x) for x in a)); print(S[-1], flush=True)
def dene(fn, k=3):
    for i in range(k):
        try: return fn()
        except Exception as e: h = e
    return h
def bolum(fn):
    try: fn()
    except Exception as e: y("HATA", fn.__name__, type(e).__name__, str(e)[:150]); traceback.print_exc()
def olaylar():
    y("== 1) olay: kod gun carpan | ham getiri | temettulu seri getirisi")
    from concurrent.futures import ThreadPoolExecutor
    def bir(x):
        k, t, c = x
        d = pd.Timestamp(t); a = dict(start=(d - pd.Timedelta(days=15)).strftime("%Y-%m-%d"), interval="1d")
        h, tm = (dene(lambda: veri._standartlastir(x.history(**a))["Close"].pct_change()) for x in (bp.Ticker(k), tg._Temettulu(bp.Ticker(k))))
        g = lambda s: f"{s.get(d, np.nan)*100:.1f}" if isinstance(s, pd.Series) else type(s).__name__
        return " ".join(str(v) for v in (k, t, c, "|", g(h), "|", g(tm)))
    with ThreadPoolExecutor(4) as h:
        for r in h.map(bir, json.load(open("tani/olaylar.json"))): y(r)
def ham_df(k, p): return veri._standartlastir(bp.Ticker(k).history(period=p, interval="1d"))
def olcu():
    y("== 2) bugunku olculer: simdiki (temettu dususu silinmis) / duz duzeltme (dusus kalirsa)")
    e = veri.endeks_gecmisi("XU100", "5y")
    for k in ("ISMEN", "NUHCM", "BASCM", "DOAS"):
        h = ham_df(k, "5y"); n = veri.kurumsal_islem_duzelt(h, k)
        for ad, d in (("canlidaki", eski.kurumsal_islem_duzelt(h, k)), ("yeni", n)):
            o = teknik.ozet(d.tail(504), e); et = etiketler.fiyat_olcumleri(d["Close"], e["Close"])
            oy = d["Close"].pct_change().tail(252).std() * 252 ** .5
            sv = seviyeler.seviye_analizi(d.tail(504))
            if ad == "yeni": y(k, "temettu", n.attrs.get("temettu"))
            y(k, ad, {a: (round(float(v), 3) if isinstance(v, (float, np.floating)) else v) for a, v in
              {"oynaklik": oy, "gg26": o.get("goreceli_guc_26h"), "ema40": o.get("ema40h_ustunde"), "zirve": o.get("zirve_kirilimi"), "golden": o.get("golden_cross"), "rsi": o.get("rsi_haftalik"),
               "ort200_ustu": et["ort200_ustu"], "gg24": et["gg24"], "sinir": et["sinir_gun63"], "1y_maks": d["Close"].tail(252).max(), "son": d["Close"].iloc[-1], "bolge": sv["bolge"], "ort40h": sv["ort40h"], "direnc": [x["seviye"] for x in sv["direncler"]]}.items()})
def skor():
    from src import tarama, evren
    y("== 3) canli skor")
    ev = evren.evren_verisi(tanilama=False); asil = veri.fiyat_gecmisi; hh = {}
    def g(duz): return lambda k, p="5y", *z, **w: duz(hh.setdefault((k, p), ham_df(k, p)) if (k, p) not in hh else hh[k, p], k)
    veri.fiyat_gecmisi = g(eski.kurumsal_islem_duzelt)
    kod = ["ISMEN", "NUHCM", "BASCM", "DOAS", "TTKOM"]
    a = tarama.puanla(kod, ev).set_index("kod")
    veri.fiyat_gecmisi = g(veri.kurumsal_islem_duzelt)
    b = tarama.puanla(kod, ev).set_index("kod"); veri.fiyat_gecmisi = asil
    for k in kod: y(k, "PUAN", a.at[k, "skor"], "->", b.at[k, "skor"])
    su = [c for c in a if c in b and c not in ("sektor", "ad") and a[c].map(lambda v: isinstance(v, (int, float, np.number)) and not isinstance(v, (bool, np.bool_))).all()]
    for k in kod:
        y(k, "canlidaki", a.at[k, "skor"], "yeni", b.at[k, "skor"], {c: [round(float(a.at[k, c]), 3), round(float(b.at[k, c]), 3)] for c in su if pd.notna(a.at[k, c]) and pd.notna(b.at[k, c]) and abs(float(a.at[k, c]) - float(b.at[k, c])) > 1e-6})
def kayit():
    from src import adil_test as at, agirlik_testi as ag, model_testi as mt
    from src.teknik_filtreler import spekulatif
    y("== 4) 4 Ocak havuzu")
    yeni_f = veri.kurumsal_islem_duzelt; veri.kurumsal_islem_duzelt = eski.kurumsal_islem_duzelt
    kp, en, _, kat, tut = ik.veri_al(); veri.kurumsal_islem_duzelt = yeni_f; t = kp.index[-1]
    sira = list(tut.loc[t].dropna().sort_values(ascending=False).index)
    y("hisse", kp.shape[1], "hafta", t.date(), "inmeyen", kp.attrs.get("inmeyen"))
    l100 = at.likit_evren(tut, kp, t, 100)
    hp = kp.copy(); et = []
    for k in ("ISMEN", "NUHCM", "BASCM", "DOAS"):
        h = teknik.haftaliga_cevir(yeni_f(veri._standartlastir(bp.Ticker(k).history(start="2024-01-01", interval="1d")), k))["Close"].reindex(kp.index)
        hp[k] = h; y(k, "islem sirasi", sira.index(k) + 1 if k in sira else None, "ilk100", k in l100, "ilk30", k in l100[:30], "temettu katkisi en buyuk", round(float(kat[k].max()), 3) if k in kat else None)
    m = [ag.momentum_6_1(x).loc[t] for x in (kp, hp)]; o = [(x.pct_change(fill_method=None).rolling(52, min_periods=40).std() * np.sqrt(52)).loc[t] for x in (kp, hp)]
    s = [spekulatif(x).fillna(False).loc[t] for x in (kp, hp)]
    y("ilk100'de degisen momentum", [k for k in l100 if abs((m[0].get(k, 0) or 0) - (m[1].get(k, 0) or 0)) > 1e-9], "oynaklik", [k for k in l100 if abs(o[0][k] - o[1][k]) > 1e-9], "spek", [k for k in l100 if s[0][k] != s[1][k]])
A = sys.argv[1]; bolum(globals()[A])
open(f"tani/ozet-{A}.txt", "w").write("\n".join(S))
