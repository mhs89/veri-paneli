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


dene("FRED txt", "https://fred.stlouisfed.org/data/IRLTLT01TRM156N.txt", lambda m: m[-200:].replace("\n", " | "))
k = os.environ.get("EVDS_API_KEY", "").strip()
taban = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"
if k:
    for kod in (450302, 4503, 450301, 450303, 450304, 450305):
        try:
            _, m2 = al(taban + f"datagroups/mode=2&code={kod}&type=json", {"key": k})
            gr = json.loads(m2)
            satirlar.append(f"kat {kod}: " + "; ".join(f"{g.get('DATAGROUP_CODE')}={g.get('DATAGROUP_NAME')}" for g in gr)[:700])
            for g in gr:
                ad = json.dumps(g, ensure_ascii=False)
                if re.search(r"getiri|faiz|gösterge|ihale|bono|tahvil", ad, re.I):
                    try:
                        _, m3 = al(taban + f"serieList/type=json&code={g.get('DATAGROUP_CODE')}", {"key": k})
                        sl = json.loads(m3)
                        satirlar.append(f"    {g.get('DATAGROUP_CODE')} ({len(sl)} seri): " + "; ".join(
                            f"{x.get('SERIE_CODE')}={x.get('SERIE_NAME')}[{x.get('FREQUENCY_STR')},{x.get('START_DATE')}-{x.get('END_DATE')}]"
                            for x in sl[:14])[:900])
                    except Exception as e:
                        satirlar.append(f"    {g.get('DATAGROUP_CODE')}: {type(e).__name__}: {str(e)[:80]}")
        except Exception as e:
            satirlar.append(f"kat {kod}: {type(e).__name__}: {str(e)[:120]}")

Path("raporlar").mkdir(exist_ok=True)
Path("raporlar/tahvil_yoklama.txt").write_text("\n".join(satirlar) + "\n", encoding="utf-8")
print("\n".join(satirlar))
