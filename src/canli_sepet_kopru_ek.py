"""Köprünün eki: zarar filtresinin etkisi hangi hisselerden. Yalnız bilgi."""
from src.canli_sepet_kopru import *  # noqa: F401,F403
from src.canli_sepet_kopru import at, bs, bst, cs, gk, gs, gv, mt, np, pd, tt, yaz_satir, yeni_kesit


def main() -> int:
    """Kısa ek: zarar filtresi açıkken (B7) kaybolan getiri nereden geliyor? KTLEV elendi mi?"""
    v = gk.Veri()
    if not gk.kapi(v, lambda *_: None):
        print("KAPI KALDI")
        return 1
    c = cs.Canli(v)
    r, cik = gs.getiriler(v), gs.cikislar(v)
    nakit = gs.rakip_serileri(v, r)["KTV / mevduat"]
    R = gs.elde(r, cik, nakit, -0.30)
    idx, gun = R.index, [t for t in c.gunler if t < gs.BIT]
    sat, S6, S7, K7 = [], {}, {}, {}
    for i, t in enumerate(gun):
        c.kesit(t)
        g, asil, tt._deger = c.son_girdi, tt._deger, bs._deger
        try:
            f4 = {k: (mt.son4_faaliyet(c._eski(c.mali, k) or {}, *q) if (q := gv.aciklanan(v.yayin(k), t)) else []) for k in g.index}
        finally:
            tt._deger = asil
        g, ev = g.assign(_faal4=pd.Series(f4)), at.likit_evren(v.ort, v.hk, t, 100)
        d6, d7 = (yeni_kesit(c, t, g, ev, bayrak=True, sektor_trend=True, metal=True, zarar=z) for z in (False, True))
        S6[t], S7[t], K7[t] = cs.sepet(d6, c.is_sektoru, bst.sektor_siniri()), cs.sepet(d7, c.is_sektoru, bst.sektor_siniri()), d7
        a, b = idx[idx.get_loc(t) + 1], idx[idx.get_loc(gun[i + 1]) + 1] if i + 1 < len(gun) else idx[-1]
        w = (1 + R[(idx > a) & (idx <= b)]).prod() - 1
        for k in set(S6[t]) ^ set(S7[t]):
            sat.append((str(t.date()), k, "yalnız filtresiz" if k in S6[t] else "yalnız filtreli", round(float(w[k]), 2), [round(x / 1e6) for x in f4.get(k) or []]))
    d = pd.DataFrame(sat, columns=["t", "kod", "sepet", "getiri", "faal"])
    print("farklı seçim:", d.groupby("sepet")["getiri"].agg(["count", "mean", "median"]).round(3).to_dict("index"))
    u = d[d["sepet"] == "yalnız filtresiz"].groupby("kod")["getiri"].sum().sort_values(ascending=False)
    print("filtrenin eleyeceği en çok kazandıranlar:", u.head(6).round(2).to_dict(), "| faaliyet kârı verisi olmayan seçim payı", round(np.mean([not (f4 or []) for f4 in d["faal"]]), 2))
    for ad, S in (("filtresiz", S6), ("filtreli", S7)):
        for cikar in ((), ("KTLEV",)):
            R2 = R.copy()
            for k in cikar:
                R2[k] = nakit.reindex(idx).fillna(0.0)
            hav = {t: ([k for k in cs.havuz(d7) if d7.at[k, "likit30"]], [k for k in cs.havuz(d7) if not d7.at[k, "likit30"]]) for t, d7 in K7.items()} if ad == "filtreli" else None
            if hav:
                yaz_satir(f"B7 {ad} {cikar or ''}", R2, S, hav, nakit, c.is_sektoru, gs.BAS, gs.BIT)
    k = v.duz["KTLEV"].dropna()
    print("KTLEV düzeltilmiş zirve", str(k.idxmax().date()), "satış haftasına göre", round(float(k.max() / k["2026-07-10"]), 2), "18.12.2026 / satış", round(float(k.iloc[-1] / k["2026-07-10"]), 2))
    print(cs._sifrele(d.to_string()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
