"""Finansal borcun dövizli kısmı: KAP raporunun ekindeki PDF dipnotundan, "Döviz pozisyonu tablosu" (28.12.2026).

Yalnız bilgi (hisse sayfası, borç bölümü). PDF'ten okunan rakama güvenilmez, tablonun kendi toplamı sınar: ticari borç +
finansal yükümlülük + diğer = kısa (ve uzun) vadeli toplam, ikisi = toplam yükümlülük. Biri tutmazsa, TL sütununun yeri
belli değilse, dövizli borç bilançodaki finansal borcu aşıyorsa ya da tablo bugünkü döneme ait değilse None döner.
Raporunu dolarla tutan şirkette (THYAO, EREGL) tablo TL'yi yabancı para sayar; onlar da okunmamış sayılır.
"""
from __future__ import annotations

import io
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "doviz_borcu.json"           # gizli depo; borc_yatirim.yml her akşam yalnız yeni raporları okur
ILK = KOK / "config" / "doviz_borcu_ilk.json"       # 28.12.2026: 584 raporun hepsi
_TEMIZ = str.maketrans({"İ": "i", "I": "ı"})
_SAYI = re.compile(r"\(?-?\d{1,3}(?:[.,]\d{3})+\)?|\(?-?\d+\)?(?![\w/])|(?<=\s)[-–−]{1,2}(?=\s|$)")
_AYLAR = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık")
_DOVIZ = r"abd dolar|amerikan dolar|\babd\b|usd|avro|euro|\beur\b"
KUR_PAYI = 0.03        # banka ve TCMB kuru farkı
PAY = 0.005             # toplam denetiminde yuvarlama payı
_BIRIM = 1.5            # tutar farkı bu kadar birimi aşmasın (yuvarlama)


def _duz(m: str) -> str:
    return m.translate(_TEMIZ).lower()


def _ilk_sayi(satir: str, ad_sonu: int) -> tuple[float | None, list[float]]:
    """Satır adından sonraki sayılar; '-' sıfırdır. (ilk, hepsi)."""
    ham = re.sub(r"\((?:\*+|\d{1,2}(?:\s*\+\s*\d{1,2})+|[ivx]+)\)", " ", satir[ad_sonu:])
    out = []
    for x in _SAYI.findall(" " + ham + " "):
        if not re.search(r"\d", x):
            out.append(0.0)
            continue
        eksi = x.startswith(("(", "-"))
        out.append((-1 if eksi else 1) * float(re.sub(r"[^\d]", "", x)))
    return (out[0] if out else None), out


_SATIR = {   # ad -> desen (satır başında; numara varsa atlanır)
    "ticari": r"ticari borçlar[^\d\-–−(]*(?:\([^\d)]*\))?", "finansal": r"finansal (?:yükümlü(?:lü)?kler|borçlar)",
    "diger_a": r"parasal olan diğer yükümlü(?:lü)?kler", "diger_b": r"parasal olmayan diğer yükümlü(?:lü)?kler", "diger": r"diğer(?: yükümlülükler| borçlar)?(?=[\s\d(\-–−*]|$)",
    "kisa": r"(?:toplam )?kısa vadeli yükümlü(?:lü)?kler", "uzun": r"(?:toplam )?uzun vadeli yükümlü(?:lü)?kler",
    "toplam": r"toplam yükümlü(?:lü)?kler",
}
_SATIR = {a: re.compile(r"^\s*(?:\d{1,2}\s*\.?\s*[ab]?\s*[.)\-]?\s*)?" + d) for a, d in _SATIR.items()}


