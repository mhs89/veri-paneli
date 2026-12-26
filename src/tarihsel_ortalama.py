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
        eski = [g_ for q, g_ in cg.items() if g_ < "2022-02-01"]
        if not eski:
            continue
        aday.append(k)
        for q in cg:
            if q >= (2016, 4) and not any(var.get(f"{a}|{AN(q)}") for a in adlar(k)):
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
    kaps = {k: z["var"].mean() if len(z) >= 200 else 0.0 for k, z in son5.items()}
    S = [k for k in H if kaps[k] >= 0.80]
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
    pickle.dump({"S": S, "H": H, "ev": o.ev, "kapi": {**oran, "sermaye": 1 - kotu / max(top, 1)}}, open(D / "haftalik.pkl", "wb"))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"evren": is_evren, "indir": lambda: is_indir(int(a[1]), int(a[2])), "kapi": is_kapi}[a[0]]()
