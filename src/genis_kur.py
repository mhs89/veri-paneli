"""Geniş sepet testi: indirilen verinin birleştirilmesi ve veri kapısı (test sonucu üretmez).

Kapı eşikleri 23.12.2026'da, kontrol sonuçları görülmeden yazıldı. Biri kalırsa test koşmaz:
  K1 kapsama: karar günü en likit 100'ün fiyat, sermaye, son 12 ay net kâr, özkaynak ve yayın günü tam olan payı ortalama
     >= %95 ve hiçbir kararda < %90.
  K2 sermaye: KAP raporundaki ödenmiş sermaye ile fark <= %1 olan örnek payı >= %98.
  K3 net kâr ve özkaynak: KAP raporuyla fark <= %2 olan örnek payı >= %95 (her biri).
  K4 bugünkü piyasa değeri: bağımsız kaynakla (hazır oran ekranı) fark <= %3 olan hisse payı >= %97.
  K5 fiyat: bülten ile düzeltilmiş seri arasında sermaye değişimiyle açıklanmayan > %5 haftalık fark, bütün
     hisse-haftaların en çok binde biri.
  K6 ad değişikliği: eski kodun bülten getirisi ile yeni kodun geçmişi arasında korelasyon >= 0,98 (her çift).

    python -m src.genis_kur
"""
from __future__ import annotations

import json
import pickle
import sys
from functools import lru_cache

import numpy as np
import pandas as pd

from src import evren_gecmisi as eg
from src import genis_veri as gv
from src import nominal, tms29
from src import oranlar as orn

AN = orn._anahtar


def yeni_ad(k: str) -> str:
    while k in gv.AD_DEGISTI:
        k = gv.AD_DEGISTI[k]
    return k


