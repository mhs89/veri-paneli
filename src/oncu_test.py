"""Öncü göstergelerin geri testi: bilanço açıklanmadan önce bilinen veriler bir sonraki bilançoyu
ve 6-12 aylık getiriyi gerçekten öngörmüş mü?

Zaman çizelgesi (her çeyrek D için, karar anı = D çeyreğinin son işlem günü):
  - O an bilinenler: D-1 çeyreğinin sektör üretimi (son ay verisi ~40 gün sonra çıkar), D çeyreğinin kuru ve
    enflasyonu, açıklanmış son bilanço (Q1-Q3 için 75 gün, Q4 için 100 gün beklenir; temel_test.GECIKME).
  - Hedef: D çeyreğinin bilançosu (henüz açıklanmamış) ve D sonundan itibaren 6 / 12 aylık getiri.
  - Ek olarak "anlık tahmin": D çeyreğinin kendi sektör verisi (~D sonu + 41 gün, bilançodan önce bilinir) ->
    D bilançosu. Getiri bu sürümde ölçülmez (çeyreklik fiyat verisi).

Bilanço hedefleri (tek çeyrek, yıllık, enflasyondan arındırılmış):
  - satış reel büyümesi, faaliyet kârı reel artışı (evet/hayır),
  - bilanço sürprizi (etiketler.bilanco_surprizi ile aynı tanım: net kâr > 0, geçen yılın aynı çeyreğinin
    1,5 katı ve önceki 4 çeyrek ortalamasının 1,3 katı).

Karar kuralı (sonuçlar görülmeden önce yazıldı):
  - Bilançoyu öngörür: sinyal ile satış reel büyümesi arasında sıra korelasyonu >= 0,10 ve her iki alt dönemde
    (2017-2021, 2022-2026) aynı işaretli; en yüksek üçte birlik dilimin satış büyümesi en düşükten yüksek.
  - Getiriyi öngörür: en yüksek ve en düşük üçte birlik dilim arasındaki 12 aylık endeks üstü getiri farkı
    >= 5 puan ve iki alt dönemde de aynı yönde.

    python -m src.oncu_test [mali_arsiv_klasörü]  -> raporlar/oncu_test_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import oncu_gostergeler as og

KOK = Path(__file__).resolve().parent.parent
FIYAT_DOSYA = KOK / "data" / "oncu" / "ceyreklik_fiyat.csv"
BASLANGIC, BITIS = (2017, 1), (2026, 2)
ALT_DONEM_SINIRI = 2022
KORELASYON_ESIK, GETIRI_ESIK = 0.10, 0.05
SURPRIZ_YILLIK, SURPRIZ_TREND = 1.5, 1.3


# ----------------------------------------------------------------- yardımcılar
def ceyrekler(bas=BASLANGIC, bit=BITIS) -> list[tuple[int, int]]:
    out, (y, c) = [], bas
    while (y, c) <= bit:
        out.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    return out


def sonraki(y: int, c: int, n: int = 1) -> tuple[int, int]:
    for _ in range(n):
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    return y, c


def son_aciklanan(y: int, c: int) -> tuple[int, int]:
    """D=(y, c) çeyreğinin sonunda açıklanmış son bilanço: D-1 (D-1 dördüncü çeyrekse D-2)."""
    p = og.onceki(y, c)
    return og.onceki(*p) if p[1] == 4 else p


def faaliyet_reel_artti(v: dict, evds: pd.DataFrame, y: int, c: int) -> bool | None:
    a, b = og.tek_ceyrek(v, "faaliyet", y, c), og.tek_ceyrek(v, "faaliyet", *og.onceki(y, c, 4))
    q = og.ceyrek_adi(y, c)
    if a is None or b is None or q not in evds.index or pd.isna(evds.at[q, "TUFE"]):
        return None
    if b <= 0:
        return bool(a > b)
    return bool(a > b * (1 + evds.at[q, "TUFE"] / 100))


def bilanco_surprizi(v: dict, y: int, c: int) -> bool | None:
    son = og.tek_ceyrek(v, "net", y, c)
    gecen = og.tek_ceyrek(v, "net", *og.onceki(y, c, 4))
    onceki4 = [og.tek_ceyrek(v, "net", *og.onceki(y, c, k)) for k in range(1, 5)]
    if son is None or gecen is None or any(x is None for x in onceki4):
        return None
    ort = float(np.mean(onceki4))
    yillik = son > 0 and (son >= SURPRIZ_YILLIK * gecen if gecen > 0 else True)
    trend = son > 0 and (son >= SURPRIZ_TREND * ort if ort > 0 else True)
    return bool(yillik and trend)


def getiri(fiyat: pd.DataFrame, kod: str, q0: str, q1: str) -> float | None:
    if kod not in fiyat.columns or q0 not in fiyat.index or q1 not in fiyat.index:
        return None
    a, b = fiyat.at[q0, kod], fiyat.at[q1, kod]
    if pd.isna(a) or pd.isna(b) or a <= 0:
        return None
    return float(b / a - 1)


def tufe_12ay(evds: pd.DataFrame, q: str) -> float | None:
    if q not in evds.index or pd.isna(evds.at[q, "TUFE"]):
        return None
    return float(evds.at[q, "TUFE"]) / 100


# ----------------------------------------------------------------- gözlem tablosu
def gozlemler(evds: pd.DataFrame, fiyat: pd.DataFrame, mali: dict[str, dict], ayar: dict) -> pd.DataFrame:
    satirlar = []
    for kod, v in mali.items():
        seri = og.hisse_serisi(kod, ayar)
        for y, c in ceyrekler():
            q, qo = og.ceyrek_adi(y, c), og.ceyrek_adi(*og.onceki(y, c))
            sy, sc = son_aciklanan(y, c)
            r = {"kod": kod, "ceyrek": q, "yil": y, "seri": seri,
                 "satis_reel": og.satis_reel_buyume(v, evds, y, c),
                 "faaliyet_artti": faaliyet_reel_artti(v, evds, y, c),
                 "surpriz": bilanco_surprizi(v, y, c),
                 "marj_ivmesi": og.marj_ivmesi(v, sy, sc),
                 "kur_etkisi": og.kur_etkisi(v, evds, sy, sc, (y, c), ayar.get("kur_min_ceyrek", 8))}
            if seri:
                r["sektor_onceki"] = og.sektor_degisimi(evds, seri, qo)
                r["sektor_anlik"] = og.sektor_degisimi(evds, seri, q)
                if seri != "YOLCU_GELIR":
                    b0, b1 = og.sektor_degisimi(evds, "BCD", qo), og.sektor_degisimi(evds, "BCD", q)
                    r["sektor_goreli_onceki"] = None if r["sektor_onceki"] is None or b0 is None else r["sektor_onceki"] - b0
                    r["sektor_goreli_anlik"] = None if r["sektor_anlik"] is None or b1 is None else r["sektor_anlik"] - b1
            for ad, n in (("6", 2), ("12", 4)):
                q1 = og.ceyrek_adi(*sonraki(y, c, n))
                h = getiri(fiyat, kod, q, q1)
                r[f"getiri_{ad}"] = h
                for endeks, ek in (("XU100", ""), ("XU050", "_x50"), ("XU030", "_x30")):
                    e = getiri(fiyat, endeks, q, q1)
                    r[f"endeks_ustu_{ad}{ek}"] = None if h is None or e is None else (1 + h) / (1 + e) - 1
            t = tufe_12ay(evds, og.ceyrek_adi(*sonraki(y, c, 4)))
            r["enflasyonu_yendi_12"] = None if r["getiri_12"] is None or t is None else bool(r["getiri_12"] > t)
            satirlar.append(r)
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- ölçüm
def _oran(s: pd.Series) -> float | None:
    s = s.dropna()
    return float(s.astype(float).mean()) if len(s) else None


def _medyan(s: pd.Series) -> float | None:
    s = s.dropna()
    return float(s.median()) if len(s) else None


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    d = pd.concat([a, b], axis=1).dropna()
    if len(d) < 20 or d.iloc[:, 0].nunique() < 3:
        return None
    return float(d.iloc[:, 0].rank().corr(d.iloc[:, 1].rank()))


def olc(df: pd.DataFrame, sinyal: str) -> dict:
    """Bir sinyal için: korelasyon, üst/alt üçte birlik dilim sonuçları, alt dönemler ve kurallı karar."""
    d = df[df[sinyal].notna()].copy()
    d[sinyal] = d[sinyal].astype(float)
    if len(d) < 30:
        return {"sinyal": sinyal, "n": len(d), "yetersiz": True}
    alt, ust = d[sinyal].quantile([1 / 3, 2 / 3])
    dilim = {"ust": d[d[sinyal] >= ust], "alt": d[d[sinyal] <= alt]}
    sonuc = {"sinyal": sinyal, "n": len(d), "ceyrek_sayisi": d["ceyrek"].nunique(), "hisse_sayisi": d["kod"].nunique(),
             "kor_satis": _spearman(d[sinyal], d["satis_reel"]), "yetersiz": False}
    for k, x in dilim.items():
        sonuc[f"{k}_satis"] = _medyan(x["satis_reel"])
        sonuc[f"{k}_faaliyet"] = _oran(x["faaliyet_artti"])
        sonuc[f"{k}_surpriz"] = _oran(x["surpriz"])
        sonuc[f"{k}_eu6"] = _medyan(x["endeks_ustu_6"])
        sonuc[f"{k}_eu12"] = _medyan(x["endeks_ustu_12"])
        sonuc[f"{k}_yendi12"] = _oran(x["endeks_ustu_12"].dropna() > 0) if x["endeks_ustu_12"].notna().any() else None
        sonuc[f"{k}_enf12"] = _oran(x["enflasyonu_yendi_12"])
        for ek in ("_x50", "_x30"):
            sutun = f"endeks_ustu_12{ek}"
            sonuc[f"{k}_eu12{ek}"] = _medyan(x[sutun]) if sutun in x else None
    donemler = {"once": d[d["yil"] < ALT_DONEM_SINIRI], "sonra": d[d["yil"] >= ALT_DONEM_SINIRI]}
    for k, x in donemler.items():
        sonuc[f"kor_satis_{k}"] = _spearman(x[sinyal], x["satis_reel"])
        if len(x) >= 30:
            a, u = x[sinyal].quantile([1 / 3, 2 / 3])
            fu, fa = _medyan(x[x[sinyal] >= u]["endeks_ustu_12"]), _medyan(x[x[sinyal] <= a]["endeks_ustu_12"])
            sonuc[f"eu12_fark_{k}"] = None if fu is None or fa is None else fu - fa
        else:
            sonuc[f"eu12_fark_{k}"] = None
    sonuc["bilanco_karari"] = bilanco_karari(sonuc)
    sonuc["getiri_karari"] = getiri_karari(sonuc)
    return sonuc


def _ayni_isaret(*x) -> bool:
    x = [v for v in x if v is not None]
    return len(x) >= 2 and (all(v > 0 for v in x) or all(v < 0 for v in x))


def bilanco_karari(s: dict) -> str:
    k = s.get("kor_satis")
    if k is None:
        return "ölçülemedi"
    if k >= KORELASYON_ESIK and _ayni_isaret(k, s.get("kor_satis_once"), s.get("kor_satis_sonra")) \
            and (s.get("ust_satis") or 0) > (s.get("alt_satis") or 0):
        return "öngörüyor"
    if k > 0:
        return "zayıf"
    return "öngörmüyor"


def getiri_karari(s: dict) -> str:
    u, a = s.get("ust_eu12"), s.get("alt_eu12")
    if u is None or a is None:
        return "ölçülemedi"
    fark = u - a
    if fark >= GETIRI_ESIK and _ayni_isaret(fark, s.get("eu12_fark_once"), s.get("eu12_fark_sonra")):
        return "öngörüyor"
    if fark <= -GETIRI_ESIK and _ayni_isaret(fark, s.get("eu12_fark_once"), s.get("eu12_fark_sonra")):
        return "ters yönde"
    return "öngörmüyor"


SINYAL_ADLARI = {
    "sektor_anlik": "Sektör üretimi, aynı çeyrek (bilançodan ~1 ay önce bilinir)",
    "sektor_onceki": "Sektör üretimi, bir önceki çeyrek",
    "sektor_goreli_anlik": "Sektör üretimi toplam sanayiden farkı, aynı çeyrek",
    "sektor_goreli_onceki": "Sektör üretimi toplam sanayiden farkı, önceki çeyrek",
    "yolcu": "Hava yolu yolcu gelirleri (THYAO, PGSUS, TAVHL)",
    "kur_etkisi": "Kur etkisi (şirketin kur duyarlılığı x reel kur)",
    "marj_ivmesi": "Marj ivmesi (son açıklanan çeyrek)",
}


def tum_olcumler(df: pd.DataFrame) -> list[dict]:
    d = df.copy()
    yolcu = d["seri"] == "YOLCU_GELIR"
    d["yolcu"] = np.where(yolcu, d.get("sektor_anlik"), np.nan)
    sanayi = d["seri"].notna() & ~yolcu
    for s in ("sektor_anlik", "sektor_onceki"):
        d.loc[~sanayi, s] = np.nan
    return [olc(d, s) for s in SINYAL_ADLARI]


# ----------------------------------------------------------------- rapor
def _y(v, puan=False) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v * 100:+.1f}" if puan else f"%{v * 100:.0f}"


def _k(v) -> str:
    return "–" if v is None else f"{v:+.2f}"


SALGIN = {f"{y}Q{c}" for y in (2020, 2021) for c in (1, 2, 3, 4)}
AZ_HISSE = 5


def guvenilirlik(o: dict) -> str:
    if o.get("yetersiz"):
        return "–"
    if o.get("hisse_sayisi", 0) < AZ_HISSE:
        return f"düşük ({o['hisse_sayisi']} hisse)"
    return "orta" if o.get("ceyrek_sayisi", 0) >= 20 else "düşük (kısa geçmiş)"


def rapor(olcumler: list[dict], df: pd.DataFrame, bugun: date | None = None,
          salginsiz: list[dict] | None = None) -> str:
    bugun = bugun or date.today()
    genel_surpriz = _oran(df["surpriz"])
    genel_faaliyet = _oran(df["faaliyet_artti"])
    s = [f"# Öncü göstergeler geri testi ({bugun:%d.%m.%Y})", "",
         "Soru: Bilanço açıklanmadan önce bilinen veriler, bir sonraki bilançoyu ve 6-12 aylık getiriyi önceden "
         "haber vermiş mi? Kararlar kurallardan çıkar; eşikler sonuçlar görülmeden yazıldı. Yatırım tavsiyesi değildir.", "",
         f"Dönem: {BASLANGIC[0]} 1. çeyrek - {BITIS[0]} {BITIS[1]}. çeyrek. Bilanço verisi: {df['kod'].nunique()} hisse. "
         f"Getiri: eşlenen hisseler, çeyrek sonu fiyatları, BIST 100'e göre (temettü hariç).", "",
         f"Karşılaştırma için tüm gözlemlerde: faaliyet kârı enflasyonun üstünde artan çeyrek oranı {_y(genel_faaliyet)}, "
         f"bilanço sürprizi oranı {_y(genel_surpriz)}.", "",
         "## Özet", "",
         "| Gösterge | Gözlem | Bilançoyu öngörür mü | Getiriyi öngörür mü | Salgın yılları hariç (bilanço / getiri) | Güvenilirlik |",
         "|---|---|---|---|---|---|"]
    ss = {o["sinyal"]: o for o in (salginsiz or [])}
    for o in olcumler:
        ad = SINYAL_ADLARI[o["sinyal"]]
        x = ss.get(o["sinyal"], {})
        ek = "–" if not x or x.get("yetersiz") else f"{x['bilanco_karari']} / {x['getiri_karari']}"
        if o.get("yetersiz"):
            s.append(f"| {ad} | {o['n']} | veri yetersiz | veri yetersiz | {ek} | – |")
        else:
            s.append(f"| {ad} | {o['n']} | {o['bilanco_karari']} | {o['getiri_karari']} | {ek} | {guvenilirlik(o)} |")
    s += ["", "## Ayrıntı", "",
          "Üst / alt: sinyalin en yüksek ve en düşük üçte birlik dilimi. Satış: tek çeyrek reel yıllık büyüme (ortanca). "
          "Faaliyet: faaliyet kârı enflasyondan hızlı artan oran. Endeks üstü: BIST 100'e göre getiri (ortanca).", "",
          "| Gösterge | Sıra kor. (satış) | 2017-21 | 2022-26 | Satış üst / alt | Faaliyet üst / alt | Sürpriz üst / alt "
          "| 6 ay endeks üstü üst / alt | 12 ay endeks üstü üst / alt | 12 ay enflasyonu yenen üst / alt |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    detay_b = ["", "12 ay BIST 50 ve BIST 30'a göre getiri (ortanca, üst / alt dilim):", "",
               "| Gösterge | BIST 50 üstü | BIST 30 üstü |", "|---|---|---|"]
    satirlar = [(o, "") for o in olcumler] + [(o, " (salgın hariç)") for o in (salginsiz or [])]
    for o, ek in satirlar:
        if o.get("yetersiz"):
            continue
        s.append(f"| {SINYAL_ADLARI[o['sinyal']]}{ek} | {_k(o['kor_satis'])} | {_k(o.get('kor_satis_once'))} | "
                 f"{_k(o.get('kor_satis_sonra'))} | {_y(o['ust_satis'], 1)} / {_y(o['alt_satis'], 1)} | "
                 f"{_y(o['ust_faaliyet'])} / {_y(o['alt_faaliyet'])} | {_y(o['ust_surpriz'])} / {_y(o['alt_surpriz'])} | "
                 f"{_y(o['ust_eu6'], 1)} / {_y(o['alt_eu6'], 1)} | {_y(o['ust_eu12'], 1)} / {_y(o['alt_eu12'], 1)} | "
                 f"{_y(o['ust_enf12'])} / {_y(o['alt_enf12'])} |")
        detay_b.append(f"| {SINYAL_ADLARI[o['sinyal']]}{ek} | {_y(o.get('ust_eu12_x50'), 1)} / {_y(o.get('alt_eu12_x50'), 1)} | "
                       f"{_y(o.get('ust_eu12_x30'), 1)} / {_y(o.get('alt_eu12_x30'), 1)} |")
    s += detay_b
    s += ["", "## Sınırlar", "",
          "- Fiyatlar çeyrek sonu kapanışlarıdır; sektör verisinin açıklandığı gün (çeyrek sonu + ~41 gün) alım test edilmedi.",
          "- 2023 4. çeyrekten itibaren bilançolar enflasyon muhasebesiyle (TMS 29) hazırlanıyor; yıllık kıyaslar enflasyona bölünerek yapıldı.",
          "- Sektör üretimi miktar gösterir, fiyatı göstermez; çelik ve rafineri gibi fiyatı dalgalı sektörlerde kâr fiyatla da değişir.",
          "- Kurum hedef revizyonları ve kart harcamaları geçmiş verisi olmadığı için bu testte yok.",
          "- Hisse sayısı az olan göstergelerde (yolcu geliri: 3 hisse) sonuç rastlantıya açıktır. Yolcu gelirindeki güçlü "
          "sonucun büyük kısmı salgın sonrası toparlanmadan (2021-2023) gelir; o dönemde yolcu geliri yılda %70-230 arttı, "
          "sonrasında %0-15 aralığında kaldı."]
    return "\n".join(s) + "\n"


def calistir(arsiv: Path = og.ARSIV, cikti: Path | None = None) -> tuple[str, pd.DataFrame, list[dict]]:
    ayar = og.ayarlar()
    evds = og.evds_tablosu()
    fiyat = pd.read_csv(FIYAT_DOSYA, index_col="ceyrek")
    mali = {f.stem: og.mali_oku(f.stem, arsiv) for f in sorted(Path(arsiv).glob("*.json"))}
    mali = {k: v for k, v in mali.items() if v.get("satis")}
    df = gozlemler(evds, fiyat, mali, ayar)
    olcumler = tum_olcumler(df)
    salginsiz = tum_olcumler(df[~df["ceyrek"].isin(SALGIN)])
    metin = rapor(olcumler, df, salginsiz=salginsiz)
    if cikti:
        cikti.write_text(metin, encoding="utf-8")
    return metin, df, olcumler


def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    arsiv = Path(sys.argv[1]) if len(sys.argv) > 1 else og.ARSIV
    cikti = KOK / "raporlar" / f"oncu_test_{date.today():%Y-%m-%d}.md"
    metin, _, _ = calistir(arsiv, cikti)
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
