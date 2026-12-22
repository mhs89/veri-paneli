"""KAP "Finansal Rapor" sayfasındaki mali tabloları okur (bilanço analistinin rakam kaynağı, 22.12.2026).

Neden İş Yatırım değil: (1) borsapy yeni çeyreği dönem bitiminden iki ay sonra ister (yıl sonu bilançosu Mart'a kadar
görünmez); KAP raporu yayımlandığı an okunur. (2) KAP raporu bu yılın ve geçen yılın aynı çeyreğini AYNI satın alma
gücüyle, şirketin kendi sunduğu haliyle yan yana verir; TÜFE çevrimi gerekmez. (3) Net parasal kazanç ayrı satırdır.
(4) İş Yatırım yıl sonu sütununu bütün sanayi şirketlerinde TÜFE ile büyütüyor; enflasyon muhasebesi uygulamayanlarda
(THYAO, EREGL...) bu yanlış.

Satırlar ekrandaki adla değil XBRL alan adıyla (kap-fr_…, ifrs-full_…) eşlenir. Sayfa değişmezse sonuç da değişmez:
aynı bildirim numarası için sonuç saklanabilir.

    from src import kap_bilanco as kb
    kb.raporlar("THYAO")   -> [{no, tarih, url}] en yeni önce
    kb.getir(no)           -> {nitelik, tur, donem, sutunlar, kalemler} ya da hata
"""
from __future__ import annotations

import html as _html
import re
from datetime import date, datetime

URL = "https://www.kap.org.tr/tr/Bildirim/{no}"
BASLIK = "finansal rapor"
_KACIS = (("\\u003c", "<"), ("\\u003e", ">"), ("\\u0026", "&"), ('\\"', '"'), ("\\n", " "), ("\\t", " "), ("\\r", " "))
_SATIR = re.compile(r'<tr class="(?:[\w-]+ )*?([a-z]+)_role_(\d+)-row-\d+[^"]*data-input-row[^"]*">')
_ALAN = re.compile(r'taxonomy-field-name">([^<|]+)')
_HUCRE = re.compile(r'<td class="taxonomy-context-value[^"]*">(.*?)</td>', re.S)
_ETIKET = re.compile(r"<[^>]*>")
_TARIH = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")


def _sade(metin: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(_ETIKET.sub(" ", metin))).strip()


def sayi(metin: str) -> float | None:
    """'-1.234.567' / '1.234,5' / '(12)' -> sayı; boş hücre None (sıfır değil)."""
    t = _sade(metin)
    if not t:
        return None
    eksi = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("()-+ ").replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if eksi else v


def _gun(m: tuple[str, str, str]) -> date:
    return date(int(m[2]), int(m[1]), int(m[0]))


def _baslik_sutunlari(parca: str) -> list[tuple[date | None, date]]:
    """Tablo başlığındaki dönemler: bilanço için (None, gün sonu), akım tabloları için (başlangıç, bitiş)."""
    sutun = []
    for h in re.findall(r'class="context-header[^"]*"[^>]*>(.*?)</td>', parca, re.S):
        tr = re.search(r'content-tr"[^>]*>(.*?)</div>', h, re.S)
        g = [_gun(x) for x in _TARIH.findall(_sade(tr.group(1) if tr else h))]
        if g:
            sutun.append((g[0], g[1]) if len(g) >= 2 else (None, g[0]))
    return sutun


def ayristir(sayfa: str) -> dict:
    """Bildirim sayfası -> {nitelik, carpan, para, tablolar: {rol: {sutunlar, satirlar: {alan: [değer…]}}}}."""
    d = sayfa
    for a, b in _KACIS:
        d = d.replace(a, b)
    ust = _sade(d[: 0] or "".join(re.findall(r"Sunum Para Birimi.{0,3000}", d, re.S)[:1]))
    m = re.search(r"Sunum Para Birimi\s*([\d\.]*)\s*(TL|TRY|USD|EUR|[A-Z]{3})", ust)
    carpan = float((m.group(1) or "1").replace(".", "") or 1) if m else None
    n = re.search(r"Finansal Tablo Niteliği\s*(Konsolide Olmayan|Konsolide)", ust)
    tablolar: dict[str, dict] = {}
    yerler = [(x.start(), x.group(2)) for x in _SATIR.finditer(d)]
    ilk = _SATIR.search(d)
    onceki_son = 0
    for i, (bas, rol) in enumerate(yerler):
        son = yerler[i + 1][0] if i + 1 < len(yerler) else bas + 20000
        t = tablolar.get(rol)
        if t is None:
            t = tablolar[rol] = {"sutunlar": _son_baslik(d, onceki_son, bas), "satirlar": {}}
        onceki_son = bas
        satir = d[bas:min(son, bas + 20000)]
        alan = _ALAN.search(satir)
        if alan:
            degerler = _donem_degerleri([sayi(h) for h in _HUCRE.findall(satir)], len(t["sutunlar"]))
            if any(v is not None for v in degerler):
                t["satirlar"].setdefault(_html.unescape(alan.group(1)).strip(), degerler)
    return {"nitelik": n.group(1) if n else None, "carpan": carpan, "para": m.group(2) if m else None, "bicim": ilk.group(1) if ilk else None,
            "tablolar": tablolar}


def _donem_degerleri(h: list, n: int) -> list:
    """Hücreler -> dönem başına bir değer. Bankalarda bilanço dönem başına üç hücredir (TP, YP, toplam): toplam alınır.
    Son satırın ardından gelen başka tabloların hücreleri atılır."""
    if not n:
        return h
    if len(h) == 3 * n:
        return h[2::3]
    return h[:n]


def _son_baslik(d: str, bas: int, son: int) -> list:
    """Tablonun ilk satırından önceki en yakın başlık satırı."""
    j = d.rfind('class="context-header', bas, son)
    if j < 0:
        return []
    b = d.rfind("<tr", bas, j)
    return _baslik_sutunlari(d[b if b >= 0 else bas:son])
