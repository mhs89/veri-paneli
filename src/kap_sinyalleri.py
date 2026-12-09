"""KAP'tan hisse bazında sinyaller: pay geri alımı (olumlu bilgi) ve tedbir / VBTS (risk).

    from src import kap_sinyalleri as ks
    b = ks.bildirimler("THYAO")          # [{tarih (datetime), baslik, url}]
    ks.geri_alim_ozeti(b)                # {geri_alim_90g, geri_alim_180g, geri_alim_son, geri_alim_program}
    ks.tedbir_durumu(b)                  # {tedbir, tedbir_tarih, tedbir_baslik}
    ks.toplu(["THYAO", "ASELS"])         # DataFrame: kod + yukarıdaki alanlar

Geri alım şimdilik skoru değiştirmez, bilgi olarak gösterilir; geçmiş etkisi ölçülünce skora eklenecek.
Tedbir (VBTS: brüt takas, tek fiyat, kredili işlem / açığa satış yasağı, emir paketi) taramada risk filtresidir.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pandas as pd

GERI_ALIM = ["geri alım", "geri alın", "geri alim"]
PROGRAM = ["geri alım program", "geri alım işlem", "geri alım kararı"]
TEDBIR = ["tedbir", "vbts", "brüt takas", "tek fiyat", "kredili işlem", "açığa satış", "emir paketi"]
# Rutin SPK duyuruları (ör. "SPK İşlem Yasağı Nedeniyle Pay Duyurusu" kişiye yönelik yasaktır, hisseye tedbir değildir)
TEDBIR_DISI = ["işlem yasağı", "pay duyurusu"]


def _tedbir_mi(baslik: str) -> bool:
    b = _kucuk(baslik)
    return any(a in b for a in TEDBIR) and not any(d in b for d in TEDBIR_DISI)


def _kucuk(m: str) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


def bildirimler(kod: str, limit: int = 100) -> list[dict]:
    try:
        from borsapy._providers.kap import get_kap_provider
        df = get_kap_provider().get_disclosures(kod, limit=limit)
    except Exception as e:
        print(f"[uyari] {kod} KAP: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    sonuc = []
    for _, r in df.iterrows():
        try:
            t = datetime.strptime(str(r["Date"])[:19], "%d.%m.%Y %H:%M:%S")
        except ValueError:
            continue
        sonuc.append({"tarih": t, "baslik": r["Title"], "url": r.get("URL")})
    return sonuc


def geri_alim_ozeti(b: list[dict], bugun: datetime | None = None) -> dict:
    bugun = bugun or datetime.now()
    ga = [x for x in b if any(a in _kucuk(x["baslik"]) for a in GERI_ALIM)]
    return {
        "geri_alim_90g": sum(x["tarih"] >= bugun - timedelta(days=90) for x in ga),
        "geri_alim_180g": sum(x["tarih"] >= bugun - timedelta(days=180) for x in ga),
        "geri_alim_son": max((x["tarih"] for x in ga), default=None),
        "geri_alim_program": any(any(p in _kucuk(x["baslik"]) for p in PROGRAM) for x in ga),
        "geri_alim_bildirimleri": sorted(ga, key=lambda x: x["tarih"], reverse=True)[:10],
    }


def tedbir_durumu(b: list[dict], gun: int = 30, bugun: datetime | None = None) -> dict:
    bugun = bugun or datetime.now()
    td = sorted([x for x in b if x["tarih"] >= bugun - timedelta(days=gun)
                 and _tedbir_mi(x["baslik"])], key=lambda x: x["tarih"], reverse=True)
    return {"tedbir": bool(td), "tedbir_tarih": td[0]["tarih"] if td else None,
            "tedbir_baslik": td[0]["baslik"] if td else None}


def hisse(kod: str) -> dict:
    b = bildirimler(kod)
    ga = geri_alim_ozeti(b)
    ga.pop("geri_alim_bildirimleri")
    return {"kod": kod, "kap_alindi": bool(b), **ga, **tedbir_durumu(b)}


def toplu(kodlar: list[str], paralel: int = 8) -> pd.DataFrame:
    with ThreadPoolExecutor(max_workers=paralel) as h:
        return pd.DataFrame(list(h.map(hisse, kodlar)))


def geri_alim_metni(r) -> str:
    n = r.get("geri_alim_90g") or 0
    if not n:
        return "–"
    son = r.get("geri_alim_son")
    return f"{n} bildirim" + (f" (son {son:%d.%m})" if son is not None and pd.notna(son) else "")
