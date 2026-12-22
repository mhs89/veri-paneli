"""Hisse sayfasının iki parçası: "Neden alınır / alınmaz" ve "Bilanço" (22.12.2026). Yalnız HTML üretir, hesap yapmaz.

Kısa satırlar ve küçük tablolar; açılır bölüm, sekme, düğme yok. Renkler anlam taşır: artış/olumlu yeşil, düşüş/olumsuz
kırmızı, açıklama gri. Sınıflar `.hd` altında toplanır; sayfa düzeni değişince yalnız STIL'e bakmak yeter.
"""
from __future__ import annotations

from html import escape

from src import bilanco_analisti as ba, hisse_dosyasi as hd

STIL = """<style>
.hd {font-size: .95rem; line-height: 1.45;}
.hd h4 {font-size: 1.05rem; font-weight: 600; margin: 18px 0 4px; padding: 0;}
.hd p {margin: 0; padding: 5px 0;}
.hd .sonuc {font-weight: 600; padding: 2px 0 8px;}
.hd .gri {font-size: .8rem; opacity: .75;}
.hd .iyi {color: #1f9d55;} .hd .kotu {color: #d64545;}
.hd table {width: 100%; border-collapse: collapse; margin: 0 0 4px;}
.hd th, .hd td {padding: 7px 0 7px 8px; text-align: right; border: none; border-bottom: 1px solid rgba(128,128,128,.2);
    font-variant-numeric: tabular-nums; vertical-align: top;}
.hd th {font-size: .8rem; font-weight: 400; opacity: .75;}
.hd th:first-child, .hd td:first-child {text-align: left; padding-left: 0;}
.hd table.satir td:first-child, .hd .sayi, .hd td.ana {white-space: nowrap;}
.hd td.ana {font-weight: 600;}
</style>"""


def _renk(iyi: bool | None) -> str:
    return "" if iyi is None else " class='iyi'" if iyi else " class='kotu'"


def neden_html(alma: list[dict], almama: list[dict], sinirlar: list[dict], uyari: str = "") -> str:
    """'Neden alınır' ve 'Neden alınmaz' (en çok üçer satır), altında fikri değiştirecek sınırlar."""
    h = "<div class='hd'>"
    for baslik, l, bos in (("Neden alınır", alma, hd.YOK_ALMA), ("Neden alınmaz", almama, hd.YOK_ALMAMA)):
        h += f"<h4>{baslik}</h4>" + "".join(f"<p>{escape(ba._bas(g['kisa']))}</p>" for g in hd.sec(l)) \
             + ("" if l else f"<p class='gri'>{ba._bas(bos)}</p>")
    if sinirlar:
        h += "<h4>Fikrimi ne değiştirir</h4><table><tr><th></th><th>Şimdi</th><th>Şu olursa</th></tr>" + "".join(
            f"<tr><td>{escape(x['olcu'])}</td><td>{escape(x['simdi'])}</td><td{_renk(x['yon'] == 'guclendirir')}>"
            f"{escape(x['sinir'])}</td></tr>" for x in sinirlar) + "</table>"
        h += "<p class='gri'>Yeşil: almama nedeni zayıflar. Kırmızı: alma nedeni zayıflar.</p>"
    return h + f"<p class='gri'>{escape((uyari + ' ' if uyari else '') + ba.NOT)}</p></div>"


def bilanco_html(dosya: dict) -> str:
    """Sonuç cümlesi, geçen yıl / bu yıl tablosu, üç kısa satır. dosya: {analiz, zaman}. Yalnız durumu 'tamam' olan."""
    a = dosya["analiz"]
    h = f"<div class='hd'><p class='sonuc'>{escape(a['sonuc'])}</p>"
    if a["tablo"]:
        h += "<table><tr><th>TL</th><th class='sayi'>Geçen yıl</th><th>Bu yıl</th><th>Fark</th></tr>" + "".join(
            f"<tr><td>{escape(t['ad'])}</td><td class='sayi'>{escape(t['once'])}</td><td class='ana'>{escape(t['simdi'])}</td>"
            f"<td{_renk(t['iyi'])}>{escape(t['fark'])}</td></tr>" for t in a["tablo"]) + "</table>"
    renk = {"iyi": True, "zayif": False}
    h += "<table class='satir'>" + "".join(f"<tr><td>{escape(x['ad'])}</td><td{_renk(renk.get(x['durum']))}>{escape(x['metin'])}</td></tr>"
                             for x in [*a["satirlar"], {"ad": "Beklentiye göre", "durum": "", "metin": ba.BEKLENTI_YOK}]) + "</table>"
    alt = [a["tablo_notu"] + ".", *a["notlar"], f"KAP raporu {a['tarih']:%d.%m.%Y}, son bakış {dosya['zaman']:%d.%m.%Y %H:%M}."]
    return h + f"<p class='gri'>{escape(' '.join(alt))}</p></div>"
