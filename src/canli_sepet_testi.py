"""Bugünkü sepet kuralının (main'deki canlı kod, 23.12.2026) onarılmış veriyle tek ölçümü (ön kayıt: canli_sepet_onarilmis).

Soru: canlı kuralın seçtiği sepet, aynı havuzdan rastgele ve sektör eşli rastgele sepetlerden iyi mi? TEK KOŞU, varyant yok.
Puan canlı fonksiyonlarla (temel_skor, oranlar.hesapla, kap_denetimi, sektor_durumu, birlesik_strateji) kurulur; girdi o gün
KAP'ta yayımlanmış İLK rapor ve o günkü piyasa değeridir (genis_kur).

    python -m src.canli_sepet_testi --kapi   -> veri kontrolleri (getiri hesaplamaz)
    python -m src.canli_sepet_testi          -> kontroller geçerse ve ön kayıt varsa tek koşu
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import copy
import pickle
import subprocess
import sys
from datetime import date

import numpy as np
import pandas as pd

from src import adil_test as at
from src import birlesik_strateji as bst
from src import birlesik_test as bt
from src import bugunku_sepet as bs
from src import evren
from src import genis_kur as gk
from src import genis_sepet_testi as gs
from src import genis_veri as gv
from src import kap_bilanco as kb
from src import kap_denetimi as kd
from src import metrikler
from src import model_testi as mt
from src import nominal, tms29
from src import sektor_durumu as sd
from src import temel_skor as ts
from src import temel_test as tt
from src import veri_kopyasi as vk

TEST_ADI = "canli_sepet_onarilmis"
ESIK, ADAY, LISTE, LIKIT30, BAGLAM = 3.5, 40, 15, 30, 250
MIN_GUNLUK_TL = 50e6                      # config/kurallar.yaml on_filtre; 2026 sonunun TL'si, geçmişe TÜFE ile indirilir
ADET, TOHUM = gs.ADET, gs.TOHUM
ORANLAR = ("fk", "pddd", "fd_favok", "roe", "favok_marji", "net_borc_favok", "nakit_donusumu", "cari_oran")
AN = gk.AN


# ----------------------------------------------------------------- veri
class Canli:
    def __init__(self, v: gk.Veri):
        self.v, self.idx = v, v.hk.index
        self.gunler = gv.canli_gunler(v.hk)
        self.kurallar = ts.kurallari_oku()
        self.paket = vk.al("model_fiyat", lambda: sys.exit("kopya yok"))[0]
        mali, _, h = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0]
        from src import sektor_eslesme
        self.harita = {**h, **sektor_eslesme.elle_esleme()}
        for k in v.kodlar:
            s = self.harita.get(k) or self.harita.get(gk.yeni_ad(k)) or gk.SEKTOR_EK.get(k)
            if s:
                self.harita[k] = s
        from src.adil_aralik import is_sektoru_haritasi
        self.is_sektoru = is_sektoru_haritasi(self.harita)
        self.mali = {k: self._mali(k, x) for k, x in mali.items()}
        self.endeks = pickle.loads((gv.DEPO / "sektor.pkl").read_bytes())
        self.haftalik_endeks = {e: s.resample("W-FRI").last() for e, s in self.endeks.items()}
        self.fiyat = self._fiyat()
        bist = self.haftalik_endeks["XU100"].reindex(self.fiyat.index).ffill()
        self.fo = mt.fiyat_olculeri(self.fiyat, bist)
        self.verim = self._verim()

    def _mali(self, k, x):
        g = x.get("_grup")
        if not nominal.nominal_mi(k, g):
            return x
        return {a: nominal.seriyi_duzelt(k, g, {**b, "_cekim": x.get("_cekim") or {}}, tt.ESKI_ARSIV_CEKIM)
                if isinstance(b, dict) and not a.startswith("_") else b for a, b in x.items()}

    def _eski(self, tablo, k):
        """Sabit kopyada kodun kendi ya da yeni adıyla serisi."""
        for a in (k, gk.yeni_ad(k)):
            if a in tablo:
                return tablo[a]
        return None

    def _fiyat(self) -> pd.DataFrame:
        """Onarılmış haftalık seri; ilk haftasından önceki geçmiş (ortalama ve oynaklık için) sabit kopyadan, düzeyi eşitlenerek."""
        f = {a: x["Close"] for a, x in self.paket["fiyatlar"].items() if len(x)}
        out = {}
        for k in self.v.kodlar:
            s = self.v.duz[k].dropna()
            e = self._eski(f, k)
            if e is not None and len(s):
                e = e.dropna()
                if s.index[0] in e.index:
                    s = pd.concat([e[e.index < s.index[0]] * (s.iloc[0] / e[s.index[0]]), s])
            out[k] = s
        d = pd.DataFrame(out).sort_index()
        return d[d.index >= "2013-06-01"]

    def _verim(self) -> pd.DataFrame:
        """Son 52 haftanın temettü verimi (brüt)."""
        t, kat = self.v.temettuler(), self.paket["katki"]
        out = {}
        for k in sorted(set(self.v.kodlar) | set(kat.columns)):
            e = self._eski(kat, k)
            e = e.dropna() if e is not None and len(e.dropna()) else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
            out[k] = pd.concat([e[e.index < self.idx[0]], t[k]]) if k in t else e
        d = pd.DataFrame(out).sort_index().reindex(self.idx.union(pd.date_range("2014-01-03", self.idx[0], freq="W-FRI")))
        return d.fillna(0.0).rolling(52, min_periods=1).sum()

    # ------------------------------------------------------------- KAP raporları -> canlı oranlar
    def rapor(self, k: str, q) -> dict | None:
        """KAP ilk raporu; birimi (bin TL / TL) düzeltilmiş, elle okunan kâr satırları yerinde (genis_kur)."""
        r = self.v.rapor(k, q)
        if not r or not r.get("kum") or not r.get("bil"):
            return None
        r, ad = copy.deepcopy(r), f"{k}|{AN(q)}"
        if ad in gk.DONEM_KARI:
            r["kum"]["net"] = gk.DONEM_KARI[ad]
        if ad in gk.GECEN_YIL and r.get("kum0"):
            r["kum0"]["net"] = gk.GECEN_YIL[ad]
        kat = self.v._kat(k, q, r)
        r = kd._olcekle(r, kat) if kat != 1.0 else r
        r.setdefault("baslangic", f"{q[0]}-01-01")
        return r

    def paketle(self, k: str, q) -> tuple[dict, bool] | None:
        """({son, yil, gecen}, enflasyon muhasebesi yok mu)."""
        son = self.rapor(k, q)
        if son is None or son.get("eski"):
            return None
        yil = self.rapor(k, (q[0] - 1, 4))
        if yil is not None and q[1] != 4 and yil.get("bitis") != son.get("bil0_tarih"):
            yil = None
        gecen = yil if q[1] == 4 else self.rapor(k, (q[0] - 1, q[1]))
        r = {"son": son, "yil": yil, "gecen": gecen}
        if son["bitis"] < "2023-12-31" or son["bicim"] != kb.GENEL:
            return r, True
        n = kd.nominal_mi(r)
        n = nominal.nominal_mi(gk.yeni_ad(k), None) if n is None else n
        if not n and gecen and gecen["bitis"] < "2023-12-31":     # ilk TMS 29 yılı: geçen yılın özkaynağı eski usulle, ortalamaya katılmaz
            r["gecen"] = {**gecen, "bil": None}
        return r, bool(n)

    def olculer(self, k: str, t, pdg) -> dict | None:
        """Canlı oranlar (oranlar.hesapla) + reel kâr değişimi + kırmızı bayraklar, t günü yayımlanmış son raporla."""
        q = gv.aciklanan(self.v.yayin(k), t)
        if q is None:
            return None
        if t < gv.YENI_BICIM_KARAR:
            return self._isy(k, q, pdg)
        p = self.paketle(k, q)
        if p is None:
            return None
        r, n = p
        h = kd.hesapla(r, pdg, self.harita.get(k), nominal=n)
        if not h or h.get("net_soy") is None:
            return None
        return {**{o: h.get(o) for o in ORANLAR}, "reel_kar": kd._kar_degisimi(r, n), "bayrak": kd.bayraklar(r),
                "net": h["net_soy"], "oz": h.get("ozkaynak")}

    def _isy(self, k: str, q, pdg) -> dict | None:
        """İlk üç karar (KAP eski biçiminde yalnız kâr ve özkaynak okunuyor): kalan kalemler sabit İş Yatırım kopyasından; kâr ve
        özkaynak yine KAP ilk raporundan (havuzdaki 100 hissede)."""
        x = self._eski(self.mali, k) or {}
        asil, tt._deger = tt._deger, bs._deger
        try:
            g = tt.gostergeler(x, *q, pdg)
            satis, faal, amort = (tt.ttm(x, a, *q) for a in ("satis", "faaliyet", "amortisman"))
        finally:
            tt._deger = asil
        out = {o: g.get(o) for o in ORANLAR}
        out["favok_marji"] = (faal + abs(amort)) / satis if satis and faal is not None and amort is not None else None
        net, oz = g.get("net_kar_ttm"), None
        if k in self.v.kodlar:
            a, b, _ = self.v.kar_ozkaynak(k, q)
            if a is not None and b is not None:
                net, oz = a, b
                out["fk"] = pdg / net if pdg and net else None
                out["pddd"] = pdg / oz if pdg and oz else None
                out["nakit_donusumu"] = out["nakit_donusumu"] if net > 0 else None
        bayrak, al = [], lambda a, d: (x.get(a) or {}).get(AN(d))
        n, c = al("net", q), al("cfo", q)
        if n and n > 0 and c is not None and c < 0.5 * n:
            bayrak.append("Kâr nakde dönmüyor")
        marj = []
        for y in (q, (q[0] - 1, q[1])):
            f = []
            for a in ("brut", "satis"):
                s0 = al(a, (y[0], y[1] - 1)) if y[1] > 1 else 0.0
                s1 = al(a, y)
                f.append(s1 - s0 if None not in (s0, s1) else None)
            marj.append(f[0] / f[1] if None not in f and f[1] > 0 else None)
        if None not in marj and marj[0] < marj[1] - 0.05:
            bayrak.append("Brüt marj kırılması")
        finans = ts.finans_grubu_mu(self.harita.get(k))
        return {**out, "reel_kar": g.get("reel_kar_degisim"), "bayrak": [] if finans else bayrak, "net": net, "oz": oz} if net is not None else None

    # ------------------------------------------------------------- canlı puan
    def sektor_puani(self, sektor: str | None, t) -> float | None:
        """Canlı 'sektör trendi' (sektor_durumu.sektor_puani): endeksin t'ye kadarki son iki yılı."""
        e = next((e for e, a in evren.SEKTOR_ENDEKSLERI.items() if a == sektor), None)
        s = self.haftalik_endeks.get(e)
        if s is None or not len(s[s.index <= t].dropna()):
            return None
        son = lambda x: x[x.index <= t].dropna().iloc[-104:]
        return sd.puan_hesapla(sd.endeks_uyarilari(son(s), son(self.haftalik_endeks["XU100"]), sektor))

    def kesit(self, t) -> pd.DataFrame:
        """t günü en likit 250'nin canlı girdileri; puan yalnız havuzdaki (en likit 100, verisi tam) hisselere."""
        v = self.v
        ev = at.likit_evren(v.ort, v.hk, t, BAGLAM)
        havuz = v.kesit(t)
        c = (t.month - 1) // 3
        son = tms29.carpan((2026, 3), (t.year, c) if c else (t.year - 1, 4)) or 1.0      # önceki çeyrek sonunun TÜFE'si
        m = {}
        for k in ev:
            o = self.olculer(k, t, v.piyasa_degeri(k, t))
            s = self.harita.get(k)
            f = lambda ad: mt._f(self.fo[ad], t, k)
            ema = f("ema_ustu")
            m[k] = {**{x: (o or {}).get(x) for x in ORANLAR}, "temettu_verimi": mt._f(self.verim, t, k) if o else None,
                    "goreceli_guc_26h": f("gg26"), "ema40h_ustunde": None if ema is None else bool(ema),
                    "zirve_kirilimi": bool(f("zirve") or 0), "golden_cross": bool(f("golden") or 0), "yillik_oynaklik": f("oynaklik"),
                    "ortalama_hacim_tl": float(v.ort.at[t, k]) / 5 * son, "sektor": s, "sektor_grubu": evren.puan_grubu(gk.yeni_ad(k), s),
                    "banka": gk.yeni_ad(k) in metrikler.BANKALAR or k in metrikler.BANKALAR, "makro_sektor_puani": self.sektor_puani(s, t),
                    "kirmizi_bayraklar": (o or {}).get("bayrak") or [], "_reel_kar": (o or {}).get("reel_kar"), "_ort": f("ort_ustu"),
                    "_net": (o or {}).get("net"), "_oz": (o or {}).get("oz"), "_tam": o is not None and k in havuz.index and bool(havuz.at[k, "tam"])}
        df = pd.DataFrame.from_dict(m, orient="index")
        gp = ts.goreceli_puanlar(df, min_grup=self.kurallar.get("skor", {}).get("sektor_ici_min_hisse", 5))
        sat = {}
        for i, k in enumerate(ev[:gv.LIKIT]):
            if not m[k]["_tam"]:
                continue
            g = gp.loc[k].to_dict()
            p = ts.grup_puanlari({**m[k], "kirmizi_bayraklar": []}, g)
            r = ts.degerlendir(k, dict(m[k]), self.kurallar, g)
            gg, ort, kar = m[k]["goreceli_guc_26h"], m[k]["_ort"], m[k]["_reel_kar"]
            sat[k] = {"skor": r["skor"], "on_filtre": r["on_filtre"], "on_skor": sum(x if x is not None else 3.0 for x in (p["degerleme"], p["kalite"])),
                      "deger_tuzagi": r["deger_tuzagi"], "goreceli_guc_26h": gg, "likit30": i < LIKIT30,
                      "bicak": bool(gg is not None and kar is not None and gg < 0 and ort == 0 and kar < 0),
                      **{f"p_{a}": r.get(f"p_{a}") for a in self.kurallar["agirliklar"]}}
        out = pd.DataFrame.from_dict(sat, orient="index")
        out["skor"] = pd.to_numeric(out["skor"], errors="coerce")
        self.son_girdi = df
        return out