class Veri:
    def __init__(self):
        if not tms29.yuklu_mu() and not tms29.yukle():
            sys.exit("TÜFE yüklenemedi")
        self.k_gun, self.v_gun = gv.bulten()
        self.hk, self.ort = gv.haftalik(self.k_gun, self.v_gun)
        self.ev = gv.evren(self.hk, self.ort)
        self.kodlar = sorted({k for v in self.ev.values() for k in v})
        with open(gv.DEPO / "fiyat.pkl", "rb") as f:
            self.f = pickle.load(f)
        self.f["olay"] = json.loads((gv.DEPO / "olay.json").read_text())
        self.isy = {}
        for k in gv.kodlar(gv.evren(self.hk, self.ort, 250)):
            y = gv.DEPO / "isy" / f"{k}.json"
            self.isy[k] = json.loads(y.read_text()) if y.exists() else {}
        self.liste = gv.liste_oku()
        self.kap = {}
        for y in gv.DEPO.glob("kap_*.json"):
            self.kap.update({a: v for a, v in json.loads(y.read_text()).items() if v})
        self.duz = self._duzeltilmis()
        self.adim = self._adimlar()

    # ---- fiyat
    def _duzeltilmis(self) -> pd.DataFrame:
        """Bülten koduna göre haftalık düzeltilmiş kapanış (temettüsüz)."""
        out, arsiv = {}, None
        for k in self.kodlar:
            s = self.f["duz"].get(yeni_ad(k))
            if s is None:
                if arsiv is None:
                    arsiv = eg.arsiv_oku()
                a = arsiv[arsiv["kod"] == k].drop_duplicates("tarih").set_index("tarih").sort_index()["kapanis"]
                s = eg.sermaye_islemi_duzelt(a)[0].resample("W-FRI").last()
            out[k] = s
        d = pd.DataFrame(out).reindex(self.hk.index)
        ham = self.hk[self.kodlar]
        son = ham.apply(lambda s: s.last_valid_index())
        for k in self.kodlar:           # eski kod kendi son işlem gününden sonra yeni kodla sürer; diğerleri biter
            if k not in gv.AD_DEGISTI:
                d.loc[d.index > son[k], k] = np.nan
        return d

    def _adimlar(self) -> pd.DataFrame:
        """Ham / düzeltilmiş haftalık getiri oranı: 1'den farklıysa o hafta sermaye işlemi var."""
        h, d = self.hk[self.kodlar], self.duz
        return (h / h.shift(1)) / (d / d.shift(1))

    # ---- mali tablo
    @lru_cache(maxsize=None)
    def tablo(self, k: str) -> tuple[dict, ...]:
        """(grup, tur, nominal, {net, oz, sermaye}, son) adayları, tercih sırasıyla (konsolide önce)."""
        d = self.isy.get(k) or {}
        if not d or not any(g.get("oz") for g in d.values()):
            k = yeni_ad(k)
            d = self.isy.get(k) or {}
        out = []
        for grup in ("XI_29", "UFRS_K", "UFRS", "XI_29K"):
            g = d.get(grup)
            if not g:
                continue
            nom = nominal.nominal_mi(yeni_ad(k), grup)
            q = [orn._q(x) for x in g["net"] if x in g["oz"]]
            if not q:
                continue
            son = max(q)
            if nom and grup == "XI_29":
                df = pd.DataFrame({"hisse senedi ihraç primleri": g.get("prim") or {}, "kardan ayrılan kısıtlanmış yedekler": g.get("yedek") or {},
                                   "net": g["net"], "oz": g["oz"]}).T
                df = nominal.yil_sonunu_geri_al(yeni_ad(k), df, son)
                g = {**g, "net": df.loc["net"].dropna().to_dict(), "oz": df.loc["oz"].dropna().to_dict()}
            out.append({"grup": grup, "nominal": nom, "son": son, **g})
        return tuple(out)

    def _al(self, g: dict, ad: str, q, hedef):
        v = g[ad].get(AN(q))
        if v is None:
            return None
        if g["nominal"]:
            return v
        birim = orn.kayit_birimi("satis" if ad == "net" else "ozkaynak", q, g["son"])
        if not tms29.tms29_mu(*hedef):
            return v if birim == q else None
        k = 1.0 if birim == hedef else tms29.carpan(hedef, birim)
        return v * k if k else None

    def rapor(self, k: str, q) -> dict | None:
        return self.kap.get(f"{k}|{AN(q)}") or self.kap.get(f"{yeni_ad(k)}|{AN(q)}")

    def kar_ozkaynak(self, k: str, q) -> tuple[float | None, float | None, str]:
        """(son 12 ay net kâr, özkaynak, kaynak): q dönemi yayımlandığı günkü TL ile."""
        tablo = self.tablo(k)
        if q in gv.KAP_CEYREK and not any(g["nominal"] for g in tablo):
            r = self.rapor(k, q)
            if not r or not r.get("kum") or not r.get("bil"):
                return None, None, "KAP yok"
            net = r["kum"]["net"]
            if q[1] != 4:
                y = self.rapor(k, (q[0] - 1, 4))
                if not y or not y.get("kum") or not r.get("kum0"):
                    return None, r["bil"]["ozkaynak"], "KAP yıl sonu yok"
                net = net + y["kum"]["net"] - r["kum0"]["net"]
            return net, r["bil"]["ozkaynak"], "KAP"
        for g in tablo:
            oz = self._al(g, "oz", q, q)
            p = [self._al(g, "net", x, q) for x in ((q,) if q[1] == 4 else (q, (q[0] - 1, 4), (q[0] - 1, q[1])))]
            if oz is not None and None not in p:
                return (p[0] if len(p) == 1 else p[0] + p[1] - p[2]), oz, g["grup"]
        return None, None, "tablo yok"

    def finans_mi(self, k: str) -> bool:
        return any(g["grup"] != "XI_29" for g in self.tablo(k)[:1])

    # ---- sermaye ve piyasa değeri
    def _sermaye_serisi(self, k: str) -> dict:
        s: dict = {}
        for g in self.tablo(k):
            for q, v in g["sermaye"].items():
                if v and v > 0:
                    s.setdefault(orn._q(q), v)
        return dict(sorted(s.items()))

    @lru_cache(maxsize=None)
    def sermaye_yolu(self, k: str) -> pd.Series:
        """Haftalık ödenmiş sermaye. Çeyrek içindeki değişim, fiyatın bölündüğü haftadan itibaren geçerlidir; fiyat
        bölünmediyse (tahsisli, birleşme) çeyrek sonundan."""
        s, idx = self._sermaye_serisi(k), self.hk.index
        if not s:
            return pd.Series(np.nan, index=idx)
        qs = list(s)
        son_gun = lambda q: pd.Timestamp(tms29._ceyrek_sonu(*q))
        yol = pd.Series(np.nan, index=idx)
        yol[idx >= son_gun(qs[0]) - pd.Timedelta(days=95)] = s[qs[0]]
        olay = self.f["olay"].get(yeni_ad(k))
        ad = self.adim[k] if k in self.adim else pd.Series(1.0, index=idx)
        for a, b in zip(qs, qs[1:]):
            if abs(s[b] / s[a] - 1) < 0.001:
                continue
            pencere = (idx > son_gun(a) - pd.Timedelta(days=75)) & (idx <= son_gun(b) + pd.Timedelta(days=6))
            gun = None
            adaylar = ad[pencere][lambda x: x < 0.97]
            if s[b] > s[a] and len(adaylar):
                gun = adaylar.index[0] if len(adaylar) == 1 else None
                if gun is None:          # birden çok bölünme: sermaye oranına en yakın düşüşten itibaren, kademeli
                    gun = adaylar.idxmin()
            if gun is None and olay:
                e = [pd.Timestamp(t) for t in olay]
                e = [t for t in e if son_gun(a) - pd.Timedelta(days=75) < t <= son_gun(b)]
                if e:
                    gun = idx[min(idx.searchsorted(min(e)), len(idx) - 1)]
            yol[idx >= (gun if gun is not None else son_gun(b))] = s[b]
        return yol

    def piyasa_degeri(self, k: str, t) -> float | None:
        x, c = self.hk.at[t, k], self.sermaye_yolu(k).at[t]
        return float(x * c) if pd.notna(x) and pd.notna(c) else None

    # ---- karar günü kesiti
    def yayin(self, k: str) -> dict:
        return gv.yayin(self.liste, k)

    def kesit(self, t) -> pd.DataFrame:
        sat = []
        for k in self.ev[t]:
            q = gv.aciklanan(self.yayin(k), t)
            net = oz = None
            kaynak = "yayın yok"
            while q is not None:         # yayımlanan son dönem okunamazsa boş kalır, eski döneme inilmez
                net, oz, kaynak = self.kar_ozkaynak(k, q)
                break
            sat.append({"kod": k, "q": AN(q) if q else None, "net": net, "oz": oz, "pd": self.piyasa_degeri(k, t),
                        "kaynak": kaynak, "finans": self.finans_mi(k), "fiyat": pd.notna(self.duz.at[t, k])})
        d = pd.DataFrame(sat).set_index("kod")
        d["tam"] = d[["net", "oz", "pd"]].notna().all(axis=1) & d["fiyat"]
        return d


