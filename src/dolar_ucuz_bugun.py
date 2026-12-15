"""Bilgi: dolar_ucuzluk_hisse kuralının BUGÜNKÜ 10 hissesi + uygulamanın kendi puanı ve oranları (Mustafa 15.12.2026
sorusu: "kendi rasyo ve bilançolarını göz önünde bulundurdun mu"). Kural testte yalnız fiyata bakıyordu; bu çıktı
yalnız inceleme içindir, canlıya girmez. Çıktı: raporlar/dolar_ucuz_bugun.txt (kısa)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("raporlar/dolar_ucuz_bugun.txt")


def _f(v, b=1):
    return "–" if v is None or pd.isna(v) else f"{v:.{b}f}"


def main() -> None:
    import borsapy as bp

    from src import tarama, veri
    from src.dolar_ucuzluk_testi import MIN_HAFTA, N_HISSE, PENCERE

    oran = pd.read_csv("data/oranlar.csv").drop_duplicates("kod").set_index("kod")
    kodlar = list(oran.index)

    def al(k):
        for p in ("10y", "max", "5y"):
            try:
                d = veri.fiyat_gecmisi(k, p)
                if d is not None and len(d):
                    return k, veri.kurumsal_islem_duzelt(d, k)   # testteki gibi bölünme düzeltmesi
            except Exception:
                continue
        return k, None

    with ThreadPoolExecutor(max_workers=6) as h:
        fiy = {k: d for k, d in h.map(al, kodlar) if d is not None and len(d)}
    hk = {}
    for k, d in fiy.items():
        d = d.copy()
        d.index = pd.to_datetime(d.index).tz_localize(None)
        hk[k] = d[["Close", "Volume"]].resample("W-FRI").last()
    kapanis = pd.DataFrame({k: v["Close"] for k, v in hk.items()})
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in hk.items()})
    usd = bp.FX("USD").history(start="2015-01-01")["Close"]
    usd.index = pd.to_datetime(usd.index).tz_localize(None)
    usd = usd.resample("W-FRI").last().reindex(kapanis.index).ffill()
    dolu = kapanis.notna().sum(axis=1)
    t = dolu[dolu >= 0.8 * dolu.max()].index[-1]
    tani = (f"tanı: hafta {len(kapanis)}, ilk {kapanis.index[0]:%Y-%m}, USD dolu {int(usd.notna().sum())}, "
            f"t'de fiyat {int(dolu.loc[t])}, uzunluk ortancası {int(kapanis.notna().sum().median())} hafta")
    p = kapanis.div(usd, axis=0)
    o = (p / p.shift(1).rolling(PENCERE, min_periods=MIN_HAFTA).mean()).loc[t]
    likit = tutar.rolling(26, min_periods=13).mean().loc[t].dropna()
    likit = likit[kapanis.loc[t].reindex(likit.index).notna()].nlargest(100).index
    sec = o.reindex(likit).dropna().nsmallest(N_HISSE)
    puan_notu = ""
    try:
        sk = tarama.puanla(list(sec.index)).set_index("kod")
        puan_notu = f"puanlanan {int(sk['skor'].notna().sum())}/{len(sk)}"
    except Exception as e:
        puan_notu = f"puan hatası {type(e).__name__}: {str(e)[:120]}"
        sk = pd.DataFrame()
    sat = [f"Dolar ucuz 10 hisse, {t:%d.%m.%Y} haftası (likit 100 içinde {int(o.reindex(likit).notna().sum())} hissenin oranı var; "
           f"fiyat verisi {len(fiy)}/{len(kodlar)}; {tani}; {puan_notu}). Sütunlar: oran (dolar fiyat / 5 yıllık ort.), skor, F/K, PD/DD, ROE, reel kâr değişimi, net borç/FAVÖK."]
    for k, r in sec.items():
        x = oran.loc[k] if k in oran.index else pd.Series(dtype=float)
        s = sk.loc[k] if k in sk.index else pd.Series(dtype=object)
        bay = s.get("kirmizi_bayraklar") or s.get("neden") or s.get("on_filtre")
        sat.append(f"{k}: oran {_f(r, 2)}, skor {_f(s.get('skor'), 2)}, F/K {_f(x.get('fk'))}, PD/DD {_f(x.get('pddd'), 2)}, "
                   f"ROE {_f(x.get('roe', np.nan) * 100 if pd.notna(x.get('roe', np.nan)) else None, 0)}%, "
                   f"reel kâr {_f(x.get('net_kar_buyume_reel', np.nan) * 100 if pd.notna(x.get('net_kar_buyume_reel', np.nan)) else None, 0)}%, "
                   f"net borç/FAVÖK {_f(x.get('net_borc_favok'))}, sektör {x.get('sektor', '–')}"
                   + (f", bayrak: {bay}" if isinstance(bay, (list, str)) and len(bay) else ""))
    sat.append("Yalnız bilgi; kural testte bilanço kullanmadı. Yatırım tavsiyesi değildir.")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))


if __name__ == "__main__":
    main()
