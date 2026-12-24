"""Hisseye giriş yolları: azar azar almak, işaret beklemek, faizde kalmak (ön kayıt: giris_yollari). Yalnız bilgi.

    python -m src.giris_yollari   -> özet (tek koşu; veri kontrollerinden biri kalırsa hiçbir getiri hesaplanmaz)

Dal claude/giris-yollari, birleştirilmez. Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import pickle
import sys

import numpy as np
import pandas as pd

from src import giris_isaretleri as gi
from src import giris_yollari_veri as gv

UFUK, ONCE = 24, 3                  # ay: ölçüm süresi; başlangıç ilk indirimden kaç ay önce
UCRET, MASRAF = 0.0052, 0.004       # BIST 30 fonu yıllık ücreti; alış ve ileride satış masrafı, alışta düşülür
MEVDUAT_VERGI, KTV_VERGI = 0.15, 0.175
AYLIK, ISARET_A, ISARET_B = [0.10] * 6, (0.20, 0.20), (0.25, 0.25, 0.50)
AD = {"A": "Azar azar", "B": "İşaret beklemek", "C": "Faizde kalmak"}


# ----------------------------------------------------------------- seriler
def fon(bist30: pd.Series) -> pd.Series:
    gun = (bist30.index - bist30.index[0]).days
    return bist30 * (1 - UCRET) ** (gun / 365.25)


def faiz_degeri(v: dict, gun: pd.DatetimeIndex) -> pd.Series:
    """Faizde duran 1 TL: TL mevduat (haftalık ortalama faiz, üç ayda bir bileşik, %15 stopaj); 27.12.2021'den KTV (%17,5)."""
    hep = pd.date_range(gun[0], gun[-1])
    m = v["mevduat"]
    m = m.reindex(m.index.union(hep)).ffill().bfill().reindex(hep) / 100 * (1 - MEVDUAT_VERGI)
    r = (1 + m / 4) ** (4 / 365.25) - 1
    k = v["ktv"].reindex(v["ktv"].index.union(hep)).ffill().reindex(hep).pct_change(fill_method=None) * (1 - KTV_VERGI)
    r = r.where(hep <= v["ktv"].index[0], k)
    r.iloc[0] = 0.0
    return (1 + r).cumprod().reindex(gun)


def fiyat_duzeyi(tufe: pd.Series, gun: pd.DatetimeIndex) -> pd.Series:
    """TÜFE düzeyi: ayın değeri ay sonuna konur, aradaki günler oransal; son açıklanan aydan sonrası sabit."""
    s = np.log(pd.Series(tufe.to_numpy(), index=tufe.index + pd.offsets.MonthEnd(0)))
    s = s.reindex(s.index.union(pd.date_range(s.index[0], gun[-1]))).interpolate("time", limit_area="inside").ffill()
    return np.exp(s).reindex(gun)


# ----------------------------------------------------------------- yollar
def islem_gunu(gun: pd.DatetimeIndex, t: pd.Timestamp, sonra: bool = False) -> pd.Timestamp | None:
    i = gun.searchsorted(t, side="right" if sonra else "left")
    return gun[i] if i < len(gun) else None


def isaret_gunleri(o: dict, bas: pd.Timestamp, bit: pd.Timestamp) -> list[pd.Timestamp | None]:
    """Uygulamanın kendi kodu (giris_isaretleri.hesapla); alım işaretin göründüğü günden sonraki işlem günü kapanışında."""
    h = gi.hesapla(o["politika"], o["fonlama"], o["tufe"], bit.date(), baslangic=bas.date())
    out = []
    for x in h["isaretler"]:
        t = islem_gunu(o["gun"], pd.Timestamp(x["tarih"]), sonra=True) if x["geldi"] else None
        out.append(t if t is not None and t <= bit else None)
    return out


