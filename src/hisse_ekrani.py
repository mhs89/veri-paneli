"""Hisse sayfasının "Neden alınır / alınmaz" ve "Bilanço" bölümlerinin satırları (22.12.2026). Yalnız yazım, hesap yok.

Sayfanın ortak görünümünü kullanır: `.neden` satırı, `tablo()` hücreleri, `artis` yeşil, `dusus` kırmızı.
"""
from __future__ import annotations

from html import escape

from src import bilanco_analisti as ba


def _renkli(metin: str, iyi: bool | None) -> str:
    return escape(metin) if iyi is None else f"<span class='{'artis' if iyi else 'dusus'}' style='white-space:normal'>{escape(metin)}</span>"


def _sayi(metin: str) -> str:
    """Tutar ile birimi dar ekranda ayrı satıra düşmesin."""
    return escape(metin).replace(" ", "&nbsp;")


def neden_html(liste: list[dict], sinif: str) -> str:
    im = "+" if sinif == "iyi" else "−"
    return "".join(f"<div class='neden {sinif}'><i>{im}</i>{escape(ba._bas(g['kisa']))}</div>" for g in liste)


def sinir_satirlari(sinirlar: list[dict]) -> list[list[str]]:
    return [[escape(x["olcu"]), f"<b>{escape(x['simdi'])}</b>", _renkli(x["sinir"], x["yon"] == "guclendirir")] for x in sinirlar]


def bilanco_satirlari(a: dict) -> list[list[str]]:
    return [[escape(t["ad"]), _sayi(t["once"]), f"<b>{_sayi(t['simdi'])}</b>", _renkli(t["fark"], t["iyi"])] for t in a["tablo"]]


def ozet_satirlari(a: dict) -> list[list[str]]:
    """Kârın kaynağı, kasaya giren, borç yükü; sonda beklenti verisinin olmadığı."""
    return [[escape(x["ad"]), _renkli(x["metin"], {"iyi": True, "zayif": False}.get(x["durum"]))] for x in a["satirlar"]] + [
        ["Beklentiye göre", ba.BEKLENTI_YOK]]


def bilanco_notu(dosya: dict) -> str:
    a = dosya["analiz"]
    return " ".join([a["tablo_notu"] + ".", *a["notlar"],
                     f"KAP raporu {a['tarih']:%d.%m.%Y}, son bakış {dosya['zaman']:%d.%m.%Y %H:%M}."])