# ----------------------------------------------------------------- sektör
SEKTOR_EK: dict[str, str] = {}      # haritada olmayan (borsadan çıkmış) kodlar, elle


def sektorler(v: Veri, durma: bool = True) -> dict[str, str]:
    """BIST sektörü (sabit kopya; bugünkü sınıflama). Ad değiştiren hisse yeni kodunun sektöründe."""
    from src import veri_kopyasi as vk

    h = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0][2]
    s = {k: h.get(k) or h.get(yeni_ad(k)) or SEKTOR_EK.get(k) for k in v.kodlar}
    yok = [k for k, x in s.items() if not x]
    if yok and durma:
        sys.exit(f"sektörü bilinmeyen: {yok}")
    return s


# ----------------------------------------------------------------- kapı
def kapi(v: Veri, yaz=print) -> bool:
    from src import veri_kopyasi as vk

    sonuc = {}
    K = {t: v.kesit(t) for t in v.ev}
    kapsam = pd.Series({t: d["tam"].mean() for t, d in K.items()})
    sonuc["K1"] = kapsam.mean() >= 0.95 and kapsam.min() >= 0.90
    yaz(f"K1 kapsama: ortalama %{kapsam.mean()*100:.1f}, en düşük %{kapsam.min()*100:.0f} ({kapsam.idxmin().date()}), karar {len(K)}")
    eksik = pd.concat([d[~d["tam"]].assign(t=str(t.date())) for t, d in K.items()])
    yaz("   eksikler (kod: karar sayısı, neden): " + "; ".join(
        f"{k}: {len(g)} {g['q'].iloc[0]} {g['kaynak'].iloc[0]}{' PDyok' if g['pd'].isna().any() else ''}{'' if g['fiyat'].all() else ' fiyatyok'}"
        for k, g in eksik.groupby(level=0)))
    # K2, K3: KAP örneği (onarımda kullanılan dönemler hariç)
    f = []
    for a, r in v.kap.items():
        k, q = a.split("|")
        q = orn._q(q)
        if q in gv.KAP_CEYREK and not any(g["nominal"] for g in v.tablo(k)):
            continue
        for g in v.tablo(k):
            x, oz, s = v._al(g, "net", q, q), v._al(g, "oz", q, q), g["sermaye"].get(AN(q))
            if x is None and oz is None:
                continue
            f.append({"a": a, "grup": g["grup"], "nit": r.get("nitelik"), "nom": g["nominal"], "net": x, "net_k": (r.get("kum") or {}).get("net"), "oz": oz,
                      "oz_k": (r.get("bil") or {}).get("ozkaynak"), "s": s, "s_k": (r.get("bil") or {}).get("sermaye")})
            break
    f = pd.DataFrame(f).set_index("a")
    for ad, pay, esik, kk in (("s", 0.01, 0.98, "K2"), ("net", 0.02, 0.95, "K3n"), ("oz", 0.02, 0.95, "K3o")):
        x = f.dropna(subset=[ad, ad + "_k"])
        fark = (x[ad] / x[ad + "_k"].where(x[ad + "_k"] != 0) - 1).abs()
        ok = fark <= pay
        sonuc[kk] = len(x) >= 150 and ok.mean() >= esik
        yaz(f"{kk} {ad}: {len(x)} rapor, uyan %{ok.mean()*100:.1f} | uymayan: " + "; ".join(
            f"{i} {x.at[i, 'grup']}{'n' if x.at[i, 'nom'] else ''} {x.at[i, ad]/1e6:.0f}/{x.at[i, ad + '_k']/1e6:.0f}" for i in x.index[~ok][:40]))
    # K4
    pay_ = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0][1]
    t = v.hk.index[v.hk.index.searchsorted(pd.Timestamp("2026-12-11"))]
    d = pd.Series({k: (v.piyasa_degeri(k, t) or np.nan) / pay_[k] - 1 for k in v.kodlar if pay_.get(k)}).dropna()
    sonuc["K4"] = (d.abs() <= 0.03).mean() >= 0.97
    yaz(f"K4 bugünkü değer: {len(d)} hisse, uyan %{(d.abs() <= 0.03).mean()*100:.1f} | uymayan " + str(d[d.abs() > 0.03].round(3).to_dict()))
    # K5
    a = v.adim.where(v.duz.notna() & v.hk[v.kodlar].notna())
    sapan = a.stack()[lambda s: (s - 1).abs() > 0.05]
    aciklanan, kalan = 0, []
    for (h, k), x in sapan.items():
        c = v.sermaye_yolu(k)
        i = c.index.get_loc(h)
        yakin = c.iloc[max(0, i - 26):i + 27].dropna()
        if len(yakin) and yakin.max() / yakin.min() > 1.001:
            aciklanan += 1
        else:
            kalan.append((k, str(h.date()), round(float(x), 3)))
    n = int(a.notna().sum().sum())
    sonuc["K5"] = len(kalan) / n <= 0.001
    yaz(f"K5 fiyat: {n} hisse-hafta, sermaye işlemi {aciklanan}, açıklanmayan {len(kalan)}: {kalan[:60]}")
    # K6
    kor = {}
    for e in [k for k in v.kodlar if k in gv.AD_DEGISTI]:
        y = v.f["duz"].get(yeni_ad(e))
        if y is None:
            kor[e] = None
            continue
        h = eg.sermaye_islemi_duzelt(v.k_gun[e])[0].resample("W-FRI").last().pct_change(fill_method=None)
        z = pd.concat([h, y.pct_change(fill_method=None)], axis=1).dropna()
        z = z[(z.abs() < 0.6).all(axis=1)]
        kor[e] = round(float(z.corr().iloc[0, 1]), 4) if len(z) > 10 else None
    sonuc["K6"] = all(x is not None and x >= 0.98 for x in kor.values())
    yaz(f"K6 ad değişikliği korelasyonu: {kor}")
    yaz("KAPI: " + ", ".join(f"{a} {'geçti' if b else 'KALDI'}" for a, b in sonuc.items()))
    return all(sonuc.values())


if __name__ == "__main__":
    v = Veri()
    print(f"kod {len(v.kodlar)}, karar {len(v.ev)}, KAP raporu {len(v.kap)}, adjusted yok: {[k for k in v.kodlar if v.f['duz'].get(yeni_ad(k)) is None]}")
    kapi(v)
    s = sektorler(v, False)
    print("sektörsüz:", [k for k, x in s.items() if not x])
    print("sektörler:", pd.Series(s).value_counts().to_dict())
