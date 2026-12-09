"""Sektör gelişmeleri akışı (kurallarla, yapay zekâ yok): haber başlıkları ve düzenleyici duyuruları.

Kaynak: Google Haberler RSS araması (Türkçe). Yalnızca başlık, kaynak, tarih ve bağlantı alınır;
haber metni kopyalanmaz. Her sektör için anahtar kelimeli bir arama, ayrıca sektörü ilgilendiren
düzenleyiciler (TCMB, BDDK, SPK, EPDK, BTK, SEDDK…) için ayrı arama yapılır.

    from src import sektor_gelismeleri as sg
    sg.haberler("Banka", gun=7)      -> [{baslik, link, kaynak, tarih(datetime), tur: "haber"}]
    sg.duzenleyici("Banka", gun=14)  -> [{..., tur: "düzenleyici", kurum: "BDDK"}]
"""
from __future__ import annotations

import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

RSS = "https://news.google.com/rss/search?q={q}&hl=tr&gl=TR&ceid=TR:tr"

# Sektör adı (src.evren.SEKTOR_ENDEKSLERI değerleri) -> arama ifadesi
SEKTOR_ARAMA = {
    "Banka": '"bankacılık sektörü" OR "kredi büyümesi" OR "mevduat faizi" OR "banka hisseleri"',
    "Sigorta": '"sigorta sektörü" OR "sigortacılık" OR "prim üretimi"',
    "Finansal kiralama/faktoring": '"finansal kiralama" OR "faktoring sektörü" OR "leasing sektörü"',
    "Aracı kurum": '"aracı kurum" OR "aracı kurumlar" OR "halka arz"',
    "GYO": '"gayrimenkul yatırım ortaklığı" OR "GYO hisseleri" OR "konut satışları"',
    "Yatırım ortaklığı": '"menkul kıymet yatırım ortaklığı" OR "girişim sermayesi yatırım ortaklığı"',
    "Holding": '"holding hisseleri" OR "holding iskontosu"',
    "Metal ana": '"çelik sektörü" OR "demir çelik" OR "alüminyum fiyatları"',
    "Metal eşya, makine": '"otomotiv sektörü" OR "beyaz eşya" OR "makine sektörü" OR "otomotiv ihracatı"',
    "Kimya, petrol, plastik": '"petrokimya" OR "rafineri" OR "akaryakıt fiyatları" OR "kimya sektörü"',
    "Gıda, içecek": '"gıda sektörü" OR "gıda fiyatları" OR "içecek sektörü"',
    "Tekstil": '"tekstil sektörü" OR "hazır giyim ihracatı" OR "tekstil ihracatı"',
    "Taş, toprak (çimento)": '"çimento sektörü" OR "çimento ihracatı" OR "seramik sektörü"',
    "Kağıt, basım": '"kağıt sektörü" OR "ambalaj sektörü" OR "selüloz fiyatları"',
    "Elektrik": '"elektrik fiyatları" OR "elektrik piyasası" OR "yenilenebilir enerji" OR "EPDK"',
    "İletişim": '"telekom sektörü" OR "mobil abone" OR "5G ihalesi" OR "BTK"',
    "Ulaştırma": '"havacılık sektörü" OR "yolcu sayısı havalimanı" OR "lojistik sektörü" OR "jet yakıtı"',
    "Turizm": '"turizm geliri" OR "turist sayısı" OR "turizm sektörü"',
    "İnşaat": '"inşaat sektörü" OR "konut satışları" OR "inşaat maliyet endeksi" OR "kentsel dönüşüm"',
    "Ticaret": '"perakende sektörü" OR "perakende satışlar" OR "tüketici güveni"',
    "Bilişim": '"bilişim sektörü" OR "yazılım ihracatı" OR "teknoloji şirketleri borsa"',
    "Spor": '"Süper Lig" kulüp borsa OR "futbol kulübü hisseleri"',
}

# Düzenleyici kurum -> arama ifadesi
DUZENLEYICI_ARAMA = {
    "TCMB": '"Merkez Bankası" (faiz OR karar OR "makroihtiyati" OR "zorunlu karşılık")',
    "BDDK": 'BDDK (karar OR düzenleme OR yönetmelik)',
    "SPK": 'SPK (karar OR bülten OR düzenleme)',
    "SEDDK": 'SEDDK OR "Sigortacılık ve Özel Emeklilik Düzenleme"',
    "EPDK": 'EPDK (karar OR tarife OR zam)',
    "BTK": 'BTK (karar OR düzenleme) telekom',
    "Rekabet Kurumu": '"Rekabet Kurulu" (soruşturma OR karar OR ceza)',
}
SEKTOR_DUZENLEYICI = {
    "Banka": ["TCMB", "BDDK"], "Sigorta": ["SEDDK", "TCMB"], "Finansal kiralama/faktoring": ["BDDK", "TCMB"],
    "Aracı kurum": ["SPK"], "GYO": ["SPK", "TCMB"], "Yatırım ortaklığı": ["SPK"], "Holding": ["SPK", "TCMB"],
    "Elektrik": ["EPDK"], "İletişim": ["BTK", "Rekabet Kurumu"], "Ticaret": ["Rekabet Kurumu", "TCMB"],
}
VARSAYILAN_DUZENLEYICI = ["TCMB"]


def _url(sorgu: str, gun: int) -> str:
    return RSS.format(q=urllib.parse.quote(f"{sorgu} when:{gun}d"))


