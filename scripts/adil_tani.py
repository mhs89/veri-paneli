"""Tanı (yalnız test dalı, birleştirilmez): THYAO'da her adil değer yönteminin canlı sonucu ve aralığı gizlenen hisse sayısı."""
import collections
import os
import sys
import types
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, ".")
import pandas as pd

import streamlit_app as app
from src import evren as evm, metrikler, oranlar, sirket_raporu as sr
from src import adil_aralik as aa

yaz = lambda *a: print(*a, file=sys.__stdout__, flush=True)  # noqa: E731


def grupla(ev):
    ev = ev.copy()
    ev["sektor"] = ev["sektor"].fillna(ev.index.to_series().map(evm.sektor_haritasi()))
    ev["sektor"] = ev.index.to_series().map(aa.alt_sektor_haritasi()).fillna(ev["sektor"])
    return ev


def goster(ad, s, f):
    yaz(f"-- {ad}: fiyat {f} aralik {s['alt']}-{s['ust']} ayrisma {s.get('ayrisma')} genislik {s.get('genislik')} uyeler {s['uyeler']}")
    for m in s["modeller"]:
        yaz("  ", m["model"], "fiyatlar", [round(x, 1) for x in m["fiyatlar"]], "simdi", round(m["simdi"], 2), "bant",
            [round(x, 2) for x in m["bant"]], "hedef", round(m["hedef"], 2), "pot", round(m["potansiyel"], 3), m["kullanildi"], m["kaynak"])
    yaz("   neden:", s["neden"])
    yaz("   gerekce:", s["gerekceler"])


def durum(s):
    if not s["modeller"]:
        return "yontem yok"
    if s["alt"] is not None:
        return "aralik var"
    k = [m for m in s["modeller"] if m["kullanildi"]]
    if not k:
        return "hepsi ucta"
    return "ayrisik" if s["ayrisma"] > aa.AYRISMA_MAX else "genis"


ham = evm.evren_verisi(tanilama=False, hesap_oranlar=False)
bizim = oranlar.evrene_uygula(ham, oranlar.oku())
ev, isy = grupla(bizim), grupla(oranlar.evrene_uygula(ham, None))
KOD = "THYAO"
r = sr.olustur(KOD, evren_df=bizim)
x = ev.loc[KOD]
yaz("THYAO", {k: x.get(k) for k in ("fk", "fd_favok", "pddd", "roe", "fk_isy", "fd_favok_isy", "fk_tarihsel_ort", "fd_favok_tarihsel_ort",
    "favok_soy", "net_borc", "azinlik", "piyasa_degeri_mn_tl", "oran_pd_tl", "favok_marji", "net_marj", "oran_tarihi", "son_ceyrek",
    "oran_kaynak", "veri_durumu", "veri_notu", "sektor")})
s, f = app.adil_aralik_hesabi(KOD, r, ev)
goster("canli hesap (kendi oranlarimiz)", s, f)
goster("yedek hesap (Is Yatirim oranlari)", *app.adil_aralik_hesabi(KOD, r, isy))
try:
    from src import veri
    d = veri.fiyat_gecmisi(KOD, "5d", onbellek=False)["Close"].dropna()
    yaz("fiyat gunu", d.index[-1], float(d.iloc[-1]))
except Exception as e:
    yaz("fiyat gunu yok", e)

hacim = pd.to_numeric(ev["hacim_3a_mn_usd"], errors="coerce")
kodlar = [k for k in ev.index if hacim.get(k) >= 1.0]


def bir(k):
    try:
        rr = types.SimpleNamespace(bilanco={}, banka=k in metrikler.BANKALAR, metrik={})
        s, f = app.adil_aralik_hesabi(k, rr, ev)
        return (k, durum(s), s, f) if f else (k, "fiyat yok", s, f)
    except Exception as e:
        return k, "hata " + type(e).__name__, None, None


with ThreadPoolExecutor(8) as h:
    sonuc = list(h.map(bir, kodlar))
yaz("LIKIT (>=1 mn $/gun)", len(kodlar), dict(collections.Counter(d for _, d, _, _ in sonuc)))
yaz("BIST100", dict(collections.Counter(d for k, d, _, _ in sonuc if bool(ev.at[k, "bist100"]))))
for ad in ("ayrisik", "genis", "hepsi ucta"):
    sec = [(k, s, f) for k, d, s, f in sonuc if d == ad]
    yaz(ad, "yontem sayisi", dict(collections.Counter((len(s["modeller"]), sum(m["kullanildi"] for m in s["modeller"])) for _, s, _ in sec)))
    for k, s, f in sorted(sec, key=lambda t: -hacim[t[0]])[:7]:
        yaz("  ", k, f, [(m["model"], round(m["fiyatlar"][1], 2), m["kullanildi"]) for m in s["modeller"]], "genislik", round(s.get("genislik") or 0, 2))
