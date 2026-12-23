"""KAP'taki pay geri alım programları tek tabloda (Listeler > Şirketlerin geri alımları). Yalnız bilgi, puana girmez.

Kaynak: "Payların Geri Alınmasına İlişkin Bildirim". Her yeni bildirim programın bütün alımlarını yeniden listelediği için
hisse başına yalnız son bildirim okunur. KAP'ın vermediği alan boş kalır, nedeni yazılır; tahmin edilmez.

    python -m src.geri_alim   -> data/geri_alim.json (geri_alim.yml, hafta içi sabah; ilk koşu son 12 ayı tarar)
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "geri_alim.json"
KONU = "payların geri alınmasına ilişkin bildirim"
GERIYE = 365          # gün: ilk taramada bakılan bildirimler
SESSIZ_GUN = 60       # bitiş tarihi ve süre yazmayan program, son bildiriminden bu kadar sonra listeden düşer
AZAMI_SAYFA = 170     # KAP bir adresten ~200 sayfadan sonra bağlantıyı kesiyor; kalan ertesi güne
SURUM = 3

_AYLAR = {a: i for i, a in enumerate(("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim",
                                      "kasım", "aralık"), 1)}
_GUN = r"\d{2}\.\d{2}\.\d{4}"
_SAYI = r"\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:,\d+)?"


def _sayi(m: str) -> float:
    return float(m.replace(".", "").replace(",", "."))


def _gun(m: str) -> str:
    g, a, y = m.split(".")
    return f"{y}-{a}-{g}"


def _alan(metin: str, ad: str, deger: str) -> str | None:
    m = re.search(ad + r"\s+(" + deger + r")(?=\s|$)", metin)
    return m.group(1) if m else None


def _yazili_gun(metin: str, sonek: str) -> str | None:
    """'31.12.2027 <sonek>' ya da '31 Aralık 2027 <sonek>' -> '2027-12-31'."""
    if m := re.search(rf"({_GUN}) {sonek}", metin):
        return _gun(m[1])
    m = re.search(rf"(\d{{1,2}}) ([A-ZÇĞİÖŞÜa-zçğıöşü]+) (\d{{4}}) {sonek}", metin)
    a = _AYLAR.get(m[2].replace("İ", "i").replace("I", "ı").lower()) if m else None
    return f"{m[3]}-{a:02d}-{int(m[1]):02d}" if a else None


def sure_coz(metin: str | None) -> tuple[str | None, int | None]:
    """'Uygulanacağı Süre' alanı -> (yazılı bitiş günü, ay sayısı): '30.09.2026-30.09.2027' -> gün; 'azami 3 (üç) yıl' -> 36 ay."""
    m = (metin or "").replace("/", ".").replace("İ", "i").replace("I", "ı").lower()
    gunler = re.findall(_GUN, m)
    if len(gunler) >= 2 or re.search(rf"{_GUN} tarihi(?:ne kadar|nde sona er)", m):
        return _gun(gunler[-1]), None
    a = re.search(r"\b(\d{1,2}|bir|iki|üç|altı)\b(?: ?\([^)]*\))? (ay|yıl)\b", m)
    if not a:
        return None, None
    n = {"bir": 1, "iki": 2, "üç": 3, "altı": 6}.get(a[1]) or int(a[1])
    return None, n * (12 if a[2] == "yıl" else 1)


def govde(sayfa: str) -> str:
    """Bildirim sayfasının form kısmı (etiketsiz metin); bulunamazsa boş."""
    from src.kap_anlasma import _temizle

    d = _temizle(sayfa)
    bas = re.search(r"Özet Bilgi .{0,400}?Yapılan Açıklama Güncelleme mi", d)
    if not bas:
        return ""
    d = d[bas.start():]
    son = re.search(r'\s[0-9a-f]{1,3}:\["\$"|\sself\.__next_f|Kamuyu Aydınlatma Platformu\'nda|\s\$RS', d)
    return d[: son.start()] if son else d[:60000]


def coz(metin: str) -> dict:
    """Bildirim metni -> program. Eksik alan None; 'eksik' nedenleri taşır."""
    d: dict = {"karar": None, "sure": None, "limit_nominal": None, "limit_tl": None, "bas": None, "bitis": None, "alim_nominal": 0.0,
               "alim_tl": 0.0, "alim_oran": 0.0, "son_alim": None, "islem": 0, "eksik": {}, "kod": None}
    form, _, ek = metin.partition(" Ek Açıklamalar ")
    k = _alan(form, "Yönetim Kurulu Karar Tarihi", _GUN)
    d["karar"] = _gun(k) if k else None
    s = re.search(r"Geri Alım Programının Uygulanacağı Süre (.{1,120}?) Geri Alı", form)
    d["sure"] = s.group(1).strip() if s else None
    n = _alan(form, r"Geri Alıma Konu (?:Azami )?Pay Miktarı \(Nominal TL\)", _SAYI)
    t = _alan(form, r"(?:Ödenecek Azami Tutar|Geri Alım İçin Ayrılan Fonun Toplam Tutarı) \(TL\)", _SAYI)
    d["limit_nominal"], d["limit_tl"] = _sayi(n) if n else None, _sayi(t) if t else None
    once, _, islem = form.partition("Geri Alım İşlemlerinin Detayları")
    kapanis = "Geri Alım Programı Sonlandı mı? Evet" in form or " Geri Alım İşleminin Tamamlanması " in islem
    # Satış ve kapanış tabloları da tarih + üç sayı taşır, alım sanılmasın
    islem = re.split(r" (?:Program Süresince Elden Çıkarılan|Geri Alım İşleminin (?:Sona Ermesi|Tamamlanması)) ", islem)[0]
    plan = [m for m in re.finditer(rf"({_GUN}) ({_GUN}) ({_SAYI}) ({_SAYI})", once)]
    if plan:
        d["bas"], d["bitis"] = min(_gun(m[1]) for m in plan), max(_gun(m[2]) for m in plan)
        d["limit_nominal"] = d["limit_nominal"] or sum(_sayi(m[3]) for m in plan)
        d["limit_oran"] = sum(_sayi(m[4]) for m in plan)
    # Tarih yalnız açıklamada yazıyor olabilir: "23 Aralık 2026 tarihinden itibaren", "31.12.2027 tarihine kadar"
    d["bas"] = d["bas"] or _yazili_gun(ek, "tarihinden itibaren")
    d["bitis"] = d["bitis"] or _yazili_gun(ek, "tarihine kadar")
    yazili, d["sure_ay"] = sure_coz(d["sure"])
    d["bitis"] = d["bitis"] or yazili
    satir = [m for m in re.finditer(rf"({_GUN}) ({_SAYI}) ({_SAYI}) ({_SAYI})(?: ({_SAYI}))?(?=\s|$)", islem)]
    onceki_sutunu = "Daha Önce Geri Alınan" in islem
    if d["karar"] and not onceki_sutunu:     # EUYO: tablo 2017'den beri bütün eski alımları listeliyor; yalnız bu kararınkiler
        satir = [m for m in satir if _gun(m[1]) >= d["karar"]]
    if satir:
        d["islem"] = len(satir)
        d["alim_nominal"] = sum(_sayi(m[2]) for m in satir)
        d["alim_oran"] = round(sum(_sayi(m[3]) for m in satir), 5)
        d["alim_tl"] = sum(_sayi(m[2]) * _sayi(m[4]) for m in satir)
        d["son_alim"] = max(_gun(m[1]) for m in satir)
        ilk = min(satir, key=lambda m: _gun(m[1]))
        onceki = _sayi(ilk[5]) if ilk[5] and onceki_sutunu else 0.0
        if abs(onceki - _sayi(ilk[2]) * _sayi(ilk[4])) < 1:     # BSOKE: sütuna pay yerine o günün TL tutarı yazılmış
            onceki = 0.0
        if onceki > 0:   # bildirim yalnız son alımları listeliyor: toplam pay biliniyor, ödenen para bilinmiyor
            oran = _sayi(ilk[3]) / _sayi(ilk[2]) if _sayi(ilk[2]) else 0.0
            d["alim_nominal"] += onceki
            d["alim_oran"] = round(d["alim_oran"] + onceki * oran, 5)
            d["alim_tl"] = None
            d["eksik"]["alim_tl"] = "bildirim önceki alımların fiyatını yazmıyor"
        elif d["limit_tl"] and d["alim_tl"] > d["limit_tl"] * 1.005:
            # BLUME, ORGE: şirketin kendi toplamı satırları doğruluyor, sınır aşılmış. Doğrulanmayan toplam gösterilmez.
            son = max(satir, key=lambda m: (_gun(m[1]), _sayi(m[5] or "0")))
            toplam = _sayi(son[5]) + _sayi(son[2]) if son[5] and onceki_sutunu else None
            if toplam and abs(toplam - d["alim_nominal"]) <= d["alim_nominal"] * 0.005:
                d["sinir_asildi"] = True
            else:
                d.update(alim_nominal=None, alim_tl=None, alim_oran=None)
                d["eksik"]["alim_tl"] = "alım satırlarının toplamı bildirimdeki sınırı aşıyor"
    elif re.search(_GUN, islem):
        d.update(alim_nominal=None, alim_tl=None, alim_oran=None)
        d["eksik"]["alim_tl"] = "alım tablosu okunamadı"
    if d["limit_tl"] is None:
        d["eksik"]["limit_tl"] = "bildirimde para sınırı yazmıyor"
    if d["bitis"] is None:
        d["eksik"]["bitis"] = "bildirimde bitiş tarihi yok"
    m = re.search(r"\b([A-Z][A-Z0-9]{3,5}), TR[A-Z0-9]{10}\b", form)
    d["kod"] = m.group(1) if m else None
    d["bitti"] = kapanis or bool(re.search(r"geri alım(?:ı)? program[^.]{0,120}(?:sonlandırıl(?:mış|ma)|sona er(?:miş|dir)|tamamlan(?:mış|dı))", ek, re.I))
    return d


def aktif_mi(p: dict, bugun: date) -> bool:
    """Bitişi geçmemiş ve şirketin bitirdiğini yazmadığı program. Bitiş yerine süre yazan, süresi dolana kadar;
    ikisini de yazmayan, bildirimi kesilince düşer."""
    if p.get("bitti"):
        return False
    if p.get("bitis"):
        return p["bitis"] >= bugun.isoformat()
    if p.get("sure_ay") and p.get("karar"):       # VAKBN: 3 yıllık program, aylarca alım yapmadan sürüyor
        if (bugun - date.fromisoformat(p["karar"])).days <= p["sure_ay"] * 30.4:
            return True
    return (bugun - date.fromisoformat(p["bildirim"])).days <= SESSIZ_GUN


def _liste(bas: date, bit: date) -> list[dict]:
    """KAP'taki özel durum açıklamalarından geri alım bildirimleri [{no, kodlar, zaman}]; bir sorgu en çok 2000 satır."""
    import httpx

    from src import kap_anlasma as ka
    from src.kap_denetimi import LISTE_URL, dene

    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers={**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json",
                                                       "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                       json={"fromDate": bas.isoformat(), "toDate": bit.isoformat(), "mkkMemberOidList": [],
                             "disclosureClass": "ODA", "subjectList": []})
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list):
            raise ValueError(f"KAP listesi beklenmeyen yanıt: {str(j)[:80]}")
        return j
    time.sleep(1)
    j = dene(al, kez=6, bekle=5)
    if len(j) >= 2000 and bit > bas:
        orta = bas + (bit - bas) // 2
        return _liste(bas, orta) + _liste(orta + timedelta(days=1), bit)
    return [{"no": str(x["disclosureIndex"]), "kodlar": [k.strip() for k in str(x.get("stockCodes") or "").split(",") if k.strip()],
             "zaman": datetime.strptime(x["publishDate"], "%d.%m.%Y %H:%M:%S").isoformat()}
            for x in j if ka._kucuk(str(x.get("subject") or "")).strip() == KONU]


