"""Yalnız bilgi (1.1.2027): geçmişte sert yükseliş haftalarında canlı puanı yüksek hisseler geride mi kaldı, sonraki 3-12 ay ne oldu?

Tanımlar sonuç görülmeden: yükseliş = BIST 100'ün haftalık getirisi >= %6 (28-31.12.2026: +%6,5), iki olay arası en az 4 hafta.
Puan, olaydan önceki haftanın kapanışında, o gün önbellekte ilk KAP raporu olan en yeni dönemle (bazı haftalarda 1-2 çeyrek eski).
Yüksek = puanı olanların (en likit 100) en yüksek beşte biri. Fark = yüksek grubun ortalaması - puanlı hepsinin ortalaması.
Yükselen = o haftanın getirisi en yüksek beşte biri. Hisse, liste adı yazılmaz.
"""
import sys

import numpy as np
import pandas as pd

from src import adil_test as at
from src import canli_sepet_testi as cs
from src import genis_kur as gk
from src import genis_sepet_testi as gs
from src import genis_veri as gv


def main():
    v = gk.Veri()
    asil = v.yayin
    bellek = {}

    def yayin(k):
        if k not in bellek:
            bellek[k] = {a: x for a, x in asil(k).items() if x[0] and str(x[1]).isdigit() and
                         (pd.Timestamp(x[2]) < gv.YENI_BICIM_KARAR or v.rapor(k, (int(x[0]), int(x[1]))))}
        return bellek[k]
    v.yayin = yayin
    c = cs.Canli(v)
    r = gs.getiriler(v)
    idx = r.index
    x = gs._hafta(v.f["seri"]["XU100"], idx).pct_change(fill_method=None)
    print(f"Veri {idx[0].date()} - {idx[-1].date()}, {r.shape[1]} hisse, hafta {len(idx)}")

    def puanlar(t):
        yeni = t not in v.ev
        if yeni:
            v.ev[t] = [k for k in at.likit_evren(v.ort, v.hk, t, gv.LIKIT) if k in v.duz]
        try:
            return c.kesit(t), v.kesit(t)
        finally:
            if yeni:
                del v.ev[t]

    def beta(t, k):
        g = r.loc[:t].iloc[-52:]
        m = x.reindex(g.index)
        y = g.reindex(columns=k)
        return y.sub(y.mean()).mul(m - m.mean(), axis=0).sum() / ((m - m.mean()) ** 2).sum()

    olay, son = [], -99
    for i in range(len(idx)):
        if x.iloc[i] >= 0.06 and i - son >= 4 and idx[i - 1] >= pd.Timestamp("2016-04-01"):
            olay.append(i)
            son = i
    ufuk = {"3 ay": 13, "6 ay": 26, "12 ay": 52}
    S, T = [], []
    for i in olay:
        t0, t = idx[i - 1], idx[i]
        K, V = puanlar(t0)
        s = K["skor"].dropna()
        if len(s) < 50:
            print("atlandı", t.date(), len(s))
            continue
        w = r.loc[t].reindex(s.index)
        yuk = s.index[s.rank(pct=True) > 0.8]
        lis = list(cs.liste(K).index)
        b = beta(t0, s.index)
        vol = r.loc[:t0].iloc[-52:].reindex(columns=s.index).std() * 52 ** .5
        q = V["q"].reindex(s.index)
        sat = {"hafta": t.date(), "endeks": x.loc[t], "dip": (1 + x.fillna(0)).cumprod().pipe(lambda e: e.loc[t0] / e.loc[:t0].iloc[-52:].max() - 1), "n": len(s), "ort": w.mean(), "yuk": w[yuk].mean() - w.mean(), "liste": w[lis].mean() - w.mean() if lis else np.nan,
               "nlis": len(lis), "rho": s.rank().corr(w.rank()), "beta_yuk": b[yuk].mean(), "beta_hep": b.mean(),
               "beta_yuk_fark": (b[yuk].mean() - b.mean()) * x.loc[t]}
        for ad, h in ufuk.items():
            son_ = min(i + h, len(idx) - 1)
            if i + h <= len(idx) - 1:
                top = (1 + r.iloc[i + 1:son_ + 1].reindex(columns=s.index).fillna(0)).prod() - 1
                sat[ad] = top[yuk].mean() - top.mean()
                sat[ad + " liste"] = top[lis].mean() - top.mean() if lis else np.nan
                sat[ad + " ilk"] = top[w.index[w.rank(pct=True) > 0.8]].mean() - top.mean()
        S.append(sat)
        # yükselenlerin özelliği
        p = v.duz.loc[:t0]
        oz = pd.DataFrame({"büyüklük": V["pd"].reindex(s.index), "beta": b, "oynaklık": vol, "zarar": (V["net"].reindex(s.index) < 0).astype(float),
                           "PD/DD": V["pd"].reindex(s.index) / V["oz"].reindex(s.index), "zirveden düşüş": p.iloc[-1].reindex(s.index) / p.iloc[-52:].max().reindex(s.index) - 1,
                           "önceki 3 ay": p.iloc[-1].reindex(s.index) / p.iloc[-14].reindex(s.index) - 1, "puan": s})
        ilk = w.rank(pct=True) > 0.8
        T.append({a: oz[a].rank(pct=True)[ilk].mean() - oz[a].rank(pct=True)[~ilk].mean() for a in oz})
    S = pd.DataFrame(S).set_index("hafta")
    f = lambda a: f"{a*100:+.1f}"
    print(f"Olay {len(S)}: " + ", ".join(f"{d} {f(a.endeks)}/{f(a.yuk)}" for d, a in S.iterrows()))
    print(f"Olay haftası: endeks ort {f(S.endeks.mean())}, puanlı hepsi {f(S.ort.mean())}; yüksek puan farkı ort {f(S.yuk.mean())} ortanca {f(S.yuk.median())}, geride {int((S.yuk < 0).sum())}/{len(S)}; "
          f"liste farkı ort {f(S.liste.mean())}, geride {int((S.liste < 0).sum())}/{int(S.liste.notna().sum())}; rho ort {S.rho.mean():+.2f}")
    print(f"Beta: yüksek {S.beta_yuk.mean():.2f}, hepsi {S.beta_hep.mean():.2f}; betanın açıkladığı fark {f(S.beta_yuk_fark.mean())}")
    for ad in ufuk:
        d = S[[ad, ad + " liste", ad + " ilk"]].dropna(subset=[ad])
        print(f"Sonraki {ad} (n={len(d)}): yüksek puan farkı ort {f(d[ad].mean())} ortanca {f(d[ad].median())}, önde {int((d[ad] > 0).sum())}; liste ort {f(d[ad + ' liste'].mean())} ortanca {f(d[ad + ' liste'].median())}, önde {int((d[ad + ' liste'] > 0).sum())}; "
              f"o haftanın ilk yükselenleri ort {f(d[ad + ' ilk'].mean())} ortanca {f(d[ad + ' ilk'].median())}, önde {int((d[ad + ' ilk'] > 0).sum())}")
        o = [d.loc[d.index < pd.Timestamp('2021-01-01').date(), ad], d.loc[d.index >= pd.Timestamp('2021-01-01').date(), ad]]
        print(f"   2016-20: {f(o[0].mean())} (n={len(o[0])}), 2021-26: {f(o[1].mean())} (n={len(o[1])})")
    T = pd.DataFrame(T)
    for ad, m in (("endeks zirvesinden %10+ aşağıda", (S.dip <= -.10).values), ("diğer", (S.dip > -.10).values)):
        print(f"SONRADAN bakış, {ad}: n={m.sum()}, yüksek puan farkı ort {f(S.yuk[m].mean())} geride {int((S.yuk[m] < 0).sum())}, rho {S.rho[m].mean():+.2f}; yükselenlerde zirveden uzaklık {T['zirveden düşüş'][m].mean():+.2f}, büyüklük {T['büyüklük'][m].mean():+.2f}, oynaklık {T['oynaklık'][m].mean():+.2f}; "
              + "; ".join(f"{u} {f(S[u][m].mean())} önde {int((S[u][m] > 0).sum())}/{int(S[u][m].notna().sum())}" for u in ufuk))
    print("Yükselenlerin sıra farkı (0 = fark yok; + yüksek): " + "; ".join(f"{a} {T[a].mean():+.2f} (aynı yön {max((T[a] > 0).sum(), (T[a] < 0).sum())}/{len(T)})" for a in T))

    # Bütün haftalar: Ocak/Temmuz puanı sonraki karara kadar taşınır
    sat = []
    for a, b_ in zip(c.gunler, c.gunler[1:] + [idx[-1]]):
        s = c.kesit(a)["skor"].dropna()
        yuk = s.index[s.rank(pct=True) > 0.8]
        for t in idx[(idx > a) & (idx <= b_)]:
            w = r.loc[t].reindex(s.index)
            sat.append((x.loc[t], w[yuk].mean() - w.mean()))
    H = pd.DataFrame(sat, columns=["x", "f"]).dropna()
    for ad, m in (("<-4", H.x < -.04), ("-4..0", (H.x >= -.04) & (H.x < 0)), ("0..3", (H.x >= 0) & (H.x < .03)), ("3..6", (H.x >= .03) & (H.x < .06)), (">=6", H.x >= .06)):
        print(f"Bütün haftalar, endeks {ad}: n={m.sum()}, yüksek puan farkı ort {H.f[m].mean()*100:+.2f}, geride %{(H.f[m] < 0).mean()*100:.0f}")
    print(f"Bütün haftalar ortalama fark {H.f.mean()*100:+.2f}")


if __name__ == "__main__":
    sys.exit(main())