# ----------------------------------------------------------------- canlı seçim zinciri
def liste(k: pd.DataFrame) -> pd.Series:
    """Takip listesi: ön skorla ilk 40 aday -> spekülatif hariç puana göre ilk 15 -> puanı 3,5 ve üstü -> düşen bıçak hariç."""
    from src.tarama import spekulatif_mi

    d = k.loc[k["on_skor"].sort_values(ascending=False).head(ADAY).index]
    d = d[d["skor"].notna()]
    d = d[~spekulatif_mi(d)].sort_values("skor", ascending=False, kind="mergesort").head(LISTE)
    return d.loc[(d["skor"] >= ESIK) & ~d["bicak"], "skor"]


def sepet(k: pd.DataFrame, is_sektoru: dict, en_cok: int | None) -> dict[str, float]:
    """6 BIST 30 (en likit 30) + 4 diğer, aynı sektörden en çok 2; hisse başına en çok %10, kalan fonda."""
    s = liste(k)
    if s.empty:
        return {}
    x = bt.hisse_sec(bst.sektorle_sinirla(s, {a: is_sektoru.get(a) for a in s.index}, en_cok), set(k.index[k["likit30"]]))
    her, _ = bst.hisse_orani(len(x))
    return {a: her for a in x}


def havuz(k: pd.DataFrame) -> list[str]:
    """Rastgele sepetlerin havuzu: canlı kuralın puan verebildiği bütün hisseler (elenme ve eşikten önce)."""
    return list(k.index[k["skor"].notna()])