def alimlar(o: dict, bas: pd.Timestamp, bit: pd.Timestamp) -> dict[str, list[tuple[float, pd.Timestamp | None]]]:
    s = isaret_gunleri(o, bas, bit)
    artis = o["artis"][(o["artis"] > bas) & (o["artis"] <= bit)]
    dur = artis[0] if len(artis) else None
    a = []
    for i, w in enumerate(AYLIK):
        t = islem_gunu(o["gun"], bas + pd.DateOffset(months=i))
        a.append((w, t if t is not None and t <= bit and (dur is None or t < dur) else None))
    return {"A": a + list(zip(ISARET_A, s[:2])), "B": list(zip(ISARET_B, s)), "C": [(1.0, None)], "isaret": s, "dur": dur}


def yol(parca: list[tuple[float, pd.Timestamp | None]], f: pd.Series, r: pd.Series) -> pd.Series:
    """Her parça alım gününe kadar faizde, o günün kapanışından sonra fonda. f ve r aynı günlerin değeri."""
    top = pd.Series(0.0, index=f.index)
    for w, t in parca:
        n = r / r.iloc[0]
        if t is not None:
            n = n.where(n.index < t, n[t] * (1 - MASRAF) * f / f[t])
        top += w * n
    return top


def defter(parca, f: pd.Series, r: pd.Series) -> float:
    """yol() ile aynı hesap, gün gün nakit ve pay defteriyle (denetim için ayrı yazıldı); son değeri döner."""
    zarf, pay = [w for w, _ in parca], 0.0
    onceki = None
    for t in f.index:
        if onceki is not None:
            zarf = [z * r[t] / r[onceki] for z in zarf]
        for i, (_, g) in enumerate(parca):
            if g == t:
                pay += zarf[i] * (1 - MASRAF) / f[t]
                zarf[i] = 0.0
        onceki = t
    return sum(zarf) + pay * f.iloc[-1]


def olc(s: pd.Series, c: pd.Series, p: pd.Series) -> dict:
    g = s < c * (1 - 1e-9)
    uzun = max((len(x) for _, x in g[g].groupby((~g).cumsum()[g])), default=0)
    return {"son": 100 * float(s.iloc[-1]), "reel": 100 * float(s.iloc[-1] / (p.iloc[-1] / p.iloc[0])), "dusus": float((s / s.cummax() - 1).min()),
            "geride": float(g.mean()), "uzun_ay": uzun / 21, "oran": float(s.iloc[-1] / c.iloc[-1])}


def pencere(o: dict, bas: pd.Timestamp, ay: int = UFUK, denetle: bool = False) -> dict:
    son = bas + pd.DateOffset(months=ay)
    bit = o["gun"][o["gun"].searchsorted(son, side="right") - 1]
    tam = son <= o["gun"][-1]
    f, r, p = (o[k][bas:bit] for k in ("fon", "faiz", "duzey"))
    al = alimlar(o, bas, bit)
    y = {k: yol(al[k], f, r) for k in "ABC"}
    if denetle:
        for k in "ABC":
            assert abs(defter(al[k], f, r) / y[k].iloc[-1] - 1) < 1e-9, k
    return {"bas": bas, "bit": bit, "tam": tam, "al": al, "olcum": {k: olc(y[k], y["C"], p) for k in "ABC"},
            "fon": float(f.iloc[-1] / f.iloc[0]), "reel_faiz": o["reel"].asof(bas),
            "hissede": {k: sum(w for w, t in al[k] if t is not None) for k in "AB"}}


# ----------------------------------------------------------------- karar (ön kayıt)
def ustun(oranlar: list[float]) -> str:
    """x'in y'ye oranları: 'önde' ancak tam dönemlerin en az dörtte üçünde önde ve geometrik ortalama aynı yönde ise."""
    a = np.array(oranlar)
    g = float(np.exp(np.log(a).mean()))
    return "önde" if (a > 1).mean() >= 0.75 and g > 1 else "geride" if (a < 1).mean() >= 0.75 and g < 1 else "belirsiz"


def geo(a) -> float:
    return float(np.exp(np.log(np.asarray(a, dtype=float)).mean()))


