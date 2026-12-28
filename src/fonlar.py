"""Fonlar: dokuz fon kovası (kira sertifikası, katılım para piyasası, yabancı hisse, temettü/katılım endeksi, hisse
seçen, BIST 30 endeks, karışık katılım, değişken ve karma, fon sepeti) ve sabit ölçekli puan (yalnız bilgi). Bütün TEFAS
fonlarının dizini (`dizin`) kodla aramada puanlanmayan fonun nedenini gösterir.

Ayarlar, ağırlıklar ve nedenleri `config/fonlar.yaml` (sonuçtan önce yazıldı). Dağılım kuralı, puan, takip listesi ve
sepet değişmez. Ham geçmiş getiri puana girmez.

Kaynaklar (ücretsiz): TEFAS toplu istekler (ücret listesi, getiri listesi, varlık dağılımı) + fon başına fiyat ve
büyüklük; endeksler temettü dahil (borsapy/TradingView), dünya hisseleri ACWI × USD/TL (yfinance), TÜFE, KAP aylık
portföy raporu (hisse içeriği; borsa yatırım fonlarının yönetim ücreti).

Dayanıklılık: fon verisi alınamazsa önceki sağlam satır (en çok `eski_veri_gun`), kovada taze pay düşükse önceki sağlam
kova; lider ancak iki koşu üst üste belirgin geçilirse değişir.

Actions'ta haftalık (`fonlar.yml`) -> raporlar/fonlar.json + raporlar/fonlar_ozet.txt.
"""
from __future__ import annotations

import json
import math
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

SURUM = 2          # raporlar/fonlar.json biçimi (1: 21.12.2026, altın kovası ve yüzdelik puan)
KOK = Path(__file__).resolve().parent.parent
AYAR = KOK / "config" / "fonlar.yaml"
CIKTI = KOK / "raporlar"


def ayar_oku(yol: Path = AYAR) -> dict:
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def buyuk(s: str) -> str:
    """Türkçe büyük harf (i -> İ, ı -> I)."""
    return (s or "").replace("i", "İ").replace("ı", "I").upper()


def _duz(s: str) -> str:
    """Ad eşleştirmesi için: büyük harf, İ = I, çoklu boşluk tek ('A1 CAPİTAL' = 'A1 CAPITAL')."""
    return " ".join(buyuk(s).replace("İ", "I").replace("BIST30", "BIST 30").split())


def kovaya_uyar(ad: str, kova: dict, ayar: dict | None = None) -> bool:
    a = _duz(ad)
    haric = kova.get("ad_haric", []) + (ayar or {}).get("ortak_haric", []) + (ayar or {}).get("kurucu_haric", [])
    if any(_duz(h) in a for h in haric):
        return False
    gruplar = kova.get("ad_gruplar") or []
    return bool(gruplar) and all(any(_duz(k) in a for k in g) for g in gruplar)


def _turu(u: dict, turler: list[str] | None) -> bool:
    """TEFAS şemsiye türü listede mi (liste yoksa hepsi)."""
    return not turler or any(_duz(t) in _duz(u.get("fund_category") or "") for t in turler)


def adaylar(ucretler: list[dict], kova: dict, ayar: dict | None = None) -> list[dict]:
    return [u for u in ucretler if _turu(u, kova.get("kategori")) and kovaya_uyar(u.get("name", ""), kova, ayar)]


def endeks_kodu(ad: str, kova: dict) -> str | None:
    """Endeks fonunun izlediği endeks, addan (config `endeksler`, sırayla ilk eşleşen)."""
    a = _duz(ad)
    return next((k for parca, k in (kova.get("endeksler") or {}).items() if _duz(parca) in a), None)


# ------------------------------------------------------------------ ölçümler (saf fonksiyonlar, test edilir)

def _temiz(s: pd.Series | None) -> pd.Series:
    if s is None:
        return pd.Series(dtype=float)
    s = pd.to_numeric(s, errors="coerce")
    s.index = pd.to_datetime(s.index)
    if getattr(s.index, "tz", None) is not None:
        s.index = s.index.tz_localize(None)
    s = s[s > 0].dropna().sort_index()          # TEFAS bazı günlerde 0 fiyat döndürüyor
    return s[~s.index.duplicated(keep="last")]


def pencere(s: pd.Series, yil: float) -> pd.Series:
    if s.empty:
        return s
    bas = s.index[-1] - pd.Timedelta(days=round(365.25 * yil))
    return s[s.index >= bas]


def yillik(s: pd.Series) -> float | None:
    """İlk ve son gözlem arasında yıllık bileşik getiri."""
    if len(s) < 2:
        return None
    gun = (s.index[-1] - s.index[0]).days
    if gun < 30:
        return None
    return float((s.iloc[-1] / s.iloc[0]) ** (365.25 / gun) - 1)


def takip(fon: pd.Series, kiyas: pd.Series, yil: float = 3) -> dict:
    """Fonun kendi günleri üzerinde kıyasla karşılaştırma: yıllık fark ve takip hatası (yıllık oynaklık)."""
    f = pencere(_temiz(fon), yil)
    k = _temiz(kiyas)
    if f.empty or k.empty:
        return {}
    k = k.reindex(k.index.union(f.index)).ffill().reindex(f.index)
    ortak = pd.concat([f, k], axis=1, keys=["f", "k"]).dropna().sort_index()
    if len(ortak) < 2:
        return {}
    yf, yk = yillik(ortak["f"]), yillik(ortak["k"])
    if yf is None or yk is None:
        return {}
    gunluk = ortak.pct_change(fill_method=None).dropna()
    hata = float((gunluk["f"] - gunluk["k"]).std() * math.sqrt(252)) if len(gunluk) > 20 else None
    return {"fark": yf - yk, "fon_yillik": yf, "kiyas_yillik": yk, "takip_hatasi": hata,
            "bas": ortak.index[0].date().isoformat(), "gun": int(len(ortak)),
            "yil": round((ortak.index[-1] - ortak.index[0]).days / 365.25, 2)}


def reel_net(fon: pd.Series, tufe_endeks: pd.Series, stopaj: float, yil: float = 3) -> float | None:
    """Stopaj satışta kazançtan kesilir: net = 1 + toplam × (1 − stopaj). Fisher ile TÜFE'den arındırılmış,
    yıllıklandırılmış. TÜFE endeksi aylık seviye (ay sonu)."""
    f = pencere(_temiz(fon), yil)
    t = _temiz(tufe_endeks)
    if len(f) < 2 or len(t) < 2:
        return None
    gun = (f.index[-1] - f.index[0]).days
    if gun < 300:
        return None
    toplam = f.iloc[-1] / f.iloc[0] - 1
    net = 1 + toplam * (1 - stopaj) if toplam > 0 else 1 + toplam
    t0 = t[t.index <= f.index[0]]
    t1 = t[t.index <= f.index[-1]]
    if t0.empty or t1.empty:
        return None
    enf = t1.iloc[-1] / t0.iloc[-1]
    return float((net / enf) ** (365.25 / gun) - 1)


def sicrama(fon: pd.Series, kiyas: pd.Series | None, yil: float = 3) -> float | None:
    """En büyük günlük sapma. Kıyas varsa |fon − kıyas| (TEFAS fiyatı bir gün gecikebildiği için 0 ve 1 gün
    kaymanın küçüğü), yoksa fonun kendi günlük getirisinin mutlak değeri."""
    f = pencere(_temiz(fon), yil)
    if len(f) < 3:
        return None
    rf = f.pct_change(fill_method=None)
    if kiyas is None:
        return float(rf.abs().max())
    k = _temiz(kiyas)
    if k.empty:
        return None
    sapma = pd.concat([(rf - _kaydir(k, f.index, g).pct_change(fill_method=None)).abs() for g in (0, 1)],
                      axis=1).min(axis=1).dropna()
    return float(sapma.max()) if not sapma.empty else None


