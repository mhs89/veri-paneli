"""Tek seferlik analiz (14.12.2026, Mustafa "dünya tarafı olumluya geçince mi bizde gecikiyoruz"), kural değil.
Ön kayıt config/on_kayit.yaml `dunya_gecikme` (tek sürüm). Özet raporlar/dunya_gecikme_ozet.txt (~12 satır).
Uygulamada hiçbir şey değişmez.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
OZET = KOK / "raporlar" / "dunya_gecikme_ozet.txt"
BAS, BIT = "2005-01-01", "2026-11-30"
YARILAR = (("2005", "2015"), ("2016", "2026"))


def indir() -> dict[str, pd.DataFrame]:
    import yfinance as yf

    veri = {}
    for kod in ("^GSPC", "EEM", "ACWI", "XU100.IS", "USDTRY=X"):
        d = yf.download(kod, start="2002-01-01", end="2026-12-01", auto_adjust=True, progress=False)
        if isinstance(d.columns, pd.MultiIndex):
            d.columns = d.columns.get_level_values(0)
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        veri[kod] = d[["Open", "Close"]].dropna(subset=["Close"])
    return veri


def nw_egim(x: pd.Series, y: pd.Series, gecikme: int = 5) -> tuple[float, float, int]:
    """OLS eğim ve Newey-West t."""
    d = pd.concat([x, y], axis=1).dropna()
    if len(d) < 50:
        return np.nan, np.nan, len(d)
    X = np.column_stack([np.ones(len(d)), d.iloc[:, 0].values])
    Y = d.iloc[:, 1].values
    b = np.linalg.lstsq(X, Y, rcond=None)[0]
    e = Y - X @ b
    XtX_i = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, gecikme + 1):
        w = 1 - L / (gecikme + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    V = XtX_i @ S @ XtX_i
    return float(b[1]), float(b[1] / np.sqrt(V[1, 1])), len(d)


def gunluk(v: dict) -> tuple[list[str], dict]:
    xu, kur = v["XU100.IS"].copy(), v["USDTRY=X"]["Close"]
    kap = xu["Close"]
    r = kap.pct_change()
    birim = r.abs() > 0.30
    ac_esit = (xu["Open"] - kap.shift(1)).abs() < 1e-9
    oran = ac_esit.groupby(xu.index.year).mean()
    kotu_yil = set(oran[oran > 0.20].index)
    acik_ok = ~xu.index.year.isin(kotu_yil) & (xu["Open"] > 0)
    tl = pd.DataFrame({
        "boşluk": (xu["Open"] / kap.shift(1) - 1).where(acik_ok & ~birim),
        "gün içi": (kap / xu["Open"] - 1).where(acik_ok),
        "gün": r.where(~birim),
    })
    kur_g = kur.reindex(xu.index).ffill()
    usd = (kap / kur_g).pct_change().where(~birim)
    tl["ertesi gün"] = tl["gün"].shift(-1)
    tl["gün $"] = usd
    tl["ertesi gün $"] = usd.shift(-1)
    tl = tl.loc[BAS:BIT]
    sonuc, sat = {}, []
    for dis in ("^GSPC", "EEM"):
        dr = v[dis]["Close"].pct_change()
        # u = d'den önceki son ABD işlem günü
        idx = dr.index.searchsorted(tl.index, side="left") - 1
        ru = pd.Series([dr.iloc[i] if i >= 0 else np.nan for i in idx], index=tl.index)
        parca = []
        for olc in tl.columns:
            b, t, n = nw_egim(ru, tl[olc])
            yar = [nw_egim(ru.loc[a:z], tl[olc].loc[a:z])[0] for a, z in YARILAR]
            sonuc[(dis, olc)] = (b, t, yar)
            parca.append(f"{olc} {b:.2f} (t {t:.1f}; {yar[0]:.2f}/{yar[1]:.2f})")
        buyuk = ru > 0.01
        ort = {o: tl[o][buyuk].mean() * 100 for o in ("boşluk", "gün içi", "ertesi gün")}
        sat.append(f"{'S&P 500' if dis == '^GSPC' else 'EEM'} t günü -> BIST t+1 eğim: " + "; ".join(parca))
        sat.append(f"  {'S&P' if dis == '^GSPC' else 'EEM'} > %1 günlerden sonra BIST ort.: boşluk %{ort['boşluk']:.2f}, "
                   f"gün içi %{ort['gün içi']:.2f}, ertesi gün %{ort['ertesi gün']:.2f} ({int(buyuk.sum())} gün)")
    kaps = f"Kapsam: {tl.index.min().date()} – {tl.index.max().date()}, {len(tl)} gün; açılış güvenilmez yıllar: " \
           f"{', '.join(map(str, sorted(kotu_yil))) or 'yok'} (boşluk/gün içi dışı); birim değişikliği günü {int(birim.sum())}."
    return [kaps] + sat, sonuc


def aylik(v: dict) -> tuple[list[str], dict]:
    def ay(s):
        return s.resample("ME").last()
    bist = ay(v["XU100.IS"]["Close"]) / ay(v["USDTRY=X"]["Close"])
    # sıfır atma: ay getirisi -%50'den kötüyse seviye 100 kat düzeltilir
    g = bist.pct_change()
    for t in g[g < -0.5].index:
        bist.loc[:t.normalize() - pd.Timedelta(days=1)] /= 100
    ileri1 = bist.shift(-1) / bist - 1
    ileri3 = bist.shift(-3) / bist - 1
    bust = bist > bist.rolling(10).mean()
    bkes = bust & ~bust.shift(1, fill_value=True)
    sat, sonuc = [], {}
    for dis in ("ACWI", "EEM"):
        s = ay(v[dis]["Close"])
        ust = s > s.rolling(10).mean()
        kes = (ust & ~ust.shift(1, fill_value=True)) & s.rolling(10).mean().notna()
        kes = kes.reindex(bist.index, fill_value=False).loc[:"2026-08-31"]
        aylar = kes[kes].index
        diger = kes[~kes].index
        d3 = ileri3.reindex(aylar).dropna(); o3 = ileri3.reindex(diger).dropna()
        d1 = ileri1.reindex(aylar).dropna(); o1 = ileri1.reindex(diger).dropna()
        gec = []
        bk = bkes[bkes].index
        for m in aylar:
            pen = [x for x in bk if abs((x.year - m.year) * 12 + x.month - m.month) <= 6]
            if pen:
                x = pen[0]
                gec.append((x.year - m.year) * 12 + x.month - m.month)
        med = float(np.median(gec)) if gec else np.nan
        fark3 = (d3.mean() - o3.mean()) * 100
        sonuc[dis] = (len(aylar), fark3, med)
        sat.append(f"{dis} olumlu dönüş {len(aylar)} kez ({aylar.min().date() if len(aylar) else '–'} – "
                   f"{aylar.max().date() if len(aylar) else '–'}): sonraki BIST $ 3 ay ort. %{d3.mean()*100:.1f} "
                   f"(medyan %{d3.median()*100:.1f}, pozitif %{(d3>0).mean()*100:.0f}) vs diğer aylar %{o3.mean()*100:.1f} "
                   f"(pozitif %{(o3>0).mean()*100:.0f}); 1 ay %{d1.mean()*100:.1f} vs %{o1.mean()*100:.1f}")
        sat.append(f"  BIST kendi 10 ay kesişmesi dönüşe göre (ay, + = sonra): {gec} medyan {med:+.1f}; "
                   f"eşleşmeyen {len(aylar) - len(gec)}")
    return sat, sonuc


def karar(g: dict, a: dict) -> list[str]:
    sat = []
    gec = []
    for olc in ("gün içi", "ertesi gün", "ertesi gün $"):
        b, t, yar = g[("^GSPC", olc)]
        if b > 0 and t >= 2 and all(y > 0 for y in yar):
            gec.append(olc)
    bos = g[("^GSPC", "boşluk")]
    sat.append(f"Günlük karar: {'GECİKME VAR (' + ', '.join(gec) + ')' if gec else 'gecikme yok'}; "
               f"boşluk eğimi {bos[0]:.2f} (t {bos[1]:.1f}) = açılışta normal tepki.")
    n, fark3, med = a["ACWI"]
    if n < 8:
        ak = f"örnek az ({n} dönüş), karar yok"
    else:
        ak = "GECİKME VAR" if fark3 >= 3 and med >= 1 else "gecikme yok"
    sat.append(f"Aylık karar (ACWI): {ak}; 3 ay fark {fark3:+.1f} puan, medyan gecikme {med:+.1f} ay.")
    return sat


def main() -> int:
    v = indir()
    eksik = [k for k, d in v.items() if d.empty or d.index.min() > pd.Timestamp("2008-06-30")]
    if eksik:
        sat = [f"Dünya gecikme analizi: VERİ HATASI, eksik/kısa seri: {', '.join(eksik)}. Sonuç yok."]
    else:
        gs, g = gunluk(v)
        as_, a = aylik(v)
        sat = ["Dünya olumluya dönünce BIST gecikiyor mu (ön kayıt dunya_gecikme, tek sürüm, kaynak yfinance; kural değil)."]
        sat += gs + as_ + karar(g, a)
    sat.append("Eğim: dış piyasa %1 → BIST %eğim. Parantez: t; 2005-15/2016-26 eğimleri. Yalnız analiz, uygulama "
               "değişmez. Yatırım tavsiyesi değildir.")
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
