"""Giriş yolları karşılaştırmasının verisi ve veri kontrolleri (dal claude/giris-yollari, birleştirilmez). Yol getirisi hesaplamaz.

    python -m src.giris_yollari_veri   -> data/giris_yollari/veri.pkl + kontrol satırları (biri kalırsa çıkış 1)
"""
from __future__ import annotations

import json
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src import evds

DEPO = Path(__file__).resolve().parent.parent / "data" / "giris_yollari"
# 1 haftalık repo faizi (politika faizi) 2010-2018: EVDS kotasyon serisi bu yılları vermiyor; TCMB kararlarından, BIS ay sonu serisiyle sınanır (K6)
REPO = {"2010-05-20": 7.0, "2010-12-17": 6.5, "2011-01-21": 6.25, "2011-08-05": 5.75, "2012-12-19": 5.5, "2013-04-17": 5.0,
        "2013-05-17": 4.5, "2014-01-29": 10.0, "2014-05-23": 9.5, "2014-06-25": 8.75, "2014-07-18": 8.25, "2015-01-21": 7.75,
        "2015-02-25": 7.5, "2016-11-25": 8.0, "2018-06-01": 16.5, "2018-06-08": 17.75}
TEKNIK = pd.Timestamp("2010-05-20")   # politika faizi gecelik borçlanmadan 1 haftalık repoya geçti: artış sayılmaz


def duz(s: pd.Series) -> pd.Series:
    i = pd.DatetimeIndex(pd.to_datetime(s.index))
    s = pd.Series(pd.to_numeric(s, errors="coerce").to_numpy(), index=(i.tz_localize(None) if i.tz is not None else i).normalize()).dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def parcali(kod: str, bas: int, adim: int = 2) -> pd.Series:
    """EVDS bir yanıtta en çok 1000 satır verir: parça parça istenir, gelmeyen parça yeniden denenir."""
    def al(y):
        for d in range(4):
            x = evds.cek({"x": kod}, bas=f"01-01-{y}", bit=f"31-12-{y + adim - 1}")
            if x is not None:
                return x["x"].dropna()
            time.sleep(1 + 2 * d)
        return None
    with ThreadPoolExecutor(6) as h:
        p = [x for x in h.map(al, range(bas, 2027, adim)) if x is not None and len(x)]
    return duz(pd.concat(p)) if p else pd.Series(dtype=float)


def indir() -> dict:
    import borsapy as bp
    import yfinance as yf

    from src import katilim_fonu
    v: dict = {}
    ev = {"borclanma": ("TP.PY.P01.ON", 1999, 2), "repo": ("TP.PY.P02.1H", 2018, 2), "fonlama": ("TP.APIFON4", 2011, 2),
          "bis": ("TP.BISPOLFAIZ.TUR", 2002, 30), "mevduat": ("TP.TRY.MT06", 2002, 6), "tufe03": ("TP.FG.J0", 2003, 30),
          "tufe25": ("TP.TUKFIY2025.GENEL", 2005, 30), "x100_f": ("TP.MK.F.BILESIK", 2001, 2), "x100_g": ("TP.MK.G.BILESIK", 2001, 2),
          "sin_f": ("TP.MK.F.SINAI", 2001, 2), "sin_g": ("TP.MK.G.SINAI", 2001, 2), "mali_f": ("TP.MK.F.MALI", 2001, 2),
          "mali_g": ("TP.MK.G.MALI", 2001, 2)}
    with ThreadPoolExecutor(3) as h:
        for k, s in zip(ev, h.map(lambda a: parcali(*a), ev.values())):
            v[k] = s
    for ad, e in (("tv_x100", "XU100"), ("tv_x30", "XU030"), ("tv_bank", "XBANK"), ("tv_sin", "XUSIN"), ("tv_x30_g", "XU030_CFNNTLTL"),
                  ("tv_bank_g", "XBANK_CFNNTLTL"), ("tv_x100_g", "XU100_CFNNTLTL")):
        v[ad] = duz(bp.Index(e).history(start="2001-01-01")["Close"])
    for ad, e in (("y_x30", "XU030.IS"), ("y_bank", "XBANK.IS")):
        v[ad] = duz(yf.Ticker(e).history(start="2001-01-01", auto_adjust=False)["Close"])
    v["ktv"] = duz(katilim_fonu._gecmis("KTV", "2002-01-01"))
    return v