def rastgele_sepet(sec: dict, k: pd.DataFrame, rng) -> dict[str, float]:
    """Aynı sayıda en likit 30 ve diğer hisse, aynı ağırlık (boş pay yine fonda)."""
    out = {}
    h = k.loc[havuz(k), "likit30"]
    for l30 in (True, False):
        n = sum(bool(k.at[a, "likit30"]) == l30 for a in sec)
        if n:
            out.update(dict.fromkeys(rng.choice(h.index[h == l30], size=n, replace=False)))
    w = next(iter(sec.values()), 0.0)
    return {str(a): w for a in out}


def sektorlu_sepet(sec: dict, k: pd.DataFrame, is_sektoru: dict, rng) -> dict[str, float]:
    w = next(iter(sec.values()), 0.0)
    s = {a: is_sektoru.get(a) or "diğer" for a in k.index}
    return {str(a): w for a in gs.sektor_esli(list(sec), havuz(k), s, rng)}


# ----------------------------------------------------------------- veri kapısı (K1-K6 genis_kur; ekler burada)
def kapi(c: Canli, K: dict, G: dict, yaz=print) -> bool:
    """K7 KAP satış, brüt kâr, amortisman, nakit akışı, borç, nakit, cari oran: iki kaynağın oranı %2 içinde >= %85, %50'den uzak <= %5
       (her kalem). İş Yatırım geçmişi şirketin sonraki raporundaki haliyle yeniden yazıyor: rakamı şirketin BİR SONRAKİ YILIN raporundaki
       geçen yıl sütunuyla tutuyorsa ilk rapor yanlış okunmuş değil, şirket sonradan değiştirmiştir (uyan sayılır, payı yazılır). İlk hali
       kaynakta hiç kalmayan 2022/4-2023/3 ve finans kolu olan şirketin satışı (canlı kod o oranları zaten kullanmaz) karşılaştırılmaz.
    K8 canlı fonksiyonun son 12 ay kârı ve özkaynağı, genis_kur'un sınanmış rakamıyla %1 içinde >= %97.
    K9 sektör endeksleri: hepsi var, 2016'dan beri boş hafta en çok 3; haftalık değişim beş günlük fiyat sınırının içinde (+%61/-%41) ve
       %25'i aşan haftada endeksin değişimi üye hisselerin en düşük ve en yüksek haftalık getirisi arasında (ağırlıklı ortalama, 2 puan pay).
    K10 fiyat geçmişinin eklendiği kopya ile onarılmış serinin 2016 haftalık getirileri: hisselerin >= %95'inde korelasyon >= 0,95.
    K11 kapsama: havuzda puanı olan >= %95; bağlam 250'sinde oranı olan her kararda >= %80."""
    v, s = c.v, {}
    ESLE = {"brüt kâr/satış": ("kum", "brut", "satis", "brut", "satis"), "amortisman/satış": ("kum", "amortisman", "satis", "amortisman", "satis"),
            "nakit akışı/satış": ("kum", "cfo", "satis", "cfo", "satis"), "cari oran": ("bil", "donen", "kvy", "donen", "kvy"),
            "nakit/özkaynak": ("bil", "nakit", "ozkaynak", "nakit", "ozkaynak"), "borç/özkaynak": ("bil", "borc", "ozkaynak", "fin_borc", "ozkaynak")}
    f = {a: [] for a in ESLE}
    for t, k in K.items():
        if t < gv.YENI_BICIM_KARAR:
            continue
        for a in k.index:
            q = gv.aciklanan(v.yayin(a), t)
            r, x = c.rapor(a, q), c._eski(c.mali, a) or {}
            if not r or r["bicim"] != kb.GENEL or gk.yeni_ad(a) in gk.PAY_GRUBU or q in gv.KAP_CEYREK:
                continue
            finans_kolu = abs(r["kum"].get("finans_brut") or 0) > gk.orn.FINANS_KOLU_PAYI * abs(r["kum"].get("brut") or 0)
            sonra = c.rapor(a, (q[0] + 1, q[1])) or {}
            r["bil"]["borc"] = sum(r["bil"].get(b) or 0.0 for b in kd.BORC)
            for ad, (tab, p1, p2, i1, i2) in ESLE.items():
                if tab == "kum" and finans_kolu:
                    continue
                kk = gk.orn._bol(r[tab].get(p1), r[tab].get(p2))
                k0 = gk.orn._bol((sonra.get("kum0") or {}).get(p1), (sonra.get("kum0") or {}).get(p2)) if tab == "kum" else None
                ii = gk.orn._bol((x.get(i1) or {}).get(AN(q)), (x.get(i2) or {}).get(AN(q)))
                if kk is not None and ii is not None:
                    f[ad].append((a, AN(q), abs(kk), abs(ii), np.nan if k0 is None else abs(k0)))
    s["K7"] = True
    for ad, l in f.items():
        d = pd.DataFrame(l, columns=["kod", "q", "kap", "isy", "sonra"]).drop_duplicates(["kod", "q"])
        e = (d["kap"] - d["isy"]).abs()
        g = e / d[["kap", "isy"]].max(axis=1).clip(lower=1e-9)
        ayni = (g <= 0.02) | (e <= 0.002)
        e2 = (d["sonra"] - d["isy"]).abs()
        ok = ayni | (e2 <= 0.02 * d[["sonra", "isy"]].max(axis=1)) | (e2 <= 0.002)
        uzak = ~ok & (g > 0.5) & (e > 0.02)
        s["K7"] &= bool(ok.mean() >= 0.85 and uzak.mean() <= 0.05)
        yaz(f"K7 {ad}: {len(d)} dönem, uyan %{ok.mean()*100:.1f} (aynı %{ayni.mean()*100:.1f}, gerisini şirket sonraki yılın raporunda değiştirmiş), çok uzak %{uzak.mean()*100:.1f}: "
            + "; ".join(f"{r.kod}|{r.q} {r.kap:.2f}/{r.isy:.2f}" for r in d[uzak].itertuples())[:1500])
        yaz("   yıllara göre uyum: " + str(ok.groupby(d["q"].str[:4]).mean().round(2).to_dict()))
    kot, n = [], 0
    for t, k in K.items():
        for a in k.index:
            net, oz, kay = v.kar_ozkaynak(a, gv.aciklanan(v.yayin(a), t))
            n += 1
            x = G[t].loc[a]
            if abs(x["_net"] - net) > 0.01 * abs(net) + 1e5 or (x["_oz"] is not None and pd.notna(x["_oz"]) and abs(x["_oz"] / oz - 1) > 0.01):
                kot.append(f"{a} {t.date()} {x['_net']/1e6:.0f}/{net/1e6:.0f} {(x['_oz'] or 0)/1e6:.0f}/{oz/1e6:.0f} {kay}")
    s["K8"] = 1 - len(kot) / n >= 0.97
    yaz(f"K8 canlı fonksiyon ile sınanmış rakam: {n} hisse-karar, uymayan {len(kot)}: {kot[:50]}")
    b, eksik = c.haftalik_endeks, [e for e in evren.SEKTOR_ENDEKSLERI if e not in c.haftalik_endeks]
    x = {e: y[y.index >= "2016-01-01"] for e, y in b.items()}
    sic = {e: round(float(y.pct_change(fill_method=None).abs().max()), 2) for e, y in x.items()}
    yeni = {e: str(y.dropna().index[0].date()) for e, y in b.items() if y.dropna().index[0] > pd.Timestamp("2015-01-01")}
    bos = {e: int(y.loc[y.first_valid_index():].isna().sum()) for e, y in x.items()}
    buyuk, kotu9 = [], []
    g_ = pd.DataFrame({a: y["Close"] for a, y in c.paket["fiyatlar"].items() if len(y)}).pct_change(fill_method=None)
    for e, y in x.items():
        z = y.pct_change(fill_method=None)
        for t, d_ in z[z.abs() > 0.25].items():
            u = g_.loc[t, [k for k in g_ if c.harita.get(k) == evren.SEKTOR_ENDEKSLERI.get(e)]].dropna() if e != "XU100" else g_.loc[t].dropna()
            o = (float(u.min()), float(u.max())) if len(u) else (np.nan, np.nan)
            buyuk.append(f"{e} {t.date()} {d_:+.2f} (üye {len(u)}: {o[0]:+.2f}/{o[1]:+.2f})")
            if not (-0.41 <= d_ <= 0.62 and o[0] - 0.02 <= d_ <= o[1] + 0.02):
                kotu9.append(buyuk[-1])
    s["K9"] = not eksik and not kotu9 and max(bos.values()) <= 3
    yaz(f"   %25'i aşan haftalar {len(buyuk)}; açıklanamayan {kotu9}")
    yaz(f"K9 sektör endeksi: eksik {eksik}, sonradan başlayan {yeni}, en büyük haftalık değişim {max(sic.items(), key=lambda z: z[1])}, boş hafta {({e: y for e, y in bos.items() if y})}")
    kor = {}
    for k in v.kodlar:
        e = c._eski({a: y["Close"] for a, y in c.paket["fiyatlar"].items() if len(y)}, k)
        if e is None or v.duz[k].first_valid_index() is None or v.duz[k].first_valid_index() > pd.Timestamp("2016-02-01"):
            continue
        z = pd.concat([e.pct_change(fill_method=None), v.duz[k].pct_change(fill_method=None)], axis=1).loc["2015-12-01":"2016-12-31"].dropna()
        if len(z) > 15:
            kor[k] = float(z.corr().iloc[0, 1])
    dusuk = {k: round(y, 2) for k, y in kor.items() if not y >= 0.95}
    s["K10"] = len(dusuk) / max(len(kor), 1) <= 0.05
    yaz(f"K10 fiyat geçmişi eki: {len(kor)} hisse, uymayan {dusuk}")
    puan = pd.Series({t: (k["skor"].notna() | ~k["on_filtre"].astype(bool)).mean() for t, k in K.items()})
    bag = pd.Series({t: g["pddd"].notna().mean() for t, g in G.items()})
    s["K11"] = puan.mean() >= 0.95 and bag.min() >= 0.80
    yaz(f"K11 kapsama: havuzda puanlanan ort. %{puan.mean()*100:.1f} (en az %{puan.min()*100:.0f}); bağlam 250'de oranı olan ort. %{bag.mean()*100:.1f}, en az %{bag.min()*100:.0f} ({bag.idxmin().date()})")
    yaz("EK KAPI " + ("GEÇTİ" if all(s.values()) else "KALDI") + ": " + ", ".join(f"{a} {'geçti' if b else 'KALDI'}" for a, b in s.items()))
    return bool(all(s.values()))


