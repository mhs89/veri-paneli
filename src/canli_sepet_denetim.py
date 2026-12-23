"""Tek koşunun denetimi: ileriye bakma var mı, sonuç birkaç hisseye ya da fiyat hatasına mı dayanıyor? Yeni kural denemez."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import birlesik_strateji as bst
from src import canli_sepet_testi as cs
from src import genis_kur as gk
from src import genis_sepet_testi as gs
from src import genis_veri as gv
from src import model_testi as mt


def main() -> int:
    v = gk.Veri()
    c = cs.Canli(v)
    r, cik = gs.getiriler(v), gs.cikislar(v)
    nakit = gs.rakip_serileri(v, r)["KTV / mevduat"]
    R = gs.elde(r, cik, nakit, -0.30)
    idx, en_cok = R.index, bst.sektor_siniri()
    gun = [t for t in c.gunler if t < gs.BIT]
    sat, gec, fark = [], [], 0
    for i, t in enumerate(gun):
        k = c.kesit(t)
        s = cs.sepet(k, c.is_sektoru, en_cok)
        a = idx[idx.get_loc(t) + 1]
        b = idx[idx.get_loc(gun[i + 1]) + 1] if i + 1 < len(gun) else idx[-1]
        w = R[(idx > a) & (idx <= b)]
        kum = (1 + w).prod() - 1
        h = cs.havuz(k)
        for x in s:
            q = gv.aciklanan(v.yayin(x), t)
            rp = v.rapor(x, q) or {}
            if rp.get("gun") and pd.Timestamp(rp["gun"]) >= t:
                gec.append(f"{x} {t.date()} rapor {rp['gun']}")
            wk = w[x]
            ham = v.hk[x].reindex([a, b])
            sat.append({"t": str(t.date()), "kod": x, "skor": k.at[x, "skor"], "getiri": round(float(kum[x]), 2), "en_iyi_hafta": round(float(wk.max()), 2), "hafta": str(wk.idxmax().date()),
                        "ham_ilk": ham.iloc[0], "ham_son": ham.iloc[1], "duz_kat": round(float(v.duz[x].reindex([a, b]).ffill().iloc[1] / v.duz[x].reindex([a, b]).ffill().iloc[0]), 2),
                        **{p: k.at[x, p] for p in ("p_degerleme", "p_kalite", "p_bilanco", "p_trend_goreceli_guc", "p_makro_sektor")}})
        f2 = c.fiyat[c.fiyat.index <= t]
        fo2 = mt.fiyat_olculeri(f2, c.haftalik_endeks["XU100"].reindex(f2.index).ffill())
        fark += sum(not np.allclose(fo2[z].loc[t, h].astype(float), c.fo[z].loc[t, h].astype(float), equal_nan=True) for z in fo2)
        print(f"{t.date()} sepet {np.mean([kum[x] for x in s]):+.2f}, havuz ort. {kum[h].mean():+.2f}, havuz ortanca {kum[h].median():+.2f}, sepette {len(s)}")
    d = pd.DataFrame(sat)
    print("karardan sonra yayımlanmış rapor kullanılan:", len(gec), gec[:20])
    print("kesilmiş fiyatla değişen ölçü sayısı:", fark)
    ls = d.groupby("kod")["getiri"].agg(["count", "sum"]).sort_values("sum", ascending=False)
    print("en çok katkı:", (ls.head(12)["sum"] / d["getiri"].sum()).round(3).tolist(), "toplam seçim", len(d), "farklı hisse", len(ls))
    print(cs._sifrele(d.to_string()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
