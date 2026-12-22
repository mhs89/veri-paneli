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

_ISIN = re.compile(r"TR[AE][A-Z0-9]{9}")          # pay senedi ISIN'leri (tahvil TRT, kira sertifikası TRD)
_ORAN = re.compile(r"(\d{1,2}[.,]\d{1,4})\s*$")
_AY = re.compile(r"(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)-(\d{4})")


def pdf_hisseleri(metin: str, bilinen: set[str]) -> tuple[str | None, list[dict]]:
    """(ay 'YYYY-MM', [{kod, oran}]) PDF metninden.

    Kurucuya göre biçim değişiyor; ortak nokta: her pay satırında ISIN var ve satırın oranı (fon portföy değerine
    göre %) ISIN'den hemen önce yazılı. Hisse kodu ISIN'den önceki parçada (ya da hemen ardından yapışık) geçen,
    `bilinen` BIST kodlarından biri. Aynı kod birden çok satırda geçerse oranlar toplanır."""
    satir = re.findall(r"^([A-Z][A-Z0-9]{2,5})\.E\s.*\s(\d{1,3},\d{2})%\s*$", metin, re.M)   # "KOD.E ... Grup% Toplam%"
    satir = [(k, o) for k, o in satir if k in bilinen]
    m = _AY.search(metin)
    ay = f"{m.group(2)}-{AYLAR[m.group(1)]:02d}" if m else None
    duz = re.sub(r"\s+", " ", metin)
    hisseler: dict[str, float] = {}
    for k, o in satir:
        hisseler[k] = hisseler.get(k, 0.0) + float(o.replace(",", ".")) / 100
    if satir:
        return ay, sorted(({"kod": k, "oran": round(v, 4)} for k, v in hisseler.items()), key=lambda x: -x["oran"])
    onceki = 0
    for mi in _ISIN.finditer(duz):
        once = duz[onceki:mi.start()]
        sonra = duz[mi.end():mi.end() + 8]
        onceki = mi.end()
        mo = _ORAN.search(once)
        if not mo:
            continue
        kod = None
        yapisik = re.match(r"([A-Z0-9]{3,6})", sonra)
        if yapisik and yapisik.group(1) in bilinen:
            kod = yapisik.group(1)
        else:
            for tok in reversed(re.findall(r"\b([A-Z][A-Z0-9]{2,5})\b", once)):
                if tok in bilinen:
                    kod = tok
                    break
        if not kod:
            continue
        hisseler[kod] = hisseler.get(kod, 0.0) + float(mo.group(1).replace(",", ".")) / 100
    liste = sorted(({"kod": k, "oran": round(v, 4)} for k, v in hisseler.items()), key=lambda x: -x["oran"])
    return ay, liste


def yonetim_ucreti(metin: str, yil: int | None, ay: int | None) -> float | None:
    """Raporun "Fon Yönetim Ücreti <tutar> <oran> %" satırından yaklaşık yıllık ücret (%): aylık oran × yıl/ay günü.
    TEFAS borsa yatırım fonlarının ücretini vermiyor; bu gerçekleşen kesintidir."""
    from calendar import monthrange
    m = re.search(r"Yönetim\s+Ücreti\s+([\d.]+,\d{2})\s+(\d+,\d+)\s*%", metin) \
        or re.search(r"\bd\)\s*Yönetim\s+Ücreti\s+([\d.]+,\d{2})\s+(0,\d{3,})", metin)      # Ziraat biçimi
    if not m or not yil or not ay:
        return None
    u = float(m.group(2).replace(",", ".")) * 365 / monthrange(int(yil), int(ay))[1]
    return round(u, 2) if 0 < u < 6 else None


def gecerli_mi(hisseler: list[dict], en_az: float = 0.5) -> bool:
    """Hisse fonunda okunan oranların toplamı makul mü (biçim tam okunamadıysa düşük ya da %100'ün çok üstü)."""
    toplam = sum(h["oran"] for h in hisseler)
    return en_az <= toplam <= 1.05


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


def fon_icerigi(kodlar: list[str], bilinen: set[str], liste: dict | None = None) -> dict:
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
            if not gecerli_mi(hisseler):
                out[kod] = {"ay": ay, "yayin": r["yayin"], "bildirim": r["no"],
                            "hata": "raporun biçimi okunamadı", "okunan": len(hisseler)}
                continue
            out[kod] = {"ay": ay, "yayin": r["yayin"], "bildirim": r["no"], "hisseler": hisseler}
        except Exception as e:
            out[kod] = {"hata": "rapor okunamadı"}
            print(f"[uyari] içerik {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def bist_kodlari() -> set[str]:
    import borsapy as bp
    return {c["symbol"] for c in bp.Index("XUTUM").components}


if __name__ == "__main__":
    kodlar = sys.argv[1:] or ["AKU", "MMH", "ZPX30", "Z30EA"]
    for k, v in fon_icerigi(kodlar, bist_kodlari()).items():
        h = v.get("hisseler") or []
        print(k, v.get("ay"), v.get("yayin"), v.get("hata", ""), len(h), "hisse, toplam",
              round(sum(x["oran"] for x in h), 3), "ilk 5:", [(x["kod"], x["oran"]) for x in h[:5]])
