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


SORU_RENK = {"evet": "artis", "kısmen": "uyarirenk", "hayır": "dusus"}


def toparlanma_satirlari(t: dict) -> list[list[str]]:
    """Kâr ve borç düzeliyor mu: [soru, rakamlar, evet / kısmen / hayır]."""
    return [[escape(x["ad"]), escape(x["metin"]).replace("−%", "−\u2060%").replace(". çeyrek ", ".&nbsp;çeyrek&nbsp;"),
             f"<b class='{SORU_RENK.get(x['durum'], 'sonuk')}'>{escape(ba._bas(x['durum']))}</b>"] for x in t["satirlar"]]


def bilanco_satirlari(a: dict) -> list[list[str]]:
    return [[escape(t["ad"]), _sayi(t["once"]), f"<b>{_sayi(t['simdi'])}</b>", _renkli(t["fark"], t["iyi"])] for t in a["tablo"]]


def ozet_satirlari(a: dict) -> list[list[str]]:
    """Kârın kaynağı, kasaya giren, borç yükü; sonda beklenti verisinin olmadığı."""
    return [[escape(x["ad"]), _renkli(x["metin"], {"iyi": True, "zayif": False}.get(x["durum"]))] for x in a["satirlar"]] + [
        ["Beklentiye göre", ba.BEKLENTI_YOK]]


BORCA_TASINAN = ("Net borç", "Net nakit", "Borç yükü")   # borç bölümü çizilince Bilanço'da yinelenmez


def borcsuz(a: dict) -> dict:
    """Analizin borç satırları olmadan hali: borç rakamlarının tek yeri borç bölümüdür."""
    return a | {x: [s for s in a[x] if not s["ad"].startswith(BORCA_TASINAN)] for x in ("tablo", "satirlar")}


def borc_tablosu(t: dict) -> list[list[str]]:
    return [[f"<b>{escape(s['ad'])}</b>" if s.get("son") else escape(s["ad"]),
             *(f"<b>{_sayi(m)}</b>" if s.get("son") else _sayi(m) if iyi is None else
               f"<span class='{'artis' if iyi else 'dusus'}'>{_sayi(m)}</span>" for m, iyi in s["hucre"])] for s in t["satirlar"]]


def metin_satirlari(l: list[dict]) -> list[list[str]]:
    return [[escape(x["ad"]), _renkli(x["metin"].replace("−%", "−\u2060%"), x["iyi"])] for x in l]      # eksi işareti satır sonunda kalmasın


DUZEY_RENK = {"Rahat": "artis", "İzlenmeli": "uyarirenk", "Riskli": "dusus"}


def durum_html(o: dict) -> str:
    """Borç bölümünün ilk satırı: renkli düzey, yanında gidiş."""
    return f"<div class='borcdurum'><b class='{DUZEY_RENK.get(o['duzey'], 'sonuk')}'>{escape(o['bas'])}.</b> {escape(o['gidis'])}</div>"


def kosul_satirlari(o: dict) -> list[list[str]]:
    return [[f"<b class='{renk}'>{ad}</b>", escape(ba._bas(o[a]) + ".")] for ad, a, renk in
            (("İyiye gider", "iyi", "artis"), ("Riske girer", "risk", "dusus")) if o[a]]


def takvim_html(l: list[dict], url: str) -> str:
    """Şirketin kendi cümlesi, altında KAP tarihi; dokununca bildirim açılır."""
    def gun(t: str) -> str:
        return f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    return "".join(f"<div class='haber'><a href='{escape(url.format(no=x['no']))}' target='_blank'>“{escape(x['cumle'])}”"
                   f"<small>Şirketin KAP açıklaması, {gun(x['tarih'])} ›</small></a></div>" for x in l)


def borc_yuku(a: dict | None) -> list[dict]:
    """Bilanço analistinin borç yükü satırı (borç/FAVÖK), borç bölümünün ilk satırı olarak."""
    return [{"ad": x["ad"], "metin": x["metin"], "iyi": {"iyi": True, "zayif": False}.get(x["durum"])}
            for x in (a or {}).get("satirlar") or [] if x["ad"] == "Borç yükü"]


def bilanco_notu(dosya: dict) -> str:
    a = dosya["analiz"]
    return " ".join([a["tablo_notu"] + ".", *a["notlar"],
                     f"KAP raporu {a['tarih']:%d.%m.%Y}, son bakış {dosya['zaman']:%d.%m.%Y %H:%M}."])