def aykiri(K: dict, G: dict, yaz=print) -> None:
    """Puanı etkileyebilecek uç oranlar (elle bakmak için; getiri yok)."""
    d = pd.concat([G[t].loc[K[t].index].assign(t=str(t.date())) for t in K])
    for ad, alt, ust in (("fk", 1.5, None), ("pddd", 0.15, 60), ("fd_favok", 0.8, None), ("roe", None, 1.5), ("favok_marji", None, 1.0), ("cari_oran", 0.1, 25)):
        x = pd.to_numeric(d[ad], errors="coerce")
        u = d[((x > 0) & (x < alt) if alt else False) | ((x > ust) if ust else False)]
        yaz(f"uç {ad}: " + "; ".join(f"{k} {r['t'][:7]} {r[ad]:.2f}" for k, r in u.iterrows())[:900])


def _sifrele(metin: str) -> str:
    """Bugünkü kurguya en yakın liste herkese açık kayda düz yazılmaz (yalnız kurgunun canlıya benzerliğini sınamak için)."""
    p = subprocess.run(["openssl", "smime", "-encrypt", "-aes256", "-binary", "-outform", "PEM", ".github/tani.pem"], input=metin.encode(), capture_output=True)
    return p.stdout.decode()


def sadakat(c: Canli, yaz=print) -> None:
    """Kurgu, verideki son haftada bugünkü canlı listeyi veriyor mu? (18.12.2026 kapanışı; getiri yok)"""
    t = c.idx[-1]
    c.v.ev[t] = [k for k in at.likit_evren(c.v.ort, c.v.hk, t, gv.LIKIT) if k in c.v.duz]
    try:
        k = c.kesit(t)
    finally:
        del c.v.ev[t]
    l = liste(k)
    x = k.sort_values("skor", ascending=False).head(25).drop(columns=["on_filtre", "deger_tuzagi"]).round(2)
    yaz(f"Sadakat {t.date()}: listede {len(l)} hisse\n" + _sifrele(l.to_string() + "\n\n" + x.to_string()))


