"""Şirketin KAP'ta açıkladığı yatırım takvimi: "ne zaman devreye girecek" sorusunun şirketin kendi cümlesiyle yanıtı.

Yalnız bilgi (hisse sayfası, Yatırımın durumu). Tahmin üretilmez: bildirimdeki cümle, tarihi ve bağlantısıyla aynen gösterilir.
Cümle ancak şunların hepsi varsa alınır: kendi tesisi/yatırımı, devreye girme ya da üretime/gelire geçme fiili, "planlanıyor /
hedefleniyor / bekleniyor" kipi ve ileri bir tarih. Pay devri, sermaye artırımı, müşteri siparişi ve finansman cümleleri alınmaz.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "kap_yatirim.json"                   # gizli depo; borc_yatirim.yml her akşam yeniler
ILK = KOK / "config" / "kap_yatirim_ilk.json.gz"            # 28.12.2026 taraması (son 14 ay, herkese açık KAP metni)
SAKLA = 430             # gün: bu kadar geriye bakılır; sayfada da "son 14 ay" yazar
OZET_KONU = re.compile(r"yatırım|tesis|fabrika|kapasite|devreye|santral|teşvik|üretim|hat kurul|inşaat|arazi|proje")
OZET_DISI = re.compile(r"yatırım fonu|yatırım kuruluşu|yatırımcı|genel kurul|ihraç|varant|pay dışında|portföy|bakım")
KONU_DISI = ("Yeni İş İlişkisi", "İhale Süreci / Sonucu", "Pay Alım Satım Bildirimi")
_TEMIZ = str.maketrans({"İ": "i", "I": "ı"})
_AY = {a: i + 1 for i, a in enumerate(("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim",
                                       "kasım", "aralık"))}
_KONU = re.compile(r"tesis|fabrika|santral|üretim|kapasite|yatırım|hat[tı]|depolama|\bges\b|\bres\b|\bhes\b|maden|otel|avm|mağaza|bina|konut|"
                   r"inşaat|liman|terminal|veri merkezi|merkezi")
_FIIL = re.compile(r"devreye (?:al|gir)|üretime (?:geç|başla|alın)|üretim\w* başla|faaliyete (?:geç|başla|alın)|işletmeye (?:al|geç|gir)|"
                   r"ticari (?:üretim|işletme|faaliyet)|tamamlan|bitiril|hizmete (?:gir|al|aç)|açılması|gelir\w* (?:elde|sağla|katkı)|satışa başla")
_KIP = re.compile(r"planlan|öngörül|hedeflen|beklen|amaçlan|tahmin ed|(?:n|ıl|il|ul|ül|gir|geç|başla\w*|al)[ae]ca[kğ]|[ae]cektir|acaktır")
_DISI = re.compile(r"pay devr|hisse devr|pay(?:lar)?ın(?:ın)? devr|devir işlem|pay sahip|sermaye artırım|bedelsiz|temettü|kar payı|kâr payı|genel kurul|birleşme|bölünme|"
                   r"halka arz|tahvil|bono|kira sertifika|kredi derece|geri alım|dava|sipariş|sevkiyat|müşteri|bakım|envanter sayım|oda_|there will|yüklenici sıfat|teslim(?:at|i\b|in)|ihale|sözleşme bedel|"
                   r"onay sürec|başvuru|rapor(?:un|u)|sunum|tescil|kurul(?:u|una|unca) onay|iştirak edil|(?:hedeflen|planlan|beklen|öngörül)di[ğg]i|öngörüldü[ğg]ü|satın alma süre|finansman|sigorta|sınırlı kalma")
_OLAY = re.compile(r"\b(?:20(?:2[5-9]|3\d))\b")
_CEYREK = {"ilk": 1, "birinci": 1, "1": 1, "ikinci": 2, "2": 2, "üçüncü": 3, "3": 3, "dördüncü": 4, "son": 4, "4": 4}


def duz(m: str) -> str:
    return re.sub(r"\s+", " ", m.translate(_TEMIZ).lower())


def tarih_bul(c: str) -> date | None:
    """Küçük harfli cümledeki en geç hedef tarih (dönemin son günü): '2027 yılının ilk çeyreği', 'haziran 2027', '2028 yılı içinde'."""
    son = []
    for m in _OLAY.finditer(c):
        y, once, sonra = int(m.group()), c[max(0, m.start() - 22): m.start()], c[m.end(): m.end() + 45]
        ay = None
        if (q := re.match(r"['’]?\w{0,4}\s*(?:yılı\w*\s*)?(ilk|birinci|ikinci|üçüncü|dördüncü|son|[1-4])(?:\.|nci|inci|üncü|ncü)?\s*çeyre", sonra)) or (
                q := re.search(r"([1-4])\s*[.]?\s*(?:çeyrek|ç)\s*[/-]?\s*$", once)):
            ay = _CEYREK[q.group(1)] * 3
        elif q := re.match(r"['’]?\w{0,4}\s*(?:yılı\w*\s*)?(ilk|birinci|ikinci|son)\s*(?:yarı|altı ay|6 ay)", sonra):
            ay = 6 if q.group(1) in ("ilk", "birinci") else 12
        elif re.match(r"['’]?\w{0,4}\s*(?:yılı\w*\s*)?ortası", sonra):
            ay = 6
        elif (q := re.search(r"(\w+)\s*$", once)) and q.group(1) in _AY:
            ay = _AY[q.group(1)]
        elif (q := re.match(r"['’]?\w{0,4}\s*(?:yılı\w*\s*)?(\w+)", sonra)) and q.group(1) in _AY:
            ay = _AY[q.group(1)]
        elif q := re.search(r"\b\d{1,2}[./](\d{1,2})[./]$", once):
            ay = int(q.group(1)) if 1 <= int(q.group(1)) <= 12 else None
        ay = ay or 12
        son.append(date(y + ay // 12, ay % 12 + 1, 1))      # ertesi ayın ilk günü: dönem bitti sayılır
    return max(son) if son else None


def cumleler(metin: str) -> list[str]:
    """Türkçe açıklama cümleleri. '4.000.000', 'A.Ş.', '01.09.2026' ve sıra sayıları cümle sonu sayılmaz."""
    t = re.sub(r"\.{2,3}\s*(?=[A-ZÇĞİÖŞÜ])", ". ", re.sub(r"\s+", " ", metin))
    t = re.split(r"(?i)işbu açıklama\w*[^.]{0,40}ingilizce|in case of a discrepancy|\bour company\b|pursuant to", t)[0]
    return [x.strip(" -•:") for x in re.split(r"(?<=[a-zçğıöşü\)”\"]{3}[.!])\s+(?=[A-ZÇĞİÖŞÜ“\"\d])", t) if x.strip()]


def takvim(metin: str, bildirim: date) -> list[dict]:
    """[{cumle, hedef}] : hedef, cümledeki en geç tarih (dönemin bittiği gün). Bildirimden önceki tarihler alınmaz."""
    out = []
    for c in cumleler(metin):
        d = duz(c)
        if not 40 <= len(d) <= 600 or not (_KONU.search(d) and _FIIL.search(d) and _KIP.search(d)) or _DISI.search(d):
            continue
        h = tarih_bul(d)
        if h and h > bildirim:
            out.append({"cumle": c, "hedef": h.isoformat()})
    return out


# ---------------------------------------------------------------- kayıt

def ilgili(konu: str, ozet: str) -> bool:
    m = duz(f"{konu} {ozet}")
    return konu not in KONU_DISI and bool(OZET_KONU.search(m)) and not OZET_DISI.search(m)


def _gun(s: str) -> date:
    g = s[:10].split(".")
    return date(int(g[2]), int(g[1]), int(g[0]))


def oku(yol: Path | None = None) -> dict:
    """{tarih, bas, kayit: {kod: [{no, tarih, hedef, cumle}]}, okunan: [no…], okunamayan: {no: satır}}; yoksa depodaki ilk tarama."""
    import gzip
    for y in (yol,) if yol else (DOSYA, ILK):
        try:
            ham = y.read_bytes()
            d = json.loads(gzip.decompress(ham) if y.suffix == ".gz" else ham)
            if isinstance(d.get("kayit"), dict):
                return d
        except (OSError, ValueError, EOFError, AttributeError):
            continue
    return {}


def ekle(d: dict, no: str, kodlar: list[str], gun: date, metin: str) -> None:
    from src import kap_anlasma as ka
    for t in takvim(ka.aciklama(metin), gun):
        for kod in kodlar:
            l = d["kayit"].setdefault(kod, [])
            if not any(x["cumle"] == t["cumle"] for x in l):
                l.append({"no": no, "tarih": gun.isoformat()} | t)


def guncelle(d: dict, bugun: date, sor, getir, en_cok: int = 150, ara: float = 0.8) -> dict:
    """Son kayıttan bu yana çıkan ilgili bildirimleri okur. Okunamayan bildirim sonraki koşuda yeniden denenir."""
    d = {"kayit": {}, "okunan": [], "okunamayan": {}} | json.loads(json.dumps(d))
    bas = date.fromisoformat(d["tarih"]) - timedelta(days=2) if d.get("tarih") else bugun - timedelta(days=SAKLA)
    okunan, kuyruk = set(d["okunan"]), dict(d["okunamayan"])
    for x in sor(bas, bugun):
        no, kodlar = str(x["disclosureIndex"]), [k.strip() for k in str(x.get("stockCodes") or "").split(",") if k.strip()]
        if kodlar and no not in okunan and ilgili(str(x.get("subject") or ""), str(x.get("summary") or "")):
            kuyruk[no] = [kodlar, _gun(str(x["publishDate"])).isoformat()]
    d["okunamayan"] = {}
    for i, (no, (kodlar, gun)) in enumerate(sorted(kuyruk.items(), key=lambda z: -int(z[0]))):
        try:
            if i >= en_cok:
                raise RuntimeError("sıra sonraki koşuda")
            metin = getir(no)
            if not metin:
                raise ValueError("metin boş")
            ekle(d, no, kodlar, date.fromisoformat(gun), metin)
            okunan.add(no)
            time.sleep(ara)
        except Exception as e:
            d["okunamayan"][no] = [kodlar, gun]
            if i < en_cok:
                print(f"[uyari] KAP {no}: {type(e).__name__}", file=sys.stderr)
    sinir = (bugun - timedelta(days=SAKLA)).isoformat()
    d["kayit"] = {k: l for k, v in d["kayit"].items() if (l := sorted((x for x in v if x["tarih"] >= sinir), key=lambda x: x["tarih"], reverse=True))}
    d["okunamayan"] = {no: v for no, v in d["okunamayan"].items() if v[1] >= sinir}
    d["okunan"] = sorted(okunan, key=int)[-4000:]      # iki günlük örtüşmede yeniden okumamak için
    return d | {"tarih": bugun.isoformat()}


def hisse(d: dict, kod: str, bugun: date) -> list[dict]:
    """Hedefi henüz geçmemiş açıklamalar, en yenisi önce, aynı hedef bir kez, en çok üç. Daha yeni bir açıklamanın hedefi
    geçtiyse (yatırım bitmiş ya da ertelenmiş olabilir) ondan eski cümleler gösterilmez."""
    out = []
    for x in d.get("kayit", {}).get(kod, []):
        if x["hedef"] <= bugun.isoformat():
            break
        if all(x["hedef"] != y["hedef"] for y in out):
            out.append(x)
    return out[:3]


def main() -> int:
    from src import kap_akisi, kap_anlasma as ka

    d = guncelle(oku(), date.today(), lambda a, b: _sor(a, b, kap_akisi), lambda no: ka.bildirim_metni(ka._getir(no)))
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"[yatirim] tarih veren hisse {len(d['kayit'])}, okunan {len(d['okunan'])}, okunamayan {len(d['okunamayan'])}")
    return 0


def _sor(bas: date, bit: date, kaynak) -> list[dict]:
    out = []
    while bas <= bit:
        son = min(bas + timedelta(days=9), bit)
        out += kaynak._sor(bas, son, "ODA", 5)
        bas = son + timedelta(days=1)
        time.sleep(1)
    return out


if __name__ == "__main__":
    raise SystemExit(main())