def rss_ayristir(xml_metni: str | bytes) -> list[dict]:
    """RSS'ten başlık, bağlantı, kaynak ve tarih. Google Haberler başlığın sonuna ' - Kaynak' ekler; atılır."""
    try:
        kok = ET.fromstring(xml_metni)
    except ET.ParseError:
        return []
    sonuc = []
    for item in kok.iter("item"):
        baslik = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        kaynak = (item.findtext("source") or "").strip()
        if kaynak and baslik.endswith(f" - {kaynak}"):
            baslik = baslik[: -len(kaynak) - 3].rstrip()
        try:
            tarih = parsedate_to_datetime(item.findtext("pubDate") or "")
            if tarih.tzinfo is None:
                tarih = tarih.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            tarih = None
        if baslik and link.startswith("http"):
            sonuc.append({"baslik": baslik, "link": link, "kaynak": kaynak or "–", "tarih": tarih})
    return sonuc


def _getir(sorgu: str, gun: int) -> list[dict]:
    istek = urllib.request.Request(_url(sorgu, gun), headers={"User-Agent": "Mozilla/5.0 (borsa-takip)"})
    try:
        with urllib.request.urlopen(istek, timeout=12) as yanit:
            return rss_ayristir(yanit.read())
    except Exception as e:
        print(f"[uyari] haber akışı: {e}", file=sys.stderr)
        return []


def _suz(kayitlar: list[dict], gun: int, en_fazla: int) -> list[dict]:
    sinir = datetime.now(timezone.utc) - timedelta(days=gun)
    gorulen, sonuc = set(), []
    for k in sorted(kayitlar, key=lambda x: x["tarih"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        anahtar = k["baslik"].lower()
        if anahtar in gorulen or (k["tarih"] and k["tarih"] < sinir):
            continue
        gorulen.add(anahtar)
        sonuc.append(k)
    return sonuc[:en_fazla]


def haberler(sektor: str, gun: int = 7, en_fazla: int = 15) -> list[dict]:
    sorgu = SEKTOR_ARAMA.get(sektor)
    if not sorgu:
        return []
    return [{**k, "tur": "haber"} for k in _suz(_getir(sorgu, gun), gun, en_fazla)]


def duzenleyici(sektor: str, gun: int = 14, en_fazla: int = 10) -> list[dict]:
    kayitlar = []
    for kurum in SEKTOR_DUZENLEYICI.get(sektor, VARSAYILAN_DUZENLEYICI):
        kayitlar += [{**k, "tur": "düzenleyici", "kurum": kurum} for k in _getir(DUZENLEYICI_ARAMA[kurum], gun)]
    return _suz(kayitlar, gun, en_fazla)


# ---------------------------------------------------------------- genel kategoriler ve hisse haberleri

KATEGORI_ARAMA = {
    "Gündem": '"Borsa İstanbul" OR "piyasalarda" OR "ekonomi gündemi" OR enflasyon OR "Merkez Bankası"',
    "Döviz": '"dolar/TL" OR "dolar kuru" OR "euro/TL" OR "döviz kurları"',
    "Altın": '"gram altın" OR "ons altın" OR "altın fiyatları"',
    "Hisse": '"BIST 100" OR "Borsa İstanbul" hisse OR "halka arz" OR "bedelsiz"',
}


def ara(sorgu: str, gun: int = 3, en_fazla: int = 30, tur: str = "haber") -> list[dict]:
    return [{**k, "tur": tur} for k in _suz(_getir(sorgu, gun), gun, en_fazla)]


def kategori(ad: str, gun: int = 2, en_fazla: int = 30) -> list[dict]:
    sorgu = KATEGORI_ARAMA.get(ad)
    return ara(sorgu, gun, en_fazla) if sorgu else []


def _sade(metin: str) -> str:
    tablo = str.maketrans("İIıŞşĞğÜüÖöÇç", "iiissgguuoocc")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in str(metin).translate(tablo).lower()).split())


def baslikta_geciyor(baslik: str, kod: str, ad_kelimesi: str | None) -> bool:
    """Haber başlığında hisse kodu ya da şirket adının ilk kelimesi geçiyor mu? Google haberi metnin
    içinde geçtiği için de bulur; başlığında şirket geçmeyen haber (ör. 'BofA alımları artırdı') elenir."""
    kelimeler = set(_sade(baslik).split())
    if _sade(kod) in kelimeler:
        return True
    a = _sade(ad_kelimesi or "")
    return len(a) >= 3 and any(k.startswith(a) for k in kelimeler)  # ek almış hâli: Turkcell'in


def hisse(kod: str, sirket_adi: str | None = None, gun: int = 14, en_fazla: int = 15) -> list[dict]:
    """Başlığında hisse kodu ya da şirketin kısa adı geçen haber başlıkları."""
    parcalar = [f'"{kod.upper()}"']
    ilk = None
    if sirket_adi:
        kelimeler = [w for w in sirket_adi.replace(".", " ").split()
                     if w.upper() not in {"A.Ş", "AŞ", "A", "Ş", "T.A.Ş", "TİC", "SAN", "VE", "LTD", "ŞTİ"}]
        kisa = " ".join(kelimeler)[:40].strip()
        ilk = kelimeler[0] if kelimeler else None
        if kisa:
            parcalar.append(f'"{kisa}"')
    kayitlar = ara(" OR ".join(parcalar), gun, en_fazla * 2)
    return [k for k in kayitlar if baslikta_geciyor(k.get("baslik", ""), kod, ilk)][:en_fazla]
