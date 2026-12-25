"""Veri yoklaması: KAP kaç yıl geriye gidiyor, İş Yatırım günlük sermaye veriyor mu. Getiri hesaplanmaz."""
from datetime import date, timedelta
import json, httpx
from src import kap_anlasma as ka
for y in (2017, 2019, 2021, 2022, 2023, 2024, 2025):
    try:
        h = ka._liste_sor(date(y, 3, 4), date(y, 3, 14))
        s = [x for x in h if ka.tur(x["baslik"])]
        print(y, "ODA", len(h), "anlaşma", len(s), end=" ")
        if s:
            x = s[len(s)//2]; m = ka.bildirim_metni(ka._getir(ka.no_bul(x["url"])))
            print(x["kodlar"], x["baslik"], len(m), "açıklama alanı", bool(ka._alan(m, "ExplanationTextBlock")), ka.tutar_bul(m))
        else: print()
    except Exception as e:
        print(y, type(e).__name__, str(e)[:100])
u = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil"
for k, a, b in (("ALCTL", "01-12-2026", "03-12-2026"), ("KTLEV", "10-08-2026", "31-08-2026"), ("ALCTL", "01-06-2022", "03-06-2022")):
    try:
        r = httpx.get(u, params={"hisse": k, "startdate": a, "enddate": b}, headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
        v = r.json()["value"]; print(k, len(v), json.dumps(v[0], ensure_ascii=False)[:1300]); print({x: v[-1].get(x) for x in ("HGDG_TARIH", "SERMAYE", "PD", "HG_KAPANIS", "HGDG_KAPANIS")})
    except Exception as e: print(k, type(e).__name__, str(e)[:100])
import yfinance as yf
d = yf.download("ALCTL.IS", start="2026-12-01", auto_adjust=False, progress=False); print(d.tail(3).to_string())
try:
    import borsapy as bp
    for i in ("XU100", "XUTUM", "XU100_CFNNTLTL"):
        try: h = bp.Index(i).history(period="5y"); print(i, len(h), h.index[0], h.index[-1])
        except Exception as e: print(i, type(e).__name__, str(e)[:80])
except Exception as e: print(e)