def borsa_sicramasi(fon: pd.Series, kiyas: pd.Series, yil: float = 3) -> float | None:
    """Borsa yatırım fonu: fiyat borsadaki kapanıştır, fonun değerinden bir iki gün sapıp geri döner (ör. ZTM25
    22.05.2024: +%8,7, ertesi gün -%5,0; endeks +%3,3 ve -%0,3). Değerleme sorunu değildir; yalnız geri dönmeyen sapma
    sayılır: güne ait sapma, onu içeren en çok 4 günlük pencerelerdeki toplam sapmaların en küçüğüdür."""
    f, k = pencere(_temiz(fon), yil), _temiz(kiyas)
    if len(f) < 10 or k.empty:
        return None
    d = (f.pct_change(fill_method=None) - _kaydir(k, f.index, 0).pct_change(fill_method=None)).dropna()
    adaylar_ = [d.rolling(n).sum().abs().shift(-ileri) for n in range(1, 5) for ileri in range(n)]
    kalici = pd.concat(adaylar_, axis=1).min(axis=1).dropna()
    return float(kalici.max()) if len(kalici) else None


def _kaydir(k: pd.Series, gunler: pd.DatetimeIndex, g: int) -> pd.Series:
    """Kıyasın g işlem günü önceki kapanışı, fonun günlerinde. Kaydırma kıyasın kendi takviminde yapılır: TEFAS'ta
    fiyatı olmayan bir gün hizayı bozup sahte 'sıçrama' üretmesin (22.12.2026: borsa fonlarında %5)."""
    k = k.shift(g)
    return k.reindex(k.index.union(gunler)).ffill().reindex(gunler)


def gecikme(fon: pd.Series, kiyas: pd.Series, en_cok: int = 3) -> int:
    """TEFAS fiyatı önceki günün kapanışını taşır: günlük sapmayı en aza indiren gün kayması (0..en_cok)."""
    f, k = _temiz(fon), _temiz(kiyas)
    if len(f) < 60 or k.empty:
        return 0
    rf = f.pct_change(fill_method=None)
    hata = {}
    for g in range(en_cok + 1):
        d = (rf - _kaydir(k, f.index, g).pct_change(fill_method=None)).dropna()
        if len(d) > 30:
            hata[g] = float(d.std())
    return min(hata, key=hata.get) if hata else 0


def hizala(fon: pd.Series, kiyas: pd.Series, yil: float) -> pd.DataFrame:
    """Fonun günlerinde {f, k}; kıyas fonun değerleme gecikmesi kadar kaydırılmış."""
    f, k = _temiz(fon), _temiz(kiyas)
    if f.empty or k.empty:
        return pd.DataFrame(columns=["f", "k"], dtype=float)
    k = _kaydir(k, f.index, gecikme(f, kiyas))
    d = pd.concat([f, k], axis=1, keys=["f", "k"]).dropna().sort_index()
    return d[d.index >= d.index[-1] - pd.Timedelta(days=round(365.25 * yil))] if len(d) else d


def en_buyuk_dusus(s: pd.Series) -> float | None:
    """Zirveden en derin iniş (negatif oran)."""
    s = _temiz(s)
    return float((s / s.cummax() - 1).min()) if len(s) > 1 else None


def dalgalanma(fon: pd.Series, akran: pd.Series, yil: float = 3) -> float | None:
    """Haftalık getirinin akran ortancasından sapmasının yıllık oynaklığı."""
    d = pd.concat([pencere(_temiz(fon), yil), _temiz(akran)], axis=1, keys=["f", "k"]).dropna().sort_index()
    h = d.resample("W-FRI").last().pct_change(fill_method=None).dropna()
    return float((h["f"] - h["k"]).std() * math.sqrt(52)) if len(h) > 20 else None


def en_kotu_hafta(fon: pd.Series, yil: float = 1) -> float | None:
    """Son `yil` yılın en düşük haftalık getirisi; türü farklı sakin fonları aynı ölçüyle karşılaştırır."""
    h = pencere(_temiz(fon), yil).resample("W-FRI").last().pct_change(fill_method=None).dropna()
    return float(h.min()) if len(h) > 20 else None


KARISIM_KATKI = 0.02      # oynak bir parça ancak açıklanan payı en az 2 puan artırıyorsa karışımda kalır
SAKIN = ("kira", "para")  # her zaman seçilebilir: hissesi %87 olan fonun kalanı parada durur, %100 hisse sayılmaz


def karisim_bul(fon: pd.Series, parcalar: dict[str, pd.Series], yil: float = 3) -> dict:
    """Fonun haftalık hareketine en çok benzeyen sabit karışım (Sharpe tarz analizi): paylar >= 0, toplam 1, fark
    getirisinin OYNAKLIĞI en az. Ortalama farkı bilerek kullanılmaz: geride kalmak karışımla örtülmesin. Açıklamaya
    KARISIM_KATKI'dan az katan oynak parça atılır (en azı önce), yerini kalanlar alır: hareketi küçük olan doların payı
    gürültüyle şişip kıyası aşağı çekmesin (27.12.2026 ilk koşusu: dövizi olmayan fonlarda %30-60 dolar çıktı).
    {pay: {ad: 0..1}, aciklama: açıklanan pay (R²), artik: yıllık artık oynaklık}. Değerleme gecikmesi 0-2 gün denenir."""
    from itertools import combinations
    f = pencere(_temiz(fon), yil)
    adlar, en_iyi = list(parcalar), None
    if len(f) < 250 or not adlar:
        return {}

    def coz(S, b, v, izin):
        """İzin verilen parçalarla en iyi karışım: (artık varyans, {sıra: pay}). 6 parçada 63 alt küme: kesin çözüm."""
        iyi = None
        for n in range(1, len(izin) + 1):
            for alt in combinations(izin, n):
                i = list(alt)
                K = np.block([[S[np.ix_(i, i)], np.ones((n, 1))], [np.ones((1, n)), np.zeros((1, 1))]])
                w = np.linalg.lstsq(K, np.append(b[i], 1.0), rcond=None)[0][:n]
                if (w < -1e-9).any() or abs(w.sum() - 1) > 1e-6:
                    continue
                artik = v - 2 * float(w @ b[i]) + float(w @ S[np.ix_(i, i)] @ w)
                if iyi is None or artik < iyi[0] - 1e-12:
                    iyi = (artik, {j: float(x) for j, x in zip(i, w) if x > 0.0005})
        return iyi
    for g in range(3):
        d = pd.concat([f] + [_kaydir(_temiz(parcalar[a]), f.index, g) for a in adlar], axis=1, keys=["_f"] + adlar).dropna()
        h = d.resample("W-FRI").last().pct_change(fill_method=None).dropna()
        if len(h) < 100:
            continue
        c = h.cov() * 52
        S, b, v = c.loc[adlar, adlar].to_numpy(), c.loc[adlar, "_f"].to_numpy(), float(c.loc["_f", "_f"])
        if v <= 0:
            continue
        izin = list(range(len(adlar)))
        s = coz(S, b, v, izin)
        while oynak := [j for j in s[1] if adlar[j] not in SAKIN and len(izin) > 1]:
            at, eksik = min(((j, coz(S, b, v, [x for x in izin if x != j])) for j in oynak), key=lambda x: x[1][0])
            if (eksik[0] - s[0]) / v >= KARISIM_KATKI:
                break
            izin.remove(at)
            s = eksik
        if en_iyi is None or s[0] < en_iyi[0] - 1e-12:
            en_iyi = (s[0], {adlar[j]: x for j, x in s[1].items()}, v)
    if en_iyi is None:
        return {}
    return {"pay": {a: round(x, 4) for a, x in en_iyi[1].items()},
            "aciklama": 1 - max(en_iyi[0], 0.0) / en_iyi[2], "artik": math.sqrt(max(en_iyi[0], 0.0))}


