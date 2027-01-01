"""Sert düşüşte al, %10 kârda sat: BIST 100 (ön kayıt: dipten_al_sat). Günlük, 2002'den, temettülü endeks - fon ücreti.

    python -m src.dipten_endeks   -> özet
"""
import sys

import numpy as np
import pandas as pd

from src import dipten_al_sat as d
from src import giris_yollari as gy
from src import giris_yollari_veri as gv

P = d.ENDEKS


def simule(isr: np.ndarray, lg: np.ndarray, ln: np.ndarray, masraf: float):
    """İşaretin ertesi günü kapanışında alınır; elde varken gelen işaret sayılmaz. Birikimli log değer ve (alış, satış, kazanç, tam)."""
    n, c, islem, i = len(lg), np.diff(ln, prepend=ln[0]), [], 0
    gunler = np.nonzero(isr)[0]
    son = -1
    for g in gunler:
        e = g + 1
        if e >= n or g < son:
            continue
        w = np.exp(lg[e + 1:e + 1 + P["sure"]] - lg[e]) - 1
        v = np.nonzero(w >= P["hedef"])[0]
        if len(v):
            s, k, tam = e + 1 + v[0], P["hedef"], True
        elif len(w) == P["sure"]:
            s, k, tam = e + P["sure"], w[-1], True
        else:
            s, k, tam = n - 1, (w[-1] if len(w) else 0.0), False
        c[e + 1:s + 1] = np.diff(lg[e:s + 1])
        if len(v):
            c[s] = np.log1p(P["hedef"]) - (lg[s - 1] - lg[e])
        c[e] += np.log1p(-masraf / 2)
        if tam:
            c[s] += np.log1p(-masraf / 2)
        islem.append((e, s, k, tam))
        son = s
    return np.cumsum(c), islem