# ----------------------------------------------------------------- tek koşu
def main() -> int:
    from src import dogruluk as dg

    yalniz_kapi = "--kapi" in sys.argv
    if not yalniz_kapi and not dg.kayitli_mi(TEST_ADI):
        print("[hata] ön kayıt yok", file=sys.stderr)
        return 1
    v, kayit = gk.Veri(), []
    yaz = print if yalniz_kapi else kayit.append
    temel = gk.kapi(v, yaz)
    c = Canli(v)
    K, G = {}, {}
    for t in c.gunler:
        K[t] = c.kesit(t)
        G[t] = c.son_girdi
    ek = kapi(c, K, G, yaz)
    en_cok = bst.sektor_siniri()
    secim = {t: sepet(k, c.is_sektoru, en_cok) for t, k in K.items()}
    if yalniz_kapi:
        aykiri(K, G)
        sadakat(c)
        n = pd.Series({t: len(s) for t, s in secim.items()})
        print(f"Kurgu: {len(n)} karar, sepette ort. {n.mean():.1f} hisse (en az {n.min()}, en çok {n.max()}), havuz ort. {np.mean([len(havuz(k)) for k in K.values()]):.0f}; "
              f"yıllara göre {n.groupby(n.index.year).mean().round(1).to_dict()}")
        return 0
    if not (temel and ek):
        print("VERİ KAPISI KALDI, test koşmadı.\n" + "\n".join(x[:300] for x in kayit))
        return 1

    BAS, BIT = gs.BAS, gs.BIT
    r, cik = gs.getiriler(v), gs.cikislar(v)
    rk = gs.rakip_serileri(v, r)
    nakit = rk["KTV / mevduat"]
    R = gs.elde(r, cik, nakit, -0.30)
    secim = {t: s for t, s in secim.items() if t < BIT}
    yil = at.yillik
    son = {m: at.portfoy(R, secim, nakit, m) for m in (0.0,) + gs.MALIYETLER}
    hep = {t: list(d.index[d["fiyat"]]) for t in v.ev if t < BIT for d in [v.kesit(t)]}
    esit = {m: gs.portfoy(R, hep, nakit, m) for m in gs.MALIYETLER}
    bas = son[0.0].index[0]
    seri = {ad: pd.concat([pd.Series({bas: 1.0}), (1 + x[x.index > bas]).cumprod()]) for ad, x in rk.items()}

    rng = np.random.default_rng(TOHUM)
    def cek(fn):
        out = []
        for _ in range(ADET):
            s = at.portfoy(R, {t: fn(t) for t in secim}, nakit, 0.0)
            out.append(s / s.iloc[0])
        return out
    ra = cek(lambda t: rastgele_sepet(secim[t], K[t], rng))
    rs = cek(lambda t: sektorlu_sepet(secim[t], K[t], c.is_sektoru, rng))

    def yuzdelik(a, b):
        ys = yil(son[0.0], a, b)
        ya, ye = (np.array([yil(x, a, b) for x in z]) for z in (ra, rs))
        return ys, float((ya < ys).mean()), float((ye < ys).mean()), float(np.median(ya)), float(np.median(ye))
    ys, pa, pe, ma, me = yuzdelik(bas, BIT)
    karar_y = min(pa, pe)
    satir, gecer = [], True
    y = gs._y
    for m in gs.MALIYETLER:
        for ad in ("eşit 100", "BIST 100", "BIST 30 fonu"):
            z = esit[m] if ad == "eşit 100" else seri[ad]
            s_ = yil(son[m], bas, BIT)
            geri = min(yil(son[m], max(a, bas), b) - yil(z, max(a, bas), b) for _, a, b in gs.DONEMLER)
            ok = s_ > yil(z, bas, BIT) and geri >= -gs.GERI_SINIR
            gecer &= ok
            satir.append(f"masraf {y(m)} {ad}: sepet {y(s_)}, rakip {y(yil(z, bas, BIT))}, kötü dönemde fark {geri*100:+.1f} puan -> {'geçti' if ok else 'KALDI'}")
    tablo = {"Bugünkü kural (%0,4)": son[0.004], "Bugünkü kural (%0,9)": son[0.009], "Eşit 100 (%0,4)": esit[0.004], **seri}
    ayr = {a: yil(at.portfoy(gs.elde(r, cik, nakit, a), secim, nakit, 0.004), bas, BIT) for a in (0.0, -1.0)}
    n = [len(s) for s in secim.values()]
    g = sorted(secim)
    fark = (son[0.004].iloc[::26].pct_change() - seri["BIST 30 fonu"].reindex(son[0.004].index).iloc[::26].pct_change()).dropna()
    oz = [f"KARAR: {gs.karar(karar_y, gecer)}",
          f"Rastgele yüzdelik %{pa*100:.1f} (ortanca {y(ma)}), sektör eşli %{pe*100:.1f} (ortanca {y(me)}); karar sayısı %{karar_y*100:.1f}. Sepet masrafsız {y(ys)}."]
    for ad, a, b in gs.DONEMLER:
        z = yuzdelik(max(a, bas), b)
        oz.append(f"{ad}: sepet {y(z[0])}, rastgele yüzdelik %{z[1]*100:.1f} (ortanca {y(z[3])}), sektör eşli %{z[2]*100:.1f} (ortanca {y(z[4])}) (yalnız bilgi)")
    oz += ["Şartlar: " + ("hepsi tuttu" if gecer else "tutmadı"), *satir,
           f"{'':38s} yıllık | " + " | ".join(a for a, *_ in gs.DONEMLER + (gs.SONRA_2024,)) + " | en büyük düşüş | oynaklık"]
    for ad, s in tablo.items():
        s = s.dropna()
        oz.append(f"{ad:38s} {y(yil(s, bas, BIT))} | " + " | ".join(y(yil(s, max(a, bas), b)) for _, a, b in gs.DONEMLER + (gs.SONRA_2024,))
                  + f" | {y(at.en_buyuk_dusus(s, bas, BIT))} | {y(s.pct_change().std() * 52 ** 0.5)}")
    oz += [f"Borsadan çıkış varsayımı: -%30 ana; 0 ile {y(ayr[0.0])}, -%100 ile {y(ayr[-1.0])} (%0,4 masraf).",
           f"Sepette ort. {np.mean(n):.1f} hisse (en az {min(n)}, en çok {max(n)}), boş kalan pay ort. {y(1 - np.mean([sum(s.values()) for s in secim.values()]))}; havuz ort. {np.mean([len(havuz(K[t])) for t in g]):.0f}; "
           f"yenilemede değişen hisse {y(np.mean([1 - len(set(secim[a]) & set(secim[b])) / max(len(secim[b]), 1) for a, b in zip(g, g[1:])]))}.",
           f"Altı aylık dönemlerin {y(float((fark > 0).mean()))} kadarında BIST 30 fonunun önünde ({len(fark)} dönem).",
           f"Dönem {bas.date()} - {son[0.004].index[-1].date()}, {len(secim)} karar günü. {[x for x in kayit if 'KAPI' in x]}",
           "Yatırım tavsiyesi değildir."]
    (gv.KOK / "raporlar").mkdir(exist_ok=True)
    (gv.KOK / "raporlar" / f"canli_sepet_ozet_{date.today().isoformat()}.txt").write_text("\n".join(oz) + "\n", encoding="utf-8")
    print("\n".join(oz))
    return 0


if __name__ == "__main__":
    sys.exit(main())