def _tablo(metin: str) -> dict | None:
    """Metindeki ilk tam tablonun yükümlülük yarısı: {kisa: {...}, uzun: {...}, toplam, bas (konum)}."""
    t, bolum, bas, konum = {"kisa": {}, "uzun": {}}, "kisa", None, 0
    for satir in metin.split("\n"):
        for ad, d in _SATIR.items():
            m = d.match(satir)
            if not m:
                continue
            v, hepsi = _ilk_sayi(satir, m.end())
            if ad in ("ticari", "finansal", "diger", "diger_a", "diger_b"):
                if ad == "ticari" and bolum == "kisa":      # tablonun yükümlülük yarısı burada başlar
                    t, bas = {"kisa": {}, "uzun": {}}, konum
                if bas is not None and bolum in ("kisa", "uzun"):
                    t[bolum].setdefault(ad, abs(v or 0.0))      # boş hücre sıfır; toplam denetimi yanlışı yakalar
                    if ad == "finansal":
                        t[bolum].setdefault("sutunlar", hepsi)
            elif ad == "kisa" and bas is not None and v is not None and bolum == "kisa":
                t["kisa"]["toplam"], bolum = abs(v), "uzun"
            elif ad == "uzun" and bolum == "uzun" and "finansal" in t["uzun"]:
                t["uzun"]["toplam"], bolum = abs(v or 0.0), "son"
            elif ad == "toplam" and bolum in ("uzun", "son") and v is not None:
                t["toplam"], t["bas"] = abs(v), bas
                return t
            break
        konum += len(satir) + 1
    if bolum == "son" and bas is not None:      # genel toplam satırı sayfa sonunda ayrı düşmüş (ASELS)
        return t | {"toplam": t["kisa"]["toplam"] + t["uzun"]["toplam"], "bas": bas}
    return None


def _tutar_mi(b: dict) -> bool:
    if "toplam" not in b or "finansal" not in b:
        return False
    s = sum(b.get(x) or 0.0 for x in ("ticari", "finansal", "diger", "diger_a", "diger_b"))
    return abs(s - b["toplam"]) <= max(_BIRIM * 2, PAY * abs(b["toplam"]))


def kur_tutar_mi(x: list[float], kur: tuple[float, float] | None) -> bool:
    """TL karşılığı = dolar x kur + avro x kur (kur, sütun sırasıyla; bin/tam birim farkı serbest)? Önceki dönemin tablosu burada elenir
    (ISSEN, 28.12.2026). Başka para birimi de varsa ya da kur bilinmiyorsa sınanamaz: True."""
    x = [abs(v) for v in x]
    if not kur or len(x) < 3 or not x[0] or abs(sum(x[1:]) / x[0] - 1) < 0.01:      # sütunlar zaten TL karşılığı
        return True
    if len(x) >= 5 and abs((x[2] + x[4]) / x[0] - 1) < 0.01:        # her dövizin yanında kendi TL karşılığı (ASELS)
        return True
    for f in (1.0, 1e-3, 1e3):
        t = f * (x[1] * kur[0] + x[2] * kur[1])
        if abs(t / x[0] - 1) < KUR_PAYI or (any(x[3:]) and 0.0 <= t < x[0]):
            return True
    return False