def main():
    v = gv.indir()
    import yfinance as yf
    for ad, e in (("y_x100", "XU100.IS"), ("y_sin", "XUSIN.IS")):
        v[ad] = gv.duz(yf.Ticker(e).history(start="2001-01-01", auto_adjust=False)["Close"])
    v["gecelik"], v["tufe94"] = gv.parcali("TP.PY.P06.ON", 2000), gv.parcali("TP.FG.T01", 2000, 30)
    k = gv.kontroller(v)
    # KTV geçmişi kaynakta 5 yıllık kayan pencere (ilk koşuda yalnız bu kaldı, getiri hesaplanmadı): faiz_degeri KTV'yi kendi ilk
    # gününden kullanır, öncesinde mevduat vardır; başlangıç 10.01.2022'yi geçmesin, boşluk sınırı (12 gün) aynı.
    t = v["ktv"]
    bos = t.index.to_series().diff().dt.days.max()
    k = [(a, t.index[0] <= pd.Timestamp("2022-01-10") and bos <= 12, f"ilk gün {t.index[0]:%d.%m.%Y}, {b}") if a == "K6 boşluk ktv" else (a, o, b) for a, o, b in k]
    print([b for a, _, b in k if a == "K6 boşluk ktv"])
    kalan = [(a, b) for a, t, b in k if not t]
    print(f"Veri kontrolü {len(k) - len(kalan)}/{len(k)}" + (f" KALAN {kalan}; hesap yapılmadı" if kalan else " geçti"))
    if kalan:
        return 1
    tr = gv.getiri_endeksleri(v)["BIST 100"]
    gun = tr.index
    c = v["tv_x100"].reindex(v["tv_x100"].index.union(gun)).ffill().reindex(gun).to_numpy()
    lg, ln = np.log(gy.fon(tr).to_numpy()), np.log(gy.faiz_degeri(v, gun).to_numpy())
    x = d.isaretler(c, P)
    n, ilk = len(gun), P["bak"]
    sh, gn, dp = d.sonuc(lg, P)
    yol = {h: d.sonuc(lg, P, h) for h in (.10, .15, .20)}
    dd = c / x["zirve"] - 1
    ep, acik, no = np.zeros(n, int), False, 0
    for i in range(ilk, n):
        if not acik and dd[i] <= -P["dusus"]:
            acik, no = True, no + 1
        elif acik and dd[i] >= 0:
            acik = False
        ep[i] = no if acik else 0
    T = lambda i: f"{gun[i]:%d.%m.%y}"
    print(f"{T(ilk)} - {T(n - 1)}, günlük kapanış; zirvesinden %15+ düşülen ayrı dönem {no}: " + ", ".join(f"{T(np.nonzero(ep == q)[0][0])} ({d.yaz(dd[ep == q].min())})" for q in range(1, no + 1)))

    def satir(ad, e):
        e = np.array([a for a in e if a < n and not np.isnan(gn[a])], int)
        g = gn[e]
        f = np.array([np.exp(ln[a + int(sh[a])] - ln[a]) - 1 for a in e])
        kal = g < P["hedef"]
        print(f"{ad}: {len(e)} | 3 ayda ulaşan: " + ", ".join(f"%{h*100:.0f} %{np.mean(yol[h][1][e] >= h)*100:.0f} (ortanca {np.median(yol[h][0][e][yol[h][1][e] >= h]) if (yol[h][1][e] >= h).any() else float('nan'):.0f} gün)" for h in yol) +
              f" | en derin kayıp ortanca {d.yaz(np.median(dp[e]))}, en kötü {d.yaz(dp[e].min())} | %10'a ulaşamayan {kal.sum()}: ortanca {d.yaz(np.median(g[kal])) if kal.any() else '-'}, ort {d.yaz(g[kal].mean()) if kal.any() else '-'}, zararda {int((g[kal] < 0).sum())}"
              f" | işlem başı ort {d.yaz(g.mean())}, aynı sürede faiz {d.yaz(f.mean())}, faizi geçen {int((g > f).sum())}")
    print("\nİŞLEMLER (masrafsız)")
    satir("Sıradan gün (her gün alınsa)", range(ilk, n))
    AD = {"A": "Düşünce al", "B": "Dönüşü gör, al"}
    yr = (gun[n - 1] - gun[ilk]).days / 365.25
    kes = [ilk, int(gun.searchsorted(pd.Timestamp("2015-01-01"))) - 1, n - 1]
    on = int(gun.searchsorted(pd.Timestamp("2017-01-01"))) - 1
    yl = lambda s, a, b: float(np.exp((s[b] - s[a]) / ((gun[b] - gun[a]).days / 365.25)) - 1)
    dort = lambda s: (yl(s, ilk, n - 1), yl(s, kes[0], kes[1]), yl(s, kes[1], kes[2]), yl(s, on, n - 1))
    dus = lambda s: np.expm1(s[ilk:] - np.maximum.accumulate(s[ilk:])).min()
    yz = lambda o: f"yıllık %{o[0]*100:.1f} (2014 sonuna kadar %{o[1]*100:.1f}, sonra %{o[2]*100:.1f}; son 10 yıl %{o[3]*100:.1f})"
    cikti = []
    fb = dort(ln)
    for k_ in "AB":
        isr = x[k_].copy()
        isr[:ilk] = False
        s, isl = simule(isr, lg, ln, d.MASRAF[0])
        o, o9 = dort(s), dort(simule(isr, lg, ln, d.MASRAF[1])[0])
        satir(AD[k_], [a for a, *_ in isl])
        print("   alış/sonuç: " + ", ".join(f"{T(a)} {d.yaz(g)}{'' if t else ' (açık)'}" for a, _, g, t in isl) + f" | ayrı düşüş {len({ep[a - 1] for a, *_ in isl} - {0})}")
        if k_ == "B":
            b = [i for i in np.nonzero(isr)[0] if i + P["sure"] < n]
            alt = [c[i + 1:i + 1 + P["sure"]].min() < x["L"][i] for i in b]
            y = [a for i, a in x["yoklama"] if i >= ilk]
            print(f"   bütün dönüş işaretleri {len(b)}: 3 ayda eski dibin altına inen {sum(alt)}; alış dibin ortanca {d.yaz(np.median([c[i + 1] / x['L'][i] - 1 for i in b]))} üstünde | eski dibe yeniden inen {len(y)}: dönen {y.count('döndü')}, önce kıran {y.count('kırıldı')}")
        r = []
        z = np.nonzero(isr)[0] - ilk
        for kay in range(1, n - ilk):
            q = np.zeros(n, bool)
            q[ilk + (z + kay) % (n - ilk)] = True
            w = simule(q, lg, ln, d.MASRAF[0])[0]
            r.append(yl(w, ilk, n - 1))
        pay = float(np.mean(np.array(r) < o[0]))
        sart = o[0] > fb[0] and o9[0] > fb[0] and min(o[1] - fb[1], o[2] - fb[2]) >= -.03 and o[3] > fb[3]
        ayri = len({ep[a - 1] for a, *_ in isl} - {0})
        kr = "ELENDİ" if pay < .95 or not sart else "KANIT AZ" if ayri < 10 else "ADAY" if pay >= .99 else "İZLEMEDE"
        cikti.append(f"{AD[k_]}: {yz(o)}, masraf %0,9 ile %{o9[0]*100:.1f}; en büyük düşüş {d.yaz(dus(s))}; hissede geçen süre %{100 * sum(b - a for a, b, *_ in isl) / (n - ilk):.0f} | rastgele zaman yüzdeliği %{pay*100:.1f} (ortanca %{np.median(r)*100:.1f}) | faiz şartı {'tuttu' if sart else 'TUTMADI'} -> {kr}")
    print("\nBÜTÜN YÖNTEM (işlem yokken faizde, masraf %0,4)")
    print(f"Hep faizde: {yz(fb)}\nHep BIST 100 fonu: {yz(dort(lg))}, en büyük düşüş {d.yaz(dus(lg))}")
    print("\n".join(cikti))
    a, L, R = x["son"]
    t26 = [(T(i), f"{c[i]:.0f}") for i in np.nonzero(x["B"])[0] if gun[i] >= pd.Timestamp("2026-06-01")]
    a26 = [(T(i), f"{c[i]:.0f}") for i in np.nonzero(x["A"])[0] if gun[i] >= pd.Timestamp("2026-06-01")]
    print(f"\nBUGÜN {T(n - 1)}: kapanış {c[-1]:.0f}, 1 yıllık zirve {x['zirve'][-1]:.0f}, uzaklık {d.yaz(dd[-1])}; düşüşün dibi {L:.0f}, aşama {a}; 2026'da düşüş işareti {a26}, dönüş işareti {t26}; yoklamalar {[(T(i), b) for i, b in x['yoklama'] if gun[i] >= pd.Timestamp('2026-06-01')]}")
    print(f"son 12 kapanış: " + " ".join(f"{gun[i]:%d.%m}:{c[i]:.0f}" for i in range(n - 12, n)))
    print("Yatırım tavsiyesi değildir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