def karisim_serisi(pay: dict[str, float], parcalar: dict[str, pd.Series]) -> pd.Series:
    """Payları sabit tutulan karışımın değeri (parçaların ortak iş günlerinde)."""
    d = pd.concat([_temiz(parcalar[a]) for a in pay], axis=1, keys=list(pay)).sort_index().ffill().dropna()
    d = d[d.index.dayofweek < 5]
    return (1 + (d.pct_change(fill_method=None).fillna(0) * pd.Series(pay)).sum(axis=1)).cumprod()


def aktif_olcum(d: pd.DataFrame, en_zayif: float | None = None) -> dict:
    """Yönetilen fon: kötü dönem, tutarlılık, en derin düşüş ve oynaklık (hizalanmış {f, k} üzerinden).
    en_zayif verilirse kötü dönem = kıyasın en zayıf bu oranda ayı (karışık fonlar); yoksa kıyasın düştüğü aylar."""
    if len(d) < 250:
        return {}
    ay = d.resample("ME").last()
    if ay.index[-1] > d.index[-1]:          # süren ay yarım: sayılmaz
        ay = ay.iloc[:-1]
    g = ay.pct_change(fill_method=None).dropna()
    kotu = g[g["k"] < 0] if en_zayif is None else g.nsmallest(round(len(g) * en_zayif), "k")
    on2 = (ay / ay.shift(12) - 1).dropna()
    h = d.resample("W-FRI").last().pct_change(fill_method=None).dropna()
    return {"kotu_donem": float((kotu["f"] - kotu["k"]).mean()) if len(kotu) >= 6 else None,
            "kotu_ay": int(len(kotu)),
            "tutarlilik": float((on2["f"] > on2["k"]).mean()) if len(on2) >= 12 else None,
            "dusus": en_buyuk_dusus(d["f"]), "kiyas_dusus": en_buyuk_dusus(d["k"]),
            "oynaklik_kat": float(h["f"].std() / h["k"].std()) if h["k"].std() > 0 else None}


def net_getiri(s: pd.Series, stopaj: float, yil: float) -> float | None:
    """Son `yil` yılın stopaj sonrası yıllık getirisi; geçmiş yetmiyorsa None."""
    p = pencere(_temiz(s), yil)
    if len(p) < 2 or (p.index[-1] - p.index[0]).days < 365 * yil - 12:
        return None
    toplam = float(p.iloc[-1] / p.iloc[0] - 1)
    net = 1 + toplam * (1 - stopaj) if toplam > 0 else 1 + toplam
    return float(net ** (365.25 / (p.index[-1] - p.index[0]).days) - 1)


_META = {"fonKodu", "fonUnvan", "tarih", "bilFiyat"}


def dagilim_paylari(satirlar: list[dict]) -> dict[str, dict[str, float]]:
    """TEFAS toplu dağılım satırları -> {fon: {varlık kodu: pay 0..1}} (her fonun en yeni günü)."""
    son: dict[str, dict] = {}
    for r in satirlar:
        k = r.get("fonKodu")
        if k and (k not in son or str(r.get("tarih")) > str(son[k].get("tarih"))):
            son[k] = r
    out = {}
    for k, r in son.items():
        pay = {a: float(v) / 100 for a, v in r.items() if a not in _META and isinstance(v, (int, float)) and v}
        if pay:
            out[k] = pay
    return out


# ------------------------------------------------------------------ puan ve eleme (sabit ölçek)

def olcekle(deger: float | None, olcek: list[float], log: bool = False) -> float | None:
    """[en iyi, en kötü] -> 1..0 (dışı kırpılır)."""
    if deger is None:
        return None
    iyi, kotu = float(olcek[0]), float(olcek[1])
    if log:
        if deger <= 0:
            return 0.0
        deger, iyi, kotu = math.log(deger), math.log(iyi), math.log(kotu)
    return max(0.0, min(1.0, (deger - kotu) / (iyi - kotu)))


def puan(s: dict, kova: dict) -> float | None:
    """0..100. Bir fonun puanı diğer fonlara bağlı değildir. Ölçütlerden biri yoksa puan yok."""
    toplam = 0.0
    for ad, w in kova["agirlik"].items():
        deger = abs(s["takip_fark"]) if ad == "yakinlik" and s.get("takip_fark") is not None else s.get(ad)
        p = olcekle(deger, kova["olcek"][ad], log=ad == "buyukluk")
        if p is None:
            return None
        toplam += w * p
    return round(100 * toplam / sum(kova["agirlik"].values()), 1)


def eleme(s: dict, kova: dict) -> str:
    """Elenme nedeni; uygunsa ''. Ucuz denetimler önce (veri çekmeden elenebilsin)."""
    def asti(alan, sinir):
        return s.get(alan) is not None and kova.get(sinir) is not None and s[alan] > kova[sinir]
    if s.get("farkli_endeks"):
        return "farklı endeks (eşit ağırlık)"
    if s.get("kisa") or (s.get("gun") is not None and s["gun"] < kova["en_az_gun"]):
        yil = {250: 1, 725: 3, 1200: 5}.get(kova["en_az_gun"])
        return f"geçmişi {yil} yıldan kısa" if yil else "geçmişi kısa"
    if asti("ucret", "ucret_en_cok"):
        return "ücreti yüksek"
    if s.get("ana_pay") is not None and s["ana_pay"] < kova.get("ana_en_az", 0):
        return "parasının yeterince büyük kısmı adının söylediği varlıkta değil"
    if asti("faizli_pay", "faizli_en_cok"):
        return "faizli araç payı yüksek"
    if asti("zor_satilan_pay", "zor_satilan_en_cok"):
        return "parasının önemli bir kısmı zor satılan fonlarda (gayrimenkul, girişim sermayesi)"
    if asti("vadeli_pay", "vadeli_en_cok"):
        return "vadeli işlem payı yüksek (borçla büyütülmüş pozisyon işareti)"
    if not s.get("byf") and (kova.get("ana_varlik") or kova.get("faizli")) \
            and s.get("ana_pay") is None and s.get("faizli_pay") is None:
        return "varlık dağılımı alınamadı"
    if s.get("gun") is None:
        return "verisi alınamadı"
    if s.get("buyukluk") is not None and s["buyukluk"] < kova["alt_sinir_tl"]:
        return "fon küçük"
    if asti("sicrama", "sicrama_esik"):
        return "fiyatında açıklanmayan ani sıçrama var"
    fark = s.get("takip_fark") if s.get("takip_fark") is not None and kova["tur"] == "endeks" else s.get("akran_fark")
    if kova.get("sapma_en_cok") is not None and fark is not None and abs(fark) > kova["sapma_en_cok"]:
        return "endeksinden çok sapıyor" if kova["tur"] == "endeks" else "benzer fonlardan çok farklı gidiyor"
    if kova.get("aciklama_en_az") is not None and s.get("artik") is not None \
            and s["aciklama"] < kova["aciklama_en_az"] and s["artik"] > kova["artik_en_cok"]:
        return "hareketi bilinen varlık türleriyle açıklanamıyor, adil kıyas kurulamadı"
    if kova.get("geride_en_cok") is not None and s.get("takip_fark") is not None \
            and s["takip_fark"] < -kova["geride_en_cok"]:
        return "kıyasının çok gerisinde kaldı" if kova["tur"] != "karisim" else "aynı karışımın çok gerisinde kaldı"
    if kova.get("dusus_fazla") is not None and s.get("dusus") is not None and s.get("kiyas_dusus") is not None \
            and s["dusus"] < s["kiyas_dusus"] - kova["dusus_fazla"]:
        return "kötü dönemde piyasadan çok daha fazla düştü"
    if asti("oynaklik_kat", "oynaklik_kat"):
        return "piyasadan çok daha oynak"
    if s.get("icerik_bakildi"):
        if s.get("bist100_pay") is None:
            return "içindeki hisseler KAP raporundan okunamadı"
        if s["bist100_pay"] < kova.get("bist100_en_az", 0):
            return "parasının çoğu BIST 100 dışı küçük hisselerde"
        if asti("tek_hisse", "tek_hisse_en_cok"):
            return "tek hisseye fazla yüklenmiş"
    if s.get("ucret") is None:
        return "yönetim ücreti doğrulanamadı"
    if s.get("puan") is None:
        return "ölçütlerinden biri hesaplanamadı"
    return ""


