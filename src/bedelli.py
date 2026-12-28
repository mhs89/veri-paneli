"""KAP sermaye artırımı formları: bedelli (rüçhan hakkı kullandırılan), tahsisli ve bedelsiz ayrı ayrı (28.12.2026).

Kaynak "Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim". Aynı artırımın bütün bildirimleri aynı yönetim kurulu karar
tarihini taşır: süreç (hisse, karar tarihi) ile kurulur. Ortaktan istenen para = rüçhan hakkı tutarı × kullandırma fiyatı.
Yalnız bilgi: puana, listelere, sepete girmez. Formda yazmayan alan boş kalır, tahmin edilmez.
"""
from __future__ import annotations

import re
from datetime import date

KONU = "Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim"
_S = r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:,\d+)?"
_GUN = r"\d{2}\.\d{2}\.\d{4}"
BEDELLI, TAHSISLI = "Bedelli Sermaye Artırımı (Rüçhan hakkı kullandırılarak)", "Bedelli Sermaye Artırımı (Tahsisli)"
_BOLUM = re.compile(r"Bedelli Sermaye Artırımı \([^)]*\)|Bedelsiz Sermaye Artırımı Pay Grup|Sermaye Azaltımı(?: \([^)]*\))? Pay Grup|"
                    r"Bildirilmesi Gereken Diğer Hususlar|Ek Açıklamalar")
_TARIHLER = {"karar": "Yönetim Kurulu Karar Tarihi", "baslangic": "Rüçhan Hakkı Kullanımı Başlangıç Tarihi",
             "bitis": "Rüçhan Hakkı Kullanımı Bitiş Tarihi", "odeme": "Ödeme Tarihi", "tescil": "Tescil Tarihi"}


def sayi(m: str) -> float:
    return float(m.replace(".", "").replace(",", "."))


def gun(m: str) -> str:
    g, a, y = m.split(".")
    return f"{y}-{a}-{g}"


def form_metni(sayfa: str) -> str:
    """KAP bildirim sayfasından formun etiketsiz metni; bulunamazsa boş."""
    from src.kap_anlasma import _temizle

    d = _temizle(sayfa)
    i = d.find("Yapılan Açıklama Güncelleme mi")
    if i < 0:
        return ""
    son = d.find('"sendData"', i)
    return d[max(0, i - 200): son if 0 < son - i < 20000 else i + 9000]


def _bolum(metin: str, bas: str) -> str:
    i = metin.find(bas)
    if i < 0:
        return ""
    s = _BOLUM.search(metin, i + len(bas))
    return metin[i + len(bas): s.start() if s else len(metin)]


def form_oku(metin: str) -> dict | None:
    """{karar, mevcut, hedef, bedelli: {tutar, oran, fiyat, para, fiyatlar}, tahsisli: {tutar}, baslangic, bitis, spk, aciklama}."""
    if "Yönetim Kurulu Karar Tarihi" not in (metin or ""):
        return None
    ust, _, aciklama = metin.partition("Ek Açıklamalar")
    o = {k: gun(m.group(1)) if (m := re.search(re.escape(ad) + rf"\s+({_GUN})", ust)) else None for k, ad in _TARIHLER.items()}
    for k, ad in (("mevcut", "Mevcut Sermaye (TL)"), ("hedef", "Ulaşılacak Sermaye (TL)")):
        m = re.search(re.escape(ad) + rf"\s+({_S})(?=\s|$)", ust)
        o[k] = sayi(m.group(1)) if m else None
    o["para"] = m.group(1) if (m := re.search(r"Para Birimi\s+([A-Z]{2,3})\b", ust)) else None
    m = re.search(r"SPK Başvuru Tarihi\s+(" + _GUN + ")", ust.replace("Tadiline İlişkin SPK Başvuru Tarihi", ""))
    o["spk_basvuru"] = gun(m.group(1)) if m else None
    b = _bolum(ust, BEDELLI)
    o["bedelli"] = None
    if b:
        grup, _, top = b.partition("TOPLAM")
        t = re.match(rf"\s*({_S})\s+({_S})\s+({_S})", top)
        fiyat = {round(sayi(x), 4) for x in re.findall(rf"(?:{_S})\s+(?:{_S}),?\d*\s+\d[\d.]*,\d{{5}}\s+(\d+(?:\.\d{{3}})*(?:,\d+)?)(?=\s)", grup)}
        o["bedelli"] = {"tutar": sayi(t.group(2)) if t else None, "oran": sayi(t.group(3)) if t else None, "fiyat": sorted(fiyat)}
    a = _bolum(ust, TAHSISLI)
    t = re.search(rf"TOPLAM\s+({_S})\s+({_S})", a)
    o["tahsisli"] = {"tutar": sayi(t.group(2)) if t else None} if a else None
    o["aciklama"] = re.split(r"Eklenen Dökümanlar|We hereby|In case of|\d+:\[", aciklama)[0].strip()[:1500]
    return o