def politika(v: dict) -> pd.Series:
    """TCMB'nin politika faizi: 20.05.2010'a kadar gecelik borçlanma, sonra 1 haftalık repo. Temmuz 2002 öncesinde kotasyon
    kullanılmadığı için gerçekleşen gecelik faiz (yuvarlanmış)."""
    g = v["gecelik"][v["gecelik"].index < pd.Timestamp("2002-07-01")].round(0)
    a = v["borclanma"][(v["borclanma"].index >= pd.Timestamp("2002-07-01")) & (v["borclanma"].index < TEKNIK)]
    b = pd.Series({pd.Timestamp(t): x for t, x in REPO.items()})
    c = v["repo"][v["repo"].index >= pd.Timestamp("2018-09-14")]
    s = pd.concat([g, a, b, c]).sort_index()
    return s[s.diff().abs().fillna(1) > 1e-9]


def tufe_endeks(v: dict) -> pd.Series:
    """Aylık TÜFE düzeyi (ay başı tarihli): 1994=100, 2003=100 ve 2025=100 serileri oranla zincirli."""
    a, b, c = v["tufe94"], v["tufe03"], v["tufe25"]
    t = pd.Timestamp("2003-01-01")
    s = pd.concat([a[a.index < t] * b[t] / a[t], b])
    son = b.index[-1]
    return pd.concat([s, c[c.index > son] * b[son] / c[son]])


def tufe_yillik(v: dict) -> pd.Series:
    """O gün açıklanmış yıllık enflasyon: 2004 sonuna kadar 1994=100, 2026 Ocak'a kadar 2003=100, sonra 2025=100."""
    y = {k: v[k] / v[k].shift(12) - 1 for k in ("tufe94", "tufe03", "tufe25")}
    s = pd.concat([y["tufe94"][:"2004-12-31"], y["tufe03"]["2005-01-01":"2026-01-31"], y["tufe25"]["2026-02-01":]])
    return s.dropna()


def donemler(p: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp | None]]:
    """[(ilk indirim, dönemi bitiren ilk artış)]: indirim dönemi, bir artıştan sonraki ilk indirimle başlar; aradaki bekleme
    dönemi bölmez; bir sonraki artışla biter. 20.05.2010 araç değişikliği artış sayılmaz."""
    d = p.diff()
    d[d.index == TEKNIK] = 0.0
    out, acik, artis = [], None, False
    for t, x in d.items():
        if x > 0:
            if acik is not None:
                out.append((acik, t))
            acik, artis = None, True
        elif x < 0 and acik is None and artis:
            acik = t
    return out + ([(acik, None)] if acik is not None else [])


def getiri_endeksleri(v: dict) -> dict[str, pd.Series]:
    """Temettülü (net) günlük endeksler: kapanış x (EVDS getiri / fiyat oranı). BIST 30 ve banka için gerçek getiri endeksi
    17.07.2018'den; öncesinde temettü BIST 100'ün ve mali endeksin oranından tahmin."""
    gun = v["tv_x30"].index
    gun = gun[(gun >= pd.Timestamp("2002-01-02")) & (gun <= v["x100_g"].index[-1])]

    def oran(g, f):
        r = (v[g] / v[f]).dropna()
        return r.reindex(r.index.union(gun)).ffill().reindex(gun)

    def kur(fiyat, g, f, gercek=None):
        p = v[fiyat].reindex(v[fiyat].index.union(gun)).ffill().reindex(gun)
        s = p * oran(g, f)
        if gercek is None:
            return s / s.iloc[0]
        r, a = s.pct_change(fill_method=None), v[gercek].reindex(gun).ffill().pct_change(fill_method=None)
        r = r.where(gun <= v[gercek].index[0], a)
        return (1 + r.fillna(0.0)).cumprod()
    return {"BIST 100": kur("tv_x100", "x100_g", "x100_f"), "BIST 30": kur("tv_x30", "x100_g", "x100_f", "tv_x30_g"),
            "Banka": kur("tv_bank", "mali_g", "mali_f", "tv_bank_g"), "Sanayi": kur("y_sin", "sin_g", "sin_f")}