def gerekce(f: dict, kova: dict) -> str:
    """Uzman olmayana tek cümle: fon neden öne çıktı / neden elendi."""
    if not f.get("uygun"):
        return f"Önerilmez: {f.get('neden')}."
    parca = [f"yıllık ücreti %{f['ucret']:.2f}".replace(".", ","),
             f"büyüklüğü {f['buyukluk'] / 1e9:.1f} milyar TL".replace(".", ",")]
    if kova["tur"] == "endeks" and f.get("takip_fark") is not None:
        parca.append(f"temettü dahil endeksine göre yılda %{f['takip_fark'] * 100:+.1f}".replace(".", ","))
    if f.get("kotu_donem") is not None:
        parca.append(f"{'kıyasın düştüğü' if kova['tur'] != 'karisim' else 'karışımının zayıf'} aylarda ona göre ayda %{f['kotu_donem'] * 100:+.1f}".replace(".", ","))
    if f.get("ozel_ks_pay") is not None and f["ozel_ks_pay"] > 0.6:
        parca.append("parasının çoğu özel şirket kira sertifikasında (devletinkinden daha riskli)")
    return ("Öne çıkan: " if f.get("oneri") else "") + ", ".join(parca) + "."


def lider_sec(uygun: list[dict], onceki: dict | None, ayar: dict) -> tuple[str | None, dict | None]:
    """(öne çıkan kod, bekleyen aday {kod, kosu}). Lider, elenmedikçe, ancak aynı fon onu lider_payi puandan fazla
    ve lider_kosu koşu üst üste geçerse değişir."""
    if not uygun:
        return None, None
    ilk = uygun[0]
    eski = next((s for s in uygun if s["kod"] == (onceki or {}).get("lider")), None)
    if eski is None or eski is ilk or ilk["puan"] - eski["puan"] <= ayar.get("lider_payi", 0):
        return (eski or ilk)["kod"], None
    bekleyen = (onceki or {}).get("bekleyen") or {}
    kosu = bekleyen.get("kosu", 0) + 1 if bekleyen.get("kod") == ilk["kod"] else 1
    if kosu >= ayar.get("lider_kosu", 1):
        return ilk["kod"], None
    return eski["kod"], {"kod": ilk["kod"], "kosu": kosu}


def kova_sirala(satirlar: list[dict], kova: dict, ayar: dict, onceki: dict | None = None) -> dict:
    """{fonlar (uygunlar puana göre, sonra elenenler), lider, bekleyen}."""
    for s in satirlar:
        s["puan"] = puan(s, kova)
        s["neden"] = eleme(s, kova)
        s["uygun"] = not s["neden"]
    uygun = sorted([s for s in satirlar if s["uygun"]], key=lambda s: (-s["puan"], s["kod"]))
    lider, bekleyen = lider_sec(uygun, onceki, ayar)
    diger = sorted([s for s in satirlar if not s["uygun"]], key=lambda s: (-(s.get("buyukluk") or 0), s["kod"]))
    for s in uygun + diger:
        s["oneri"] = s["kod"] == lider
        s["gerekce"] = gerekce(s, kova)
    return {"fonlar": uygun + diger, "lider": lider, "bekleyen": bekleyen}


OLCUT = {"ucret": "Ücret", "yakinlik": "Endeksine yakınlık", "dalgalanma": "Sakinlik", "kotu_donem": "Kötü ayda dayanma",
         "tutarlilik": "Tutarlılık", "buyukluk": "Büyüklük"}


def puan_parcalari(f: dict, kova: dict) -> list[dict]:
    """Puanın dökümü: her ölçüt {ad, deger, alinan, en_cok}; hesaplanamayan ölçütte alinan None."""
    toplam = sum(kova["agirlik"].values())
    out = []
    for ad, w in kova["agirlik"].items():
        deger = abs(f["takip_fark"]) if ad == "yakinlik" and f.get("takip_fark") is not None else f.get(ad)
        p = olcekle(deger, kova["olcek"][ad], log=ad == "buyukluk")
        out.append({"olcut": ad, "ad": OLCUT[ad], "deger": deger, "alinan": None if p is None else round(100 * w * p / toplam, 1),
                    "en_cok": 100 * w / toplam})
    return out


def zayif_yan(f: dict, kova: dict) -> dict | None:
    """En çok puan kaybettiren ölçüt."""
    p = [x for x in puan_parcalari(f, kova) if x["alinan"] is not None]
    return max(p, key=lambda x: x["en_cok"] - x["alinan"]) if p else None


def eleme_rakami(f: dict, kova: dict) -> str:
    """Elenme nedeninin rakamı ve sınırı ('%3,20, sınır %3,00'); rakamı olmayan nedende ''."""
    n = f.get("neden") or ""
    alan = {"ücreti yüksek": ("ucret", "ucret_en_cok", 1, 2), "parasının yeterince": ("ana_pay", "ana_en_az", 100, 0),
            "faizli araç": ("faizli_pay", "faizli_en_cok", 100, 0), "parasının önemli": ("zor_satilan_pay", "zor_satilan_en_cok", 100, 0),
            "vadeli": ("vadeli_pay", "vadeli_en_cok", 100, 0), "fiyatında": ("sicrama", "sicrama_esik", 100, 1),
            "benzer fonlardan": ("akran_fark", "sapma_en_cok", 100, 1), "endeksinden çok": ("takip_fark", "sapma_en_cok", 100, 1),
            "kıyasının çok": ("takip_fark", "geride_en_cok", 100, 1), "aynı karışımın": ("takip_fark", "geride_en_cok", 100, 1),
            "piyasadan çok": ("oynaklik_kat", "oynaklik_kat", 1, 2), "parasının çoğu BIST": ("bist100_pay", "bist100_en_az", 100, 0),
            "tek hisseye": ("tek_hisse", "tek_hisse_en_cok", 100, 0)}
    for bas, (a, sinir, kat, b) in alan.items():
        if n.startswith(bas) and f.get(a) is not None and kova.get(sinir) is not None:
            on = "" if a == "oynaklik_kat" else "%"
            return f"{on}{abs(f[a]) * kat:.{b}f}, sınır {on}{kova[sinir] * kat:.{b}f}".replace(".", ",")
    if n == "fon küçük" and f.get("buyukluk"):
        return f"{f['buyukluk'] / 1e6:.0f} milyon TL, sınır {kova['alt_sinir_tl'] / 1e6:.0f} milyon TL"
    return ""


def kapsam_nedeni(ad: str, tur: str, ayar: dict) -> str:
    """Hiçbir kovaya girmeyen fonun nedeni (config `kapsam_disi`, sırayla ilk eşleşen); anahtarı döner."""
    a, t = f" {_duz(ad)} ", _duz(tur)
    for k in ayar["kapsam_disi"]:
        if k.get("kurucu"):
            if any(_duz(x) in a for x in ayar["kurucu_haric"]):
                return k["anahtar"]
        elif not (k.get("ad") or k.get("tur")) or any(_duz(x) in a if x.strip() == x else f" {_duz(x)} " in a for x in k.get("ad", [])) \
                or any(_duz(x) in t for x in k.get("tur", [])):
            return k["anahtar"]
    return "diger"


