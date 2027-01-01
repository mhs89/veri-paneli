"""Yalnız bilgi (1.1.2027): 28-31.12.2026 yükselişinde puanı yüksek hisseler geride mi kaldı, yükselenlerin ortak özelliği ne?

Tanımlar getiri görülmeden yazıldı. Fiyat: Borsa İstanbul günlük bülteni. Puan: 28.12 taraması (yükselişten önce), ay için 8.12.
Özellikler 28.12 kapanışında. Evren: canlı taramanın likit evreni. Yükselen = getirisi en yüksek beşte bir; geri kalanla kıyaslanır.
Puan, liste ve sepet adı yazılmaz; yalnız grup rakamı.
"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

D = Path("data")
p1 = lambda a: f"{a*100:+.1f}"


def sira(a, b):
    d = pd.concat([a, b], axis=1).dropna().rank()
    return d.iloc[:, 0].corr(d.iloc[:, 1])


def main():
    # 28.12 oranları (11:00 UTC öncesi son kayıt)
    h = subprocess.run(["git", "-C", "_kisisel", "log", "-1", "--before=2026-12-28T12:00:00Z", "--format=%H", "--", "data/oranlar.csv"], capture_output=True, text=True).stdout.strip()
    (D / "oranlar.csv").write_bytes(subprocess.run(["git", "-C", "_kisisel", "show", f"{h}:data/oranlar.csv"], capture_output=True).stdout)
    from src import canli_takip, evren, evren_gecmisi as eg, kap_denetimi, oranlar, temel_skor, veri
    o = pd.read_csv(D / "oranlar.csv", index_col="kod")
    print("oranlar günü", str(o["tarih"].max())[:10], o["veri_durumu"].value_counts().to_dict())
    o["tarih"] = date.today().isoformat()
    o.to_csv(D / "oranlar.csv")
    print("bülten", eg.arsiv_guncelle(bas=date(2026, 12, 21), bit=date(2026, 12, 31)))
    a = eg.arsiv_oku(bas="2025-11-01")
    F = a.pivot_table(index="tarih", columns="kod", values="kapanis", aggfunc="last")
    H = a.pivot_table(index="tarih", columns="kod", values="tutar", aggfunc="last")
    print("son günler", {str(t.date()): int(n) for t, n in F.tail(7).notna().sum(axis=1).items()})
    F = F.apply(lambda s: eg.sermaye_islemi_duzelt(s)[0].reindex(F.index))
    x = veri.endeks_gecmisi("XU100", "2y")
    x = x[[c for c in x.columns if c.lower() in ("close", "kapanis")][0]]
    x.index = pd.DatetimeIndex(x.index).tz_localize(None).normalize()
    print("XU100", {str(t.date()): round(float(b)) for t, b in x.loc["2026-12-08":"2026-12-31"].iloc[[0, -5, -4, -3, -2, -1]].items()})
    t8, t25, t28, t31 = (pd.Timestamp(f"2026-12-{g:02d}") for g in (8, 25, 28, 31))
    R = {"28-31": F.loc[t31] / F.loc[t28] - 1, "25-31": F.loc[t31] / F.loc[t25] - 1, "8-31": F.loc[t31] / F.loc[t8] - 1}
    E = {"28-31": x[t31] / x[t28] - 1, "25-31": x[t31] / x[t25] - 1, "8-31": x[t31] / x[t8] - 1}
    g = F.loc[t28:t31].pct_change(fill_method=None).iloc[1:]
    sinir = g.abs().max() > 0.105
    print("günlük sınırı aşan (sermaye işlemi olabilir, çıkarıldı):", int(sinir.sum()))

    ev = evren.evren_verisi(tanilama=False)
    kur = temel_skor.kurallari_oku()
    ayar = kur.get("tarama", {})
    lik = ev[((ev["hacim_3a_mn_usd"].fillna(0) >= ayar.get("min_hacim_mn_usd", 1.0)) & (ev["piyasa_degeri_mn_tl"].fillna(0) >= ayar.get("min_piyasa_degeri_mn_tl", 5000))) | ev["bist100"]]
    gp = temel_skor.goreceli_puanlar(lik, min_grup=kur.get("skor", {}).get("sektor_ici_min_hisse", 5))
    G = {k: temel_skor.grup_puanlari(lik.loc[k].to_dict(), gp.loc[k].to_dict()) for k in lik.index}
    engel = set(kap_denetimi.engelliler())
    U = [k for k in lik.index if k in F and pd.notna(R["28-31"].get(k)) and not sinir.get(k, True) and k not in engel]
    print(f"likit evren {len(lik)}, ölçülen {len(U)}, BIST 100 üyesi {int(lik['bist100'].reindex(U).sum())}, KAP engelli {len(set(lik.index) & engel)}")
    gun = F.pct_change(fill_method=None)
    xg = x.pct_change().reindex(gun.index)

    def ozellik(t):
        w = gun.loc[:t].iloc[-250:]
        m = xg.reindex(w.index)
        y = w[U]
        b = y.sub(y.mean()).mul(m - m.mean(), axis=0).sum() / ((m - m.mean()) ** 2).sum()
        p = F.loc[:t, U]
        d = pd.DataFrame({"beta": b.where(y.count() > 120), "oynaklık": (y.iloc[-60:].std() * 250 ** .5), "zirveden uzaklık": p.iloc[-1] / p.iloc[-250:].max() - 1,
                          "önceki 1 ay": p.iloc[-1] / p.iloc[-22] - 1, "önceki 6 ay": p.iloc[-1] / p.iloc[-126] - 1, "TL hacim (20g)": H.loc[:t, U].iloc[-20:].mean()})
        return d
    Z = ozellik(t28)
    oo = o.reindex(U)
    Z["büyüklük (mr TL)"] = oo["piyasa_degeri"] / (1e9 if oo["piyasa_degeri"].median() > 1e8 else 1e3)
    Z["PD/DD"] = pd.to_numeric(lik["pddd"].reindex(U), errors="coerce")
    Z["FD/FAVÖK"] = pd.to_numeric(lik["fd_favok"].reindex(U), errors="coerce").where(lambda s: s > 0)
    Z["zarar"] = (pd.to_numeric(oo["net_soy"], errors="coerce") < 0).astype(float)
    Z["ROE"] = pd.to_numeric(lik["roe"].reindex(U), errors="coerce")
    Z["net borç/FAVÖK"] = pd.to_numeric(lik["net_borc_favok"].reindex(U), errors="coerce")
    Z["değerleme puanı"] = pd.Series({k: G[k]["degerleme"] for k in U}, dtype=float)
    Z["kalite puanı"] = pd.Series({k: G[k]["kalite"] for k in U}, dtype=float)
    Z["değer+kalite"] = Z["değerleme puanı"].fillna(3) + Z["kalite puanı"].fillna(3)
    Z["yabancı payı"] = pd.to_numeric(lik["yabanci_payi"].reindex(U), errors="coerce")
    Z["yabancı 1a değişim*"] = pd.to_numeric(lik["yabanci_degisim_1a_puan"].reindex(U), errors="coerce")
    Z["hacim artışı*"] = H.loc[pd.Timestamp("2026-12-29"):t31, U].mean() / Z["TL hacim (20g)"]
    b100 = lik["bist100"].reindex(U).astype(bool)

    # ---- 1. puan
    sg = pd.read_csv(D / "skor_gecmisi.csv")
    sp = lambda g: sg[sg["tarih"] == g].set_index("kod")["skor"].astype(float)

    def puan_kiyas(ad, s, pen, Zt):
        r = R[pen]
        s = s[[k for k in s.index if k in U and pd.notna(r.get(k))]]
        q = pd.qcut(s.rank(method="first"), 3, labels=["düşük", "orta", "yüksek"])
        gr = {a: r[s.index[q == a]] for a in ("yüksek", "orta", "düşük")}
        b = Zt["beta"]
        print(f"[{ad}, {pen}] endeks {p1(E[pen])}; puanlı {len(s)} ort {p1(r[s.index].mean())} ortanca {p1(r[s.index].median())}; likit evren ortanca {p1(r[U].median())} ort {p1(r[U].mean())}; BIST100 üyeleri ortanca {p1(r[U][b100].median())} ort {p1(r[U][b100].mean())}")
        print("   " + "; ".join(f"{a} n={len(z)} ort {p1(z.mean())} ortanca {p1(z.median())} endeksi geçen {int((z > E[pen]).sum())} beta {b[z.index].mean():.2f} oynaklık {Zt['oynaklık'][z.index].median():.2f}" for a, z in gr.items()) + f"; rho {sira(s, r[s.index]):+.2f}")
        art = r[s.index] - b[s.index] * E[pen]
        print(f"   beta düşülünce rho {sira(s, art):+.2f}; yüksek {p1(art[gr['yüksek'].index].mean())} düşük {p1(art[gr['düşük'].index].mean())}")
    puan_kiyas("puan 28.12", sp("2026-12-28"), "28-31", Z)
    puan_kiyas("puan 21.12", sp("2026-12-21"), "28-31", Z)
    puan_kiyas("puan 28.12", sp("2026-12-28"), "25-31", Z)
    puan_kiyas("puan 08.12", sp("2026-12-08"), "8-31", ozellik(t8))

    def grup(ad, kod, pen):
        r = R[pen].reindex([k for k in kod if k in F and not sinir.get(k, True)]).dropna()
        print(f"   {ad} {pen}: n={len(r)} ort {p1(r.mean())} ortanca {p1(r.median())} en az {p1(r.min())} en çok {p1(r.max())} endeksi geçen {int((r > E[pen]).sum())}, beta {Z['beta'].reindex(r.index).mean():.2f}")
    from src import sirket_raporu as sr
    esik = sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
    for g_, pen in (("2026-12-28", "28-31"), ("2026-12-21", "28-31"), ("2026-12-14", "8-31"), ("2026-12-08", "8-31")):
        l = pd.read_csv(D / "takip" / f"liste_{g_}.csv")
        l = l[l["skor"].astype(float) >= esik]
        k, _ = canli_takip.bicak_ayir(l)
        grup(f"takip listesi {g_}", list(k["kod"]), pen)
    dj = sorted((D / "birlesik").glob("dengeleme_*.json"))
    son = json.loads(dj[-1].read_text())
    hs = next((son[a] for a in ("hisseler", "sepet", "hisse_sepeti") if a in son), None)
    if hs:
        kod = [z["kod"] if isinstance(z, dict) else z for z in (hs if isinstance(hs, list) else hs.keys())]
        for pen in ("28-31", "8-31"):
            grup(f"kâğıt sepet ({dj[-1].stem[-10:]})", kod, pen)
    else:
        print("   sepet alanları", list(son))

    # ---- 2. yükselenler
    r = R["28-31"][U]
    for ad, K in (("likit evren", U), ("BIST 100", [k for k in U if b100[k]])):
        rr = r[K]
        ilk = rr.rank(pct=True) > 0.8
        A, B = rr.index[ilk], rr.index[~ilk]
        print(f"[{ad}] yükselen {len(A)} ort {p1(rr[A].mean())}, geri kalan {len(B)} ort {p1(rr[B].mean())}")
        for s in Z:
            z = Z.loc[K, s]
            m = (lambda q: f"%{q.mean()*100:.0f}") if s == "zarar" else (lambda q: f"{q.median():.2f}")
            n = z.notna().sum()
            rho = sira(z, rr)
            print(f"   {s}: {m(z[A])} / {m(z[B])}  rho {rho:+.2f} t {rho*np.sqrt((n-2)/(1-rho**2)):+.1f} (n={n})")
        bb = Z["beta"]
        print(f"   beta payı: fark {p1(rr[A].mean()-rr[B].mean())}, betanın açıkladığı {p1((bb[A].mean()-bb[B].mean())*E['28-31'])}")
        # birlikte
        ad_ = ["beta", "büyüklük (mr TL)", "zirveden uzaklık", "önceki 1 ay", "önceki 6 ay", "PD/DD", "zarar", "değer+kalite"]
        X = Z.loc[K, ad_].rank(pct=True).sub(0.5)
        X["zarar"] = Z.loc[K, "zarar"] - Z.loc[K, "zarar"].mean()
        X = X.fillna(0)
        M = np.column_stack([np.ones(len(X)), X.values])
        y = rr.clip(rr.quantile(.01), rr.quantile(.99)).values
        kat, *_ = np.linalg.lstsq(M, y, rcond=None)
        e = y - M @ kat
        iv = np.linalg.inv(M.T @ M)
        se = np.sqrt(np.diag(iv @ (M.T * e ** 2) @ M @ iv))
        r2 = 1 - e.var() / y.var()
        print(f"   birlikte (en düşükten en yükseğe puan): " + "; ".join(f"{a} {p1(c)} (t {c/s_:+.1f})" for a, c, s_ in zip(ad_, kat[1:], se[1:])) + f"; R2 {r2:.2f}, yalnız beta R2 {X['beta'].corr(pd.Series(y, X.index))**2:.2f}")
    bd = pd.cut(Z["büyüklük (mr TL)"], [0, 10, 25, 75, 1e9], labels=["<10", "10-25", "25-75", ">75"])
    print("büyüklük mr TL: " + "; ".join(f"{a} n={len(z)} ortanca {p1(z.median())}" for a, z in r.groupby(bd, observed=True)))
    bd = pd.qcut(Z["beta"], 4, labels=["1", "2", "3", "4"])
    print("beta dörtlük: " + "; ".join(f"{a} ({Z['beta'][z.index].mean():.2f}) {p1(z.mean())}" for a, z in r.groupby(bd, observed=True)))
    sk = r.groupby(lik["sektor_grubu"].reindex(U)).agg(["median", "size"])
    print("sektör ortanca: " + "; ".join(f"{a} {p1(z['median'])} ({int(z['size'])})" for a, z in sk[sk["size"] >= 5].sort_values("median", ascending=False).iterrows()))
    print("en çok yükselen 20: " + ", ".join(f"{a} {p1(b)}" for a, b in r.sort_values(ascending=False).head(20).items()))
    print("BIST100 en çok 15: " + ", ".join(f"{a} {p1(b)}" for a, b in r[b100].sort_values(ascending=False).head(15).items()))
    # ağırlıklı endeks katkısı: büyükler
    for a, z in (("gün " + str(t.date()), gun.loc[t, U]) for t in gun.loc[pd.Timestamp("2026-12-29"):t31].index):
        print(f"   {a}: likit ortanca {p1(z.median())}, endeks {p1(xg[t])}" if False else f"   {a}: likit ortanca {p1(z.median())}")


if __name__ == "__main__":
    sys.exit(main())