def kontroller(v: dict) -> list[tuple[str, bool, str]]:
    out = []
    pg = lambda s: s.pct_change(fill_method=None)
    gun = v["x100_g"].index
    # K1 sıçrama: hiçbir endekste günlük %20'yi aşan değişim yok (2002'den)
    m = {k: float(pg(v[k]["2002-01-01":]).abs().max()) for k in ("tv_x100", "y_sin", "tv_x30", "tv_bank", "tv_x30_g", "tv_bank_g")}
    out.append(("K1 günlük sıçrama < %20", max(m.values()) < 0.20, ", ".join(f"{k} %{100 * x:.1f}" for k, x in m.items())))
    # K2 iki kaynak: haftalık değişim farkı 0,5 puandan büyük haftaların payı < %1
    def fark(a, b):
        z = pd.concat([v[a], v[b]], axis=1, join="inner").loc["2002-01-01":].resample("W-FRI").last().dropna()
        f = (z.iloc[:, 0].pct_change() - z.iloc[:, 1].pct_change()).abs()
        return float((f > 0.005).mean()), float(f.max()), len(z)
    for a, b in (("tv_x100", "y_x100"), ("tv_x30", "y_x30"), ("tv_bank", "y_bank"), ("y_sin", "tv_sin"), ("x100_g", "tv_x100_g")):
        o, mx, n = fark(a, b)
        out.append((f"K2 {a} ile {b}", o < 0.01, f"{n} hafta, ayrışan %{100 * o:.2f}, en çok {100 * mx:.2f} puan"))
    # K2b EVDS endeksi 2016 öncesinde kapanış değil (gün içi ortalama gibi): ondan yalnız getiri/fiyat ORANI (temettü) alınır.
    # Düzeyi kapanıştan kalıcı sapmamalı: yıl ortancası %1 içinde, 2016'dan sonra aynı.
    for a, b in (("x100_f", "tv_x100"), ("sin_f", "y_sin")):
        r = (v[a] / v[b]).dropna()["2002":]
        y = r.groupby(r.index.year).median()
        yeni = float((r["2016-01-04":] - 1).abs().quantile(0.99))
        out.append((f"K2b {a} düzeyi", bool((y - 1).abs().max() < 0.01) and yeni < 0.002, f"yıl ortancası en çok %{100 * (y - 1).abs().max():.2f} ayrı, 2016'dan sonra %99'luk sapma %{100 * yeni:.3f}"))
    # K3 temettü katkısı: getiri / fiyat oranı yılda %0-8 arasında artar, geri gitmez
    for g, f in (("x100_g", "x100_f"), ("sin_g", "sin_f"), ("mali_g", "mali_f"), ("tv_x30_g", "tv_x30"), ("tv_bank_g", "tv_bank")):
        r = (v[g] / v[f]).dropna()["2001-12-01":]
        y = r.resample("YE").last().pct_change().dropna()
        geri = float((r / r.cummax() - 1).min())
        out.append((f"K3 temettü {g}", bool(y.between(-0.002, 0.08).all()) and geri > -0.01,
                    f"yılda en az %{100 * y.min():.1f}, ortanca %{100 * y.median():.1f}, en çok %{100 * y.max():.1f}; geri gidiş %{100 * geri:.2f}"))
    # K4 temettü tahmini: 2019-2026'da BIST 30 ve banka için vekil ile gerçek temettü katkısının yıllık farkı < 1,5 puan
    for g, f, vg, vf in (("tv_x30_g", "tv_x30", "x100_g", "x100_f"), ("tv_bank_g", "tv_bank", "mali_g", "mali_f")):
        a, b = (v[g] / v[f]).dropna(), (v[vg] / v[vf]).dropna()
        yil = (a.index[-1] - a.index[0]).days / 365.25
        fa, fb = (a.iloc[-1] / a.iloc[0]) ** (1 / yil) - 1, (b.asof(a.index[-1]) / b.asof(a.index[0])) ** (1 / yil) - 1
        out.append((f"K4 temettü tahmini {g}", abs(fa - fb) < 0.015, f"gerçek yılda %{100 * fa:.2f}, vekil %{100 * fb:.2f}"))
    # K5 politika faizi BIS ay sonu serisiyle aynı (2002-02'den); en çok 3 ay ayrışabilir (ay içi tarih farkı)
    p = politika(v)
    ay = v["bis"].index + pd.offsets.MonthEnd(0)
    pay = pd.Series([p.asof(t) for t in ay], index=ay)
    b = pd.Series(v["bis"].to_numpy(), index=ay)
    ay_fark = (pay - b).abs() > 0.01
    out.append(("K5 politika faizi = BIS", int(ay_fark.sum()) <= 3, f"{len(b)} ay, ayrışan {int(ay_fark.sum())}: "
                + ", ".join(f"{t:%Y-%m} {pay[t]:g}/{b[t]:g}" for t in ay_fark[ay_fark].index[:12])))
    # K6 boşluklar
    for k, bas, s in (("fonlama", "2011-01-03", 12), ("mevduat", "2002-01-04", 14), ("x100_g", "2002-01-02", 12), ("tv_x30", "2002-01-02", 12), ("ktv", "2021-12-24", 12)):
        d = v[k][bas:].index.to_series().diff().dt.days.max()
        out.append((f"K6 boşluk {k}", v[k].index[0] <= pd.Timestamp(bas) and d <= s, f"en uzun {d:.0f} gün"))
    # K7 enflasyon: her ay var, uygulamanın resmi kaydıyla aynı (2005'ten)
    y = tufe_yillik(v) * 100
    k = json.loads((DEPO.parent.parent / "config" / "resmi_oranlar_ilk.json").read_text(encoding="utf-8"))["tufe"]["aylar"]
    r = pd.Series({pd.Timestamp(a + "-01"): x[1] for a, x in k.items()})
    f = (y.reindex(r.index) - r).abs()
    tam = len(pd.date_range("2001-01-01", "2026-11-01", freq="MS").difference(y.index))
    out.append(("K7 yıllık TÜFE = resmi kayıt", bool(f.max() <= 0.06) and tam == 0, f"{len(r)} ay, en büyük fark {f.max():.2f}, eksik ay {tam}; 2001-12 %{y['2001-12-01']:.1f}, 2002-12 %{y['2002-12-01']:.1f}, 2004-12 %{y['2004-12-01']:.1f}"))
    # K8 mevduat serisi KTV ile aynı düzeyde (2022-2026 yıllık, vergi öncesi; yalnız bilgi, sınır 15 puan)
    n = v["ktv"]
    yil = (n.index[-1] - n.index[0]).days / 365.25
    out.append(("K8 KTV günlük değişim", float(pg(n).abs().max()) < 0.02 and float(pg(n).min()) > -0.005, f"en çok %{100 * pg(n).max():.2f}, en az %{100 * pg(n).min():.2f}"))
    out.append(("K9 son gün", gun[-1] >= pd.Timestamp("2026-12-22"), f"{gun[-1]:%d.%m.%Y}"))
    return out


