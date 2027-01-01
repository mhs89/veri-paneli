"""Ek denetim: zirveden uzaklık ikinci kaynakla (bölünmeye göre düzeltilmiş) aynı mı; puan farkının ne kadarı beta, düşüş ve büyüklük."""
import io
import contextlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from src import yukselis_olcumu as yo


def main():
    tut = {}
    asil = pd.Series.groupby
    # ana ölçümün tablolarını yerelden almak için izleme
    import sys

    def iz(cer, olay, arg):
        if cer.f_code.co_name == "main" and cer.f_code.co_filename.endswith("yukselis_olcumu.py"):
            def ic(c, o, a):
                if o == "return":
                    tut.update({k: c.f_locals[k] for k in ("Z", "R", "E", "F", "U", "lik", "sg", "x", "b100") if k in c.f_locals})
                return ic
            return ic
    sys.settrace(iz)
    with contextlib.redirect_stdout(io.StringIO()):
        yo.main()
    sys.settrace(None)
    Z, R, E, F, U, sg, x, b100 = (tut[k] for k in ("Z", "R", "E", "F", "U", "sg", "x", "b100"))
    from src import veri
    t28, t31 = pd.Timestamp("2026-12-28"), pd.Timestamp("2026-12-31")

    def al(k):
        try:
            d = veri.fiyat_gecmisi(k, "2y")
            s = d[[c for c in d.columns if c.lower() in ("close", "kapanis")][0]]
            s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
            return k, s
        except Exception:
            return k, None
    with ThreadPoolExecutor(6) as h:
        P = {k: s for k, s in h.map(al, U) if s is not None and t28 in s.index and t31 in s.index}
    d = pd.DataFrame({"z2": {k: s[t28] / s.loc[:t28].iloc[-250:].max() - 1 for k, s in P.items()}, "r2": {k: s[t31] / s[t28] - 1 for k, s in P.items()},
                      "a6": {k: s[t28] / s.loc[:t28].iloc[-126] - 1 for k, s in P.items() if len(s.loc[:t28]) >= 126}})
    d["z1"], d["r1"], d["boy"], d["beta"], d["oyn"] = Z["zirveden uzaklık"], R["28-31"], Z["büyüklük (mr TL)"], Z["beta"], Z["oynaklık"]
    d["b100"] = b100
    print(f"ikinci kaynak {len(d)}/{len(U)}; getiri farkı 0,5 puandan çok {int(((d.r1-d.r2).abs() > .005).sum())}; zirveden uzaklık farkı 3 puandan çok {int(((d.z1-d.z2).abs() > .03).sum())}")
    print(f"endeks 28.12'de 250 günlük zirvesinden {x[t28]/x.loc[:t28].iloc[-250:].max()-1:+.3f}, 6 ay {x[t28]/x.loc[:t28].iloc[-126]-1:+.3f}")
    for ad, e in (("likit", d), ("BIST100", d[d.b100])):
        i = e.r1.rank(pct=True) > .8
        print(f"{ad}: zirveden uzaklık (düzeltilmiş) yükselen {e.z2[i].median():.2f} / geri kalan {e.z2[~i].median():.2f} rho {yo.sira(e.z2, e.r1):+.2f}; 6 ay {e.a6[i].median():.2f} / {e.a6[~i].median():.2f} rho {yo.sira(e.a6, e.r1):+.2f}")
        q = pd.qcut(e.z2, 4, labels=["en çok düşen", "2", "3", "zirveye en yakın"])
        print("   dörtlük: " + "; ".join(f"{a} ({e.z2[z.index].median():.2f}) ortanca {z.median()*100:+.1f} ort {z.mean()*100:+.1f} n={len(z)}" for a, z in e.r1.groupby(q, observed=True)))
        kb = e.boy < 25
        dz = e.z2 < e.z2.median()
        print("   " + "; ".join(f"{a} n={int(m.sum())} ortanca {e.r1[m].median()*100:+.1f}" for a, m in (("küçük+çok düşmüş", kb & dz), ("küçük+az düşmüş", kb & ~dz), ("büyük+çok düşmüş", ~kb & dz), ("büyük+az düşmüş", ~kb & ~dz))))
    s = sg[sg.tarih == "2026-12-28"].set_index("kod")["skor"].astype(float)
    e = d.join(s.rename("puan"), how="inner")
    print(f"puanlı {len(e)}: puan ile zirveden uzaklık rho {yo.sira(e.puan, e.z2):+.2f}, oynaklık {yo.sira(e.puan, e.oyn):+.2f}, büyüklük {yo.sira(e.puan, e.boy):+.2f}, beta {yo.sira(e.puan, e.beta):+.2f}, betası olmayan {int(e.beta.isna().sum())}")
    q = pd.qcut(e.puan.rank(method="first"), 3, labels=["d", "o", "y"])
    for a in "yod":
        m = q == a
        print(f"   {a}: zirveden uzaklık {e.z2[m].median():.2f}, büyüklük {e.boy[m].median():.0f}, beta {e.beta[m].mean():.2f}, getiri ort {e.r1[m].mean()*100:+.1f}")
    rng = np.random.default_rng(0)
    y, ds = e.r1.values, (q == "y").values
    dd = (q == "d").values
    f0 = y[ds].mean() - y[dd].mean()
    pr = np.mean([abs((z := rng.permutation(y))[ds].mean() - z[dd].mean()) >= abs(f0) for _ in range(5000)])
    print(f"yüksek-düşük fark {f0*100:+.1f}, karıştırma olasılığı {pr:.3f}")
    for ad, kol in (("yalnız puan", []), ("+beta", ["beta"]), ("+düşüş", ["z2"]), ("+beta+düşüş+büyüklük", ["beta", "z2", "boy"]), ("+oynaklık", ["oyn"])):
        X = e[["puan"] + kol].rank(pct=True).sub(.5).fillna(0)
        M = np.column_stack([np.ones(len(X)), X.values])
        k = np.linalg.lstsq(M, y, rcond=None)[0]
        er = y - M @ k
        iv = np.linalg.inv(M.T @ M)
        se = np.sqrt(np.diag(iv @ (M.T * er ** 2) @ M @ iv))
        print(f"   {ad}: puanın etkisi {k[1]*100:+.1f} (t {k[1]/se[1]:+.1f})")


if __name__ == "__main__":
    main()
