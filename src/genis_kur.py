"""Geniş sepet testi: indirilen verinin birleştirilmesi ve veri kapısı (test sonucu üretmez).

Kaynak sırası: kâr, özkaynak ve sermaye şirketin KAP'taki İLK raporundan (İş Yatırım geçmişi sonradan yeniden yazıyor:
HEKTS 2021 özkaynağı 5.032, ilk raporda 1.412 mn TL); KAP'ta okunamayan dönem İş Yatırım'dan. Fiyat bülten, sermaye
işlemi düzeltmesi TradingView, sermaye artırımının günü İş Yatırım olay tablosu (hak kullanım günü).

Kapı (23.12.2026; ilk sürümde K1-K3 kaldı, onarımdan sonra, hiçbir getiri görülmeden bu haliyle yazıldı). Biri kalırsa test koşmaz:
  K1 kapsama: karar günü en likit 100'ün verisi tam payı ortalama >= %95, hiçbir kararda < %90. O gün KAP'ta 12 aylık
     raporu bulunmayan hisse (yeni halka arz, raporunu yayımlamayan) eksik veri değil, kural gereği havuz dışıdır; ayrı yazılır.
  K2 sermaye: karar günlerindeki sermaye, son yayımlanan KAP raporundakiyle ya da karar gününden hemen önce biten çeyreğin KAP
     raporundakiyle (o gün gerçekte geçerli olan) aynı (<= %1) ya da arada kayıtlı artırım/azaltım var: >= %99.
  K3 kâr ve özkaynak: rakamların >= %97'si KAP ilk raporundan; iki kaynağın %2 içinde tuttuğu pay >= %85; %50'den çok ayrışan
     pay <= %3 (yazılır, tek tek bakılır).
  K4 bugünkü piyasa değeri: hazır oran ekranıyla fark <= %3 olan hisse payı >= %97.
  K5 fiyat: bülten ile düzeltilmiş seri arasında sermaye değişimiyle açıklanmayan > %5 haftalık fark, hisse-haftaların en çok binde biri.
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
from src import kap_bilanco as kb
from src import kap_denetimi as kd
from src import nominal, tms29
from src import oranlar as orn

AN = orn._anahtar
# Birden çok pay grubu işlem gören şirket: İş Yatırım yalnız grubun payını verir; kâr, özkaynak, sermaye KAP'tan (şirketin tamamı),
# piyasa değeri grupların toplamı (fiyat x o grubun payı).
GRUPLAR = [{"KRDMA": 240.3e6, "KRDMB": 119.5e6, "KRDMD": 780.2e6}, {"ADANA": 88.2e6, "ADBGR": 82.9e6, "ADNAC": 165.3e6}]
PAY_GRUBU = {k: g for g in GRUPLAR for k in g}
# Kâr tablosunun geçen yıl sütunu raporun kendi özkaynak değişim tablosuyla çelişenler: özkaynak tablosundaki tutar (elle okundu).
GECEN_YIL = {"KZBGY|2025Q2": 7219863617.0, "PEKGY|2025Q2": 561.2e6, "ZOREN|2016Q3": -381.2e6, "TSPOR|2025Q2": -625.8e6,
             "GSRAY|2017Q2": -144.7e6, "TAVHL|2019Q2": 460.0e6, "MOBTL|2022Q3": 107.0e6, "TMSN|2022Q3": 40.9e6, "TTKOM|2016Q3": -131.5e6,
             "EGEEN|2016Q3": 83.4e6, "TURSG|2021Q2": 679.0e6, "AFYON|2018Q3": 26.2e6, "AFYON|2019Q1": -4.6e6}
# Kâr tablosunda ana ortaklık satırı yanlış, bilançodaki dönem net kârı farklı olanlar (bilançodaki tutar).
DONEM_KARI = {"PEKGY|2025Q2": 444.0e6, "AFYON|2017Q2": -5.9e6, "AFYON|2017Q3": 26.2e6, "AFYON|2018Q3": 10.9e6, "AFYON|2019Q1": -14.5e6, "ALTNY|2024Q4": 304.4e6}
# Borsadan çıkmış, hazır temettü serisi olmayan hisseler: KAP yıl sonu nakit akışındaki ödenen temettü (mn TL), Mayıs sonu piyasa
# değerine bölünür (SODA'da 27.05.2016 düşüşü bununla tutar). %15'i aşan yıl iki ödeme sayılır (Mayıs ve Kasım).
ODENEN_TEMETTU = {
    "ADNAC": {2016: 148.5, 2017: 145.0, 2018: 116.0, 2019: 233.6}, "ANACM": {2016: 6.0, 2017: 60.3, 2018: 67.9, 2019: 124.9, 2020: 100.5},
    "ASLAN": {2016: 49.4, 2018: 40.0, 2019: 0.1}, "BMEKS": {2016: 2.1}, "SODA": {2016: 240.5, 2017: 201.1, 2018: 225.7, 2019: 345.0, 2020: 245.0},
    "TRKCM": {2016: 104.3, 2017: 120.4, 2018: 170.0, 2019: 199.4, 2020: 130.0}}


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
        self.kap = {a: v for a, v in gv.kap_oku().items() if v}
        self.duz = self._duzeltilmis()
        self.adim = self._adimlar()

    # ---- fiyat
    def olaylar(self, k: str) -> dict:
        """Sermaye artırımı: hak kullanım günü -> sonraki sermaye."""
        return {pd.Timestamp(t): c for t, c in sorted((self.f["olay"].get(yeni_ad(k)) or {}).items()) if c and c > 0}

    def _duzeltilmis(self) -> pd.DataFrame:
        """Bülten koduna göre haftalık düzeltilmiş kapanış (temettüsüz). Haftalık getiri:
        1. TradingView'in bölünmeye göre düzeltilmiş serisi (ham).
        2. Bizim kurumsal_islem_duzelt o hafta bir DÜŞÜŞÜ silmişse onunki (TradingView'in atladığı artırım, büyük temettü).
        3. Bir YÜKSELİŞİ silmişse: yakında sermaye olayı varsa onunki, yoksa ham (gerçek yükseliş, ör. 03.2017 YESIL).
        4. Sermaye olayı olmayan haftada ham ile bülten %5'ten çok ayrışıyorsa bülten (resmi kapanış). Olay tablosu eksik olabilir
           (AEFES 06.2025, TERA 10.2025): bülten düşmüş ve raporlardaki sermaye o dönemde artmışsa bölünmedir, ham kalır.
        Hazır serisi olmayan (borsadan çıkmış) hissede bölünme günü _bedelsiz_bol ile bulunur."""
        out, arsiv, idx = {}, None, self.hk.index
        for k in self.kodlar:
            y = yeni_ad(k)
            ham, duz = self.f["ham"].get(y), self.f["duz"].get(y)
            if ham is None:
                if arsiv is None:
                    arsiv = eg.arsiv_oku()
                a = arsiv[arsiv["kod"] == k].drop_duplicates("tarih").set_index("tarih").sort_index()["kapanis"]
                a = self._bedelsiz_bol(k, a)
                out[k] = eg.sermaye_islemi_duzelt(a)[0].resample("W-FRI").last().reindex(idx)
                continue
            ham, duz, b = ham.reindex(idx), duz.reindex(idx), self.hk[k]
            h, d, r = (x / x.shift(1) for x in (ham, duz, b))
            olay = list(self.olaylar(k))
            yakin = pd.Series([any(-10 <= (t - o).days <= 17 for o in olay) for t in idx], index=idx)
            son = b.last_valid_index()
            hedef = h.where(~(h / d < 0.97), d).where(~((h / d > 1.03) & yakin), d)
            artis, dusus = pd.Series(False, index=idx), pd.Series(False, index=idx)
            s_ = self._sermaye_serisi(k)
            for a, z in zip(list(s_), list(s_)[1:]):
                x = artis if s_[z] / s_[a] > 1.03 else dusus if s_[z] / s_[a] < 0.97 else None
                if x is not None:
                    x |= (idx > self._donem_sonu(k, a) - pd.Timedelta(days=75)) & (idx <= self._donem_sonu(k, z) + pd.Timedelta(days=100))
            resmi = ~yakin & ~(artis & (r / h < 0.95)) & ~(dusus & (r / h > 1.05)) & ((r / h - 1).abs() > 0.05) & (idx < son) & (hedef == h)
            hedef = hedef.where(~resmi, r)
            azalis = [t for (t, c), (_, c0) in zip(list(self.olaylar(k).items())[1:], self.olaylar(k).items()) if c < c0]
            ters = (hedef / r < 0.95) & ~pd.Series([any(-10 <= (t - o).days <= 17 for o in azalis) for t in idx], index=idx) & (idx < son) & (r < 1.6) & ~dusus
            hedef = hedef.where(~ters, r)     # 5. Azaltım yokken düzeltme getiriyi düşürüyorsa (iptal edilen artırım, TSPOR 06.2025) bülten
            k_ = (h / hedef).where(h.notna() & hedef.notna(), 1.0)
            out[k] = ham * k_[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        d = pd.DataFrame(out).reindex(idx)
        son = self.hk[self.kodlar].apply(lambda s: s.last_valid_index())
        for k in self.kodlar:           # eski kod kendi son işlem gününden sonra yeni kodla sürer; diğerleri biter
            if k not in gv.AD_DEGISTI:
                d.loc[d.index > son[k], k] = np.nan
        return d

    def _bedelsiz_bol(self, k: str, a: pd.Series) -> pd.Series:
        """Borsadan çıkmış hissenin %25'ten küçük bölünmesi (SODA, TRKCM, ANACM): raporda sermayenin arttığı dönemde, piyasaya göre
        düşüşü beklenen orana (eski/yeni sermaye) en yakın gün; 3 puandan uzaksa bölünme yazılmaz."""
        s = self._sermaye_serisi(k)
        piy = self.k_gun.pct_change(fill_method=None).median(axis=1)
        rel = a.pct_change() - piy.reindex(a.index)
        a = a.copy()
        self.bolunen = getattr(self, "bolunen", [])
        for q, z in zip(list(s), list(s)[1:]):
            b = s[q] / s[z] - 1
            if not -0.25 < b < -0.03:
                continue
            w = rel[(rel.index > self._donem_sonu(k, q) - pd.Timedelta(days=30)) & (rel.index <= self._donem_sonu(k, z) + pd.Timedelta(days=60))]
            if not len(w):
                continue
            t = (w - b).abs().idxmin()
            tamam = abs(w[t] - b) <= 0.03
            self.bolunen.append((k, str(t.date()), round(b, 3), round(float(w[t]), 3), [(str(i.date()), round(float(x), 3)) for i, x in w.nsmallest(3).items()], tamam))
            if tamam:
                a[a.index < t] *= 1 + b
        return a

    def temettuler(self) -> pd.DataFrame:
        """Haftalık temettü verimi (brüt, o haftaki fiyata göre), bütün kodlar."""
        idx = self.hk.index
        d = pd.DataFrame({c: self.f["temettu"].get(yeni_ad(c), pd.Series(dtype=float)) for c in self.duz.columns}).reindex(idx).fillna(0.0)
        for k, yillar in ODENEN_TEMETTU.items():
            for y, tutar in yillar.items():
                t = idx[idx >= pd.Timestamp(f"{y}-05-27")][0]
                pay = tutar * 1e6 / (self.piyasa_degeri(k, t) or np.nan) if k in d and pd.notna(self.hk.at[t, k]) else np.nan
                if pd.isna(pay):
                    continue
                gunler = [t] if pay <= 0.15 else [t, idx[idx >= pd.Timestamp(f"{y}-11-15")][0]]
                for g in gunler:
                    d.at[g, k] += pay / len(gunler)
        return d.clip(0, 0.15)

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

    def _yil_sonu(self, k: str, q, r: dict) -> dict | None:
        y = self.rapor(k, (q[0] - 1, 4))
        return y if y and y.get("kum") and y["bitis"] == r.get("bil0_tarih") else None

    def _kap(self, k: str, q) -> tuple[float | None, float | None, str]:
        """KAP ilk raporundan son 12 ay net kâr (ana ortaklık) ve özkaynak, raporun kendi TL'siyle."""
        r = self.rapor(k, q)
        if not r or not r.get("kum") or not r.get("bil") or r["kum"]["net"] == 0:     # 0: okunamamış satır (SODA 2015/4)
            return None, None, "KAP yok"
        kat, oz = self._kat(k, q, r), r["bil"]["ozkaynak"]
        net = DONEM_KARI.get(f"{k}|{AN(q)}", r["kum"]["net"])
        if r["ay"] >= 12:
            return net * kat, oz * kat, "KAP"
        y = self._yil_sonu(k, q, r)
        if y is None or not r.get("kum0") or y["kum"]["net"] == 0:
            return None, oz * kat, "KAP yıl sonu yok"
        # Yıl sonu rakamını bu raporun TL'sine çeviren çarpan raporun kendisinde: aynı yıl sonu özkaynağının iki yazılışı.
        c, (a, b) = 1.0, ((r.get("bil0") or {}).get("ozkaynak_toplam"), (y.get("bil") or {}).get("ozkaynak_toplam"))
        tufe = tms29.carpan(kd._takvim(r["bitis"]), kd._takvim(y["bitis"])) if y["bitis"] >= "2023-12-31" else None
        if tufe:
            nom = nominal.nominal_mi(yeni_ad(k), None) or r["bicim"] != kb.GENEL
            if a and b:                       # rapor ne diyorsa o: TÜFE oranı mı, aynı tutar mı
                nom = abs(a / b - 1) < abs(a / b / tufe - 1)
            c = 1.0 if nom else tufe
        net0 = GECEN_YIL.get(f"{k}|{AN(q)}", r["kum0"]["net"])
        yil = DONEM_KARI.get(f"{k}|{q[0] - 1}Q4", y["kum"]["net"])
        return (net + yil * self._kat(k, (q[0] - 1, 4), y) / kat * c - net0) * kat, oz * kat, "KAP"

    def _kat(self, k: str, q, r: dict) -> float:
        """Birimi yanlış yazılmış rapor ('bin TL' / 'TL' / 'milyon TL'; VAKFN 2025, PGSUS 2021/1, THYAO 2015): sermayesi komşu
        dönemlerin bin katı ya da binde (milyonda) biri. Sermaye tek adımda 200 kat değişmez."""
        s, d = (r.get("bil") or {}).get("sermaye"), self._isy_sermaye(k)
        c = d.get(q) or (float(np.median(list(d.values()))) if d else 0) or self._kap_medyan(k)
        if not s or not c or 1 / 200 < c / s < 200:
            return 1.0
        return 10.0 ** (3 * round(np.log10(c / s) / 3))

    @lru_cache(maxsize=None)
    def _kap_medyan(self, k: str) -> float:
        x = [r["bil"]["sermaye"] for a, r in self.kap.items() if a.split("|")[0] in (k, yeni_ad(k)) and (r.get("bil") or {}).get("sermaye")]
        return float(np.median(x)) if x else 0.0

    def _isy(self, k: str, q) -> tuple[float | None, float | None, str]:
        if q in gv.KAP_CEYREK and not any(g["nominal"] for g in self.tablo(k)):
            return None, None, "kaynak yeniden yazılmış"
        for g in self.tablo(k):
            oz = self._al(g, "oz", q, q)
            p = [self._al(g, "net", x, q) for x in ((q,) if q[1] == 4 else (q, (q[0] - 1, 4), (q[0] - 1, q[1])))]
            if oz is not None and None not in p:
                return (p[0] if len(p) == 1 else p[0] + p[1] - p[2]), oz, g["grup"]
        return None, None, "tablo yok"

    def kar_ozkaynak(self, k: str, q) -> tuple[float | None, float | None, str]:
        """(son 12 ay net kâr, özkaynak, kaynak): q dönemi yayımlandığı günkü TL ile. Önce KAP ilk raporu."""
        net, oz, n = self._kap(k, q)
        if net is not None and oz is not None:
            return net, oz, n
        if k in PAY_GRUBU or k == "MRDIN":
            return None, None, n
        i = self._isy(k, q)
        return i if i[0] is not None else (None, oz, n)

    @lru_cache(maxsize=None)
    def finans_mi(self, k: str) -> bool:
        r = next((v for a, v in self.kap.items() if a.split("|")[0] in (k, yeni_ad(k))), None)
        return r["bicim"] != kb.GENEL if r else any(g["grup"] != "XI_29" for g in self.tablo(k)[:1])

    # ---- sermaye ve piyasa değeri
    @lru_cache(maxsize=None)
    def _isy_sermaye(self, k: str) -> dict:
        s: dict = {}
        for g in self.tablo(k):
            for q, v in g["sermaye"].items():
                if v and v > 0:
                    s.setdefault(orn._q(q), v)
        m = float(np.median(list(s.values()))) if s else 0        # "bin TL" hatası (VAKFN 2024 ve 2025: 4 ve 5)
        return {q: v * 1000 if 0 < v < m / 200 else v for q, v in sorted(s.items())}

    @lru_cache(maxsize=None)
    def _sermaye_serisi(self, k: str) -> dict:
        """Dönem -> ödenmiş sermaye: KAP ilk raporu, yoksa İş Yatırım (birleşmede geçmişi değişen MRDIN'de yalnız KAP)."""
        s = {} if k in PAY_GRUBU or k == "MRDIN" else dict(self._isy_sermaye(k))
        for a, r in self.kap.items():
            kod, q = a.split("|")
            if kod in (k, yeni_ad(k)) and (r.get("bil") or {}).get("sermaye") and not (k == "MRDIN" and kod != k):
                q = orn._q(q)
                s[q] = r["bil"]["sermaye"] * self._kat(k, q, r)
        qs = sorted(s)
        for a, b, c in zip(qs, qs[1:], qs[2:]):     # tek çeyrek sapıp eski yerine dönen sermaye yazım hatasıdır (ESEN 2021/1)
            olay = any(abs(x / s[b] - 1) < 0.01 and abs((self._donem_sonu(k, b) - t).days) < 120 for t, x in self.olaylar(k).items())
            if abs(s[a] / s[c] - 1) < 0.001 and abs(s[b] / s[a] - 1) > 0.001 and not olay:      # POLHO 2025: bedelsiz, sonra azaltım
                s[b] = s[a]
        return {q: s[q] for q in qs}

    @lru_cache(maxsize=None)
    def _donem_sonu(self, k: str, q) -> pd.Timestamp:
        """Gerçek dönem sonu: özel hesap dönemli şirkette (kulüpler: yıl sonu 31 Mayıs) KAP raporundaki tarih."""
        r = self.rapor(k, q)
        if r and r.get("bitis"):
            return pd.Timestamp(r["bitis"])
        f = [(pd.Timestamp(x["bitis"]) - pd.Timestamp(tms29._ceyrek_sonu(*orn._q(a.split("|")[1])))).days
             for a, x in self.kap.items() if a.split("|")[0] in (k, yeni_ad(k)) and x.get("bitis")]
        return pd.Timestamp(tms29._ceyrek_sonu(*q)) + pd.Timedelta(days=int(np.median(f)) if f else 0)

    @lru_cache(maxsize=None)
    def sermaye_yolu(self, k: str) -> pd.Series:
        """Haftalık ödenmiş sermaye. Artırım hak kullanım gününden geçerlidir (fiyat o gün bölünür). Olay tablosunda
        olmayan değişim (tahsisli, birleşme, azaltım): fiyatın bölündüğü hafta, bölünmediyse dönem sonu."""
        s, idx = self._sermaye_serisi(k), self.hk.index
        if not s:
            return pd.Series(np.nan, index=idx)
        qs, gun = list(s), lambda q: self._donem_sonu(k, q)
        olay = [(t, c) for t, c in self.olaylar(k).items() if t > gun(qs[0]) - pd.Timedelta(days=30)]
        kabul = [(t, c) for t, c in olay if gun(qs[-1]) - t < pd.Timedelta(days=200)
                 or any(abs(s[q] / c - 1) < 0.01 and -200 <= (gun(q) - t).days <= 400 for q in qs)]
        ad = self.adim[k] if k in self.adim else pd.Series(1.0, index=idx)
        # Fiyat o gün bölünmüş ama sonraki rapor yeni sermayeyi göstermiyorsa (tescil gecikmesi, ara basamak, kaynak eski sermayeyi
        # yazıyor): bölünme oranı sermaye oranını tutuyorsa ya da sermaye sonradan o düzeye varmışsa olay geçerlidir.
        for t, c in olay:
            w = ad[(idx >= t - pd.Timedelta(days=3)) & (idx <= t + pd.Timedelta(days=10))]
            if (t, c) in kabul or not (w < 0.95).any():
                continue
            once = [s[q] for q in qs if gun(q) < t] + [x for o, x in olay if o < t]
            once = max((x for x in once if x < c), default=None)
            if (once and abs(w.min() / (once / c) - 1) < 0.06) or any(s[q] >= c * 0.99 for q in qs if 0 <= (gun(q) - t).days < 400):
                kabul.append((t, c))
        kabul.sort()
        degisim = list(kabul)
        ad = ad.where(~pd.Series([any(-3 <= (w - t).days <= 10 for t, _ in kabul) for w in idx], index=idx), 1.0)   # o bölünmenin sahibi belli
        for a, b in zip(qs, qs[1:]):
            r = s[b] / s[a]
            if abs(r - 1) < 0.001 or any(abs(s[b] / c - 1) < 0.01 and -400 <= (gun(b) - t).days <= 400 for t, c in kabul):
                continue
            pencere = (idx > gun(a) - pd.Timedelta(days=75)) & (idx <= gun(b) + pd.Timedelta(days=100))
            x = ad[pencere]
            if b == qs[-1] and r >= 1.25 and not (x < 0.95).any() and k != "MIATK":
                continue            # son çeyrek: tescil edilmiş ama henüz bölünmemiş bedelsiz (MTRKS, SARKY); MIATK 2026 birleşme
            x = x[x < 0.95] if r > 1 else x[x > 1.05]
            degisim.append(((x.idxmin() if r > 1 else x.idxmax()) - pd.Timedelta(days=1) if len(x) else gun(b), s[b]))
        yol = pd.Series(np.nan, index=idx)
        yol[idx >= gun(qs[0]) - pd.Timedelta(days=95)] = s[qs[0]]
        for t, c in sorted(degisim):
            yol[idx >= t] = c
        return yol

    def piyasa_degeri(self, k: str, t) -> float | None:
        if k in PAY_GRUBU:
            x = [self.hk[g].loc[:t].iloc[-3:].ffill().iloc[-1] * n if g in self.hk else np.nan for g, n in PAY_GRUBU[k].items()]
            return float(sum(x)) if all(pd.notna(i) for i in x) else None
        x, c = self.hk.at[t, k], self.sermaye_yolu(k).at[t]
        return float(x * c) if pd.notna(x) and pd.notna(c) else None

    # ---- karar günü kesiti
    def yayin(self, k: str) -> dict:
        return gv.yayin(self.liste, k)

    def _raporsuz(self, k: str, t) -> bool:
        y = self.yayin(k)
        q = gv.aciklanan(y, t)
        if q is None or (t - pd.Timestamp(tms29._ceyrek_sonu(*q))).days > 460:
            return True
        return q[1] != 4 and not gv.raporlar_q(y, (q[0] - 1, 4))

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
        # O gün KAP'ta 12 aylık raporu olmayan: hiç rapor yok, son raporu 15 aydan eski ya da önceki yıl sonu raporu yayımlanmamış
        d["raporsuz"] = [self._raporsuz(k, t) for k in d.index]
        d["tam"] = ~d["raporsuz"] & d[["net", "oz", "pd"]].notna().all(axis=1) & d["fiyat"]
        return d


# ----------------------------------------------------------------- sektör
CIMENTO, KIMYA = "Taş, toprak (çimento)", "Kimya, petrol, plastik"
SEKTOR_EK = {      # haritada olmayan (borsadan çıkmış, Yakın İzleme'de) kodlar, asıl işine göre elle; sonuç görülmeden yazıldı
    "ADNAC": CIMENTO, "ASLAN": CIMENTO, "ANACM": CIMENTO, "TRKCM": CIMENTO, "USAK": CIMENTO, "SODA": KIMYA, "SEKUR": KIMYA,
    "TRILC": KIMYA, "AGROT": "Bilişim", "AKFEN": "Holding", "ALVES": "Metal eşya, makine", "BMEKS": "Ticaret", "BOYP": "Ticaret",
    "KIPA": "Ticaret", "CEOEM": "Diğer hizmet", "FLAP": "Turizm", "NTTUR": "Turizm", "HUBVC": "Yatırım ortaklığı",
    "VERTU": "Yatırım ortaklığı", "HURGZ": "Kağıt, basım", "IHLGM": "İnşaat", "YYAPI": "İnşaat", "PRKME": "Madencilik",
    "TERA": "Aracı kurum", "YGYO": "GYO"}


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
    kapsam = pd.Series({t: (d["tam"] | d["raporsuz"]).mean() for t, d in K.items()})
    sonuc["K1"] = kapsam.mean() >= 0.95 and kapsam.min() >= 0.90
    hepsi = pd.concat([d.assign(t=t) for t, d in K.items()])
    rs = hepsi[hepsi["raporsuz"]]
    yaz(f"K1 kapsama: ortalama %{kapsam.mean()*100:.1f}, en düşük %{kapsam.min()*100:.0f} ({kapsam.idxmin().date()}), karar {len(K)}; "
        f"KAP'ta 12 aylık raporu olmayan {len(rs)} hisse-karar, en çok {rs.groupby('t').size().max()} ({rs.groupby('t').size().idxmax().date()})")
    eksik = hepsi[~hepsi["tam"] & ~hepsi["raporsuz"]]
    yaz("   eksikler: " + "; ".join(f"{k}: {len(g)} {g['q'].iloc[0]} {g['kaynak'].iloc[0]}{' PDyok' if g['pd'].isna().any() else ''}{'' if g['fiyat'].all() else ' fiyatyok'}"
                                   for k, g in eksik.groupby(level=0)))
    # K2: karar günündeki sermaye, o dönemin KAP raporundaki sermaye
    ok, kotu = 0, []
    for k, g in hepsi[hepsi["tam"]].iterrows():
        r = v.rapor(k, orn._q(g["q"]))
        x = (r or {}).get("bil", {}).get("sermaye") if r else None
        if not x:
            continue
        x *= v._kat(k, orn._q(g["q"]), r)
        c = v.sermaye_yolu(k)
        son = pd.Timestamp(r["bitis"])
        son_q = [(pd.Timestamp(z["bitis"]), z["bil"]["sermaye"] * v._kat(k, orn._q(a.split("|")[1]), z)) for a, z in v.kap.items()
                 if a.split("|")[0] in (k, yeni_ad(k)) and (z.get("bil") or {}).get("sermaye") and son < pd.Timestamp(z["bitis"]) <= g["t"] + pd.Timedelta(days=3)]
        son_q = max(son_q)[1] if son_q else x
        if abs(c.at[g["t"]] / x - 1) <= 0.01 or abs(c.at[g["t"]] / son_q - 1) <= 0.01 or any(son - pd.Timedelta(days=200) < o <= g["t"] for o in v.olaylar(k)):
            ok += 1
        else:
            kotu.append(f"{k} {g['t'].date()} {c.at[g['t']]/1e6:.0f}/{x/1e6:.0f}")
    sonuc["K2"] = ok / max(ok + len(kotu), 1) >= 0.99
    yaz(f"K2 sermaye: {ok + len(kotu)} hisse-karar, uyan %{ok/max(ok+len(kotu),1)*100:.2f} | uymayan: {kotu[:40]}")
    # K3
    t3 = hepsi[hepsi["tam"]]
    kap_pay = float((t3["kaynak"] == "KAP").mean())
    f = []
    for (k, q), g in t3[t3["kaynak"] == "KAP"].groupby([t3.index[t3["kaynak"] == "KAP"], "q"]):
        i = v._isy(k, orn._q(q))
        if i[0] is not None and k not in PAY_GRUBU:
            f.append((k, q, g["net"].iloc[0], i[0], g["oz"].iloc[0], i[1]))
    f = pd.DataFrame(f, columns=["kod", "q", "net", "net_i", "oz", "oz_i"])
    fn, fo = (f["net_i"] / f["net"] - 1).abs(), (f["oz_i"] / f["oz"] - 1).abs()
    iyi, uzak = [float((x <= 0.02).mean()) for x in (fn, fo)], [float((x > 0.5).mean()) for x in (fn, fo)]
    sonuc["K3"] = kap_pay >= 0.97 and min(iyi) >= 0.85 and max(uzak) <= 0.03
    yaz(f"K3 kaynak: KAP ilk raporu %{kap_pay*100:.1f} (diğer: {t3.loc[t3['kaynak'] != 'KAP', 'kaynak'].value_counts().to_dict()}); {len(f)} dönem iki kaynakla: "
        f"net kâr %2 içinde %{iyi[0]*100:.1f}, %50'den uzak %{uzak[0]*100:.1f}; özkaynak %{iyi[1]*100:.1f}, %{uzak[1]*100:.1f}")
    for ad, x in (("net", fn), ("oz", fo)):
        yaz(f"   {ad} uzak: " + "; ".join(f"{f.at[i,'kod']}|{f.at[i,'q']} {f.at[i,ad]/1e6:.0f}/{f.at[i,ad+'_i']/1e6:.0f}" for i in x[x > 0.5].index))
    y = f.assign(ok=(fn <= 0.02) & (fo <= 0.02)).groupby(f["q"].str[:4])["ok"].mean().round(2)
    yaz(f"   yıllara göre uyum: {y.to_dict()}")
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
        yakin = c.iloc[max(0, i - 2):i + 3].dropna()
        if (len(yakin) and yakin.max() / yakin.min() > 1.001) or h == v.hk[k].last_valid_index():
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
    x = v.temettuler()
    print("ek temettü:", {k: {str(t.date()): round(float(z), 3) for t, z in x[k].items() if z > 0} for k in ODENEN_TEMETTU if k in x})
    s = sektorler(v, False)
    print("sektörsüz:", [k for k, x in s.items() if not x])
    print("sektörler:", pd.Series(s).value_counts().to_dict())