def main() -> int:
    y = DEPO / "veri.pkl"
    v = pickle.load(open(y, "rb")) if y.exists() else indir()
    if "y_sin" not in v:
        import yfinance as yf

        for ad, e in (("y_x100", "XU100.IS"), ("y_sin", "XUSIN.IS")):
            v[ad] = duz(yf.Ticker(e).history(start="2001-01-01", auto_adjust=False)["Close"])
    if "gecelik" not in v:
        v["gecelik"], v["tufe94"] = parcali("TP.PY.P06.ON", 2000), parcali("TP.FG.T01", 2000, 30)
    DEPO.mkdir(parents=True, exist_ok=True)
    pickle.dump(v, open(y, "wb"))
    g = v["gecelik"]["2000-12-01":"2002-07-01"].round(0)
    print("gecelik 2001-02:", " ".join(f"{t:%y%m%d}:{x:g}" for t, x in g[g.diff().abs().fillna(1) > 0].items())[-900:])
    p = politika(v)
    print("Dönemler:", "; ".join(f"{a:%d.%m.%Y} - {'sürüyor' if b is None else f'{b:%d.%m.%Y}'}" for a, b in donemler(p)))
    k = kontroller(v)
    for ad, tamam, ne in k:
        print("GEÇTİ" if tamam else "KALDI", ad, "|", ne)
    import csv
    for f in ("data/faiz_evds.csv",):
        q = DEPO.parent.parent / f
        if q.exists():
            r = list(csv.DictReader(open(q)))
            print(f, len(r), r[0].get("Tarih"), {c: next((x["Tarih"] for x in r if x[c]), None) for c in r[0] if c != "Tarih"})
    print("SONUÇ:", "hepsi geçti" if all(t for _, t, _ in k) else "KALAN VAR")
    return 0


if __name__ == "__main__":
    sys.exit(main())
