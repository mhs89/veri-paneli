"""Geçici yoklama: TR 10 yıllık tahvil faizi geçmişi için ücretsiz kaynaklar (PR #74, birleşmeden önce silinir).
Çıktı raporlar/tahvil_yoklama.txt: kaynak başına bir satır (durum, ilk/son tarih, son değer)."""
import io
import json
import os
import re
import urllib.request
from pathlib import Path

import pandas as pd

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
satirlar = []


def al(adres, basliklar=None, zaman=40):
    r = urllib.request.Request(adres, headers={"User-Agent": UA, **(basliklar or {})})
    with urllib.request.urlopen(r, timeout=zaman) as y:
        return y.status, y.read().decode("utf-8", "ignore")


def dene(ad, adres, isle, basliklar=None):
    try:
        durum, metin = al(adres, basliklar)
        satirlar.append(f"{ad}: HTTP {durum}; {isle(metin)}")
    except Exception as e:
        satirlar.append(f"{ad}: {type(e).__name__}: {str(e)[:120]}")


def csv_ozet(metin, tarih=0, deger=1, sep=","):
    df = pd.read_csv(io.StringIO(metin), sep=sep)
    s = pd.Series(pd.to_numeric(df.iloc[:, deger], errors="coerce").values, index=df.iloc[:, tarih]).dropna()
    return f"{len(s)} satır, {s.index[0]}..{s.index[-1]}, son {s.iloc[-1]}" if len(s) else f"boş: {metin[:120]!r}"


dene("FRED IRLTLT01TRM156N", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01TRM156N", csv_ozet)
dene("FRED INTGSBTRM193N", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INTGSBTRM193N", csv_ozet)
dene("OECD KEI IRLT", "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_KEI@DF_KEI,4.0/TUR.M.IRLT.PA._Z._Z._Z"
     "?startPeriod=2010-01&dimensionAtObservation=AllDimensions&format=csvfile",
     lambda m: csv_ozet(m, tarih=list(pd.read_csv(io.StringIO(m)).columns).index("TIME_PERIOD"),
                        deger=list(pd.read_csv(io.StringIO(m)).columns).index("OBS_VALUE")))
dene("OECD FINMARK IRLT", "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/TUR.M.IRLT.PA....."
     "?startPeriod=2010-01&dimensionAtObservation=AllDimensions&format=csvfile",
     lambda m: csv_ozet(m, tarih=list(pd.read_csv(io.StringIO(m)).columns).index("TIME_PERIOD"),
                        deger=list(pd.read_csv(io.StringIO(m)).columns).index("OBS_VALUE")))
dene("stooq 10try.b", "https://stooq.com/q/d/l/?s=10try.b&i=m", lambda m: csv_ozet(m, deger=4) if "Date" in m else m[:120])
dene("investing", "https://www.investing.com/rates-bonds/turkey-10-year-bond-yield-historical-data", lambda m: f"{len(m)} bayt")

k = os.environ.get("EVDS_API_KEY", "").strip()
if k:
    for taban in ("https://evds3.tcmb.gov.tr/igmevdsms-dis/", "https://evds2.tcmb.gov.tr/service/evds/"):
        try:
            _, m = al(taban + "categories/type=json", {"key": k})
            kat = json.loads(m)
            uygun = [c for c in kat if re.search(r"tahvil|borçlan|dibs|menkul|faiz|bond|securit", json.dumps(c, ensure_ascii=False), re.I)]
            satirlar.append(f"EVDS {taban.split('/')[2]} kategoriler {len(kat)}; uygun: " +
                            "; ".join(f"{c.get('CATEGORY_ID')}={c.get('TOPIC_TITLE_TR')}" for c in uygun)[:400])
            for c in uygun[:6]:
                _, m2 = al(taban + f"datagroups/mode=2&code={c.get('CATEGORY_ID')}&type=json", {"key": k})
                gr = json.loads(m2)
                satirlar.append(f"  kat {c.get('CATEGORY_ID')}: " + "; ".join(
                    f"{g.get('DATAGROUP_CODE')}={g.get('DATAGROUP_NAME')}" for g in gr
                    if re.search(r"tahvil|dibs|gösterge|getiri|borçlanma|ihale", json.dumps(g, ensure_ascii=False), re.I))[:500])
            break
        except Exception as e:
            satirlar.append(f"EVDS {taban.split('/')[2]}: {type(e).__name__}: {str(e)[:120]}")

Path("raporlar").mkdir(exist_ok=True)
Path("raporlar/tahvil_yoklama.txt").write_text("\n".join(satirlar) + "\n", encoding="utf-8")
print("\n".join(satirlar))