GORUNUR = {"hs": "hisse", "byf": "borsa fonu", "yhs": "yabancı hisse", "ybyf": "yabancı borsa fonu", "km": "altın ve gümüş", "yyf": "başka fonlar", "kmbyf": "altın ve gümüş", "btaa": "kira sertifikalı taahhütlü işlem",
           "gykb": "gayrimenkul fonu", "gsykb": "girişim sermayesi fonu", "vint": "vadeli işlem teminatı", "btas": "kira sertifikalı taahhütlü işlem"}
KIRA = ("kkstl", "osks", "oksyd", "khtl", "khd", "kmkks", "kksd", "kksyd")      # kksd, kksyd: dövizli kamu kira sertifikası (TEFAS'ta adı
                                                                              # yazmıyor; dövizli kira fonlarının %74-97'si, 27.12.2026)


def varlik_ozeti(pay: dict[str, float] | None, faizli: list[str]) -> list:
    """TEFAS dağılımı -> [[ad, yüzde], ...] büyükten küçüğe, %3 ve üstü. Kodu tanınmayan pay 'diğer'."""
    t: dict[str, float] = {}
    for k, v in (pay or {}).items():
        ad = "faizli araçlar" if k in faizli else "kira sertifikası ve katılma hesabı" if k in KIRA else GORUNUR.get(k, "diğer")
        t[ad] = t.get(ad, 0) + v
    return [[a, round(100 * v)] for a, v in sorted(t.items(), key=lambda x: -x[1]) if v >= 0.03]


def dizin_kur(ucretler: list[dict], byfler: list[dict], emeklilik: list[dict], dagilim: dict, kovalar: dict, ayar: dict) -> dict:
    """Kovalarda olmayan bütün fonlar: {kod: {n: neden anahtarı, ad, u: ücret, v: varlık özeti}}. Serbest ve emeklilik
    fonlarında yalnız neden tutulur (binden fazla fon; dosya küçük kalsın)."""
    var = {x for k in kovalar.values() for f in k.get("fonlar", []) for x in (f["kod"], f.get("tefas"))}
    faizli, out = ayar["kovalar"]["degisken"]["faizli"], {}
    for e in emeklilik:
        out[e["fund_code"]] = {"n": "emeklilik"}
    for u in list(ucretler) + list(byfler):
        kod = u.get("fund_code")
        if not kod or kod in var:
            continue
        n = kapsam_nedeni(u.get("name") or "", u.get("fund_category") or "", ayar)
        out[kod] = {"n": n} if n == "serbest" else {"n": n, "ad": u.get("name"), "u": u.get("applied_fee"),
                                                    "v": varlik_ozeti(dagilim.get(kod), faizli)}
    return out


def fon_ara(v: dict, kod: str, ayar: dict) -> dict:
    """Kodla arama (ağ yok): {durum: puanli | elendi | kapsam_disi | yok, ...}."""
    kod = _duz(kod).replace(" ", "")
    for anahtar, kova in v.get("kovalar", {}).items():
        f = next((f for f in kova.get("fonlar", []) if kod in (f["kod"], f.get("tefas"))), None)
        if f is not None and anahtar in ayar["kovalar"]:
            uygun = [x["kod"] for x in sorted((x for x in kova["fonlar"] if x.get("uygun")), key=lambda x: -x["puan"])]
            return {"durum": "puanli" if f.get("uygun") else "elendi", "kod": f["kod"], "fon": f, "kova": kova, "anahtar": anahtar,
                    "sira": uygun.index(f["kod"]) + 1 if f.get("uygun") else None, "uygun": len(uygun)}
    d = (v.get("dizin") or {}).get("fonlar", {}).get(kod)
    if d:
        metin = "Bireysel emeklilik fonu. Yalnız emeklilik hesabından alınır; bu sayfa TEFAS yatırım fonlarını puanlıyor." if d["n"] == "emeklilik" \
            else next((k["metin"] for k in ayar["kapsam_disi"] if k["anahtar"] == d["n"]), "Bu fonun türü puanlanmıyor.")
        return {"durum": "kapsam_disi", "kod": kod, "metin": metin, **d}
    return {"durum": "yok", "kod": kod}


def fon_listele(v: dict, bas: str, ayar: dict) -> dict[str, dict]:
    """Kodu yazılan harflerle başlayanlar, alfabe sırasıyla: {gecen | elenen | puansiz: {kod: tür adı}}. Puan yazılmaz:
    türler arası karşılaştırılmaz."""
    bas = _duz(bas).replace(" ", "")
    out: dict[str, dict] = {"gecen": {}, "elenen": {}, "puansiz": {}}
    if not bas:
        return out
    for anahtar, kova in v.get("kovalar", {}).items():
        for f in kova.get("fonlar", []) if anahtar in ayar["kovalar"] else []:
            if any((x or "").startswith(bas) for x in (f["kod"], f.get("tefas"))):
                tur = ayar["kovalar"][anahtar]["ad"].removesuffix("ları").removesuffix("lar").removesuffix("u").removesuffix(" fon")
                out["gecen" if f.get("uygun") else "elenen"][f["kod"]] = tur
    out["puansiz"] = {k: "" for k in (v.get("dizin") or {}).get("fonlar", {}) if k.startswith(bas)}
    return {g: dict(sorted(x.items())) for g, x in out.items()}


def elindeki_kiyas(kovalar: dict[str, dict], kod: str) -> dict | None:
    """Elindeki fonla karşılaştırma, bütün 'akran' kovalarında (kira sertifikası + katılım para piyasası).
    'Daha iyi' = ücreti düşük ya da eşit, son 1 yıl (varsa son 3 yıl) net getirisi yüksek, son yılın en kötü haftası en
    çok 0,1 puan daha kötü ve özel şirket kira sertifikası payı daha fazla değil (ek risk alarak kazanmamış).
    Sıra: önce ücret (kalıcı fark), sonra büyüklük."""
    fonlar = [f for k in kovalar.values() if k.get("tur") == "akran" for f in k.get("fonlar", [])]
    ben = next((f for f in fonlar if f["kod"] == kod), None)
    if ben is None or ben.get("net_1y") is None:
        return None
    iyi = [f for f in fonlar if f is not ben and f.get("uygun") and f.get("net_1y") is not None
           and f["ucret"] <= ben["ucret"] and f["net_1y"] > ben["net_1y"]
           and (f.get("net_3y") is None or ben.get("net_3y") is None or f["net_3y"] > ben["net_3y"])
           and (f.get("kotu_hafta") if f.get("kotu_hafta") is not None else -1) >= (ben.get("kotu_hafta") or 0) - 0.001
           and (f.get("ozel_ks_pay") or 0) <= (ben.get("ozel_ks_pay") or 0)]
    iyi.sort(key=lambda f: (round(f["ucret"], 1), -(f.get("buyukluk") or 0)))
    return {"kod": kod, "uygun": ben["uygun"], "neden": ben["neden"], "daha_iyi": [f["kod"] for f in iyi]}


# ------------------------------------------------------------------ veri (Actions'ta)

def _dene(is_, ad: str, kez: int = 3, bekle: float = 5.0):
    """TEFAS ara sıra boş ya da hata döndürüyor: artan beklemeyle yeniden dene."""
    import time
    son = None
    for i in range(kez):
        try:
            sonuc = is_()
            bos = sonuc is None or (isinstance(sonuc, (dict, list)) and not sonuc) or \
                bool(getattr(sonuc, "empty", False))
            if not bos:
                return sonuc
        except Exception as e:
            son = e
        time.sleep(bekle * (i + 1))
    if son is not None:
        print(f"[uyari] {ad}: {type(son).__name__}: {son}", file=sys.stderr)
    return None


