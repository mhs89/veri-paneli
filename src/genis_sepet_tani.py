"""Geniş sepet testi, veri tanısı 1: geçmiş piyasa değeri hangi kaynaktan kurulabilir? (birleştirilmez)"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import requests

from src import adil_test as at
from src import evren_gecmisi as eg
from src import veri_kopyasi as vk

URL = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil"


def tekil(s, kod, bas, bit):
    r = s.get(URL, params={"hisse": kod, "startdate": bas, "enddate": bit + ".json"}, timeout=30)
    try:
        return r.status_code, r.json().get("value") or []
    except Exception:
        return r.status_code, []


def main():
    paket, _ = vk.al("model_fiyat", lambda: sys.exit("kopya yok"))
    mali, pay, harita = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0]
    fiy = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    idx = paket["endeks"].index
    kap = pd.DataFrame({k: v["Close"] for k, v in fiy.items()}).reindex(idx)
    tut = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiy.items()}).reindex(idx)
    ort = tut.rolling(26, min_periods=13).mean()
    cik = paket["cikislar"]
    print("Fiyat", idx[0].date(), idx[-1].date(), kap.shape, "çıkan", len(cik), "mali", len(mali), "pay", len(pay))
    aylar = [t for t in at.dengeleme_tarihleri(idx, pd.Timestamp("2015-01-01"), idx[-1], aylar=(1, 4, 7, 10))]
    ev = {t: at.likit_evren(ort, kap, t, 100) for t in aylar}
    hep = sorted({k for v in ev.values() for k in v})
    c100 = [k for k in hep if k in cik]
    print("Karar", len(aylar), aylar[0].date(), aylar[-1].date(), "| likit 100 toplam ad", len(hep), "| çıkan", len(c100))
    print("Mali verisi boş:", [k for k in hep if not (mali.get(k) or {}).get("ozkaynak")])
    print("pay yok:", [k for k in hep if k not in pay])
    print("çıkanlar:", {k: str(pd.Timestamp(cik[k]).date()) for k in c100})
    ilk = {k: str(kap[k].first_valid_index().date()) for k in c100}
    print("çıkanların ilk fiyatı:", ilk)
    print("çekim günleri:", pd.Series([d for k in hep for d in ((mali.get(k) or {}).get("_cekim") or {}).values()]).value_counts().head(8).to_dict())
    print("grup:", pd.Series([(mali.get(k) or {}).get("_grup") for k in hep]).value_counts(dropna=False).to_dict())

    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://www.isyatirim.com.tr/", "X-Requested-With": "XMLHttpRequest"})
    print("\n== HisseTekil")
    alan = None
    for kod in ["THYAO", "HEKTS", "SASA", "KRDMD", "ISCTR", "GUBRF", "ALBRK", *c100[:12]]:
        for bas, bit in (("04-01-2016", "08-01-2016"), ("06-01-2020", "08-01-2020"), ("06-01-2025", "08-01-2025")):
            try:
                kodu, v = tekil(s, kod, bas, bit)
            except Exception as e:
                print(kod, bas, type(e).__name__)
                continue
            if v and alan is None:
                alan = sorted(v[0])
                print("alanlar:", alan)
            if v:
                x = v[0]
                print(kod, x.get("HGDG_TARIH"), {a: x.get(a) for a in ("HGDG_KAPANIS", "HG_KAPANIS", "SERMAYE", "PD", "HAO_PD", "HGDG_HACIM", "HG_HACIM")})
            else:
                print(kod, bas, kodu, "boş")

    print("\n== Mali tabloda ödenmiş sermaye")
    from borsapy._providers.isyatirim import get_isyatirim_provider
    p = get_isyatirim_provider()
    for kod in ["THYAO", "HEKTS", "SASA", "KRDMD", "ISCTR", "AKGRT", "ALBRK", *c100[:8]]:
        for g in ("XI_29", "UFRS_K", "UFRS", "XI_29K"):
            try:
                df = p._fetch_financial_table(symbol=kod, table_name="GELIR_TABLOSU", financial_group=g,
                                              periods=[(2018, 12), (2020, 12), (2024, 6), (2024, 12)])
            except Exception as e:
                df = None
            if df is None or df.empty:
                continue
            m = [i for i in df.index if "sermaye" in str(i).lower().replace("i̇", "i")]
            print(kod, g, [(i.strip()[:45], [None if pd.isna(z) else float(z) for z in np.atleast_2d(df.loc[i].values)[0]]) for i in m[:4]], list(df.columns))
            break

    print("\n== Bülten")
    a = eg.arsiv_oku()
    print(a["tarih"].min(), a["tarih"].max(), len(a), a["kod"].nunique())
    b = a[a["tarih"] == pd.Timestamp("2016-01-04")].set_index("kod")["kapanis"]
    print({k: b.get(k) for k in ["THYAO", "HEKTS", "SASA", "KRDMD", "ISCTR", "GUBRF", "ALBRK"]})


if __name__ == "__main__":
    main()
