"""Enflasyon muhasebesi (TMS 29) UYGULAMAYAN şirketlerin rakamları: KAP'taki haliyle kullanılır (22.12.2026).

Kim: (1) hesap para birimi döviz olan sanayi/hizmet şirketleri (THYAO, EREGL...; config/enflasyon_muhasebesi_yok.yaml),
(2) banka, sigorta, finansal kiralama, faktoring, tasarruf finansman (tablo formatı UFRS, UFRS_K, XI_29K).

İki hata düzeltilir (KAP ile kıyas, 22.12.2026):
- İş Yatırım yıl sonu sütununu bütün XI_29 şirketlerinde TÜFE ile büyütüyor; 1. grupta bu yanlıştır (KAP'ta 2025 satışı
  955,5 mr olan THYAO 1.187,8 mr görünüyor). Diğer çeyreklere ve 2. gruba dokunmuyor. `yil_sonunu_geri_al` sütunu,
  büyütüldüğü çarpana geri böler. Çarpan src/tms29.py kayıt birimi modelinden gelir; bilançodaki değişmeyen kalemlerden
  (ihraç primi, kısıtlanmış yedekler) ölçülebiliyorsa ölçülen kullanılır: kaynak hatasını düzeltirse geri bölme durur.
- Bu şirketlerde birikimli rakamlar nominaldir: tek çeyrek = Qn − Qn−1, son 12 ay = düz toplam; TÜFE çevrimi yapılmaz.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

from src import tms29

LISTE = Path(__file__).resolve().parent.parent / "config" / "enflasyon_muhasebesi_yok.yaml"
NOMINAL_GRUP = ("UFRS", "UFRS_K", "XI_29K")
SANAYI_GRUP = "XI_29"
ILK_SISEN_YIL = 2024          # kaynak 2023 yıl sonunu bu şirketlerde büyütmemiş (THYAO, EREGL, ENKAI)
OLCUM_PAY = 0.002
SABIT_KALEM = ("hisse senedi ihraç primleri", "kardan ayrılan kısıtlanmış yedekler")


@lru_cache(maxsize=4)
def _ayar(yol: str) -> dict:
    try:
        return yaml.safe_load(Path(yol).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def listede_mi(kod: str | None) -> bool:
    return bool(kod) and str(kod).upper() in (_ayar(str(LISTE)).get("kodlar") or [])


def _sismemis(kod: str | None, yil: int) -> bool:
    """Kaynağın büyütmediği bilinen yıl sonu (halka arzdan önceki yıl gibi)."""
    return yil < ILK_SISEN_YIL or yil in ((_ayar(str(LISTE)).get("yil_sonu_buyutulmemis") or {}).get(str(kod).upper()) or [])


def _carpan(kod: str | None, birim: tuple[int, int], q: tuple[int, int]) -> float | None:
    """Kaynağın yıl sonu sütununu büyüttüğü çarpan. Özel hesap dönemli şirkette (ör. yılı Mart'ta biten ARENA) kaynağın
    'Q4' etiketi takvim çeyreğinden kayıktır: config'teki kayma kadar ileri alınır."""
    n = int((_ayar(str(LISTE)).get("ozel_donem_kaymasi") or {}).get(str(kod).upper()) or 0)
    kay = lambda d: ((d[0] * 4 + d[1] - 1 + n) // 4, (d[0] * 4 + d[1] - 1 + n) % 4 + 1)
    return tms29.carpan(kay(birim), kay(q))


def nominal_mi(kod: str | None, grup: str | None) -> bool:
    return grup in NOMINAL_GRUP or (grup in (None, SANAYI_GRUP) and listede_mi(kod))


def _q(sutun) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{4})(?:Q([1-4]))?", str(sutun))      # '2025Q4' ya da yıllık tabloda '2025'
    return (int(m[1]), int(m[2] or 4)) if m else None


def _olculen(kod: str, df: pd.DataFrame, sutun, q: tuple[int, int], son: tuple[int, int]) -> float | None:
    """Yıl sonu sütununun büyütüldüğü çarpan, değişmeyen özkaynak kalemlerinden. Ölçülemezse None."""
    komsu = [c for c in df.columns if _q(c) in ((q[0] + 1, 1), (q[0], 3))]
    adlar = [str(i).strip().lower().replace("i̇", "i") for i in df.index]
    aday, d = {1.0}, q
    while d < son:
        d = (d[0], d[1] + 1) if d[1] < 4 else (d[0] + 1, 1)
        if k := _carpan(kod, d, q):
            aday.add(k)
    bulunan = []
    for i, ad in enumerate(adlar):
        if not ad.startswith(SABIT_KALEM):
            continue
        v = pd.to_numeric(df.iloc[i], errors="coerce")
        for c in komsu:
            a, b = v[sutun], v[c]
            if pd.notna(a) and pd.notna(b) and b:
                yakin = min(aday, key=lambda k: abs(a / b / k - 1))
                if abs(a / b / yakin - 1) <= OLCUM_PAY:
                    bulunan.append(yakin)
    return max(set(bulunan), key=bulunan.count) if bulunan else None


def yil_sonunu_geri_al(kod: str, df: pd.DataFrame, son: tuple[int, int] | None = None) -> pd.DataFrame:
    """Listedeki sanayi şirketinin tablosunda yıl sonu sütunları KAP'taki tutara döner. TÜFE yoksa o sütunlar boş kalır
    (yanlış rakamla hesap yapılmaz). son: şirketin tablodaki en yeni çeyreği; verilmezse sütunlardan bulunur."""
    donem = {c: _q(c) for c in df.columns}
    ceyrek = [q for c, q in donem.items() if q and "Q" in str(c)]
    son = son or (max(ceyrek) if ceyrek else tms29.son_rapor(pd.Timestamp.today().date()))
    out = df.copy()
    for c, q in donem.items():
        if not q or q[1] != 4 or _sismemis(kod, q[0]):
            continue
        birim = tms29.kayit_birimi(*q, son=son)
        if birim == q:
            continue
        k = _olculen(kod, df, c, q, son) or _carpan(kod, birim, q)
        out[c] = pd.to_numeric(df[c], errors="coerce") / k if k else float("nan")
    return out


def tabloyu_duzelt(kod: str, grup: str | None, df: pd.DataFrame) -> pd.DataFrame:
    """İş Yatırım tablosu alınınca bir kez uygulanır. df.attrs['nominal'] = True: birikimli rakamlar çevrilmeden kullanılır."""
    if df is None or df.empty or not nominal_mi(kod, grup):
        return df
    if grup not in NOMINAL_GRUP:
        if not tms29.yuklu_mu():
            tms29.yukle()
        df = yil_sonunu_geri_al(kod, df)
    df.attrs["nominal"] = True
    return df


def seriyi_duzelt(kod: str | None, grup: str | None, seri: dict, cekim=None) -> dict:
    """Arşiv serisi ({'2025Q4': değer, '_cekim': {...}}, temel_test.mali_veri) için aynı düzeltme; '_nominal' işareti koyar.
    Arşivde ölçülecek kalem yok: çarpan, rakamın çekildiği güne göre kayıt birimi modelinden gelir."""
    if not nominal_mi(kod, grup):
        return seri
    out = {**seri, "_nominal": True}
    if grup in NOMINAL_GRUP:
        return out
    for ad, v in seri.items():
        q = _q(ad) if "Q" in str(ad) else None
        if not q or q[1] != 4 or v is None or _sismemis(kod, q[0]):
            continue
        birim = tms29.kayit_birimi(*q, tms29._cekim(seri, *q, cekim))
        if birim != q:
            k = _carpan(kod, birim, q)
            out[ad] = v / k if k else None
    return out
