"""Aracı kurum raporları: hisse için kurum hedefleri ve rapor bağlantıları (hedeffiyat.com.tr).

    from src import kurum_raporlari
    kurum_raporlari.liste("THYAO") -> {"sayfa": url | None, "raporlar": [{kurum, tarih, oneri, hedef, link}]}

Sayfa yapısı değişebilir: önce tablo, yoksa kart yapısı (2026 sonu) okunur; ikisi de okunamazsa sayfa bağlantısı döner.
Kurumların kendi sitelerindeki ücretsiz raporlar için: `KURUM_SAYFALARI`.
"""
from __future__ import annotations

import re
import sys

KURUM_SAYFALARI = {
    "İş Yatırım": "https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/default.aspx",
    "Gedik Yatırım": "https://gedik.com/arastirma",
    "Garanti BBVA Yatırım": "https://www.garantibbvayatirim.com.tr/arastirma",
    "Yapı Kredi Yatırım": "https://www.ykyatirim.com.tr/arastirma",
    "Halk Yatırım": "https://www.halkyatirim.com.tr/arastirma",
}


def _kucuk(m: str) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


def tablo_ayristir(html: str) -> list[dict]:
    """Sayfadaki tabloyu okur: kurum, tarih, öneri, hedef fiyat ve (varsa) rapor bağlantısı."""
    import pandas as pd
    from io import StringIO

    try:
        tablolar = pd.read_html(StringIO(html), extract_links="body")
    except Exception:
        return []
    for t in tablolar:
        sutunlar = {_kucuk(str(c)): c for c in t.columns}
        kurum_s = next((c for k, c in sutunlar.items() if "kurum" in k), None)
        hedef_s = next((c for k, c in sutunlar.items() if "hedef" in k), None)
        if kurum_s is None or hedef_s is None:
            continue
        tarih_s = next((c for k, c in sutunlar.items() if "tarih" in k), None)
        oneri_s = next((c for k, c in sutunlar.items() if "öneri" in k or "tavsiye" in k), None)
        sonuc = []
        for _, r in t.iterrows():
            def metin(c):
                v = r[c] if c is not None else None
                return (v[0] if isinstance(v, tuple) else v) if v is not None else None
            link = next((v[1] for v in r.values if isinstance(v, tuple) and v[1] and
                         re.search(r"\.pdf|rapor|report", v[1], re.I)), None)
            hedef = re.sub(r"[^\d,\.]", "", str(metin(hedef_s) or "")).replace(".", "").replace(",", ".")
            sonuc.append({"kurum": metin(kurum_s), "tarih": metin(tarih_s), "oneri": metin(oneri_s),
                          "hedef": float(hedef) if hedef else None, "link": link})
        return sonuc
    return []


AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
         "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
KART_LINK = re.compile(r'<a\s+href="(/hedef-fiyat/[^"]+)"\s+title="([^"]*)"\s+class="[^"]*btn-sm[^"]*"[^>]*>([^<]+)</a', re.S)
KART_HEDEF = re.compile(r'hedeffiyat\s+badge[^>]*>\s*<span>\s*([\d.,]+)\s*₺', re.S)
KART_TARIH = re.compile(r'senettarih[^>]*>\s*(?:[^,<]+,\s*)?(\d{1,2})\s+(\w+)\s+(\d{4})', re.S)


def kart_ayristir(html: str, kod: str | None = None) -> list[dict]:
    """2026 sonu sayfa yapısı: her kurum tahmini bir kart (tablo yok). Kart: hedef fiyat rozeti, kurum adını ve
    açıklamayı taşıyan öneri bağlantısı (title), altında tarih."""
    sonuc = []
    for m in KART_LINK.finditer(html):
        href, baslik, oneri = m.group(1), m.group(2), m.group(3).strip()
        if kod and not re.search(rf"\b{re.escape(kod.upper())}\b", baslik):
            continue
        onceki = list(KART_HEDEF.finditer(html, max(0, m.start() - 3000), m.start()))
        hedef = None
        if onceki:
            h = onceki[-1].group(1)
            hedef = float(h.replace(",", "")) if "." in h and "," in h else float(h.replace(",", "."))
        t = KART_TARIH.search(html, m.end(), m.end() + 1500)
        tarih = None
        if t and _kucuk(t.group(2)) in AYLAR:
            tarih = f"{int(t.group(1)):02d}.{AYLAR[_kucuk(t.group(2))]:02d}.{t.group(3)}"
        sonuc.append({"kurum": baslik.split(",")[0].strip() or None, "tarih": tarih, "oneri": oneri, "hedef": hedef,
                      "link": "https://www.hedeffiyat.com.tr" + href, "aciklama": baslik})
    return sonuc


def liste(kod: str) -> dict:
    try:
        from borsapy._providers.hedeffiyat import HedeFiyatProvider
        p = HedeFiyatProvider()
    except Exception as e:
        print(f"[uyari] hedeffiyat: {e}", file=sys.stderr)
        return {"sayfa": None, "raporlar": []}
    try:
        url = p._get_stock_url(kod.upper())
    except Exception:
        url = None
    if not url:
        return {"sayfa": None, "raporlar": []}
    try:
        html = p._client.get(url, timeout=15, headers={"Accept-Language": "tr-TR,tr;q=0.9"}).text
        return {"sayfa": url, "raporlar": tablo_ayristir(html) or kart_ayristir(html, kod)}
    except Exception as e:
        print(f"[uyari] {kod} kurum raporları: {e}", file=sys.stderr)
        return {"sayfa": url, "raporlar": []}