def _bp():
    import borsapy as bp
    return bp


def _tefas():
    from borsapy._providers.tefas import get_tefas_provider
    return get_tefas_provider()


def ucret_listesi(tip: str = "YAT") -> list[dict]:
    return _tefas().get_management_fees(tip)


def bes_yillik_kodlar() -> dict[str, tuple[bool, bool]]:
    """TEFAS getiri listesi (tek istek): {kod: (3 yıllık getirisi var mı, 5 yıllık var mı)}."""
    alan = {f"donemGetiri{x}": "1" for x in ("1a", "3a", "6a", "yb", "1y", "3y", "5y")}
    r = _tefas()._post_json_v2("fonGetiriBazliBilgiGetir", {"fonTipi": "YAT", "dil": "TR", "calismaTipi": 2, **alan},
                               "fonGetiriBazliBilgiGetir")
    return {x["fonKodu"]: (x.get("getiri3y") is not None, x.get("getiri5y") is not None) for x in r}


def toplu_dagilim() -> list[dict]:
    """Bütün fonların son günlerdeki varlık dağılımı (tek istek)."""
    t, bugun = _tefas(), pd.Timestamp(date.today())
    istek = t._allocation_payload("", "YAT", f"{bugun - pd.Timedelta(days=6):%Y%m%d}", f"{bugun:%Y%m%d}")
    return t._post_json_v2(t.ALLOCATION_ENDPOINT, {**istek, "bitSira": 20000}, "toplu dağılım")


def fon_gecmis(kod: str) -> pd.Series | None:
    r = _dene(lambda: _tefas()._post_json_v2("fonFiyatBilgiGetir", {"fonKodu": kod, "dil": "TR", "periyod": 60},
                                             "fonFiyatBilgiGetir"), f"fiyat {kod}")
    if not r:
        return None
    return _temiz(pd.Series({str(x["tarih"])[:10]: x.get("fiyat") for x in r if x.get("tarih")}, dtype=float))


def fon_buyuklugu(kod: str) -> float | None:
    r = _dene(lambda: _tefas()._post_json_v2("fonBilgiGetir", {"fonKodu": kod}, "fonBilgiGetir"), f"büyüklük {kod}")
    try:
        return float(r[0].get("portBuyukluk") or 0) or None if r else None
    except (TypeError, ValueError):
        return None


def borsa_kodu(kod: str) -> str | None:
    """Borsa yatırım fonunun BIST kodu (TEFAS profilindeki KAP bağlantısından: .../z30kp-ziraat-...)."""
    r = _dene(lambda: _tefas()._post_json_v2("fonProfilBilgiGetir", {"fonKodu": kod, "dil": "TR"}, "profil"),
              f"profil {kod}")
    m = re.search(r"/genel/([a-z0-9]{3,6})-", (r[0].get("kapLink") or "") if r else "")
    return m.group(1).upper() if m else None


