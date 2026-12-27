"""Adil değerin dayandığı İş Yatırım çok yıllık ortalamaları doğru mu? (ön kayıt: on_kayit.yaml, tarihsel_ortalama; yalnız test dalı)

    python -m src.tarihsel_ortalama evren              -> bugünkü tarama + hisse listesi + eksik KAP raporları (oran hesaplamaz)
    python -m src.tarihsel_ortalama indir <parça> <n>  -> eksik KAP ilk raporları ve HisseTekil fiyat/sermaye
    python -m src.tarihsel_ortalama kapi               -> haftalık oranlar ve veri kapısı (İş Yatırım'la kıyas YAZMAZ)
    python -m src.tarihsel_ortalama sonuc              -> kapı geçtiyse kıyas
"""
from __future__ import annotations

import copy
import json
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_aralik as aa, genis_kur as gk, genis_veri as gv, kap_bilanco as kb, kap_denetimi as kd, nominal, oranlar as orn, tms29

D = Path("cikti")
_e = Path("eski/haftalik.pkl")
ESKI_S = set(pickle.load(open(_e, "rb"))["S"]) if _e.exists() else set()
SON, BAS5 = pd.Timestamp("2026-12-25"), pd.Timestamp("2021-12-24")
SINIR = {"fk": 40.0, "fd": 25.0}
ISY_AD = {"fk": "fk_tarihsel_ort", "fd": "fd_favok_tarihsel_ort"}
AN = gk.AN
KRD = {"KRDMA": 240.3e6, "KRDMB": 119.5e6, "KRDMD": 780.2e6}
yaz = lambda *a: print(*a, flush=True)  # noqa: E731


def adlar(k: str) -> list[str]:
    """Kodun kendisi ve eski adları."""
    out, ekle = [k], [k]
    while ekle:
        x = ekle.pop()
        for e, y in gv.AD_DEGISTI.items():
            if y == x and e not in out:
                out.append(e); ekle.append(e)
    return out


def liste() -> dict:
    return gv.liste_oku()


def yayin(l: dict, k: str) -> dict:
    out = {}
    for a in reversed(adlar(k)):
        out.update(l.get(a) or {})
    return out


def ceyrek_gun(l: dict) -> dict:
    """Dönem -> ilk yayın günü."""
    out: dict = {}
    for y, c, g in l.values():
        if y and c and str(c).isdigit():
            q = (int(y), int(c))
            out[q] = min(out.get(q, g), g)
    return out


# ------------------------------------------------------------------ 1. evren
def is_evren() -> None:
    from src import evren as evm
    ham = evm.evren_verisi(tanilama=False, hesap_oranlar=False)
    ev = orn.evrene_uygula(ham, orn.oku())
    ev["sektor"] = ev["sektor"].fillna(ev.index.to_series().map(evm.sektor_haritasi()))
    ev["resmi_sektor"] = ev["sektor"]
    alt = aa.alt_sektor_haritasi()
    ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    hacim = pd.to_numeric(ev["hacim_3a_mn_usd"], errors="coerce")
    ev["likit"] = hacim >= aa.LIKIT_MIN_MN_USD
    D.mkdir(exist_ok=True)
    l = kd.liste_guncelle({}, date(2026, 12, 18), date(2026, 12, 25))
    (gv.DEPO / "liste_ek.json").write_text(json.dumps(l))
    (D / "liste_ek.json").write_text(json.dumps(l))
    ls, var = liste(), gv.kap_oku()
    from src import finans_adil as fa
    aday, eksik = [], []
    for k in ev.index[ev["likit"]]:
        g, uye = aa.grup_uyeleri(k, ev, alt)
        if g is None or fa.finans_mi(g) or g in aa.YALNIZ_PDDD:
            continue
        cg = ceyrek_gun(yayin(ls, k))
        if k in ESKI_S or not [g_ for q, g_ in cg.items() if g_ < "2024-12-20"]:
            continue
        aday.append(k)
        for q in cg:
            if q >= (2020, 4) and not any(var.get(f"{a}|{AN(q)}") for a in adlar(k)):
                eksik.append((k, q))
    pickle.dump({"ev": ev, "aday": aday, "eksik": sorted(eksik, key=lambda x: (x[1], x[0]), reverse=True)}, open(D / "evren.pkl", "wb"))
    yaz("evren", len(ev), "likit", int(ev["likit"].sum()), "5 yıl önce raporu olan aday", len(aday), "eksik KAP raporu", len(eksik),
        "2021/3 sonrası", sum(q >= (2021, 3) for _, q in eksik), "oran_kaynak", ev["oran_kaynak"].value_counts().to_dict())
    n = [k for k in aday if nominal.listede_mi(k)]
    yaz("N", len(n), n)
    yaz("kendi geçmişi", [k for k in aday if sum(bool(ev["likit"].get(u)) or u == k for u in aa.grup_uyeleri(k, ev, alt)[1]) < aa.GRUP_MIN])


