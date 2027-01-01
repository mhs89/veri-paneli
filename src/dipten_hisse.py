"""Sert düşüşte al, %20 kârda sat: hisseler (ön kayıt: dipten_al_sat). Haftalık kapanış, en likit 100, borsadan çıkanlar dahil.

    python -m src.dipten_hisse   -> özet (hisse adı yazılmaz)
"""
import sys
from datetime import date

import numpy as np
import pandas as pd

from src import dipten_al_sat as d
from src import evren_gecmisi as eg
from src import genis_kur as gk
from src import genis_sepet_testi as gs

P, YER, ADET, TOHUM = d.HISSE, 10, 500, 2027


def portfoy(aday, LG, nk, ilk: int, masraf: float):
    """aday[i]: i haftasının kapanışında işaret veren sütunlar (likitlik sırasıyla); i+1 kapanışında alınır. 10 eşit yer, boş yer faizde."""
    n = len(LG)
    nakit, poz, seri, adet = 1.0, {}, np.ones(n), 0
    for i in range(ilk + 1, n):
        nakit *= 1 + nk[i]
        for k in list(poz):
            e, tutar = poz[k]
            g = np.exp(LG[i, k] - LG[e, k]) - 1
            if g >= P["hedef"] or i - e >= P["sure"]:
                nakit += tutar * (1 + min(g, P["hedef"])) * (1 - masraf / 2)
                del poz[k]
        top = nakit + sum(t * np.exp(LG[i, k] - LG[e, k]) for k, (e, t) in poz.items())
        for k in aday[i - 1]:
            if len(poz) >= YER:
                break
            if k in poz:
                continue
            t = min(top / YER, nakit)
            nakit -= t
            poz[k] = (i, t * (1 - masraf / 2))
            adet += 1
        seri[i] = nakit + sum(t * np.exp(LG[i, k] - LG[e, k]) for k, (e, t) in poz.items())
    seri[:ilk + 1] = 1.0
    return seri, adet


