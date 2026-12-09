"""Bilgi etiketleri: "Dinlenmiş büyük", "Kaymağı yenmiş", "Spekülatif / sert hareketli".

Yalnızca bilgi içindir; skora, sıralamaya ve al/sat kurallarına GİRMEZ.
Kaynak: raporlar/kazanan_analizi_*.md (2020-2025'te BIST'i yenen hisselerin hareket öncesi özellikleri).
Eşikler etiketlerin geçmiş sonucuna bakılmadan önce sabitlendi (08.12.2026); geçmiş sonuç aynı raporda yazılır.

Tanımlar (hepsi yalnızca o gün bilinen fiyatlarla; "endekse göre" = BIST 100'e göre göreceli getiri):
- Büyük: piyasa değerine göre BIST'in ilk 30 şirketi. Küçük: 101. sıra ve sonrası.
- Kaymağı yenmiş: büyük; son 3 yılda endeksi %40+ geçmiş (araştırmada büyük 30'un en çok kazandıran üçte birinin
  sınırı ortalama bu civardı) ve son 12 ayda hâlâ endeksin gerisinde değil (henüz dinlenmemiş). Araştırmada bu grup
  sonraki 12 ayda diğer büyüklerin gerisinde kaldı. Marj zirvede ya da kendi geçmişine göre pahalıysa açıklamaya eklenir.
- Dinlenmiş büyük: büyük; 4 yıl önce ile 2 yıl önce arasında endeksi %40+ geçmiş, son 2 yılda ise endeksin
  gerisinde ya da yatay (THYAO tipi: 2021-23'te koştu, sonra yerinde saydı).
- Spekülatif / sert hareketli: küçük ve şunlardan biri: yıllık oynaklık %70+, son 6 ayda endeksin %100+ önünde,
  son 3 ayda (63 işlem günü) 8 ya da daha fazla gün %9.5+ (tavan/taban yakını) hareket. Halka açıklık oranının
  geçmişi olmadığı için tanımda yok.
- Değer tuzağı: ucuz görünüyor (F/K, PD/DD) ama kârlılık ya da kalite zayıf. Canlıda skor kartının değer tuzağı
  kuralı kullanılır; geçmiş testte aynı fikrin geçmiş verili sürümü (src/temel_test.py deger_tuzagi:
  değerleme en iyi %40 ve ROE ya da Piotroski en kötü %30).
- Bilanço sürprizi: son açıklanan çeyreğin tek çeyrek net kârı pozitif; geçen yılın aynı çeyreğinin en az 1.5 katı
  (geçen yıl zarar idiyse kâra geçmesi yeter) ve önceki 4 çeyreğin ortalamasının en az 1.3 katı.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BUYUK_SIRA, KUCUK_SIRA = 30, 100
KAYMAK_GG36, DINLENMIS_ONCE, DINLENMIS_GG24 = 0.40, 0.40, 0.0
SPEK_OYNAKLIK, SPEK_GG6, SPEK_SINIR, SINIR_HAREKET = 0.70, 1.0, 8, 0.095
SURPRIZ_YILLIK, SURPRIZ_TREND = 1.5, 1.3

ETIKETLER = {
    "Kaymağı yenmiş": "Büyük şirket; son 3 yılda endeksi çok geçti ve hâlâ dinlenmedi. Geçmişte bu tip büyükler "
                      "sonraki yıl çoğunlukla diğer büyüklerin gerisinde kaldı.",
    "Dinlenmiş büyük": "Büyük şirket; geçmişte endeksi çok geçti, son 2 yıldır endeksin gerisinde ya da yatay.",
    "Spekülatif / sert hareketli": "Küçük şirket; çok oynak, kısa sürede aşırı yükselmiş ya da sık tavan/taban "
                                   "hareketi var. Fiyat hızlı ve sert dönebilir.",
    "Değer tuzağı": "Ucuz görünüyor ama kârlılık ya da kalite zayıf; ucuzluğun bir nedeni olabilir.",
    "Bilanço sürprizi": "Son çeyrek kârı hem geçen yılın aynı çeyreğinin hem de son dönem ortalamasının belirgin üstünde.",
}


def _tek_ceyrek(v: dict, y: int, c: int) -> float | None:
    """Yıl başından birikimli net kârdan tek çeyrek net kâr."""
    from src import temel_test as tt

    a = tt._deger(v, "net", y, c)
    if a is None or c == 1:
        return a
    b = tt._deger(v, "net", y, c - 1)
    return None if b is None else a - b


def bilanco_surprizi(v: dict, y: int, c: int) -> tuple[bool | None, str]:
    """v: temel_test.mali_veri çıktısı; (y, c): o gün açıklanmış son çeyrek. (sonuç, açıklama); veri yoksa None."""
    from src import temel_test as tt

    son = _tek_ceyrek(v, y, c)
    gecen = _tek_ceyrek(v, *tt.onceki(y, c, 4))
    onceki4 = [_tek_ceyrek(v, *tt.onceki(y, c, k)) for k in range(1, 5)]
    if son is None or gecen is None or any(x is None for x in onceki4):
        return None, ""
    ort = float(np.mean(onceki4))
    yillik = son > 0 and (son >= SURPRIZ_YILLIK * gecen if gecen > 0 else True)
    trend = son > 0 and (son >= SURPRIZ_TREND * ort if ort > 0 else True)
    oran = lambda a, b: f"{a / b:.1f} katı" if b > 0 else "zarardan kâra"
    return bool(yillik and trend), (f"{y} {c}. çeyrek net kârı geçen yılın aynı çeyreğinin {oran(son, gecen)}, "
                                    f"önceki 4 çeyrek ortalamasının {oran(son, ort)}.")


def _goreceli(k: pd.Series, e: pd.Series, gun: int, bitis: int = 0) -> float | None:
    """[-1-bitis-gun, -1-bitis] aralığında hisse / endeks - 1 (işlem günü sayısıyla)."""
    if len(k) <= gun + bitis or len(e) <= gun + bitis:
        return None
    a, b = -1 - bitis - gun, -1 - bitis
    v = float((k.iloc[b] / k.iloc[a]) / (e.iloc[b] / e.iloc[a]) - 1)
    return None if np.isnan(v) or np.isinf(v) else v


def fiyat_olcumleri(kapanis: pd.Series, endeks: pd.Series) -> dict:
    """Günlük kapanış (o güne kadar) ve BIST 100 serisinden etiket ölçüleri."""
    e = endeks.dropna()
    e = e[~e.index.duplicated(keep="last")]
    k = kapanis.dropna()
    k = k[~k.index.duplicated(keep="last")]
    ee = e.reindex(k.index).ffill().dropna()
    k = k.reindex(ee.index)
    r = k.pct_change().tail(63)
    return {
        "gg6": _goreceli(k, ee, 126), "gg12": _goreceli(k, ee, 252), "gg24": _goreceli(k, ee, 504),
        "gg36": _goreceli(k, ee, 756), "gg_once": _goreceli(k, ee, 504, bitis=504),
        "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252)) if len(k) > 60 else None,
        "sinir_gun63": int((r.abs() >= SINIR_HAREKET).sum()) if len(r) >= 40 else None,
    }


def _v(o: dict, k: str):
    v = o.get(k)
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


def etiketle(o: dict, sira: float | None) -> list[str]:
    """o: fiyat_olcumleri (+ isteğe bağlı marj_zirve, pddd_kendi). sira: piyasa değeri sırası (1 = en büyük)."""
    if sira is None or (isinstance(sira, float) and np.isnan(sira)):
        return []
    sonuc = []
    gg12, gg24, gg36, once = _v(o, "gg12"), _v(o, "gg24"), _v(o, "gg36"), _v(o, "gg_once")
    if sira <= BUYUK_SIRA:
        dinlenmis = once is not None and gg24 is not None and once >= DINLENMIS_ONCE and gg24 <= DINLENMIS_GG24
        if dinlenmis:
            sonuc.append("Dinlenmiş büyük")
        elif gg36 is not None and gg12 is not None and gg36 >= KAYMAK_GG36 and gg12 >= 0:
            sonuc.append("Kaymağı yenmiş")
    elif sira > KUCUK_SIRA:
        oyn, gg6, sinir = _v(o, "oynaklik"), _v(o, "gg6"), _v(o, "sinir_gun63")
        if ((oyn is not None and oyn >= SPEK_OYNAKLIK) or (gg6 is not None and gg6 >= SPEK_GG6)
                or (sinir is not None and sinir >= SPEK_SINIR)):
            sonuc.append("Spekülatif / sert hareketli")
    return sonuc


def etiketle_temel(deger_tuzagi: bool | None, surpriz: bool | None) -> list[str]:
    return ([("Değer tuzağı")] if deger_tuzagi is True else []) + (["Bilanço sürprizi"] if surpriz is True else [])


def aciklama(etiket: str, o: dict) -> str:
    """Etiketin neden verildiğini rakamla anlatan tek cümle."""
    y = lambda v: f"%{v*100:+.0f}" if v is not None else "–"
    if etiket == "Kaymağı yenmiş":
        ek = []
        if o.get("marj_zirve") is True:
            ek.append("kâr marjı kendi geçmişine göre zirvede")
        if _v(o, "pddd_kendi") is not None and o["pddd_kendi"] >= 1.5:
            ek.append(f"PD/DD kendi 3 yıllık ortancasının {o['pddd_kendi']:.1f} katı")
        return (f"Son 3 yılda endekse göre {y(_v(o, 'gg36'))}, son 12 ayda {y(_v(o, 'gg12'))}"
                + (f"; {', '.join(ek)}" if ek else "") + ".")
    if etiket == "Dinlenmiş büyük":
        return f"4-2 yıl önce endekse göre {y(_v(o, 'gg_once'))}, son 2 yılda {y(_v(o, 'gg24'))}."
    if etiket == "Spekülatif / sert hareketli":
        p = []
        if _v(o, "oynaklik") is not None and o["oynaklik"] >= SPEK_OYNAKLIK:
            p.append(f"yıllık oynaklık %{o['oynaklik']*100:.0f}")
        if _v(o, "gg6") is not None and o["gg6"] >= SPEK_GG6:
            p.append(f"6 ayda endekse göre {y(o['gg6'])}")
        if _v(o, "sinir_gun63") is not None and o["sinir_gun63"] >= SPEK_SINIR:
            p.append(f"son 3 ayda {o['sinir_gun63']} gün %9.5+ hareket")
        return ", ".join(p).capitalize() + "."
    if etiket == "Bilanço sürprizi":
        return o.get("surpriz_aciklama", "")
    if etiket == "Değer tuzağı":
        return "Değerleme ucuz, kârlılık ya da kalite zayıf (skor kartındaki değer tuzağı kuralı)."
    return ""


def piyasa_degeri_sirasi(evren_df: pd.DataFrame | None) -> dict[str, int]:
    """evren.evren_verisi() çıktısından hisse -> piyasa değeri sırası (1 = en büyük)."""
    if evren_df is None or "piyasa_degeri_mn_tl" not in evren_df:
        return {}
    s = pd.to_numeric(evren_df["piyasa_degeri_mn_tl"], errors="coerce").dropna()
    return {k: int(v) for k, v in s.rank(ascending=False, method="first").items()}


def hisse_etiketleri(kod: str, sira: int | None, endeks: pd.Series | None = None,
                     deger_tuzagi: bool | None = None, surpriz: bool = True) -> list[dict]:
    """Tek hisse için (arayüz): [{'etiket', 'aciklama', 'ne_demek'}]. Veri alınamazsa boş liste.
    deger_tuzagi: skor kartındaki (temel_skor.degerlendir) 'deger_tuzagi' değeri."""
    from src import veri

    try:
        g = veri.fiyat_gecmisi(kod, "5y")
        e = endeks if endeks is not None else veri.endeks_gecmisi("XU100", "5y")["Close"]
    except Exception:
        return []
    o = fiyat_olcumleri(g["Close"], e)
    sp, o["surpriz_aciklama"] = surpriz_canli(kod) if surpriz else (None, "")
    return [{"etiket": t, "aciklama": aciklama(t, o), "ne_demek": ETIKETLER[t]}
            for t in etiketle(o, sira) + etiketle_temel(deger_tuzagi, sp)]


def surpriz_canli(kod: str) -> tuple[bool | None, str]:
    """Bugün için bilanço sürprizi (İş Yatırım mali tabloları; temel_test arşivini kullanır)."""
    from datetime import date

    from src import temel_test as tt

    y, c = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler = [tt.onceki(y, c, k) for k in range(8, -1, -1)]
    try:
        return bilanco_surprizi(tt.mali_veri(kod, ceyrekler), y, c)
    except Exception:
        return None, ""


def ekle(df: pd.DataFrame, sira: dict[str, int], surpriz: bool = True) -> pd.DataFrame:
    """Tarama tablosuna 'etiket' ve 'etiket_aciklama' sütunları ekler (bilgi; skora girmez).
    Değer tuzağı tablodaki 'deger_tuzagi' sütunundan (skor kartı) alınır."""
    from src import veri

    df = df.copy()
    df["etiket"], df["etiket_aciklama"] = "", ""
    try:
        e = veri.endeks_gecmisi("XU100", "5y")["Close"]
    except Exception:
        return df
    for i, kod in df["kod"].items():
        try:
            o = fiyat_olcumleri(veri.fiyat_gecmisi(kod, "5y")["Close"], e)
        except Exception:
            continue
        dt = bool(df.at[i, "deger_tuzagi"]) if "deger_tuzagi" in df and pd.notna(df.at[i, "deger_tuzagi"]) else None
        sp, o["surpriz_aciklama"] = surpriz_canli(kod) if surpriz else (None, "")
        et = etiketle(o, sira.get(kod)) + etiketle_temel(dt, sp)
        df.at[i, "etiket"] = ", ".join(et)
        df.at[i, "etiket_aciklama"] = " ".join(aciklama(t, o) for t in et)
    return df
