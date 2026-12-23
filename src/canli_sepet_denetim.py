"""Tek koşunun denetimi 2: fiyatlar Yahoo ile tutuyor mu, sonuç birkaç hisseye mi dayanıyor? Kural ve karar değişmez; yalnız bilgi."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import adil_test as at
from src import birlesik_strateji as bst
from src import bugunku_sepet as bs
from src import canli_sepet_testi as cs
from src import genis_kur as gk
from src import genis_sepet_testi as gs


def main() -> int:
    v = gk.Veri()
    c = cs.Canli(v)
    r, cik = gs.getiriler(v), gs.cikislar(v)
    nakit = gs.rakip_serileri(v, r)["KTV / mevduat"]
    R = gs.elde(r, cik, nakit, -0.30)
    idx = R.index
    gun = [t for t in c.gunler if t < gs.BIT]
    K = {t: c.kesit(t) for t in gun}
    S = {t: cs.sepet(K[t], c.is_sektoru, bst.sektor_siniri()) for t in gun}
    # (1) Yahoo: her seçimin dönem getirisi (bölünmeye göre düzeltilmiş kapanış, temettüsüz)
    import yfinance as yf

    kod = sorted({gk.yeni_ad(k) for s in S.values() for k in s})
    y = yf.download([f"{k}.IS" for k in kod], start="2016-03-25", end="2026-12-22", auto_adjust=False, progress=False)["Close"]
    y.columns = [str(x).replace(".IS", "") for x in y.columns]
    y.index = pd.DatetimeIndex(y.index).tz_localize(None)
    y = y.resample("W-FRI").last()
    n = ok = 0
    kotu, puan = [], []
    for i, t in enumerate(gun):
        a, b = idx[idx.get_loc(t) + 1], idx[idx.get_loc(gun[i + 1]) + 1] if i + 1 < len(gun) else idx[-1]
        for k in S[t]:
            e = gk.yeni_ad(k)
            z = y[e].reindex([a, b]) if e in y else pd.Series([np.nan, np.nan])
            d = v.duz[k].loc[:b].ffill().iloc[-1] / v.duz[k].loc[:a].ffill().iloc[-1]
            if z.isna().any():
                continue
            n += 1
            f = d / (z.iloc[1] / z.iloc[0]) - 1
            ok += abs(f) <= 0.03
            if abs(f) > 0.03:
                kotu.append(f"{k} {a.date()} bizde {d-1:+.2f}, Yahoo {z.iloc[1]/z.iloc[0]-1:+.2f}")
    print(f"Yahoo: {n}/{sum(map(len, S.values()))} seçim karşılaştırıldı, %3 içinde {ok}; tutmayan {len(kotu)}: {kotu[:40]}")
    # (2) yoğunlaşma: en çok kazandıran hisse(ler) herkes için (sepet ve rastgele) fona çevrilince
    kat = {}
    for i, t in enumerate(gun):
        a, b = idx[idx.get_loc(t) + 1], idx[idx.get_loc(gun[i + 1]) + 1] if i + 1 < len(gun) else idx[-1]
        for k in S[t]:
            kat[gk.yeni_ad(k)] = kat.get(gk.yeni_ad(k), 0.0) + 0.1 * float((1 + R.loc[(idx > a) & (idx <= b), k]).prod() - 1)
    sira = sorted(kat, key=kat.get, reverse=True)
    print("en çok katkı:", [(k, round(kat[k], 2)) for k in sira[:8]], "toplam", round(sum(kat.values()), 2))
    for ad, cikar in (("olduğu gibi", []), (f"{sira[0]} fonda", sira[:1]), ("ilk 3 fonda", sira[:3]), ("ilk 5 fonda", sira[:5])):
        R2 = R.copy()
        for k in R2.columns:
            if gk.yeni_ad(k) in cikar:
                R2[k] = nakit.reindex(idx).fillna(0.0)
        rng = np.random.default_rng(cs.TOHUM)
        s = at.portfoy(R2, S, nakit, 0.0)
        A = [at.portfoy(R2, {t: cs.rastgele_sepet(S[t], K[t], rng) for t in gun}, nakit, 0.0) for _ in range(cs.ADET)]
        B = [at.portfoy(R2, {t: cs.sektorlu_sepet(S[t], K[t], c.is_sektoru, rng) for t in gun}, nakit, 0.0) for _ in range(cs.ADET)]
        for dn, a, b in (("bütün dönem", gs.BAS, gs.BIT),) + tuple(gs.DONEMLER):
            a = max(a, s.index[0])
            q = at.yillik(s, a, b)
            x, z = (np.array([at.yillik(o, a, b) for o in l]) for l in (A, B))
            print(f"{ad} | {dn}: sepet {gs._y(q)}, rastgele %{(x < q).mean()*100:.1f} (ortanca {gs._y(np.median(x))}, %5-%95 {gs._y(np.quantile(x, .05))}-{gs._y(np.quantile(x, .95))}), sektör eşli %{(z < q).mean()*100:.1f} (ortanca {gs._y(np.median(z))}, %5-%95 {gs._y(np.quantile(z, .05))}-{gs._y(np.quantile(z, .95))})")
    # (3) daha önce görülen yaklaşık çizgiyle yıl yıl fark (ikisi de zaten koşulmuş seri)
    s, e = at.portfoy(R, S, nakit, 0.004), bs.seri(v, R, nakit)
    yy = lambda x: x.groupby(x.index.year).last().pct_change().round(2).dropna().to_dict()
    print("yıllar, yeni kurgu:", yy(s))
    print("yıllar, eski yaklaşık çizgi:", yy(e))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