def oku(sayfalar: list[str], bitis: str, birim: float, finansal_borc: float, kur: tuple[float, float] | None = None) -> tuple[float | None, str]:
    """(dövizli finansal borç TL, neden). sayfalar: PDF sayfa metinleri; bitis: '2026-09-30'; birim: rapordaki 1'in TL karşılığı;
    kur: o günün (dolar, avro) kuru. İlk tablo bu dönemindir; o reddedilirse sonrakine geçilmez (önceki dönem çıkar)."""
    y, a, g = bitis.split("-")
    bugunku = (f"{int(g)} {_AYLAR[int(a) - 1]} {y}", f"{g}.{a}.{y}", f"{g}/{a}/{y}", f"{int(g)} {_AYLAR[int(a) - 1]} ve")
    for s in sayfalar:
        d = _duz(s)
        t = _tablo(d)
        if t is None:
            continue
        ust = d[max(0, t["bas"] - 3500): t["bas"]]
        varlik = [m.start() for m in re.finditer(r"\n\s*(?:\d{1,2}\s*[.)]?\s*)?(?:ticari alacak|parasal finansal varlık)", ust)]
        bas = max((x for x in varlik if re.search(_DOVIZ, ust[max(0, x - 420): x])), default=None)
        baslik = ust[max(0, bas - 420): bas] if bas is not None else ""
        para = [m.start() for m in re.finditer(_DOVIZ, baslik)]
        if not re.search(r"abd|usd|amerikan", baslik):
            return None, "dolar sütunu yok (raporu dolarla tutuyor olabilir)"
        ilk = para[-1]
        for x in reversed(para[:-1]):        # başlıktaki para birimi öbeği: üstteki düz yazıda geçen avro/dolar değil
            if ilk - x > 70:
                break
            ilk = x
        once_ = baslik[max(0, ilk - 170): ilk]
        kesin = re.search(r"karşılı|toplam\s*tl|tl\s*toplam|fonksiyonel|tl\s*tutar", once_) and "avro \nkarşılı" not in once_
        if not kesin and not re.search(r"\btl\b|türk lirası|toplam", once_):
            return None, "TL sütununun yeri belli değil"
        # başlıkta yalnız önceki dönem yazıyorsa bu, geçen dönemin tablosudur
        yer = list(re.finditer(r"\d{1,2} (?:%s)(?: \d{4}| ve)|\d{2}[./]\d{2}[./]\d{4}" % "|".join(_AYLAR), baslik))
        tarih = [m.group() for m in yer if yer[-1].start() - m.start() <= 45]       # tabloya en yakın tarih(ler); sayfa üstbilgisi değil
        if tarih and not any(b in o for o in tarih for b in bugunku):
            continue        # yalnız önceki dönemin tablosu: asıl tablo başka sayfada olabilir
        iki = len(set(tarih)) > 1       # iki dönem yan yana: sütunların ilk yarısı bu dönem
        if not _tutar_mi(t["kisa"]) or not _tutar_mi(t["uzun"]) or abs(t["kisa"]["toplam"] + t["uzun"]["toplam"] - t["toplam"]) > max(
                _BIRIM * 2, PAY * abs(t["toplam"])):
            return None, "tablonun toplamı tutmuyor"
        sutun = [x[: len(x) // 2] if iki and len(x) % 2 == 0 else x for x in (t[b].get("sutunlar") or [] for b in ("kisa", "uzun"))]
        if not kesin and any(len(x) > 1 and max(map(abs, x[1:])) > abs(x[0]) for x in sutun):
            return None, "ilk sütun TL karşılığı değil"
        dolar, avro = (re.search(d_, baslik[ilk:]) for d_ in (r"abd|usd|amerikan", r"avro|euro|\beur\b"))
        sirali = kur and (kur if not avro or dolar and dolar.start() < avro.start() else kur[::-1])
        if not all(kur_tutar_mi(x, sirali) for x in sutun):
            return None, "kurla tutmuyor"
        v = ((t["kisa"].get("finansal") or 0.0) + (t["uzun"].get("finansal") or 0.0)) * birim
        if v < 0 or v > 1.02 * finansal_borc:
            return None, "bilançodaki borçtan büyük"
        return min(v, finansal_borc), ""
    return None, "tablo yok"


# ---------------------------------------------------------------- PDF ve kayıt

_EK = re.compile(r'href="(https://www\.kap\.org\.tr/tr/api/file/download/[0-9a-f]+)">([^<]*)<')
_YABANCI = re.compile(r"(?i)\b(ing|eng|english|cmb|report)\b")


def pdf_ekleri(sayfa: str) -> list[str]:
    s = sayfa.replace("\\/", "/").replace('\\"', '"').replace("\\u003e", ">").replace("\\u003c", "<")
    ekler = dict.fromkeys(_EK.findall(s))       # adı İngilizce görünen en sona: Türkçe raporun adında da "report" geçebiliyor (TCELL)
    return [u for u, _ in sorted(ekler, key=lambda e: bool(_YABANCI.search(e[1])))]


def doviz_sayfalari(pdf: bytes) -> list[str]:
    """Döviz tablosu olabilecek sayfaların metni. KAP dosyanın başına kısa bir ek koyuyor, PDF imzasından okunur."""
    from pypdf import PdfReader
    bas = pdf.find(b"%PDF", 0, 4096)
    if bas < 0:
        raise ValueError("PDF değil")
    out = []
    for p in PdfReader(io.BytesIO(pdf[bas:])).pages:
        m = p.extract_text() or ""
        d = re.sub(r"\s+", " ", _duz(m))
        if "finansal yükümlülük" in d and ("döviz pozisyon" in d or "yabancı para pozisyon" in d) or "parasal olan diğer yükümlülük" in d:
            out.append(m)
    return out


def kayit_oku() -> dict:
    """{tarih, hisse: {kod: {no, tl, neden}}}; canlı kayıt yoksa depodaki ilk tarama."""
    for y in (DOSYA, ILK):
        try:
            d = json.loads(y.read_text(encoding="utf-8"))
            if isinstance(d.get("hisse"), dict):
                return d
        except (OSError, ValueError, AttributeError):
            continue
    return {}


def hisse(d: dict, kod: str, no) -> float | None:
    """Ekrandaki raporun (aynı bildirim no) dövizli finansal borcu, TL; başka döneme ait kayıt kullanılmaz."""
    x = d.get("hisse", {}).get(kod) or {}
    return x.get("tl") if str(x.get("no")) == str(no) else None


def main(sure_sn: float = 1500, en_cok: int = 90) -> int:
    """Son finansal raporu değişen sanayi şirketlerinin PDF'ini okur. Kalan bir sonraki koşuya kalır (KAP bir adresi sınırlıyor)."""
    import httpx
    import pandas as pd

    from src import kap_anlasma as ka, kap_bilanco as kb, kap_denetimi as kd

    d, bitis, kurlar = kayit_oku(), time.monotonic() + sure_sn, {}
    h = d.setdefault("hisse", {})
    isler = [(k, r) for k, r in sorted(kd.depo_oku().get("rapor", {}).items())
             if (r.get("son") or {}).get("bicim") == kb.GENEL and str((h.get(k) or {}).get("no")) != str(r["no"])]

    def al(u):
        y = httpx.get(u, headers=ka.BASLIK, timeout=90, follow_redirects=True)
        y.raise_for_status()
        return y

    def kur(gun: str) -> tuple[float, float]:
        if gun not in kurlar:
            t = pd.Timestamp(gun)
            k = ka.kurlar(t - pd.Timedelta(days=12), ("USD", "EUR"))
            usd, eur = (ka._son_deger(k.get(p), t)[0] for p in ("USD", "EUR"))
            if not usd or not eur:
                raise RuntimeError("kur alınamadı")      # sınanamayan rakam yazılmaz, hisse sonraki koşuya kalır
            kurlar[gun] = usd, eur
        return kurlar[gun]
    okunan = hata = 0
    for kod, r in isler[:en_cok]:
        if time.monotonic() > bitis or hata >= 5:
            break
        try:
            b = r["son"]["bil"] or {}
            borc = sum(b.get(x) or 0.0 for x in ("borc_kv", "borc_uv_kv", "borc_uv"))
            if borc <= 0:
                h[kod] = {"no": r["no"], "tl": None, "neden": "borcu yok"}
                continue
            sayfa = kd.dene(lambda: al(kb.URL.format(no=r["no"])).text)
            carpan = kb.ayristir(sayfa)["carpan"] or 1.0
            tl, neden = None, "ek PDF yok"
            for u in pdf_ekleri(sayfa)[:3]:
                tl, neden = oku(doviz_sayfalari(kd.dene(lambda: al(u)).content), r["son"]["bitis"], carpan, borc, kur(r["son"]["bitis"]))
                if tl is not None:
                    break
            h[kod] = {"no": r["no"], "tl": tl, "neden": neden}
            okunan, hata = okunan + 1, 0
        except Exception as e:
            hata += 1
            print(f"[uyari] {kod} dipnot: {type(e).__name__}: {e}", file=sys.stderr)
    d["tarih"] = date.today().isoformat()
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"[doviz] bekleyen {len(isler)}, okunan {okunan}, döviz payı bilinen {sum(x['tl'] is not None for x in h.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
