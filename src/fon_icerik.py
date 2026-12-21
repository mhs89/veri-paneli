"""Fonların açıklanan hisse içeriği: KAP aylık "Portföy Dağılım Raporu" (herkese açık, ücretsiz).

Yol: KAP fon listesi (`/tr/YatirimFonlari/YF` ve BYF listesi) -> fon kodunun sayfa adı (permaLink) ->
`/tr/fon-bildirimleri/<permaLink>` -> en yeni "Portföy Dağılım Raporu" bildirimi -> bildirim sayfasındaki PDF eki
-> "III-FON PORTFÖY DEĞERİ TABLOSU"nun HİSSE SENETLERİ bölümü (standart SPK/Takasbank biçimi).
Her hisse: kod, fon portföy değerine oranı (%), satırın son yüzdesi (ISIN'den hemen önce).

Rapor ayda bir, ay bittikten sonraki ilk günlerde yayımlanır; liste o ayın son günüdür. Yalnız bilgi:
puan, takip listesi, sepet değişmez. Hesap Actions'ta (`fonlar.yml`), çıktı raporlar/fonlar.json içinde.
"""
from __future__ import annotations

import io
import re
import sys

K = "https://www.kap.org.tr"
B = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
LISTE = ["/tr/YatirimFonlari/YF", "/tr/YatirimFonlari/BYF"]
AYLAR = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6, "Temmuz": 7, "Ağustos": 8,
         "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}

_SATIR_SONU = re.compile(r"([\d.]+,\d+)\s*(TR[A-Z0-9]{10})\s*$")
_KOD = re.compile(r"^([A-Z][A-Z0-9]{2,5})\s")
_AY = re.compile(r"^(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)-(\d{4})\s*$")


def _sayi(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def pdf_hisseleri(metin: str, bilinen: set[str] | None = None) -> tuple[str | None, list[dict]]:
    """(ay 'YYYY-MM', [{kod, oran}]) PDF metninden. Yalnız HİSSE SENETLERİ bölümü; `bilinen` verilirse
    yalnız o kodlar (BIST hisseleri) alınır; pay senedi ISIN'i (TRA/TRE) olmayan satır alınmaz. Oran: fon portföy değerine göre, 0..1."""
    ay = None
    hisseler: dict[str, float] = {}
    bolum = False
    kod = None
    for satir in (x.strip() for x in metin.splitlines()):
        if not satir:
            continue
        m = _AY.match(satir)
        if m and ay is None:
            ay = f"{m.group(2)}-{AYLAR[m.group(1)]:02d}"
        u = satir.upper()
        if u.startswith("HİSSE SENETLERİ"):
            bolum = True
            continue
        if not bolum:
            continue
        mk = _KOD.match(satir)
        if mk and (bilinen is None or mk.group(1) in bilinen):
            kod = mk.group(1)
        ms = _SATIR_SONU.search(satir)
        if ms and kod:
            if ms.group(2).startswith(("TRA", "TRE")):     # pay senedi ISIN'leri
                hisseler[kod] = hisseler.get(kod, 0.0) + _sayi(ms.group(1)) / 100
            kod = None
    liste = sorted(({"kod": k, "oran": round(v, 4)} for k, v in hisseler.items()), key=lambda x: -x["oran"])
    return ay, liste


def _get(adres: str, timeout: int = 60):
    import httpx
    r = httpx.get(adres if adres.startswith("http") else K + adres, headers=B, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    return r


def sayfa_adlari() -> dict[str, str]:
    """Fon kodu -> KAP sayfa adı (permaLink)."""
    out: dict[str, str] = {}
    for adres in LISTE:
        try:
            s = _get(adres, 90).text.replace('\\"', '"')
        except Exception as e:
            print(f"[uyari] KAP fon listesi {adres}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        for m in re.finditer(r'"permaLink":"([^"]+)","title":"[^"]*","fundCode":"([A-Z0-9]+)"', s):
            out.setdefault(m.group(2), m.group(1))
    return out


def son_rapor(sayfa_adi: str) -> tuple[str, str] | None:
    """(bildirim no, yayın tarihi) en yeni Portföy Dağılım Raporu."""
    t = _get(f"/tr/fon-bildirimleri/{sayfa_adi}").text.replace('\\"', '"')
    adaylar = []
    for m in re.finditer(r'"publishDate":"([^"]+)".{0,600}?"disclosureIndex":(\d+).{0,800}?"title":"([^"]+)"', t):
        if "Portföy Dağılım" in m.group(3):
            adaylar.append((int(m.group(2)), m.group(1)))
    if not adaylar:
        for m in re.finditer(r'"disclosureIndex":(\d+).{0,1500}?Portföy Dağılım', t):
            adaylar.append((int(m.group(1)), ""))
    if not adaylar:
        i = t.find("Portföy Dağılım")
        print(f"[tani] {sayfa_adi[:12]} uzunluk {len(t)} konum {i}: {t[max(0, i - 700):i + 200]!r}"
              if i >= 0 else f"[tani] {sayfa_adi[:12]} uzunluk {len(t)}, başlık yok; disclosureIndex sayısı "
              f"{t.count('disclosureIndex')}, örnek {t[t.find('disclosure'):t.find('disclosure') + 400]!r}",
              file=sys.stderr)
        return None
    no, tarih = max(adaylar)
    return str(no), tarih


def rapor_metni(no: str) -> str:
    from pypdf import PdfReader
    sayfa = _get(f"/tr/Bildirim/{no}").text
    ekler = re.findall(r'download\\?/([0-9a-fA-F]{20,})', sayfa)
    for ek in dict.fromkeys(ekler):
        c = _get(f"/tr/api/file/download/{ek}", 90).content
        if b"%PDF" in c[:4096]:
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(c[c.find(b"%PDF"):])).pages)
    raise RuntimeError("PDF eki yok")


def fon_icerigi(kodlar: list[str], bilinen: set[str] | None = None, adlar: dict[str, str] | None = None) -> dict:
    """Kod -> {ay, yayin, bildirim, hisseler:[{kod, oran}]} ya da {hata}."""
    adlar = adlar if adlar is not None else sayfa_adlari()
    out = {}
    for kod in kodlar:
        try:
            ad = adlar.get(kod)
            if not ad:
                out[kod] = {"hata": "KAP fon listesinde yok"}
                continue
            r = son_rapor(ad)
            if not r:
                out[kod] = {"hata": "portföy dağılım raporu bulunamadı"}
                continue
            ay, liste = pdf_hisseleri(rapor_metni(r[0]), bilinen)
            out[kod] = {"ay": ay, "yayin": r[1], "bildirim": r[0], "hisseler": liste}
        except Exception as e:
            out[kod] = {"hata": f"{type(e).__name__}"}
            print(f"[uyari] içerik {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


if __name__ == "__main__":
    kodlar = sys.argv[1:] or ["AKU", "MMH", "ZPX30", "Z30EA"]
    for k, v in fon_icerigi(kodlar).items():
        h = v.get("hisseler") or []
        print(k, v.get("ay"), v.get("yayin"), v.get("hata", ""), len(h), "hisse, toplam",
              round(sum(x["oran"] for x in h), 3), "ilk 5:", [(x["kod"], x["oran"]) for x in h[:5]])
