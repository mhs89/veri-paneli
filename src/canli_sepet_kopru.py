"""Eski sonuç (%35,2 / rastgele %83) ile yeni sonuç (%49,0 / %99,8) arasındaki fark, adım adım; ileriye bakma aramaları.

Ara adımlar yalnız farkı açıklamak içindir: seçim, ayar ya da karar için KULLANILMAZ (ön kayıt canli_sepet_onarilmis değişmez).
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from src import adil_kiyas_testi as ak
from src import adil_test as at
from src import agirlik_testi as ag
from src import birlesik_strateji as bst
from src import bugunku_sepet as bs
from src import canli_sepet_testi as cs
from src import evren, metrikler, nominal, sektor_eslesme
from src import genis_kur as gk
from src import genis_sepet_testi as gs
from src import genis_veri as gv
from src import model_testi as mt
from src import temel_skor as ts
from src import temel_test as tt
from src import toplam_getiri as tg
from src import veri_kopyasi as vk

ADET = 500


def yaz_satir(ad, R, sec, havuz, nakit, sektor, bas, bit, donem=gs.DONEMLER, gecikme=1):
    """havuz: t -> (en likit 30'dan puanlı, diğer puanlı). Getiri %0,4 masrafla; yüzdelik masrafsız, iki kıyasla."""
    rng = np.random.default_rng(2026)
    p = lambda s, m: at.portfoy(R, s, nakit, m, gecikme=gecikme)

    def liq():
        o = {}
        for t, s in sec.items():
            a, b = havuz[t]
            n = sum(k in set(a) for k in s)
            x = list(rng.choice(a, n, replace=False)) if n else []
            x += list(rng.choice(b, len(s) - n, replace=False)) if len(s) > n else []
            o[t] = dict(zip(x, s.values()))
        return o

    def sek():
        o = {}
        for t, s in sec.items():
            h = havuz[t][0] + havuz[t][1]
            o[t] = dict(zip(gs.sektor_esli(list(s), h, {k: sektor.get(k) or "diğer" for k in h}, rng), s.values()))
        return o
    n, b0 = p(sec, 0.0), p(sec, 0.004)
    A, B = [p(liq(), 0.0) for _ in range(ADET)], [p(sek(), 0.0) for _ in range(ADET)]
    out = []
    for d, a, b in (("bütün", bas, bit),) + tuple(donem):
        a, b = max(a, n.index[0]), min(b, n.index[-1])
        q = at.yillik(n, a, b)
        x, z = (np.array([at.yillik(o, a, b) for o in l]) for l in (A, B))
        out.append(f"{d} {gs._y(at.yillik(b0, a, b))} (rast. {(x < q).mean()*100:.0f}, ort. {gs._y(np.median(x))}; sekt. {(z < q).mean()*100:.0f})")
    adet = np.mean([len(s) for s in sec.values()])
    pay = np.mean([sum(s.values()) for s in sec.values()])
    print(f"{ad}: {len(sec)} karar, {adet:.1f} hisse, hissede %{pay*100:.0f} | " + " | ".join(out), flush=True)


# ----------------------------------------------------------------- eski zincir (adil_kiyas A / bugunku_sepet)
def eski(c: cs.Canli, onarilmis: bool, bas, bit, nakit_yeni):
    v, paket = c.v, c.paket
    mali, pay0, harita = vk.al("model_mali", lambda: sys.exit("yok"))[0]
    ad = set(gv.AD_DEGISTI) if onarilmis else set()
    f = {k: x for k, x in paket["fiyatlar"].items() if len(x) and k not in ad}
    idx = paket["endeks"].index
    kap = pd.DataFrame({k: x["Close"] for k, x in f.items()}).reindex(idx)
    tut = pd.DataFrame({k: x["Close"] * x["Volume"] for k, x in f.items() if "Volume" in x}).reindex(index=idx, columns=kap.columns)
    ort = tut.rolling(26, min_periods=13).mean()
    kat = paket["katki"].reindex(index=idx, columns=kap.columns).fillna(0.0)
    verim, fo, kural = kat.rolling(52, min_periods=1).sum(), mt.fiyat_olculeri(kap, paket["endeks"]), ts.kurallari_oku()
    onceki: dict = {}
    for e in gv.AD_DEGISTI:
        onceki.setdefault(gk.yeni_ad(e), []).append(e)

    def deger(k, t):
        for a in [k, *onceki.get(k, [])]:
            if a in v.hk and t in v.hk.index and pd.notna(v.hk.at[t, a]):
                return v.piyasa_degeri(a, t)
    son, sec, hav, asil = kap.ffill().iloc[-1], {}, {}, tt._deger
    if onarilmis:
        tt._deger = bs._deger
    try:
        for t in ag.karar_tarihleri(idx, bas, min(bit, idx[-2])):
            e250, e100 = (at.likit_evren(ort, kap, t, n) for n in (mt.GENIS, mt.LIKIT))
            pay = {k: d * son[k] / kap.at[t, k] for k in e250 if (d := deger(k, t))} if onarilmis else pay0
            K = mt.kesit_skor(t, e250, c.mali if onarilmis else mali, pay, kap, fo, verim, harita, kural)
            e = [k for k in e100 if k in K.index]
            sec[t] = mt.sepet(K.loc[e], K["skor"], mt.ESIK_CANLI, mt.SEPET_CANLI, e100[:30])
            h = [k for k in e if pd.notna(K.at[k, "skor"])]
            hav[t] = ([k for k in h if k in e100[:30]], [k for k in h if k not in e100[:30]])
    finally:
        tt._deger = asil
    if onarilmis:
        n = nakit_yeni.reindex(idx).fillna(0.0)
        cik = {k: t for k, t in paket["cikislar"].items() if k not in ad}
        r = tg.toplam_getiri(ak.bosluklu_getiri(kap), kat)
        R = at.tutma_getirisi(r, {k: t for k, t in cik.items() if k in gv.BIRLESTI}, n, 0.0)
        b = {k: t for k, t in cik.items() if k not in gv.BIRLESTI and k in r}
        R[list(b)] = at.tutma_getirisi(r[list(b)], b, n, -0.30)
    else:
        from src import vergi
        faiz, _, fon, _ = vk.al("model_diger", lambda: sys.exit("yok"))[0]
        n = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
        R = at.tutma_getirisi(tg.toplam_getiri(ak.bosluklu_getiri(kap), kat), paket["cikislar"], n, -0.30)
    return R, sec, hav, n, harita


# ----------------------------------------------------------------- yeni kurgu, parçaları açılıp kapanabilir puan
def yeni_kesit(c: cs.Canli, t, G: pd.DataFrame, ev100, *, bayrak, sektor_trend, metal, zarar, sektorsuz=False):
    m = {k: {a: (None if (x is None or (isinstance(x, float) and np.isnan(x))) else x) for a, x in r.items()} for k, r in G.to_dict("index").items()}
    for k, x in m.items():
        x["sektor_grubu"] = "diğer" if sektorsuz else x["sektor_grubu"] if metal else evren.sektor_grubu(x["sektor"])
        if not bayrak:
            x["kirmizi_bayraklar"] = []
        if not sektor_trend or sektorsuz:
            x["makro_sektor_puani"] = None
        if zarar:
            x["faaliyet_kari_son4"] = x["_faal4"]
    gp = ts.goreceli_puanlar(pd.DataFrame.from_dict(m, orient="index"), min_grup=c.kurallar["skor"]["sektor_ici_min_hisse"])
    out = {}
    for i, k in enumerate(ev100):
        if k not in m or not m[k]["_tam"]:
            continue
        g = gp.loc[k].to_dict()
        p = ts.grup_puanlari({**m[k], "kirmizi_bayraklar": []}, g)
        r = ts.degerlendir(k, dict(m[k]), c.kurallar, g)
        gg, kar = m[k]["goreceli_guc_26h"], m[k]["_reel_kar"]
        out[k] = {"skor": r["skor"], "on_skor": sum(x if x is not None else 3.0 for x in (p["degerleme"], p["kalite"])), "deger_tuzagi": r["deger_tuzagi"],
                  "goreceli_guc_26h": gg, "likit30": i < 30, "bicak": bool(gg is not None and kar is not None and gg < 0 and m[k]["_ort"] == 0 and kar < 0)}
    d = pd.DataFrame.from_dict(out, orient="index")
    d["skor"] = pd.to_numeric(d["skor"], errors="coerce")
    return d


def sec_eski(d):
    """Eski testin seçimi: ön eleme, sektör sınırı ve tamamlama yok; 6 + 4, 1/10."""
    from src.tarama import spekulatif_mi

    s = d.loc[(d["skor"] >= 3.5) & ~d["bicak"] & ~spekulatif_mi(d), "skor"].sort_values(ascending=False, kind="mergesort")
    a, b = [k for k in s.index if d.at[k, "likit30"]][:6], [k for k in s.index if not d.at[k, "likit30"]][:4]
    return dict.fromkeys(a + b, 0.1)


def main() -> int:
    from src import canli_zarar_bilgi
    try:
        canli_zarar_bilgi.main()
    except Exception as e:
        print("canlı liste bilgisi:", type(e).__name__, str(e)[:200])
    v = gk.Veri()
    if not gk.kapi(v, lambda *_: None):
        print("KAPI KALDI")
        return 1
    c = cs.Canli(v)
    r, cik = gs.getiriler(v), gs.cikislar(v)
    nakit = gs.rakip_serileri(v, r)["KTV / mevduat"]
    R = gs.elde(r, cik, nakit, -0.30)
    BAS, BIT = gs.BAS, gs.BIT
    a, h, s, n, hr = eski(c, False, pd.Timestamp("2015-01-01"), pd.Timestamp("2025-12-31"), nakit)[0:5]
    R0, sec0, hav0, n0, har0 = a, h, s, n, hr
    yaz_satir("A0 eski test, eski veri 2015-2025", R0, sec0, hav0, n0, har0, pd.Timestamp("2015-01-01"), pd.Timestamp("2025-12-31"), ())
    R0, sec0, hav0, n0, har0 = eski(c, False, pd.Timestamp("2016-04-08"), BIT, nakit)
    yaz_satir("A1 aynısı, 2016-2026", R0, sec0, hav0, n0, har0, BAS, BIT)
    R1, sec1, hav1, n1, har1 = eski(c, True, pd.Timestamp("2016-04-08"), BIT, nakit)
    yaz_satir("A2 onarılmış piyasa değeri ve adlar (36,2 çizgisi)", R1, sec1, hav1, n1, har1, BAS, BIT)

    gun = [t for t in v.ev if t < BIT]
    G, EV = {}, {}
    for t in gun:
        c.kesit(t)
        g = c.son_girdi
        asil, tt._deger = tt._deger, bs._deger
        try:
            f4 = {}
            for k in g.index:
                q = gv.aciklanan(v.yayin(k), t)
                f4[k] = mt.son4_faaliyet(c._eski(c.mali, k) or {}, *q) if q else []
        finally:
            tt._deger = asil
        G[t], EV[t] = g.assign(_faal4=pd.Series(f4)), at.likit_evren(v.ort, v.hk, t, 100)
    en_cok = bst.sektor_siniri()
    oct_ = [t for t in gun if t in set(c.gunler)]

    def kos(ad, gunler, secici, gecikme=1, **o):
        K = {t: yeni_kesit(c, t, G[t], EV[t], **o) for t in gunler}
        sec = {t: secici(k) for t, k in K.items()}
        hav = {t: ([k for k in cs.havuz(d) if d.at[k, "likit30"]], [k for k in cs.havuz(d) if not d.at[k, "likit30"]]) for t, d in K.items()}
        yaz_satir(ad, R, sec, hav, nakit, c.is_sektoru, BAS, BIT, gecikme=gecikme)
        return K, sec
    canli = lambda d: cs.sepet(d, c.is_sektoru, en_cok)
    kapali = dict(bayrak=False, sektor_trend=False, metal=False, zarar=True)
    kos("B1 eski kural, KAP ilk raporları ve gerçek yayın günü", gun, sec_eski, **kapali)
    kos("B2 + metal eşya bölünmesi ve kırmızı bayraklar", gun, sec_eski, **{**kapali, "metal": True, "bayrak": True})
    kos("B3 + sektör trendi", gun, sec_eski, bayrak=True, sektor_trend=True, metal=True, zarar=True)
    kos("B4 zarar filtresi kapalı (canlıdaki gibi)", gun, sec_eski, bayrak=True, sektor_trend=True, metal=True, zarar=False)
    tam = dict(bayrak=True, sektor_trend=True, metal=True, zarar=False)
    kos("B5 + 40 aday, ilk 15, sektörden 2, tamamlama", gun, canli, **tam)
    K, S = kos("B6 yalnız Ocak ve Temmuz = ön kayıtlı test", oct_, canli, **tam)
    kos("B7 bilgi: B6, zarar filtresi çalışsaydı", oct_, canli, **{**tam, "zarar": True})
    kos("C1 arama: sektör bilgisi hiç yok (sıra, trend, sınır)", oct_, lambda d: cs.sepet(d, c.is_sektoru, None), **tam, sektorsuz=True)
    kos("C2 arama: işlem 5 hafta sonra", oct_, canli, gecikme=5, **tam)
    # ---- ileriye bakma ve sağ kalan yanlılığı
    yas, elle, duz, tavan, bin = [], 0, 0, [], 0
    el = set(sektor_eslesme.elle_esleme())
    g_ = v.k_gun.pct_change(fill_method=None)
    for t, s in S.items():
        gun_ = [d for d in v.k_gun.index if d <= R.index[R.index.get_loc(t) + 1]][-1]
        for k in s:
            q = gv.aciklanan(v.yayin(k), t)
            rp = v.rapor(k, q) or {}
            if rp.get("gun"):
                yas.append(((t - pd.Timestamp(rp["gun"])).days, k, str(t.date())))
            elle += k in el or gk.yeni_ad(k) in el
            ad = f"{k}|{gk.AN(q)}"
            duz += ad in gk.DONEM_KARI or ad in gk.GECEN_YIL
            x = g_.at[gun_, k] if k in g_ else np.nan
            if x >= 0.095:
                tavan.append(f"{k} {gun_.date()} {x:+.3f}")
            bin += 1
    print(f"seçim {bin}; rapor yaşı en az {min(yas)[:3]}, ortanca {np.median([y[0] for y in yas])} gün; elle sektör {elle}; elle düzeltilmiş kâr satırı {duz}; alım günü tavanda: {tavan}")
    cikan = set(cik) | set(gv.BIRLESTI)
    L = [(k in cikan, k in K[t].index) for t in oct_ for k in EV[t]]
    print(f"sağ kalan: en likit 100'de sonradan çıkan {sum(a for a, _ in L)} hisse-karar, bunlardan havuzda {sum(a and b for a, b in L)}; kalanlardan havuzda %{100*sum(b for a, b in L if not a)/max(sum(not a for a, _ in L),1):.0f}; "
          f"sepete girip sonra çıkan: {sorted({k for s in S.values() for k in s if k in cikan})}")
    k = v.k_gun["KTLEV"].dropna()
    z = k.pct_change()
    x = z["2025-07-11":"2026-07-10"]
    print(f"KTLEV resmi bülten: {[(str(d.date()), float(k[:d].iloc[-1])) for d in pd.to_datetime(['2025-07-11','2025-10-10','2026-01-09','2026-04-10','2026-07-10','2026-10-02','2026-12-18'])]}; işlem günü {len(x)}, "
          f"günlük en çok {x.max():+.3f} en az {x.min():+.3f}, tavan günü {(x > .095).sum()}, sermaye olayı {[(str(d.date()), c_) for d, c_ in v.olaylar('KTLEV').items() if d.year >= 2025]}, "
          f"sermaye {v.sermaye_yolu('KTLEV').loc['2025-07-11':].dropna().unique().tolist()}, günlük işlem ort. mn TL {v.v_gun['KTLEV']['2025-07-11':'2026-07-10'].mean()/1e6:.0f}")
    fk = {str(t.date()): (round(G[t].at["KTLEV", "fk"], 1), round(G[t].at["KTLEV", "pddd"], 1), v.rapor("KTLEV", gv.aciklanan(v.yayin("KTLEV"), t)).get("gun")) for t in oct_ if "KTLEV" in G[t].index and t >= pd.Timestamp("2025-01-01") and G[t].at["KTLEV", "fk"] is not None}
    print("KTLEV F/K, PD/DD, rapor günü:", fk)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