# ------------------------------------------------------------------ 2. indirme
ISY = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil"


def _tekil(k: str) -> pd.DataFrame:
    import httpx
    from src import kap_anlasma as ka
    parca = []
    for a, b in ((2017, 2019), (2020, 2022), (2023, 2024), (2025, 2026)):
        def al():
            r = httpx.get(ISY, params={"hisse": k, "startdate": f"01-01-{a}", "enddate": f"31-12-{b}"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            return r.json()["value"]
        parca += ka._yeniden(al, deneme=4, bekle=3)
        time.sleep(0.3)
    d = pd.DataFrame(parca)
    if d.empty:
        return d
    d = d.rename(columns={"HG_KAPANIS": "ham", "SERMAYE": "sermaye", "PD": "pd", "HGDG_KAPANIS": "duz"})
    d["gun"] = pd.to_datetime(d["HGDG_TARIH"], format="%d-%m-%Y")
    return d[["gun", "ham", "duz", "sermaye", "pd"]].drop_duplicates("gun").sort_values("gun").assign(kod=k)


def is_indir(p: int, n: int) -> None:
    e = pickle.load(open(D / "evren.pkl", "rb"))
    hata, t = [], []

    def al(k):
        try:
            return _tekil(k)
        except Exception as x:
            hata.append(f"{k} {type(x).__name__}")
            return pd.DataFrame()
    with ThreadPoolExecutor(2) as h:
        t = [x for x in h.map(al, e["aday"][p::n]) if len(x)]
    pd.concat(t).to_pickle(D / f"tekil_{p}.pkl")
    l, depo, kh, basla = liste(), {}, 0, time.monotonic()

    def indir(no):
        time.sleep(1.2)
        return kd._duzelt(kb.indir(no))
    benim = e["eksik"][p::n]
    ardisik = 0
    for k, q in benim:
        try:
            depo[f"{k}|{AN(q)}"] = kd.dene(lambda: gv.ilk_rapor(yayin(l, k), q, indir), kez=3, bekle=20)
            ardisik = 0
        except Exception:
            kh, ardisik = kh + 1, ardisik + 1
        if ardisik >= 5 or time.monotonic() - basla > 40 * 60:
            break
    (D / f"kap3_{p}.json").write_text(json.dumps(depo))
    yaz(f"indir {p}/{n}: fiyat {len(t)} hisse, hata {hata}; KAP istenen {len(benim)}, denenen {len(depo) + kh}, okunan {sum(bool(v) for v in depo.values())}, "
        f"hata {kh}, tanınmayan {[a for a, v in depo.items() if not v][:12]}; {time.monotonic() - basla:.0f} sn")


# ------------------------------------------------------------------ 3. haftalık oranlar
class Oran:
    def __init__(self):
        if not tms29.yuklu_mu() and not tms29.yukle():
            sys.exit("TÜFE yüklenemedi")
        e = pickle.load(open(D / "evren.pkl", "rb"))
        self.ev, self.aday, self.l = e["ev"], e["aday"], liste()
        self.kap = {a: v for a, v in gv.kap_oku().items() if v}
        for y in sorted(D.rglob("kap3_*.json")):
            self.kap.update({a: v for a, v in json.loads(y.read_text()).items() if v})
        f = pd.concat([pd.read_pickle(y) for y in sorted(D.rglob("tekil_*.pkl"))])
        self.f = {k: g.set_index("gun").sort_index() for k, g in f.groupby("kod")}
        self.duzeltilen: list = []

    def rapor(self, k, q):
        r = next((self.kap[f"{a}|{AN(q)}"] for a in adlar(k) if f"{a}|{AN(q)}" in self.kap), None)
        if not r or not r.get("kum") or not r.get("bil") or r.get("eski"):
            return None
        r = copy.deepcopy(r)
        for a in adlar(k):
            if f"{a}|{AN(q)}" in gk.DONEM_KARI:
                r["kum"]["net"] = gk.DONEM_KARI[f"{a}|{AN(q)}"]
            if f"{a}|{AN(q)}" in gk.GECEN_YIL and r.get("kum0"):
                r["kum0"]["net"] = gk.GECEN_YIL[f"{a}|{AN(q)}"]
        s, t = r["bil"].get("sermaye"), self.sermaye(k, r["bitis"])     # "bin TL" yazım hatası
        if s and t and not 1 / 200 < t / s < 200:
            kat = 10.0 ** (3 * round(np.log10(t / s) / 3))
            self.duzeltilen.append((k, AN(q), kat))
            r = kd._olcekle(r, kat)
        r.setdefault("baslangic", f"{q[0]}-01-01")
        return r

    def sermaye(self, k, gun):
        f = self.f.get(k)
        s = f["sermaye"].loc[:pd.Timestamp(gun)] if f is not None else []
        return float(s.iloc[-1]) if len(s) else None

    def soy(self, k: str, q) -> dict | None:
        """O dönemin 12 aylık kârı, FAVÖK'ü, net borcu; N'de ayrıca büyütülmüş iki hal."""
        son = self.rapor(k, q)
        if son is None:
            return None
        yil = None if q[1] == 4 else self.rapor(k, (q[0] - 1, 4))
        if yil is not None and yil.get("bitis") != son.get("bil0_tarih"):
            yil = None
        if q[1] != 4 and yil is None:
            return None
        r = {"son": son, "yil": yil, "gecen": None}
        n = True if son["bitis"] < "2023-12-31" or son["bicim"] != kb.GENEL else kd.nominal_mi(r)
        n = nominal.nominal_mi(k, None) if n is None else n

        def h(x):
            o = kd.hesapla(x, 1e9, self.ev["resmi_sektor"].get(k), nominal=n) or {}
            return {a: o.get(b) for a, b in (("net", "net_soy"), ("favok", "favok_soy"), ("nb", "net_borc"), ("az", "azinlik"))}
        out = {**h(r), "nominal": bool(n), "bitis": son["bitis"]}
        if nominal.listede_mi(k) and son["bitis"] >= "2024-12-31":
            T = kd._takvim
            if yil is not None:
                a = tms29.carpan(T(son["bitis"]), T(yil["bitis"]))                      # o gün: yıl sonu son raporun TL'sine
                sq = min((T(yil["bitis"])[0] + 1, 4), (2026, 3))
                b = tms29.carpan(sq, T(yil["bitis"]))                                    # bugün geriye bakınca
                for ad, c in (("anlik", a), ("geri", b)):
                    out[ad] = h({**r, "yil": {**yil, "kum": {x: v * c if v is not None else None for x, v in yil["kum"].items()}}})
            else:
                c = tms29.carpan(min((T(son["bitis"])[0] + 1, 4), (2026, 3)), T(son["bitis"]))
                out["anlik"] = {x: out[x] for x in ("net", "favok", "nb", "az")}
                out["geri"] = h({**r, "son": kd._olcekle(son, c)})
        return out

    def haftalik(self, k: str) -> pd.DataFrame:
        f = self.f.get(k)
        if f is None:
            return pd.DataFrame()
        f = f[(f["ham"] > 0) & (f["sermaye"] > 0)]
        f = f.loc[:SON]
        w = f.groupby(f.index.to_period("W-FRI")).tail(1)
        pdg = w["ham"] * w["sermaye"] * (sum(KRD.values()) / KRD[k] if k in KRD else 1.0)
        cg = sorted((pd.Timestamp(g), q) for q, g in ceyrek_gun(yayin(self.l, k)).items())
        s = {q: self.soy(k, q) for _, q in cg if q >= (2016, 4)}
        sat = []
        for t, p in pdg.items():
            q = max((q for g, q in cg if g < t), default=None)
            x = s.get(q)
            d = {"gun": t, "pd": p, "q": AN(q) if q else None, "var": x is not None}
            for ek, y in (("", x), ("_anlik", (x or {}).get("anlik") or x), ("_geri", (x or {}).get("geri") or x)):
                if y:
                    if y["net"]:
                        d["fk" + ek] = p / y["net"]
                    if y["favok"] and y["nb"] is not None:
                        d["fd" + ek] = (p + y["nb"] + (y["az"] or 0)) / y["favok"]
                        d["favok_var"] = True
            sat.append(d)
        z = pd.DataFrame(sat).set_index("gun")
        for a in ("fk", "fd", "fk_anlik", "fd_anlik", "fk_geri", "fd_geri"):
            if a not in z:
                z[a] = np.nan
        z.attrs["soy"] = {AN(q): v for q, v in s.items()}
        return z


def is_kapi() -> None:
    o = Oran()
    H = {}
    for k in o.aday:
        z = o.haftalik(k)
        if len(z):
            H[k] = z
    son5 = {k: z.loc[z.index > BAS5] for k, z in H.items()}
    kaps = {k: z["var"].mean() if len(z) else 0.0 for k, z in son5.items()}
    gecerli = {k: {a: int(((z[a] > 0) & (z[a] <= SINIR[a])).sum()) for a in ("fk", "fd")} for k, z in son5.items()}
    S = [k for k in H if max(gecerli[k].values()) >= 104]
    yaz("geçerli hafta 104 altı:", {k: v for k, v in gecerli.items() if k not in S})
    yaz("aday", len(o.aday), "fiyatı gelen", len(H), "S (5 yıl kapsama >= %80)", len(S), "dışarıda", [(k, round(kaps.get(k, 0), 2)) for k in o.aday if k not in S])
    # Kapı 1: bugünkü oranlar canlı ile (aynı piyasa değeriyle, fiyat günü farkı girmesin)
    sap, bak = [], {"fk": 0, "fd": 0}
    for k in S:
        q = H[k]["q"].iloc[-1]
        x = H[k].attrs["soy"].get(q)
        r = o.ev.loc[k]
        p = pd.to_numeric(r.get("oran_pd_tl"), errors="coerce") * (sum(KRD.values()) / KRD[k] if k in KRD else 1)
        if x is None or pd.isna(p) or r.get("oran_kaynak") != "hesap":
            sap.append((k, q, "karşılaştırılamadı")); continue
        for a, c, b in (("fk", r.get("fk"), p / x["net"] if x["net"] else None),
                        ("fd", r.get("fd_favok"), (p + x["nb"] + (x["az"] or 0)) / x["favok"] if x["favok"] and x["nb"] is not None else None)):
            if pd.isna(c) or b is None:
                continue
            bak[a] += 1
            if abs(b / c - 1) > 0.03:
                sap.append((k, a, q, r.get("son_ceyrek"), round(b, 2), round(float(c), 2)))
    oran = {a: 1 - sum(len(s) > 3 and s[1] == a for s in sap) / max(bak[a], 1) for a in bak}
    yaz("KAPI1 canlıyla ±%3:", {a: f"{oran[a]:.3f} ({bak[a]})" for a in bak}, sap[:60])
    # Kapı 2: sermaye
    top = kotu = 0
    ser = []
    for k in S:
        if k in KRD:
            continue
        for q in {q for q in son5[k]["q"].dropna()}:
            y, c = orn._q(q)
            r = o.rapor(k, (y, c))
            if r and r["bil"].get("sermaye"):
                a, b = r["bil"]["sermaye"], o.sermaye(k, r["bitis"])
                if b:
                    top += 1
                    if abs(a / b - 1) > 0.01:
                        kotu += 1; ser.append((k, q, round(b / a, 3)))
    yaz("KAPI2 sermaye ±%1:", round(1 - kotu / max(top, 1), 4), top, ser[:60])
    pdf = [(k, round(float((f["pd"] / (f["ham"] * f["sermaye"]) * 1.0).median()), 6)) for k, f in list(o.f.items())[:5]]
    yaz("PD birimi", pdf, "birim düzeltilen", sorted(set(o.duzeltilen))[:20])
    pickle.dump({"S": S, "H": H, "ev": o.ev, "sap": sap, "kapi": {**oran, "sermaye": 1 - kotu / max(top, 1)}}, open(D / "haftalik.pkl", "wb"))


# ------------------------------------------------------------------ 4. kıyas
SURE = (1, 2, 3, 5, 7, 99)
IST = {"ortalama": lambda x: x.mean(), "medyan": lambda x: x.median(), "harmonik": lambda x: 1 / (1 / x).mean()}


def ortalama(z: pd.DataFrame, a: str, sure=5, bitis=SON, ust=None, ist="ortalama", ornek="haftalik", en_az=0.7) -> float:
    """Bir hissenin ortalama oranı; pencerede oranı kurulabilen hafta payı en_az'ın altındaysa boş."""
    bas = bitis - pd.DateOffset(years=sure) if sure < 99 else pd.Timestamp("2017-06-01")
    w = z.loc[(z.index > bas) & (z.index <= bitis)]
    hafta = (bitis - bas).days / 7
    if w["var"].sum() < en_az * hafta:
        return np.nan
    if ornek == "yilsonu":
        w = w.groupby(w.index.year).tail(1)
        w = w[w.index.month == 12]
    x = w[a].dropna()
    x = x[(x > 0) & (x <= (ust or np.inf))]
    return float(IST[ist](x)) if len(x) else np.nan


def bizim(z, a, kok=None):
    kok = kok or a[:2]
    b = SON - pd.DateOffset(years=5)
    x = z.loc[z.index > b, a]
    x = x[(x > 0) & (x <= SINIR[kok])]
    return float(x.mean()) if len(x) >= 104 else np.nan


def izgara():
    for s in SURE:
        for b in (SON, pd.Timestamp("2025-12-31")):
            for u in ("yok", 100.0, "canli"):
                for i in IST:
                    for o in ("haftalik", "yilsonu"):
                        yield {"sure": s, "bitis": b, "ust": u, "ist": i, "ornek": o}


def uygula(z, a, g):
    u = None if g["ust"] == "yok" else SINIR[a[:2]] if g["ust"] == "canli" else g["ust"]
    return ortalama(z, a, g["sure"], g["bitis"], u, g["ist"], g["ornek"])


def _ln(isy, biz):
    return np.log(isy / biz).replace([np.inf, -np.inf], np.nan).dropna()


def is_sonuc() -> None:
    V = pickle.load(open(D / "haftalik.pkl", "rb"))
    K = V["kapi"]
    if min(K["fk"], K["fd"]) < 0.95 or K["sermaye"] < 0.98:
        sys.exit(f"KAPI KALDI, sonuç yok: {K}")
    S, H, ev = V["S"], V["H"], V["ev"]
    N = [k for k in S if nominal.listede_mi(k)]
    E = [k for k in S if k not in N]
    alt = aa.alt_sektor_haritasi()
    KG = [k for k in S if sum(bool(ev["likit"].get(u)) or u == k for u in aa.grup_uyeleri(k, ev, alt)[1]) < aa.GRUP_MIN]
    yaz(f"HİSSE {len(S)}: N {len(N)}, E {len(E)}, kendi geçmişi {len(KG)}")
    pc = pd.Series({k: H[k]["pd"].iloc[-1] / (sum(KRD.values()) / KRD[k] if k in KRD else 1) for k in S}) / pd.to_numeric(ev["oran_pd_tl"], errors="coerce").reindex(S)
    yaz("son haftanın piyasa değeri / canlı: medyan", round(pc.median(), 3), "±%10 dışında", pc[(pc - 1).abs() > .1].round(2).to_dict())
    rng = np.random.default_rng(7)
    T = pd.DataFrame(index=S)
    for a in ("fk", "fd"):
        isy = pd.to_numeric(ev[ISY_AD[a]], errors="coerce").reindex(S)
        isy = isy.where(isy > 0)
        T[a + "_isy"] = isy
        for ek in ("", "_anlik", "_geri"):
            T[a + ek] = pd.Series({k: bizim(H[k], a + ek) for k in S})
        T[a + "_med"] = pd.Series({k: uygula(H[k], a, {"sure": 5, "bitis": SON, "ust": "canli", "ist": "medyan", "ornek": "haftalik"}) for k in S})
        T[a + "_gecerli"] = pd.Series({k: float(((x := H[k].loc[H[k].index > BAS5, a]) > 0).mul(x <= SINIR[a]).mean()) for k in S})
        # A) yöntem
        tek, cift = E[::2], E[1::2]
        aday = []
        for g in izgara():
            s = pd.Series({k: uygula(H[k], a, g) for k in E})
            x = _ln(isy.reindex(tek), s.reindex(tek))
            if len(x) >= 0.7 * isy.reindex(tek).notna().sum():
                aday.append((float(x.abs().median()), g, s))
        aday.sort(key=lambda x: x[0])
        for m, g, s in aday[:4]:
            y = _ln(isy.reindex(cift), s.reindex(cift))
            yaz(f"{a} YÖNTEM adayı: medyan |ln| {m:.3f} -> öteki yarı {y.abs().median():.3f}, ±%10 içinde {float(((np.exp(y) - 1).abs() <= .10).mean()):.0%} ({len(y)}), "
                f"yön {np.exp(y.median()) - 1:+.0%}", {**g, "bitis": str(g["bitis"].date())})
        g, s = aday[0][1], aday[0][2]
        y = _ln(isy.reindex(cift), s.reindex(cift))
        bulundu = ((np.exp(y) - 1).abs() <= .10).mean() >= 0.60
        yaz(f"{a} yöntem {'BULUNDU' if bulundu else 'BİLİNMİYOR'}")
        kars = pd.Series({k: uygula(H[k], a, g) for k in S}) if bulundu else T[a]
        T[a + "_kars"] = kars
        f = (isy / kars - 1).dropna()
        T[a + "_fark"] = f
        tut, uzak = (f.abs() <= .15), (f.abs() > .15) & (f.abs() <= .30)
        p = tut.mean()
        yaz(f"{a} EŞLEŞME: {len(f)} hisse, tutuyor {tut.sum()} ({p:.0%}), uzak {uzak.sum()}, tutmuyor {(f.abs() > .30).sum()}; medyan fark {f.median():+.0%}; "
            f"İşY düşük {int((f < -.15).sum())}, yüksek {int((f > .15).sum())} -> {'TUTUYOR' if p >= .8 else 'KISMEN' if p >= .6 else 'TUTMUYOR'}; "
            f"İşY boş {int(isy.isna().sum())}, bizde boş {int(kars.isna().sum())}")
        yaz(f"{a} kümeler: " + "; ".join(f"{ad} {int((f.reindex(kk).dropna().abs() <= .15).sum())}/{f.reindex(kk).notna().sum()} medyan {f.reindex(kk).median():+.0%}"
                                         for ad, kk in (("N", N), ("E", E), ("kendi geçmişi", KG))))
        # B) büyütülmüş yıl sonu
        n, e = _ln(isy.reindex(N), kars.reindex(N)), _ln(isy.reindex(E), kars.reindex(E))
        bs = [np.median(rng.choice(n, len(n))) - np.median(rng.choice(e, len(e))) for _ in range(5000)]
        ana = [T.loc[N, a + "_anlik"], T.loc[N, a + "_geri"]]
        yakin = [int((np.log(isy.reindex(N) / q).abs() < np.log(isy.reindex(N) / T.loc[N, a]).abs()).sum()) for q in ana]
        yaz(f"{a} BÜYÜTME: N-E medyan fark {n.median() - e.median():+.3f} [%95 {np.percentile(bs, 2.5):+.3f}; {np.percentile(bs, 97.5):+.3f}]; büyütülmüş hesap daha yakın "
            f"anlık {yakin[0]}/{len(n)}, geriye {yakin[1]}/{len(n)}; hatanın ortalamaya etkisi medyan anlık {(ana[0] / T.loc[N, a] - 1).median():+.1%} (en çok {(ana[0] / T.loc[N, a] - 1).min():+.1%}), "
            f"geriye {(ana[1] / T.loc[N, a] - 1).median():+.1%} (en çok {(ana[1] / T.loc[N, a] - 1).min():+.1%})")
        # C) nedenler
        ned = {}
        for k in f.index[f.abs() > .15]:
            i = isy[k]
            ic = lambda v: pd.notna(v) and abs(i / v - 1) <= .15  # noqa: E731
            if k in N and (ic(T.at[k, a + "_anlik"]) or ic(T.at[k, a + "_geri"])):
                ned[k] = "büyütülmüş yıl sonu"
            elif T.at[k, a + "_gecerli"] < .7:
                ned[k] = "zarar / sınır üstü"
            elif ic(T.at[k, a + "_med"]):
                ned[k] = "uç değer"
            else:
                s_ = next((x for x in SURE if x != 5 and ic(uygula(H[k], a, {"sure": x, "bitis": SON, "ust": "canli", "ist": "ortalama", "ornek": "haftalik"}))), None)
                ned[k] = f"süre {s_}" if s_ else "açıklanamadı"
        T[a + "_neden"] = pd.Series(ned)
        yaz(f"{a} NEDEN:", pd.Series(ned).value_counts().to_dict())
        yaz(f"{a} açıklanamayan:", [(k, round(isy[k], 1), round(T.at[k, a], 1)) for k, v in ned.items() if v == "açıklanamadı"][:40])
        don = pd.DataFrame({y: {k: bizim_yil(H[k], a, y) for k in E} for y in range(2018, 2027)})
        yaz(f"{a} E'nin yıllık medyan oranı:", don.median().round(1).to_dict())
    yaz(T.loc[sorted(set(N) | set(KG)), [c for c in T if not c.endswith(("_med", "_kars"))]].round(2).to_string())
    T.to_pickle(D / "tablo.pkl")
    T.to_csv(D / "tablo.csv")
    is_etki(T, ev, S)


def bizim_yil(z, a, y):
    x = z.loc[str(y), a] if str(y) in z.index.year.astype(str) else pd.Series(dtype=float)
    x = x[(x > 0) & (x <= SINIR[a])]
    return x.mean() if len(x) >= 20 else np.nan


def is_etki(T, ev, S) -> None:
    """Adil aralık aynı fiyat ve oranlarla iki kez: İş Yatırım ortalamasıyla ve bizimkiyle."""
    import types

    import streamlit_app as app
    from src import metrikler, sirket_raporu as sr
    alt = aa.alt_sektor_haritasi()
    b = ev.copy()
    for a in ("fk", "fd"):
        v = T[a].dropna()
        b.loc[v.index, ISY_AD[a]] = v
    asil = aa.hesapla
    kayit = threading_local()

    def yakala(*x, **y):
        kayit.x = (x, y)
        return asil(*x, **y)
    aa.hesapla = yakala

    def bir(k):
        rr = sr.olustur(k, evren_df=ev) if k == "THYAO" else types.SimpleNamespace(bilanco={}, banka=k in metrikler.BANKALAR, metrik={})
        try:
            s, f = app.adil_aralik_hesabi(k, rr, ev)
            x, y = kayit.x
            return k, s, asil(x[0], b, *x[2:], **y), f
        except Exception as e:
            return k, None, None, type(e).__name__
    from src import finans_adil as fa
    kodlar = [k for k in ev.index[ev["likit"]] if not fa.finans_mi(ev["sektor"].get(k)) and ev["sektor"].get(k) not in aa.YALNIZ_PDDD]
    with ThreadPoolExecutor(8) as h:
        R = [r for r in h.map(bir, kodlar) if r[1] is not None]
    v1, v2 = [k for k, s, _, _ in R if s["alt"] is not None], [k for k, _, s, _ in R if s["alt"] is not None]
    iki = {k: (s["orta"], t["orta"], f) for k, s, t, f in R if s["alt"] is not None and t["alt"] is not None}
    d = pd.Series({k: y / x - 1 for k, (x, y, _) in iki.items()})
    yaz(f"ETKİ: hesaplanan {len(R)}/{len(kodlar)}; aralığı olan {len(v1)} -> {len(v2)} (giden {len(set(v1) - set(v2))}, gelen {len(set(v2) - set(v1))}); ikisinde de olan {len(d)}: "
        f"orta değer medyan {d.median():+.1%}, mutlak medyan {d.abs().median():.1%}, >%10 {int((d.abs() > .1).sum())}, >%20 {int((d.abs() > .2).sum())}; "
        f"fiyata göre yön değişen {sum((x > f) != (y > f) for x, y, f in iki.values())}")
    yaz("en çok:", [(k, round(iki[k][0], 1), round(iki[k][1], 1), iki[k][2]) for k in d.abs().sort_values(ascending=False).index[:12]])
    for k, s, t, f in R:
        if k in ("THYAO", "PGSUS", "TTKOM", "TCELL", "SISE", "AEFES", "TAVHL", "EREGL"):
            yaz(k, f, "|", *[(m["model"], round(m["fiyatlar"][1], 1), "hedef", round(m["hedef"], 2)) for m in s["modeller"]], s["alt"] and round(s["alt"], 1), s["ust"] and round(s["ust"], 1),
                "->", *[(m["model"], round(m["fiyatlar"][1], 1), "hedef", round(m["hedef"], 2)) for m in t["modeller"]], t["alt"] and round(t["alt"], 1), t["ust"] and round(t["ust"], 1))


def threading_local():
    import threading
    return threading.local()


# ------------------------------------------------------------------ 5. sonuç görüldükten SONRA eklenen açıklama adımı (hükmü değiştirmez)
def _eski_tekil(k):
    import httpx
    from src import kap_anlasma as ka
    p = []
    for a, b in ((2008, 2010), (2011, 2013), (2014, 2017)):
        def al():
            r = httpx.get(ISY, params={"hisse": k, "startdate": f"01-01-{a}", "enddate": f"31-12-{b}"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            return r.json()["value"]
        try:
            p += ka._yeniden(al, deneme=3, bekle=3)
        except Exception:
            pass
    d = pd.DataFrame(p)
    if d.empty:
        return k, pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    d["gun"] = pd.to_datetime(d["HGDG_TARIH"], format="%d-%m-%Y")
    return k, d.drop_duplicates("gun").set_index("gun").sort_index()["PD"].astype(float)


def is_uzun() -> None:
    """İş Yatırım ortalaması 7 yıldan uzun mu? 2017 öncesi İş Yatırım'ın kendi tablolarıyla (sabit kopya) tamamlanır."""
    from src import temel_test as tt, veri_kopyasi as vk
    V = pickle.load(open(D / "haftalik.pkl", "rb"))
    S, H, ev = V["S"], V["H"], V["ev"]
    mali = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0][0]
    if not tms29.yuklu_mu():
        tms29.yukle()
    with ThreadPoolExecutor(4) as h:
        P = dict(h.map(_eski_tekil, S))
    U = {}
    for k in S:
        x = next((mali[a] for a in adlar(k) if a in mali), None)
        s = P[k][P[k] > 0]
        s = s[s.index < "2017-06-02"]
        sat = []
        if x and len(s):
            bel = {}
            for t, p in s.groupby(s.index.to_period("W-FRI")).tail(1).items():
                q = tt.aciklanmis_son_ceyrek(t.date())
                if q not in bel:
                    n, f, a = (tt.ttm(x, z, *q) for z in ("net", "faaliyet", "amortisman"))
                    b, c = tt._deger(x, "fin_borc", *q), tt._deger(x, "nakit", *q)
                    bel[q] = (n, f + abs(a) if f is not None and a is not None else None, b - c if b is not None and c is not None else None)
                n, f, nb = bel[q]
                sat.append({"gun": t, "var": n is not None, "fk": p / n if n else np.nan, "fd": (p + nb) / f if f and nb is not None else np.nan})
        z = H[k][["var", "fk", "fd"]]
        U[k] = pd.concat([pd.DataFrame(sat).set_index("gun"), z[z.index >= "2017-06-02"]]) if sat else z
    # Kontrol: iki kaynak 2017 Haziran - 2018'de aynı mı (uzatma güvenilir mi)
    yaz("uzatma: 2009'dan verisi olan", sum(z.index[z["var"]].min() < pd.Timestamp("2009-12-31") for z in U.values()), "2013'ten", sum(z.index[z["var"]].min() < pd.Timestamp("2013-12-31") for z in U.values()))
    sic = {a: pd.Series({k: z[a].loc["2017-06-02":"2017-07-31"].median() / z[a].loc["2017-04-01":"2017-06-01"].median() for k, z in U.items()}) for a in ("fk", "fd")}
    yaz("birleşme yerinde sıçrama medyan", {a: (round(s.median(), 2), f"±%25 içinde {((s - 1).abs() < .25).sum()}/{s.notna().sum()}") for a, s in sic.items()})
    N = [k for k in S if nominal.listede_mi(k)]
    E = [k for k in S if k not in N]
    cap = {"fk": (None, 100.0, 50.0, 40.0, 30.0, 25.0, 20.0), "fd": (None, 100.0, 50.0, 25.0, 20.0, 15.0)}
    for a in ("fk", "fd"):
        isy = pd.to_numeric(ev[ISY_AD[a]], errors="coerce").reindex(S)
        isy = isy.where(isy > 0)
        son = []
        for y in (2009, 2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025):
            for bit in (SON, pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"), pd.Timestamp("2023-12-31"), pd.Timestamp("2022-12-31")):
                if bit < pd.Timestamp(f"{y}-12-31"):
                    continue
                for u in cap[a]:
                    for i in IST:
                        s = {}
                        for k in E:
                            w = U[k].loc[f"{y}-01-01":bit]
                            if w["var"].sum() < .5 * (bit - pd.Timestamp(f"{y}-01-01")).days / 7:
                                continue
                            x = w[a].to_numpy(float)
                            x = x[(x > 0) & (x <= (u or np.inf))]
                            if len(x) >= 10:
                                s[k] = x.mean() if i == "ortalama" else np.median(x) if i == "medyan" else 1 / (1 / x).mean()
                        l = np.log(isy.reindex(E) / pd.Series(s).reindex(E)).dropna()
                        t_, c_ = l.reindex(E[::2]).dropna(), l.reindex(E[1::2]).dropna()
                        if len(t_) >= 35 and len(c_) >= 25:
                            son.append((t_.abs().median(), y, str(bit.date()), u, i, c_.abs().median(), (np.exp(c_) - 1).abs().le(.1).mean(), len(c_), c_.median()))
        son.sort(key=lambda r: r[0])
        for r in son[:6]:
            yaz(f"{a} UZUN", [round(float(z), 3) if isinstance(z, float) else z for z in r])
        en = {}
        for r in son:
            en.setdefault(r[1], r)
        yaz(f"{a} başlangıç yılına göre en iyi (tek yarı, öteki yarı medyan |ln|):", {y: (round(float(en[y][0]), 3), round(float(en[y][5]), 3), en[y][2][:4], en[y][3], en[y][4][:3]) for y in sorted(en)})
    b = pd.Timestamp("2009-01-01")
    for k in ("THYAO", "PGSUS", "TTKOM", "SISE", "EREGL", "TCELL", "TUPRS"):
        if k in U:
            yaz(k, "İşY", [round(float(ev.at[k, ISY_AD[a]]), 2) for a in ("fk", "fd")], "yıllık ort", {a: {y: round(float(m), 1) for y, m in U[k][a].where((U[k][a] > 0) & (U[k][a] <= SINIR[a])).groupby(U[k].index.year).mean().items() if pd.notna(m)} for a in ("fk", "fd")})


def is_tohum() -> None:
    """Eski (115) + yeni hisselerin haftalık çarpanları -> tek dosya. Bugünkü oranı canlıyla ±%3 tutmayan oran dosyaya girmez."""
    import gzip
    A, B = pickle.load(open("eski/haftalik.pkl", "rb")), pickle.load(open(D / "haftalik.pkl", "rb"))
    haf = [d.date().isoformat() for d in pd.date_range(BAS5 + pd.Timedelta(days=7), SON, freq="W-FRI")]
    out, say, cik = {"fk": {}, "fd": {}}, {}, []
    for V in (A, B):
        ev = V["ev"]
        for k in V["S"]:
            z = V["H"][k]
            x = z.attrs["soy"].get(z["q"].iloc[-1])
            r = ev.loc[k]
            p = pd.to_numeric(r.get("oran_pd_tl"), errors="coerce") * (sum(KRD.values()) / KRD[k] if k in KRD else 1)
            for a, c in (("fk", "fk"), ("fd", "fd_favok")):
                if x is None or pd.isna(p) or pd.isna(r.get(c)):
                    b = None
                else:
                    b = (p / x["net"] if x["net"] else None) if a == "fk" else ((p + x["nb"] + (x["az"] or 0)) / x["favok"] if x["favok"] and x["nb"] is not None else None)
                if r.get("oran_kaynak") != "hesap" or b is None or abs(b / float(r[c]) - 1) > .03:
                    cik.append((k, a, None if b is None else round(b, 2), r.get(c), r.get("son_ceyrek"))); continue
                w = z.loc[z.index > BAS5, a]
                w = w.groupby(w.index.to_period("W-FRI")).last()
                d = {t.end_time.date().isoformat(): v for t, v in w.items()}
                v = [None if h not in d or not 0 < d[h] <= SINIR[a] else round(float(d[h]), 2) for h in haf]
                if sum(y is not None for y in v) >= 104:
                    out[a][k] = v
    yaz("TOHUM hafta", len(haf), haf[0], haf[-1], {a: len(v) for a, v in out.items()}, "bugünkü oranı canlıyla tutmadığı için dışarıda", cik)
    m = {"surum": 1, "haftalar": haf, **out}
    ham = json.dumps(m, separators=(",", ":")).encode()
    with open("carpan_gecmisi_ilk.json.gz", "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
        g.write(ham)
    yaz("ort:", {k: (round(np.nanmean([y for y in out["fk"][k] if y]), 2) if k in out["fk"] else None, round(np.nanmean([y for y in out["fd"][k] if y]), 2) if k in out["fd"] else None)
                for k in ("THYAO", "PGSUS", "SISE", "EREGL", "ARCLK", "KCHOL", "TUPRS")})


if __name__ == "__main__":
    a = sys.argv[1:]
    {"evren": is_evren, "indir": lambda: is_indir(int(a[1]), int(a[2])), "kapi": is_kapi, "sonuc": is_sonuc, "uzun": is_uzun, "tohum": is_tohum}[a[0]]()
