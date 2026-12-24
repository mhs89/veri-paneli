"""Giriş yolları karşılaştırması: yalnız veri tanısı 2 (dal claude/giris-yollari, birleştirilmez). Getiri hesaplamaz."""
from __future__ import annotations

import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from src import evds


def parcali(kod, bas=1996, adim=2):
    """EVDS bir yanıtta en çok 1000 satır verir: iki yıllık parçalarla istenir."""
    def al(y):
        try:
            d = evds.cek({"x": kod}, bas=f"01-01-{y}", bit=f"31-12-{y + adim - 1}")
            return None if d is None else d["x"].dropna()
        except Exception:
            return None
    with ThreadPoolExecutor(4) as h:
        p = [x for x in h.map(al, range(bas, 2027, adim)) if x is not None and len(x)]
    s = pd.concat(p).sort_index() if p else pd.Series(dtype=float)
    return s[~s.index.duplicated(keep="last")]


def degisim(s):
    return s[s.diff().abs().fillna(1) > 1e-9]


def iste(yol):
    for taban in evds.ADRESLER:
        try:
            i = urllib.request.Request(taban + yol, headers={"key": evds.anahtar(), "User-Agent": "veri-paneli"})
            return json.loads(urllib.request.urlopen(i, timeout=60).read().decode())
        except Exception as e:
            print(taban[8:20], type(e).__name__, str(e)[:80])


def main():
    for g in ("bie_mkbrgn", "bie_bispolfaiz"):
        for x in iste(f"serieList/type=json&code={g}") or []:
            ad = x.get("SERIE_NAME", "")
            if g == "bie_mkbrgn" or "rkiye" in ad:
                print(g, x.get("SERIE_CODE"), ad[:80], x.get("START_DATE"), x.get("END_DATE"))
    for ara in ("TP.PY.P01.1H", "TP.PY.P02.1H", "TP.PY.P01.ON", "TP.PY.P02.ON", "TP.PY.P06.ON"):
        for x in iste(f"serieList/type=json&code={ara}") or []:
            print(ara, x.get("SERIE_NAME", "")[:90], x.get("START_DATE"))
    for kod in ("TP.PY.P02.1H", "TP.PY.P01.ON", "TP.PY.P02.ON", "TP.PY.P06.ON"):
        s = degisim(parcali(kod, 2002))
        print(kod, len(s), " ".join(f"{t:%y%m%d}:{v:g}" for t, v in s.items()))
    s = parcali("TP.APIFON4", 2010)
    a = s.resample("ME").last().dropna()
    print("APIFON4 ay sonu", f"{s.index[0]:%Y-%m-%d}", " ".join(f"{t:%y%m}:{v:g}" for t, v in a.items()))
    m = parcali("TP.TRY.MT06", 2002, 6)
    print("mevduat", len(m), f"{m.index[0]:%Y-%m-%d}", "en uzun boşluk", m.index.to_series().diff().dt.days.max(), " ".join(f"{t:%y%m}:{v:g}" for t, v in m.resample("QE").last().items()))


if __name__ == "__main__":
    main()