def main():
    v = gk.Veri()
    kayit = []
    if not gk.kapi(v, kayit.append):
        print("VERİ KAPISI KALDI, test koşmadı.\n" + "\n".join(x[:300] for x in kayit))
        return 1
    r, cik = gs.getiriler(v), gs.cikislar(v)
    rk = gs.rakip_serileri(v, r)
    faiz = rk["KTV / mevduat"]
    R = gs.elde(r, cik, faiz, -0.30)
    idx, kod = R.index, list(R.columns)
    duz = v.duz.reindex(columns=kod)
    dolu = duz.ffill().to_numpy()
    LG = np.log1p(R.to_numpy().clip(-.999)).cumsum(axis=0)
    nk = faiz.reindex(idx).fillna(0).to_numpy()
    LN = np.log1p(nk).cumsum()
    n, yer = len(idx), {k: j for j, k in enumerate(kod)}
    evgun = sorted(v.ev)
    likit = []                      # o hafta geçerli en likit 100 (son çeyrek kararı), likitlik sırasıyla, o hafta ve sonraki hafta fiyatı olan
    var = duz.notna().to_numpy()
    for i, t in enumerate(idx):
        g = [x for x in evgun if x <= t]
        likit.append([yer[k] for k in v.ev[g[-1]] if k in yer and var[i, yer[k]] and (i + 1 >= n or var[i + 1, yer[k]])] if g else [])
    ilk = next(i for i in range(n) if i >= P["bak"] and likit[i])
    S = {k: np.zeros((n, len(kod)), bool) for k in "AB"}
    Ld, yok, son = np.full((n, len(kod)), np.nan), [], {}
    Z = np.full((n, len(kod)), np.nan)
    for j in range(len(kod)):
        x = d.isaretler(dolu[:, j], P)
        S["A"][:, j], S["B"][:, j], Ld[:, j], Z[:, j] = x["A"], x["B"], x["L"], x["zirve"]
        yok += [(i, j, a) for i, a in x["yoklama"]]
        son[j] = x["son"]
    print(f"Veri kapısı geçti. {idx[ilk].date()} - {idx[-1].date()}, haftalık kapanış, {len(kod)} hisse ({len(cik)} borsadan çıkmış), temettü dahil.")
    sh, gn, dp = d.sonuc(LG, P)
    yol = {h: d.sonuc(LG, P, h) for h in (.10, .15, .20)}
    fz = np.full((n, len(kod)), np.nan)     # aynı sürede faiz
    for i in range(n):
        m = ~np.isnan(sh[i])
        fz[i, m] = np.exp(LN[i + sh[i, m].astype(int)] - LN[i]) - 1
    L = np.zeros((n, len(kod)), bool)
    for i in range(ilk, n):
        L[i, likit[i]] = True
    # endeksin ayrı düşüşleri (haftalık, zirvesinden %15)
    xu = gs._hafta(v.f["seri"]["XU100"], idx)
    dd = (xu / xu.rolling(53, min_periods=26).max() - 1).to_numpy()
    ep, acik, no = np.zeros(n, int), False, 0
    for i in range(n):
        if not acik and dd[i] <= -.15:
            acik, no = True, no + 1
        elif acik and dd[i] >= 0:
            acik = False
        ep[i] = no if acik else 0

    def satir(ad, M):
        i, j = np.nonzero(M[:-1])
        e = i + 1
        m = ~np.isnan(gn[e, j])
        i, j, e = i[m], j[m], e[m]
        g, f = gn[e, j], fz[e, j]
        al = {h: np.mean(yol[h][1][e, j] >= h) for h in yol}
        sr = {h: np.median(yol[h][0][e, j][yol[h][1][e, j] >= h]) for h in yol}
        kal = g < P["hedef"]
        ay = pd.Series(g - f).groupby([f"{idx[x]:%Y-%m}" for x in e]).agg(["sum", "count"])
        rng = np.random.default_rng(1)
        bs = [x["sum"].sum() / x["count"].sum() for x in (ay.iloc[rng.integers(0, len(ay), len(ay))] for _ in range(2000))]
        print(f"{ad}: {len(g)} işlem, {len(ay)} ayrı ay, {len(set(ep[i]) - {0})} endeks düşüşü | 13 haftada hedefe ulaşan: " +
              ", ".join(f"%{h*100:.0f} %{al[h]*100:.0f} (ortanca {sr[h]:.0f} hf)" for h in yol) +
              f" | yoldaki en derin kayıp ortanca {d.yaz(np.median(dp[e, j]))}, en kötü onda bir {d.yaz(np.quantile(dp[e, j], .1))} | %20'ye ulaşamayan {kal.sum()}: ortanca {d.yaz(np.median(g[kal]))}, ort {d.yaz(g[kal].mean())}, zararda %{(g[kal] < 0).mean()*100:.0f}"
              f" | işlem başı ort {d.yaz(g.mean())} ortanca {d.yaz(np.median(g))}, aynı sürede faiz {d.yaz(f.mean())}, fark {d.yaz((g - f).mean())} [{d.yaz(np.quantile(bs, .025))}; {d.yaz(np.quantile(bs, .975))}]")
        return i, j, e
    print("\nİŞLEMLER (masrafsız)")
    satir("Sıradan gün (her likit hisse, her hafta)", L)
    AD = {"A": "Düşünce al", "B": "Dönüşü gör, al"}
    sec = {k: S[k] & L for k in "AB"}
    for k in "AB":
        i, j, e = satir(AD[k], sec[k])
        if k == "B":
            alt = np.array([np.nanmin(dolu[a + 1:a + 14, b]) < Ld[a, b] for a, b in zip(i, j)])
            print(f"   dönüş göründükten sonra 13 haftada eski dibin altına inen: %{alt.mean()*100:.0f}; alış fiyatı dibin ortanca {d.yaz(np.median([dolu[b_, c] / Ld[a, c] - 1 for a, c, b_ in zip(i, j, e)]))} üstünde")
            y = [a for (q, c, a) in yok if L[q, c]]
            print(f"   eski dibe yeniden inen {len(y)} durumdan dönen %{np.mean([a == 'döndü' for a in y])*100:.0f}, önce kıran %{np.mean([a == 'kırıldı' for a in y])*100:.0f}")
    print("\nBÜTÜN YÖNTEM (10 eşit yer, boş yer faizde)")
    yil = (idx[-1] - idx[ilk]).days / 365.25
    orta = idx.searchsorted(pd.Timestamp("2022-01-01")) - 1
    y1, y2 = (idx[orta] - idx[ilk]).days / 365.25, (idx[-1] - idx[orta]).days / 365.25
    bol = lambda s: (d.yillik(s[-1] / s[ilk], yil), d.yillik(s[orta] / s[ilk], y1), d.yillik(s[-1] / s[orta], y2))
    dus = lambda s: (s[ilk:] / np.maximum.accumulate(s[ilk:]) - 1).min()
    for ad, x in (("Faiz (KTV / mevduat)", faiz), ("BIST 30 fonu", rk["BIST 30 fonu"]), ("BIST 100", rk["BIST 100"])):
        s = (1 + x.reindex(idx).fillna(0)).cumprod().to_numpy()
        print(f"{ad}: yıllık %{bol(s)[0]*100:.1f} (2021 sonuna kadar %{bol(s)[1]*100:.1f}, sonra %{bol(s)[2]*100:.1f}), en büyük düşüş {d.yaz(dus(s))}")
    fb = bol(np.exp(LN))
    for k in "AB":
        aday = [[c for c in likit[i] if sec[k][i, c]] for i in range(n)]
        o = {}
        for m in d.MASRAF:
            s, adet = portfoy(aday, LG, nk, ilk, m)
            o[m] = bol(s)
            if m == d.MASRAF[0]:
                ds = dus(s)
        rng = np.random.default_rng(TOHUM)
        say = np.array([len(a) for a in aday])
        ys = {"aynı haftalar": [], "rastgele zaman": []}
        for _ in range(ADET):
            kay = int(rng.integers(13, n - ilk - 13))
            sz = say.copy()
            sz[ilk:] = np.roll(say[ilk:], kay)
            for ad, w in (("aynı haftalar", say), ("rastgele zaman", sz)):
                q = [sorted(rng.choice(len(likit[i]), size=min(w[i], len(likit[i])), replace=False)) if w[i] and likit[i] else [] for i in range(n)]
                ys[ad].append(bol(portfoy([[likit[i][a] for a in x] for i, x in enumerate(q)], LG, nk, ilk, d.MASRAF[0])[0])[0])
        yz = {a: float(np.mean(np.array(b) < o[d.MASRAF[0]][0])) for a, b in ys.items()}
        en = min(yz.values())
        sart = all(o[m][0] > fb[0] for m in d.MASRAF) and min(o[d.MASRAF[0]][1] - fb[1], o[d.MASRAF[0]][2] - fb[2]) >= -.03
        kr = "ADAY" if en >= .99 and sart else "İZLEMEDE" if en >= .95 and sart else "ELENDİ"
        print(f"{AD[k]}: yıllık " + ", ".join(f"%{o[m][0]*100:.1f} (masraf %{m*100:.1f})" for m in d.MASRAF) + f"; 2021 sonuna kadar %{o[d.MASRAF[0]][1]*100:.1f}, sonra %{o[d.MASRAF[0]][2]*100:.1f}; en büyük düşüş {d.yaz(ds)}; {adet} işlem"
              f" | rastgele yüzdelik: " + ", ".join(f"{a} %{b*100:.1f} (ortanca %{np.median(ys[a])*100:.1f})" for a, b in yz.items()) + f" | faizi geçme şartı {'tuttu' if sart else 'TUTMADI'} -> {kr}")
    # bugün
    eg.arsiv_guncelle(bas=date(2026, 12, 18), bit=date(2026, 12, 31))
    a = eg.arsiv_oku(bas="2026-12-14").pivot_table(index="tarih", columns="kod", values="kapanis", aggfunc="last").ffill()
    t0 = a.index[a.index <= idx[-1]][-1]
    kat = a.iloc[-1] / a.loc[t0]
    bug, ck, yakin = [], 0, 0
    for j in likit[-1]:
        k = kod[j]
        q = kat.get(k, np.nan)
        if np.isnan(q) or q < .75 or q > 1.6:
            continue
        ck += 1
        seri = np.append(dolu[:, j], dolu[-1, j] * q)
        bug.append(seri[-1] / np.nanmax(seri[-53:]) - 1)
        yakin += bool(d.isaretler(seri, P)["B"][-5:].any())
    bug = np.array(bug)
    print(f"\nBUGÜN ({a.index[-1].date()}): likit {ck} hissenin {int((bug <= -P['dusus']).sum())}'i 52 hafta zirvesinden %30+ aşağıda (ortanca {d.yaz(np.median(bug))}); son 5 haftada 'dönüş' işareti veren {yakin}")
    print("Yatırım tavsiyesi değildir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
