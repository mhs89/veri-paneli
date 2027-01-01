"""Veri sağlığı: her veri kaynağının son güncellenme tarihi (Özet'teki satır, 22.12.2026).

Tarihler dosyanın içinden okunur (indirme saati değil): uygulama dosyaları yarım saatte bir yeniden indirdiği için
dosya saati her şeyi taze gösterirdi. Sınır, kaynağın çalışma sıklığı + tatil payıdır. Yalnız bilgi.

    python -m src.veri_sagligi   -> kaynak, tarih, yaş (gün)
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
GUNLUK, HAFTALIK, AYLIK = 4, 9, 35   # gün; günlükte hafta sonu ve gece gecikmesi payı

# (ad, tür, yol, sınır gün, açıklama). tür: json (içindeki "tarih"), csv ("tarih" sütunu), dizin (csv ilk sütunu tarih),
# ad (dosya adındaki en yeni tarih), baslik (md başlığındaki tarih)
KAYNAKLAR = [
    ("Makro ve risk kontrolü", "baslik", "raporlar/makro_son.md", GUNLUK, "hafta içi her gün"),
    ("Mali oranlar", "csv", "data/oranlar.csv", GUNLUK, "hafta içi her gün"),
    ("Haftalık çarpan geçmişi", "carpan", "data/carpan_gecmisi.json.gz", HAFTALIK, "hafta içi her gün; tarih haftanın cuması"),
    ("KAP rakam kontrolü", "json", "data/kap_rapor.json", GUNLUK, "hafta içi her gün"),
    ("Veri denetimi", "ad", "raporlar/denetim_*.md", GUNLUK, "hafta içi her gün"),
    ("Kurum hedef fiyatları", "csv", "data/hedef_gecmisi.csv", GUNLUK, "hafta içi her gün"),
    ("Piyasa değerlemesi", "json", "raporlar/piyasa_degerleme.json", GUNLUK, "hafta içi her gün"),
    ("Haftalık tarama (takip listesi)", "ad", "data/takip/liste_*.csv", HAFTALIK, "her pazartesi"),
    ("Politika faizi ve enflasyon kaydı", "resmi", "data/resmi_oranlar.json", GUNLUK, "hafta içi her gün"),
    ("Faiz (EVDS)", "dizin", "data/faiz_evds.csv", 21, "her cumartesi; tarih verinin kendi günü"),
    ("Düşüşte dayananlar", "json", "raporlar/dusus_dayanim.json", HAFTALIK, "her cumartesi"),
    ("Geri alımlar (KAP)", "json", "data/geri_alim.json", GUNLUK, "hafta içi her gün"),
    ("Yeni anlaşmalar (KAP)", "json", "data/kap_anlasma_durum.json", GUNLUK, "hafta içi her gün"),
    ("Dövizli borç (KAP dipnotu)", "json", "data/doviz_borcu.json", GUNLUK, "hafta içi her gün"),
    ("Yatırım takvimi (KAP)", "json", "data/kap_yatirim.json", GUNLUK, "hafta içi her gün"),
    ("Temettü, geri alım ve bedelli kaydı", "json", "data/ortak_para.json", GUNLUK, "hafta içi her gün"),
    ("Kâr ve borç çeyrekleri (KAP)", "json", "data/toparlanma.json", GUNLUK, "hafta içi her gün"),
    ("Fonlar", "json", "raporlar/fonlar.json", HAFTALIK, "her cumartesi"),
    ("İleri kayıt", "json", "raporlar/izleme.json", AYLIK, "her ayın 4'ü"),
]
_TARIH = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _gun(v) -> date | None:
    m = _TARIH.search(str(v))
    return date.fromisoformat(m.group(1)) if m else None


def son_tarih(tur: str, yol: str, kok: Path = KOK) -> date | None:
    """Kaynağın içindeki en yeni tarih; dosya yoksa ya da tarih okunamazsa None."""
    try:
        if tur == "ad":
            t = [_gun(p.stem) for p in kok.glob(yol)]
            return max((x for x in t if x), default=None)
        dosya = kok / yol
        if tur == "json":
            return _gun(json.loads(dosya.read_text(encoding="utf-8")).get("tarih"))
        if tur == "resmi":      # kaydın en son yenilendiği gün
            return max(filter(None, (_gun(v.get("alindi")) for v in json.loads(dosya.read_text(encoding="utf-8")).values()
                                     if isinstance(v, dict))), default=None)
        if tur == "carpan":
            from src import carpan_gecmisi
            return _gun((carpan_gecmisi.oku(dosya) or {}).get("haftalar", [None])[-1])
        if tur == "baslik":
            return _gun(dosya.read_text(encoding="utf-8").lstrip().splitlines()[0])
        sutun = pd.read_csv(dosya, usecols=["tarih"] if tur == "csv" else [0]).iloc[:, 0]
        t = pd.to_datetime(sutun, errors="coerce").max()
        return None if pd.isna(t) else t.date()
    except Exception:
        return None


def durum(bugun: date | None = None, kok: Path = KOK, ek: list[tuple[str, datetime | None, int, str]] | None = None) -> list[dict]:
    """[{ad, tarih, gun, durum: güncel / gecikti / okunamadı, siklik}]. ek: (ad, zaman, sınır gün, sıklık) hazır kayıtlar."""
    bugun = bugun or date.today()
    ham = [(ad, son_tarih(tur, yol, kok), sinir, s) for ad, tur, yol, sinir, s in KAYNAKLAR]
    ham = [(ad, z.date() if z else None, sinir, s) for ad, z, sinir, s in ek or []] + ham
    out = []
    for ad, t, sinir, siklik in ham:
        yas = (bugun - t).days if t else None
        out.append({"ad": ad, "tarih": t, "gun": yas, "siklik": siklik,
                    "durum": "okunamadı" if yas is None else ("gecikti" if yas > sinir else "güncel")})
    return out


def satir(d: list[dict]) -> str:
    """Özet'teki tek satır."""
    kotu = sorted((x for x in d if x["durum"] != "güncel"), key=lambda x: -(x["gun"] or 0))   # en eskisi önce
    if not kotu:
        en = max(d, key=lambda x: x["gun"])
        return f"✅ {len(d)} veri kaynağının hepsi güncel (en eskisi {en['ad']}, {en['tarih']:%d.%m.%Y})"
    adlar = ", ".join(f"{x['ad']} ({x['tarih']:%d.%m.%Y})" if x["tarih"] else f"{x['ad']} (okunamadı)" for x in kotu[:3])
    fazla = f" ve {len(kotu) - 3} kaynak daha" if len(kotu) > 3 else ""
    return f"⚠️ {len(d)} veri kaynağından {len(kotu)}'i güncel değil: {adlar}{fazla}"


def main() -> int:
    for x in durum():
        print(f"{x['ad']}: {x['tarih'] or 'okunamadı'} ({'–' if x['gun'] is None else x['gun']} gün) {x['durum']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
