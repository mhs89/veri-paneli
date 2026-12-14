"""Tek seferlik bakış (14.12.2026, Mustafa "Hangilerini eliyor bak"): ön kayıt olcumsuz_kar kuralı bugünkü takip
listesinden hangi hisseleri çıkarırdı ve kâr büyümesi neden ölçülemiyor (kaynakta eski dönem yok / geçen yıl zarar /
bizim arşiv hatası). Kural canlıya alınmaz. Özet raporlar/olcumsuz_bugun_ozet.txt.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
OZET = KOK / "raporlar" / "olcumsuz_bugun_ozet.txt"
# 14.12.2026 seçim farkı (konsolide + uzun çeyrek eşleme) yeni takip listesi = sepet
LISTE = os.environ.get("LISTE", "TAVHL,CCOLA,THYAO,TUPRS,ALBRK,KRDMD,RGYAS,TRGYO,ENKAI").split(",")


def _y(x) -> str:
    return "–" if x is None else f"%{x * 100:.1f}".replace(".", ",")


def _m(x) -> str:
    return "–" if x is None else f"{x / 1e9:.2f}".replace(".", ",")


def bak(kod: str, bugun: date) -> str:
    from src import etiketler as et
    from src import temel_test as tt
    from src import tms29

    son = et.son_biten_ceyrek(bugun)
    ceyrekler = [tt.onceki(*son, k) for k in range(11, -1, -1)]
    v = tt.mali_veri(kod, ceyrekler)
    y, c = et.canli_ceyrek(v, bugun)
    y0, c0 = tt.onceki(y, c, 4)
    canli = et.reel_kar_degisim(v, y, c)
    testteki = tt.gostergeler(v, y, c, None).get("reel_kar_degisim")
    s = et._net_serisi(v)
    net = tms29.ttm(s, y, c, cekim=tt.ESKI_ARSIV_CEKIM)
    net0 = tms29.ttm(s, y0, c0, cekim=tt.ESKI_ARSIV_CEKIM)
    netler = v.get("net") or {}
    ilk = min(netler) if netler else "yok"
    bas = f"{kod} ({v.get('_grup')}, {y}Ç{c}, ilk çeyrek {ilk}): canlı {_y(canli)}, test usulü {_y(testteki)}"
    if canli is not None and testteki is not None:
        return bas + " -> ölçülüyor, çıkmaz"
    if net is not None and net0 is not None and net0 <= 0:
        return bas + f" -> ÇIKAR: geçen yıl 12 ay zarar ({_m(net0)} mlr), kaynak doğru"
    if net is None:
        return bas + " -> ÇIKAR: bu yılın 12 ay kârı hesaplanamadı"
    # geçen yılın 12 ayı için gereken çeyrekler: y0Ç(c0), (y0-1)Ç4, (y0-1)Ç(c0)
    gerek = [(y0, c0)] + ([(y0 - 1, 4), (y0 - 1, c0)] if c0 != 4 else [])
    eksik = [q for q in gerek if netler.get(tt.anahtar(*q)) is None]
    if not eksik:
        return bas + f" -> ÇIKAR: çeyrekler var ama hesap boş (TÜFE?) net {_m(net)} / önce {_m(net0)}"
    with tempfile.TemporaryDirectory() as d:
        taze = tt.mali_veri(kod, eksik, arsiv=Path(d))
    kaynakta = [q for q in eksik if (taze.get("net") or {}).get(tt.anahtar(*q)) is not None]
    e = ", ".join(f"{a}Ç{b}" for a, b in eksik)
    if kaynakta:
        return bas + f" -> ÇIKAR: {e} arşivde yok ama kaynakta VAR (bizim veri hatası)"
    return bas + f" -> ÇIKAR: {e} kaynakta da yok (gerçek veri boşluğu)"


def main() -> int:
    from src import tms29

    tufe = tms29.yukle()
    bugun = date.today()
    sat = [f"Ölçülemeyen kâr kuralı bugün ne çıkarır ({bugun}, TÜFE {'var' if tufe else 'YOK'}). "
           f"Takip listesi = sepet ({len(LISTE)}): {', '.join(LISTE)}"]
    cik = []
    for kod in LISTE:
        try:
            r = bak(kod, bugun)
        except Exception as e:
            r = f"{kod}: hata {type(e).__name__}: {e}"
        if "ÇIKAR" in r:
            cik.append(kod)
        sat.append(r)
    sat.insert(1, f"Çıkacaklar ({len(cik)}): {', '.join(cik) or '–'}; yerlerine giren olmaz (listede başka aday yok).")
    sat.append("Bakış yalnız; kural canlıya alınmadı. Yatırım tavsiyesi değildir.")
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