def _indir(no: str) -> str:
    import httpx

    from src import kap_anlasma as ka
    from src.kap_denetimi import dene

    def al():
        r = httpx.get(ka.KAP_URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True)
        r.raise_for_status()
        m = govde(r.text)
        if not m:
            raise RuntimeError("bildirim metni yok")
        return m
    time.sleep(0.5)
    return dene(al, kez=3, bekle=4)


def oku(yol: Path = DOSYA) -> dict:
    try:
        d = json.loads(yol.read_text(encoding="utf-8"))
        return d if d.get("surum") == SURUM else {}
    except (OSError, ValueError):
        return {}


def guncelle(eski: dict, bugun: date, liste=_liste, indir=_indir, once: set[str] = frozenset()) -> dict:
    """Yeni bildirimleri ekler. 'son': ortaklık -> son bildirimi {no, kodlar, zaman}; 'program': ortaklık -> çözülmüş program.
    Sayfası okunamayan bildirim ertesi koşuda yeniden denenir (program eski bildirimden kalır, no eşleşmez).
    once: ilk okunacak kodlar (bankalar)."""
    son, prog = dict(eski.get("son") or {}), dict(eski.get("program") or {})
    a = date.fromisoformat(eski["tarih"]) - timedelta(days=3) if eski.get("tarih") else bugun - timedelta(days=GERIYE)
    while a <= bugun:
        b = min(a + timedelta(days=9), bugun)
        for x in liste(a, b):
            ana = ",".join(x["kodlar"])
            if ana and x["zaman"] >= (son.get(ana) or {}).get("zaman", ""):
                son[ana] = x
        a = b + timedelta(days=1)
    bekleyen = sorted((k for k, x in son.items() if (prog.get(k) or {}).get("no") != x["no"]), key=lambda k: son[k]["zaman"], reverse=True)
    bekleyen.sort(key=lambda k: not once & set(k.split(",")))     # KAP keserse bankalar eksik kalmasın
    hata = 0
    for k in bekleyen[:AZAMI_SAYFA]:
        try:
            prog[k] = {**coz(indir(son[k]["no"])), "no": son[k]["no"], "bildirim": son[k]["zaman"][:10]}
            hata = 0
        except Exception as e:
            hata += 1
            print(f"[uyari] geri alım {k} {son[k]['no']}: {type(e).__name__}: {e}", file=sys.stderr)
            if hata >= 6:      # KAP bağlantıyı kesti
                break
    okunmayan = [k for k, x in son.items() if (prog.get(k) or {}).get("no") != x["no"]]
    return {"surum": SURUM, "tarih": bugun.isoformat(), "son": son, "program": prog, "okunmayan": len(okunmayan)}


