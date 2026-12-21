"""Fonların açıklanan hisse içeriği: KAP aylık "Portföy Dağılım Raporu" (herkese açık, ücretsiz).

Yol: KAP fon bildirimi sorgusu (`/tr/api/disclosure/funds/byCriteria`, KAP'ın kendi bildirim sorgu sayfasının
kullandığı adres; tarih aralığı verilir, bütün fonların bildirimleri döner) -> fon kodunun en yeni "Portföy Dağılım
Raporu" -> bildirim sayfasındaki PDF eki -> "III-FON PORTFÖY DEĞERİ TABLOSU"nun HİSSE SENETLERİ bölümü
(standart SPK/Takasbank biçimi).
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


def rapor_listesi(gun: int = 45, pencere: int = 2, bugun=None) -> dict[str, dict]:
    """Fon kodu -> en yeni Portföy Dağılım Raporu {no, yayin, yil, ay} son `gun` gün içinde."""
    import time
    from datetime import date, timedelta

    import httpx
    bugun = bugun or date.today()
    out: dict[str, dict] = {}
    h = {**B, "Content-Type": "application/json", "Accept": "application/json", "Origin": K,
         "Referer": K + "/tr/bildirim-sorgu"}
    a = bugun - timedelta(days=gun)
    with httpx.Client(headers=h, timeout=60) as c:
        while a <= bugun:
            b = min(a + timedelta(days=pencere - 1), bugun)
            for deneme in range(3):
                try:
                    r = c.post(K + "/tr/api/disclosure/funds/byCriteria",
                               json={"fromDate": a.isoformat(), "toDate": b.isoformat(), "fundOidList": []})
                    if r.status_code == 200:
                        for x in r.json() or []:
                            if "Portföy Dağılım" not in (x.get("subject") or "") or not x.get("fundCode"):
                                continue
                            yeni = {"no": str(x["disclosureIndex"]), "yayin": x.get("publishDate"),
                                    "yil": x.get("year"), "ay": x.get("period")}
                            for kod in str(x["fundCode"]).replace(" ", "").split(","):
                                eski = out.get(kod)
                                if eski is None or int(yeni["no"]) > int(eski["no"]):
                                    out[kod] = yeni
                        break
                except Exception as e:
                    if deneme == 2:
                        print(f"[uyari] KAP sorgu {a}: {type(e).__name__}: {e}", file=sys.stderr)
                time.sleep(3 * (deneme + 1))
            a = b + timedelta(days=1)
    return out


def rapor_metni(no: str) -> str:
    from pypdf import PdfReader
    sayfa = _get(f"/tr/Bildirim/{no}").text
    ekler = re.findall(r'download\\?/([0-9a-fA-F]{20,})', sayfa)
    for ek in dict.fromkeys(ekler):
        c = _get(f"/tr/api/file/download/{ek}", 90).content
        if b"%PDF" in c[:4096]:
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(c[c.find(b"%PDF"):])).pages)
    raise RuntimeError("PDF eki yok")


def fon_icerigi(kodlar: list[str], bilinen: set[str] | None = None, liste: dict | None = None) -> dict:
    """Kod -> {ay, yayin, bildirim, hisseler:[{kod, oran}]} ya da {hata}."""
    liste = liste if liste is not None else rapor_listesi()
    out = {}
    for kod in kodlar:
        r = liste.get(kod)
        if not r:
            out[kod] = {"hata": "son 45 günde portföy dağılım raporu bulunamadı"}
            continue
        try:
            ay, hisseler = pdf_hisseleri(rapor_metni(r["no"]), bilinen)
            if r.get("yil") and r.get("ay"):
                ay = f"{r['yil']}-{int(r['ay']):02d}"
            out[kod] = {"ay": ay, "yayin": r["yayin"], "bildirim": r["no"], "hisseler": hisseler}
        except Exception as e:
            out[kod] = {"hata": "rapor okunamadı"}
            print(f"[uyari] içerik {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


if __name__ == "__main__" and "--ornek" in sys.argv:    # tanı: biçim örneği
    lst = rapor_listesi()
    for kod in [a for a in sys.argv[1:] if a != "--ornek"]:
        m = rapor_metni(lst[kod]["no"]).splitlines()
        i = next((n for n, x in enumerate(m) if re.search(r"TR[AE][A-Z0-9]{9}", x)), 0)
        print(f"== {kod} satır {len(m)} ilk ISIN {i}")
        for x in m[max(0, i - 14): i + 16]:
            print("   |", x[:170])
    sys.exit(0)

if __name__ == "__main__":
    kodlar = sys.argv[1:] or ["AKU", "MMH", "ZPX30", "Z30EA"]
    for k, v in fon_icerigi(kodlar).items():
        h = v.get("hisseler") or []
        print(k, v.get("ay"), v.get("yayin"), v.get("hata", ""), len(h), "hisse, toplam",
              round(sum(x["oran"] for x in h), 3), "ilk 5:", [(x["kod"], x["oran"]) for x in h[:5]])
