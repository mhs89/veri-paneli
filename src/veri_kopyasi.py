"""Geçmiş testleri için sabit veri kopyası (Mustafa 13.12.2026: 'Önce veri, sonra test').

Sorun: testler her koşuda fiyatı, endeksi, faizi yeniden indiriyordu; kaynak sonradan düzeltince aynı kuralın
sonucu koşudan koşuya oynuyordu (canlı A 2010-18 yıllık %14,1 -> %13,8). Çözüm: testin girdileri bir kez indirilir,
data/kopya/<etiket>/<ad>.pkl.gz olarak saklanır (gizli depoya kisisel-kaydet ile gider); aynı etiketle sonraki koşular
dosyadan okur. Yeni kopya ancak etiket değişince (config/veri_kopyasi.yaml ya da VERI_KOPYASI ortam değişkeni) alınır.
VERI_KOPYASI=kapali -> kopya kullanılmaz (eski davranış).

    from src import veri_kopyasi as vk
    fiyatlar, durum = vk.al("model_fiyat", lambda: indir(...))
    ozet.append(vk.satir())   # "Veri kopyası 2026-12-13: model_fiyat okundu (a1b2c3d4)"
"""
from __future__ import annotations

import gzip
import hashlib
import os
import pickle
from pathlib import Path
from typing import Any, Callable

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "kopya"
AYAR = KOK / "config" / "veri_kopyasi.yaml"
KAYIT: dict[str, tuple[str, str]] = {}   # ad -> (durum, özet karma)


def etiket() -> str | None:
    e = (os.environ.get("VERI_KOPYASI") or "").strip()
    if not e and AYAR.exists():
        for satir in AYAR.read_text(encoding="utf-8").splitlines():
            if satir.strip().startswith("etiket:"):
                e = satir.split(":", 1)[1].strip().strip("\"'")
    return None if not e or e.lower() == "kapali" else e


def _karma(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()[:8]


def al(ad: str, uret: Callable[[], Any], klasor: Path | None = None) -> tuple[Any, str]:
    """Kopya varsa oku, yoksa üret ve yaz. Dönüş: (nesne, 'okundu' | 'yazıldı' | 'kapalı')."""
    e = etiket()
    if e is None:
        KAYIT[ad] = ("kapalı", "-")
        return uret(), "kapalı"
    yol = (klasor or KLASOR) / e / f"{ad}.pkl.gz"
    if yol.exists():
        with gzip.open(yol, "rb") as f:
            nesne = pickle.load(f)
        durum = "okundu"
    else:
        nesne = uret()
        yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_suffix(".tmp")
        with gzip.open(gecici, "wb", compresslevel=6) as f:
            pickle.dump(nesne, f, protocol=pickle.HIGHEST_PROTOCOL)
        gecici.replace(yol)
        durum = "yazıldı"
    KAYIT[ad] = (durum, _karma(yol))
    return nesne, durum


def satir() -> str:
    if not KAYIT:
        return "Veri kopyası: kullanılmadı."
    e = etiket()
    parca = ", ".join(f"{a} {d} ({k})" for a, (d, k) in KAYIT.items())
    return f"Veri kopyası {e or 'kapalı'}: {parca}."