def kod_sec(ana: str, p: dict, bist100: set[str]) -> str:
    """Ortaklığın kodlarından borsada bilineni: 'ISATR,ISBTR,ISCTR,ISKUR,TIB' -> ISCTR."""
    kodlar = ana.split(",")
    if p.get("kod") in kodlar:
        return p["kod"]
    return next((k for k in kodlar if k in bist100), kodlar[0])


def tablo(d: dict, bugun: date, bankalar: set[str], bist100: set[str]) -> list[dict]:
    """Ekran sırası: önce bankalar, sonra diğerleri; ikisi de alınan tutara göre (bilinmeyen sonda)."""
    out = []
    for ana, p in (d.get("program") or {}).items():
        if aktif_mi(p, bugun):
            kod = kod_sec(ana, p, bist100)
            out.append({**p, "kod": kod, "banka": kod in bankalar})
    return sorted(out, key=lambda p: (not p["banka"], -(p["alim_tl"] or 0), p["kod"]))


def main() -> int:
    from src import evren

    bugun, eski = date.today(), oku()
    try:
        bankalar = {k for k, x in (evren.sektor_haritasi() or {}).items() if "banka" in str(x).lower()}
        bist100 = set(evren.endeks_uyeleri("XU100") or ())
    except Exception as e:
        print(f"[uyari] sektör ya da endeks listesi: {type(e).__name__}: {e}", file=sys.stderr)
        bankalar, bist100 = set(eski.get("bankalar") or ()), set()
    d = guncelle(eski, bugun, once=bankalar)
    d["bankalar"] = sorted(bankalar) or eski.get("bankalar") or []
    d["tablo"] = tablo(d, bugun, set(d["bankalar"]), bist100)
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[geri alım] program {len(d['program'])}, süren {len(d['tablo'])}, banka {sum(x['banka'] for x in d['tablo'])}, "
          f"okunamayan {d['okunmayan']}")
    return 0 if d["tablo"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