# ----------------------------------------------------------------- hazırlık
def hazirla(v: dict) -> dict:
    e = gv.getiri_endeksleri(v)
    gun = e["BIST 30"].index
    p = gv.politika(v)
    hep = pd.date_range("2002-01-01", gun[-1])
    pg = p.reindex(p.index.union(hep)).ffill().reindex(hep)
    fon_m = pd.concat([pg[:"2010-12-31"], v["fonlama"]])     # fonlama maliyeti 2011'den yayımlanıyor; öncesi politika faizi
    d = p.diff()
    yil = gv.tufe_yillik(v)
    bilinen = gi._gunluk(gi._yayin(yil), hep)
    return {"gun": gun, "e": e, "fon": fon(e["BIST 30"]), "faiz": faiz_degeri(v, gun), "duzey": fiyat_duzeyi(gv.tufe_endeks(v), gun),
            "politika": p / 100, "fonlama": fon_m / 100, "tufe": yil, "artis": d[(d > 0) & (d.index != gv.TEKNIK)].index,
            "indirim": d[d < 0].index, "reel": pg / 100 - bilinen, "p": p}


def donem_listesi(p: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp | None]]:
    """Şubat 2002'den sonra başlayan dönemler: önceki yılların faizi günlük piyasa faizi, politika faizi değil."""
    return [(a, b) for a, b in gv.donemler(p[p.index >= pd.Timestamp("2001-10-04")]) if a >= pd.Timestamp("2006-06-08")]


def t(x) -> str:
    return "-" if x is None else f"{x:%d.%m.%y}"