def endeks_serisi(kod: str, bas: str) -> pd.Series | None:
    """Temettü dahil endeks (net, yoksa brüt getiri endeksi)."""
    for ek in ("_CFNNTLTL", "_CFCNTLTL"):
        try:
            s = _temiz(_bp().Index(kod + ek).history(start=bas)["Close"])
            if len(s) > 250:
                return s
        except Exception as e:
            print(f"[uyari] endeks {kod}{ek}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
    return None


def dunya_serisi(kod: str, bas: str) -> pd.Series | None:
    """ABD'de işlem gören dünya hisse fonu × USD/TL (temettü düzeltmeli)."""
    try:
        import yfinance as yf
        a, k = (_temiz(yf.Ticker(x).history(start=bas, auto_adjust=True)["Close"]) for x in (kod, "TRY=X"))
        a.index, k.index = a.index.normalize(), k.index.normalize()
        k = k[~k.index.duplicated(keep="last")]
        s = a * k.reindex(k.index.union(a.index)).ffill().reindex(a.index)
        return _temiz(s) if len(s) > 250 else None
    except Exception as e:
        print(f"[uyari] {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def dolar_serisi(bas: str) -> pd.Series | None:
    try:
        import yfinance as yf
        s = _temiz(yf.Ticker("TRY=X").history(start=bas)["Close"])
        s.index = s.index.normalize()
        return _temiz(s) if len(s) > 250 else None
    except Exception as e:
        print(f"[uyari] USD/TL: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def tufe_endeksi() -> pd.Series | None:
    """Aylık TÜFE değişiminden zincirlenmiş seviye."""
    try:
        from src import resmi_veri
        t = resmi_veri.tufe("2018-01-01")
        return None if t is None else (1 + t["MonthlyInflation"].fillna(0) / 100).cumprod()
    except Exception as e:
        print(f"[uyari] TÜFE: {type(e).__name__}: {e}", file=sys.stderr)
        return None


class Kap:
    """KAP aylık portföy raporları; liste ilk gerektiğinde bir kez alınır."""

    def __init__(self):
        self._liste = self._bist = self._yuz = None

    def liste(self) -> dict:
        from src import fon_icerik as fi
        if self._liste is None:
            self._liste = fi.rapor_listesi()
        return self._liste

    def icerik(self, kodlar: list[str]) -> dict:
        from src import fon_icerik as fi
        if self._bist is None:
            self._bist = _dene(fi.bist_kodlari, "BIST kodları") or set()
        return fi.fon_icerigi(kodlar, self._bist, self.liste()) if self._bist else {}

    def bist100(self) -> set[str]:
        if self._yuz is None:
            self._yuz = {c["symbol"] for c in _dene(lambda: _bp().Index("XU100").components, "XU100") or []}
        return self._yuz

    def ucret(self, kod: str) -> float | None:
        from src import fon_icerik as fi
        r = self.liste().get(kod)
        if not r:
            return None
        try:
            return fi.yonetim_ucreti(fi.rapor_metni(r["no"]), r.get("yil"), r.get("ay"))
        except Exception as e:
            print(f"[uyari] KAP ücret {kod}: {type(e).__name__}: {e}", file=sys.stderr)
            return None


def _eski_satir(onceki_kova: dict | None, kod: str, ayar: dict) -> dict | None:
    """Önceki koşudan bu fonun satırı, yeterince yeniyse."""
    for f in (onceki_kova or {}).get("fonlar", []):
        if f.get("tefas", f["kod"]) == kod and f.get("gun") and f.get("veri_tarihi"):
            yas = (pd.Timestamp(date.today()) - pd.Timestamp(f["veri_tarihi"])).days
            if yas <= ayar.get("eski_veri_gun", 0):
                return {k: v for k, v in f.items() if k not in ("puan", "uygun", "neden", "oneri", "gerekce")}
    return None


def karisim_parcalari(ayar: dict, ortak: dict) -> dict[str, pd.Series] | str:
    """Karışım kıyasının parçaları {ad: seri} (bir kez alınır); biri eksikse nedeni (str): eksik parçayla kıyas kurulmaz."""
    if "parcalar" not in ortak:
        p, eksik = {}, None
        for ad, k in ayar["karisim_parcalari"].items():
            if k["tur"] == "akran":
                s = (ortak.get("akran") or {}).get(k["kova"])
            elif k["tur"] == "endeks":
                s = _dene(lambda: endeks_serisi(k["kod"], ortak["bas"]), k["kod"])
            else:
                s = _dene(lambda: dolar_serisi(ortak["bas"]) if k["tur"] == "dolar" else dunya_serisi(k["kod"], ortak["bas"]), ad)
            if s is None or len(s) < 700:
                eksik = f"karışım kıyasının '{k['ad']}' parçası alınamadı"
                break
            p[ad] = s
        ortak["parcalar"] = eksik or p
    return ortak["parcalar"]


def kova_hesapla(kova: dict, ayar: dict, ortak: dict, onceki: dict | None = None) -> dict:
    """Bir kova. ortak: {ucretler, byfler, gecmis, dagilim, tufe, kap, bas}. Taze pay yetersizse {'hata': ...}."""
    bugun = date.today().isoformat()
    satirlar, seriler, aday, taze = [], {}, 0, 0
    liste = [(u, False) for u in adaylar(ortak["ucretler"], kova, ayar)] + \
            [(u, True) for u in adaylar(ortak["byfler"], kova, ayar)]
    for u, byf in liste:
        kod = u["fund_code"]
        pay = ortak["dagilim"].get(kod)
        s = {"kod": kod, "tefas": kod, "ad": u.get("name"), "byf": byf, "ucret": u.get("applied_fee"),
             "veri_tarihi": bugun,
             "ana_pay": sum(pay.get(k, 0) for k in kova["ana_varlik"]) if pay and kova.get("ana_varlik") else None,
             "faizli_pay": sum(pay.get(k, 0) for k in kova["faizli"]) if pay and kova.get("faizli") else None,
             "ozel_ks_pay": pay.get("osks", 0.0) if pay else None,
             "zor_satilan_pay": sum(pay.get(k, 0) for k in ("gykb", "gsykb")) if pay and kova.get("zor_satilan_en_cok") else None,
             "vadeli_pay": pay.get("vint", 0.0) if pay and kova.get("vadeli_en_cok") else None,
             "hisse_pay": sum(pay.get(k, 0) for k in ("hs", "byf")) if pay and kova["tur"] == "karisim" else None,
             "varlik": varlik_ozeti(pay, ayar["kovalar"]["degisken"]["faizli"]) if pay else [],
             "farkli_endeks": any(_duz(k) in _duz(u.get("name") or "") for k in kova.get("farkli_endeks", []))}
        uc, bes = ortak["gecmis"].get(kod, (False, False))
        if not byf and kod in ortak["gecmis"]:
            s["kisa"] = (kova["en_az_gun"] >= 1200 and not bes) or (kova["en_az_gun"] >= 725 and not uc)
        satirlar.append(s)
        if eleme({**s, "gun": 10 ** 6, "ucret": s["ucret"] or 0, "puan": 0}, kova) and kod != ayar.get("elindeki"):
            continue                       # adından, ücretinden ya da geçmişinden elendi: fiyat istenmez
        aday += 1
        seri, buy = fon_gecmis(kod), fon_buyuklugu(kod)
        if seri is None or len(seri) < 20 or buy is None:
            eski = _eski_satir(onceki, kod, ayar)
            if eski:
                satirlar[-1] = {**s, **eski}
            continue
        taze += 1
        s["buyukluk"], s["gun"] = buy, int(len(seri))
        if byf:
            s["kod"] = borsa_kodu(kod) or kod
            s["ucret"], s["ucret_yaklasik"] = ortak["kap"].ucret(s["kod"]), True
        seriler[kod] = seri
    if not aday or taze / aday < ayar.get("taze_en_az", 0.8):
        return {"hata": f"{aday - taze}/{aday} fonun verisi yok"}

    gunluk = pd.DataFrame({k: v.pct_change(fill_method=None) for k, v in seriler.items()})
    akran = (1 + gunluk.median(axis=1).fillna(0)).cumprod()
    ortak.setdefault("akran", {})[ortak.get("anahtar")] = akran        # karışım kıyasının para ve kira parçası
    tur, k = kova["kiyas"]["tur"], kova["kiyas"]
    endeksler: dict[str, pd.Series | None] = {}
    if tur in ("endeks", "dunya"):
        endeksler[k["kod"]] = (endeks_serisi if tur == "endeks" else dunya_serisi)(k["kod"], ortak["bas"])
        if endeksler[k["kod"]] is None:
            return {"hata": f"kıyas {k['kod']} alınamadı"}
    parcalar = karisim_parcalari(ayar, ortak) if tur == "karisim" else {}
    if tur == "karisim" and isinstance(parcalar, str):
        return {"hata": parcalar}
    for s in satirlar:
        seri = seriler.get(s["tefas"])
        if seri is None:
            continue
        s["net_1y"], s["net_3y"] = net_getiri(seri, kova["stopaj"], 1), net_getiri(seri, kova["stopaj"], 3)
        s["reel_net"] = reel_net(seri, ortak["tufe"], kova["stopaj"], ayar["yil"]) if ortak["tufe"] is not None else None
        kod = k.get("kod") if tur != "kendi" else endeks_kodu(s["ad"], kova)
        if tur not in ("akran", "karisim"):
            if kod and kod not in endeksler:
                endeksler[kod] = endeks_serisi(kod, ortak["bas"])
            s["endeks"] = kod
        kiyas = akran if tur == "akran" else endeksler.get(kod) if kod else None
        if tur == "karisim":
            b = karisim_bul(seri, parcalar, ayar["yil"])
            if b:
                s["karisim"], s["aciklama"], s["artik"] = b["pay"], b["aciklama"], b["artik"]
                kiyas = karisim_serisi(b["pay"], parcalar)
        if tur == "akran":
            s["akran_fark"] = takip(seri, akran, ayar["yil"]).get("fark")
            s["dalgalanma"], s["kotu_hafta"] = dalgalanma(seri, akran, ayar["yil"]), en_kotu_hafta(seri)
        elif kiyas is not None:
            d = hizala(seri, kiyas, ayar["yil"])
            yf, yk = yillik(d["f"]), yillik(d["k"])
            s["takip_fark"] = yf - yk if yf is not None and yk is not None else None
            if kova["tur"] == "aktif":
                s.update(aktif_olcum(hizala(seri, kiyas, ayar["uzun_yil"])))
            elif kova["tur"] == "karisim":       # karışım son 3 yıldan kuruldu, ölçüm de o dönemde
                s.update(aktif_olcum(d, en_zayif=1 / 3))
                s["kiyas_yillik"], s["fon_yillik"] = yk, yf
        olcu = akran if tur == "akran" or kova.get("sicrama_kiyas") == "akran" else kiyas
        s["sicrama"] = (borsa_sicramasi if s["byf"] else sicrama)(seri, olcu, ayar["yil"]) if olcu is not None else None
    if kova.get("icerik_sart"):
        for s in satirlar:
            s["puan"] = puan(s, kova)
        bak = [s for s in satirlar if not eleme(s, kova) and (s.get("hisse_pay") if s.get("hisse_pay") is not None else 1)
               >= kova.get("icerik_hisse_en_az", 0)]
        icerik, yuz = (ortak["kap"].icerik([s["kod"] for s in bak]), ortak["kap"].bist100()) if bak else ({}, set())
        for s in bak:
            s["icerik_bakildi"], s["icerik"] = True, icerik.get(s["kod"]) or {"hata": "KAP raporu alınamadı"}
            h = s["icerik"].get("hisseler")
            if h and yuz:
                toplam = sum(x["oran"] for x in h)
                s["bist100_pay"] = sum(x["oran"] for x in h if x["kod"] in yuz) / toplam
                s["tek_hisse"] = max(x["oran"] for x in h)
    if kova.get("hisse_icerigi"):
        icerik = ortak["kap"].icerik([s["kod"] for s in satirlar if s.get("gun")])
        for s in satirlar:
            s["icerik"] = icerik.get(s["kod"])
    ana = endeksler.get(k.get("kod")) if tur in ("endeks", "dunya") else None
    out = {"ad": kova["ad"], "tur": kova["tur"], "kiyas": k["ad"], "stopaj": kova["stopaj"], "tarih": bugun,
           "kiyas_yillik": yillik(pencere(ana, ayar["yil"])) if ana is not None else None,
           "taze": f"{taze}/{aday}", **kova_sirala(satirlar, kova, ayar, onceki)}
    return out


def onceki_oku(yol: Path = CIKTI / "fonlar.json") -> dict:
    try:
        v = json.loads(yol.read_text(encoding="utf-8"))
        return v if v.get("surum") == SURUM else {}
    except (OSError, ValueError):
        return {}


def goster_oku(yol: Path, ilk: Path = KOK / "config" / "fonlar_ilk.json") -> dict:
    """Sayfanın verisi: haftalık sonuç; yoksa ya da eski biçimdeyse depodaki ilk doğrulanmış sonuç."""
    v = onceki_oku(yol) or onceki_oku(ilk)
    if v and yol != ilk:                      # haftalık sonuçta hiç hesaplanamamış kova ilk sonuçtan tamamlanır
        i = onceki_oku(ilk)
        v["kovalar"] = {**i.get("kovalar", {}), **v["kovalar"]}
        if i.get("dizin"):
            v.setdefault("dizin", i["dizin"])
    return v


def hesapla(ayar: dict | None = None, onceki: dict | None = None) -> dict:
    ayar = ayar or ayar_oku()
    onceki = onceki or {}
    eski = onceki.get("kovalar", {})
    sonuc = {"surum": SURUM, "tarih": date.today().isoformat(), "yil": ayar["yil"], "kovalar": {}, "bekletilen": {}}
    ortak = {"ucretler": _dene(ucret_listesi, "ücret listesi") or [],
             "byfler": _dene(lambda: ucret_listesi("BYF"), "BYF listesi") or [],
             "gecmis": _dene(bes_yillik_kodlar, "getiri listesi") or {},
             "dagilim": dagilim_paylari(_dene(toplu_dagilim, "toplu dağılım") or []),
             "tufe": tufe_endeksi(), "kap": Kap(),
             "bas": (pd.Timestamp(date.today()) - pd.Timedelta(days=round(365.25 * ayar["uzun_yil"]) + 40)
                     ).date().isoformat()}
    for anahtar, kova in ayar["kovalar"].items():
        ortak["anahtar"] = anahtar
        try:
            r = {"hata": "TEFAS listeleri alınamadı"} if not (ortak["ucretler"] and ortak["dagilim"]) \
                else kova_hesapla(kova, ayar, ortak, eski.get(anahtar))
        except Exception as e:
            r = {"hata": f"{type(e).__name__}: {str(e)[:120]}"}
        if "hata" in r:                    # hatalı veriyle çalışılmaz: önceki sağlam kova kalır
            sonuc["bekletilen"][anahtar] = r["hata"]
            if anahtar in eski:
                sonuc["kovalar"][anahtar] = eski[anahtar]
        else:
            sonuc["kovalar"][anahtar] = r
        print(f"{anahtar}: {r.get('hata') or 'taze ' + r['taze']}", flush=True)
    # kodla arama dizini: yarım liste kaydedilmez, önceki kalır
    eski_dizin, dizin = onceki.get("dizin"), {}
    if len(ortak["ucretler"]) > 500 and len(ortak["dagilim"]) > 500:
        emk = _dene(lambda: ucret_listesi("EMK"), "emeklilik listesi") or []
        if not emk:
            emk = [{"fund_code": k} for k, d in ((eski_dizin or {}).get("fonlar") or {}).items() if d["n"] == "emeklilik"]
        dizin = dizin_kur(ortak["ucretler"], ortak["byfler"], emk, ortak["dagilim"], sonuc["kovalar"], ayar)
    if dizin and len(dizin) >= 0.9 * len((eski_dizin or {}).get("fonlar") or {}):
        sonuc["dizin"] = {"tarih": sonuc["tarih"], "fonlar": dizin}
    elif eski_dizin:
        sonuc["dizin"] = eski_dizin
    sonuc["elindeki"] = elindeki_kiyas(sonuc["kovalar"], ayar.get("elindeki"))
    xu030 = _dene(lambda: _bp().Index("XU030").components, "XU030")
    if xu030:
        sonuc["endeks_hisseleri"] = {"XU030": sorted(c["symbol"] for c in xu030), "tarih": sonuc["tarih"]}
    elif onceki.get("endeks_hisseleri"):
        sonuc["endeks_hisseleri"] = onceki["endeks_hisseleri"]
    return sonuc


def _y(v, basamak: int = 1) -> str:
    return "–" if v is None else f"%{v * 100:+.{basamak}f}"


def ozet_satirlari(v: dict) -> list[str]:
    sat = [f"Fonlar {v['tarih']} (son {v['yil']} yıl; TEFAS/BIST/KAP). Yatırım tavsiyesi değildir."]
    for kova in v["kovalar"].values():
        uygun = [f for f in kova["fonlar"] if f.get("uygun")]
        sat.append(f"{kova['ad']}: {len(kova['fonlar'])} aday, {len(uygun)} uygun, taze {kova.get('taze')}; öne çıkan "
                   f"{kova.get('lider') or 'yok'}. İlk üç: " + "; ".join(
                       f"{f['kod']} {f['puan']} (ücret %{f['ucret']:.2f})" for f in uygun[:3]))
    e = v.get("elindeki")
    if e:
        sat.append(f"{e['kod']}: {'uygun' if e['uygun'] else e['neden']}; daha iyi: {', '.join(e['daha_iyi']) or 'yok'}")
    for k, n in v.get("bekletilen", {}).items():
        sat.append(f"BEKLETİLDİ {k}: {n} (önceki sağlam sonuç gösterilir)")
    return sat


def tani_satirlari(v: dict) -> list[str]:
    """Kova başına her fonun ölçütleri (tek satır). Herkese açık fon verisi; kayda basılabilir."""
    alan = [("ana", "ana_pay"), ("faiz", "faizli_pay"), ("osks", "ozel_ks_pay"), ("sic", "sicrama"),
            ("fark", "takip_fark"), ("akran", "akran_fark"), ("dalga", "dalgalanma"), ("hafta", "kotu_hafta"), ("n1", "net_1y"),
            ("n3", "net_3y"), ("reel", "reel_net"), ("kotu", "kotu_donem"), ("tut", "tutarlilik"), ("dd", "dusus"),
            ("kdd", "kiyas_dusus"), ("b100", "bist100_pay"), ("tek", "tek_hisse"),
            ("zor", "zor_satilan_pay"), ("vad", "vadeli_pay"), ("r2", "aciklama"), ("artik", "artik")]
    sat = []
    for ad, kova in v["kovalar"].items():
        for f in kova["fonlar"]:
            sat.append(f"{ad} {f['kod']} p={f.get('puan')} {'OK' if f.get('uygun') else f.get('neden')} | "
                       f"u={f.get('ucret')} b={round((f.get('buyukluk') or 0) / 1e6)} g={f.get('gun')} "
                       + " ".join(f"{k}={f[a] * 100:.2f}" for k, a in alan if f.get(a) is not None)
                       + (f" ok={f['oynaklik_kat']:.2f}" if f.get("oynaklik_kat") else "")
                       + (" [" + " ".join(f"{a}{round(100 * x)}" for a, x in f["karisim"].items()) + "]" if f.get("karisim") else ""))
    return sat


def main() -> None:
    v = hesapla(onceki=goster_oku(CIKTI / "fonlar.json"))
    CIKTI.mkdir(exist_ok=True)
    ozet = "\n".join(ozet_satirlari(v))
    (CIKTI / "fonlar_ozet.txt").write_text(ozet + "\n", encoding="utf-8")
    (CIKTI / "fonlar_tani.txt").write_text("\n".join(tani_satirlari(v)) + "\n", encoding="utf-8")
    print(ozet)
    if len(v["bekletilen"]) == len(ayar_oku()["kovalar"]):
        print("VERİ HATASI: hiçbir kova hesaplanamadı, sonuç kaydedilmiyor")
        sys.exit(2)
    (CIKTI / "fonlar.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