def main() -> int:
    v = pickle.load(open(gv.DEPO / "veri.pkl", "rb"))
    k = gv.kontroller(v)
    kalan = [ad for ad, tamam, _ in k if not tamam]
    print(f"Veri kontrolü: {len(k) - len(kalan)}/{len(k)} geçti" + (f"; KALAN: {kalan}. Hesap yapılmadı." if kalan else ""))
    if kalan:
        return 1
    o = hazirla(v)
    dl = donem_listesi(o["p"])
    w = []
    print("\n1) İNDİRİM DÖNEMLERİ (100 TL, 24 ay, ilk indirimden 3 ay önce başlar)")
    for a, b in dl:
        x = pencere(o, islem_gunu(o["gun"], a - pd.DateOffset(months=ONCE)), denetle=True)
        w.append(x)
        m, s = x["olcum"], x["al"]["isaret"]
        print(f"* ilk indirim {t(a)}, dönem sonu {t(b)} | başlangıç {t(x['bas'])}, bitiş {t(x['bit'])}{'' if x['tam'] else ' (YARIM)'} | başta reel faiz {100 * x['reel_faiz']:.1f} | işaretler {t(s[0])} / {t(s[1])} / {t(s[2])} | aylık alım durdu {t(x['al']['dur'])} | hisseye geçen A %{100 * x['hissede']['A']:.0f} B %{100 * x['hissede']['B']:.0f} | fon {100 * x['fon']:.0f}")
        for y in "ABC":
            z = m[y]
            print(f"    {AD[y]:16s} son {z['son']:.1f} reel {z['reel']:.1f} düşüş %{100 * z['dusus']:.1f} faizin gerisinde günlerin %{100 * z['geride']:.0f}'i (en uzun {z['uzun_ay']:.0f} ay) faize oranı {z['oran']:.3f}")
    tam = [x for x in w if x["tam"]]
    A, B = [x["olcum"]["A"]["oran"] for x in tam], [x["olcum"]["B"]["oran"] for x in tam]
    AB = [a / b for a, b in zip(A, B)]
    print(f"\n2) KARAR ({len(tam)} tam dönem)")
    for ad, r in (("Azar azar / faiz", A), ("Beklemek / faiz", B), ("Azar azar / beklemek", AB)):
        print(f"  {ad}: önde {sum(x > 1 for x in r)}/{len(r)}, geo. ort. {geo(r):.3f}, ortanca {np.median(r):.3f}, en kötü {min(r):.3f}, en iyi {max(r):.3f} -> {ustun(r)}")
    for y in "ABC":
        print(f"  {AD[y]}: ortalama son {np.mean([x['olcum'][y]['son'] for x in tam]):.1f}, ortalama reel {np.mean([x['olcum'][y]['reel'] for x in tam]):.1f}, reel ortanca {np.median([x['olcum'][y]['reel'] for x in tam]):.1f}, reel en kötü {min(x['olcum'][y]['reel'] for x in tam):.1f}, en büyük düşüş %{100 * min(x['olcum'][y]['dusus'] for x in tam):.1f}, ort. geride %{100 * np.mean([x['olcum'][y]['geride'] for x in tam]):.0f}")

    print("\n3) HER AY BAŞLASAYDI (2002-02'den)")
    for ay in (24, 36):
        bas = [islem_gunu(o["gun"], g) for g in pd.date_range("2002-02-01", "2026-12-01", freq="MS")]
        z = [pencere(o, g, ay) for g in bas if g + pd.DateOffset(months=ay) <= o["gun"][-1]]
        yakin = lambda x: bool(((o["indirim"] > x["bas"]) & (o["indirim"] <= x["bas"] + pd.DateOffset(months=6))).any())
        gr = {"hepsi": z, "6 ay içinde indirim gelmedi": [x for x in z if not yakin(x)], "başta reel faiz >= 5 puan": [x for x in z if x["reel_faiz"] >= gi.ESIK]}
        for ad, q in gr.items():
            a, b = [x["olcum"]["A"]["oran"] for x in q], [x["olcum"]["B"]["oran"] for x in q]
            c = [i / j for i, j in zip(a, b)]
            print(f"  {ay} ay, {ad} ({len(q)} başlangıç): " + "; ".join(f"{n} önde %{100 * np.mean(np.array(r) > 1):.0f}, geo {geo(r):.3f}, en kötü {min(r):.3f}" for n, r in (("A/C", a), ("B/C", b), ("A/B", c)))
                  + f"; en büyük düşüş A %{100 * min(x['olcum']['A']['dusus'] for x in q):.0f} B %{100 * min(x['olcum']['B']['dusus'] for x in q):.0f}; reel ort. " + " / ".join(f"{np.mean([x['olcum'][y]['reel'] for x in q]):.0f}" for y in "ABC"))

    print("\n4) SEKTÖRLER: ilk indirimden önceki 6 ay, sonraki 6 ay, sonraki 12 ay (temettülü %, TL)")
    sek = {h: {ad: [] for ad in ("Banka", "Sanayi", "BIST 100", "Faiz")} for h in ("-6", "+6", "+12")}
    seri = {**{ad: o["e"][ad] for ad in ("Banka", "Sanayi", "BIST 100")}, "Faiz": o["faiz"]}
    for a, _ in dl:
        t0 = o["gun"][o["gun"].searchsorted(a) - 1]
        satir = []
        for h, ay in (("-6", -6), ("+6", 6), ("+12", 12)):
            u = t0 + pd.DateOffset(months=ay)
            if u > o["gun"][-1]:
                continue
            for ad, s in seri.items():
                x = float(s.asof(t0) / s.asof(u) - 1) if ay < 0 else float(s.asof(u) / s.asof(t0) - 1)
                sek[h][ad].append(x)
            satir.append(f"{h}: " + " ".join(f"{ad} {100 * sek[h][ad][-1]:.0f}" for ad in seri))
        print(f"  {t(a)} | " + " | ".join(satir))
    for h, d in sek.items():
        x = np.array(d["BIST 100"])
        for ad in ("Banka", "Sanayi"):
            f = (1 + np.array(d[ad])) / (1 + x) - 1
            print(f"  {h} {ad} - BIST 100: önde {int((f > 0).sum())}/{len(f)}, ortanca fark %{100 * np.median(f):.1f}")
        print(f"  {h} BIST 100 faizi geçti {int((x > np.array(d['Faiz'])).sum())}/{len(x)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
