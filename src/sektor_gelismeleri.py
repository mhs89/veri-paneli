"""Sektör gelişmeleri akışı (kurallarla, yapay zekâ yok): haber başlıkları ve düzenleyici duyuruları.

Kaynak: Google Haberler RSS araması (Türkçe; Bloomberg HT, AA, Dünya, Reuters Türkçe gibi birçok yayını tarar) ve
doğrudan RSS akışları (AA Ekonomi, Bloomberg HT). Yalnızca başlık, kaynak, tarih ve bağlantı alınır;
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
    # 'when:' kısa dönemler içindir; uzun dönemde (6 ay, 1 yıl) tarih sınırı 'after:' ile verilir
    if gun <= 30:
        return RSS.format(q=urllib.parse.quote(f"{sorgu} when:{gun}d"))
    bas = (datetime.now(timezone.utc) - timedelta(days=gun)).date().isoformat()
    return RSS.format(q=urllib.parse.quote(f"{sorgu} after:{bas}"))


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


def _oku(url: str) -> list[dict]:
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (borsa-takip)"})
    try:
        with urllib.request.urlopen(istek, timeout=12) as yanit:
            return rss_ayristir(yanit.read())
    except Exception as e:
        print(f"[uyari] haber akışı: {e}", file=sys.stderr)
        return []


def _getir(sorgu: str, gun: int) -> list[dict]:
    return _oku(_url(sorgu, gun))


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
    "Döviz": '"dolar/TL" OR "dolar kuru" OR "euro/TL" OR "döviz kurları" OR "dolar endeksi"',
    "Altın": '"gram altın" OR "ons altın" OR "altın fiyatları" OR "gümüş fiyatları"',
    "Emtia": ('"Brent petrol" OR "petrol fiyatları" OR "doğalgaz fiyatları" OR "rafineri marjı" OR "motorin" '
              'OR "emtia fiyatları" OR OPEC'),
    "Dünya": ('Fed faiz OR "ABD enflasyon" OR "ABD istihdam" OR "Avrupa Merkez Bankası" OR "küresel piyasalar" '
              'OR "ABD tahvil faizi"'),
    "Hisse": '"BIST 100" OR "Borsa İstanbul" hisse OR "halka arz" OR "bedelsiz"',
}

# Doğrudan RSS akışları (Google aramasından bağımsız ikinci kaynak). Kategoriye, başlıktaki kelimelerle süzülür.
DOGRUDAN_RSS = {
    "AA Ekonomi": "https://www.aa.com.tr/tr/rss/default?cat=ekonomi",
    "Bloomberg HT": "https://www.bloomberght.com/rss",
}
KATEGORI_KELIMELER = {
    "Gündem": None,  # ekonomi akışının tamamı
    "Döviz": ("dolar", "euro", "kur", "döviz", "rezerv"),
    "Altın": ("altın", "gümüş", "ons"),
    "Emtia": ("petrol", "brent", "doğalgaz", "doğal gaz", "motorin", "benzin", "akaryakıt", "rafineri", "opec",
              "emtia", "bakır", "buğday", "lng"),
    "Dünya": ("fed", "abd", "avrupa merkez", "ecb", "powell", "warsh", "tahvil", "küresel", "çin", "japonya"),
    "Hisse": ("borsa", "bist", "hisse", "halka arz", "temettü", "bedelsiz"),
}


def ara(sorgu: str, gun: int = 3, en_fazla: int = 30, tur: str = "haber") -> list[dict]:
    return [{**k, "tur": tur} for k in _suz(_getir(sorgu, gun), gun, en_fazla)]


def _kucuk(metin: str) -> str:
    return str(metin or "").replace("İ", "i").replace("I", "ı").lower()


def dogrudan(kelimeler: tuple[str, ...] | None = None, gun: int = 2, okuyucu=None) -> list[dict]:
    """Doğrudan RSS akışlarından (AA, Bloomberg HT) başlıkta kelimelerden biri geçen haberler."""
    okuyucu = okuyucu or _oku
    sonuc = []
    for ad, url in DOGRUDAN_RSS.items():
        for k in okuyucu(url):
            if kelimeler and not any(w in _kucuk(k["baslik"]) for w in kelimeler):
                continue
            sonuc.append({**k, "kaynak": k["kaynak"] if k["kaynak"] != "–" else ad, "tur": "haber"})
    return _suz(sonuc, gun, 100)


def kategori(ad: str, gun: int = 2, en_fazla: int = 30) -> list[dict]:
    """Google Haberler araması + doğrudan RSS akışları, aynı başlık bir kez."""
    sorgu = KATEGORI_ARAMA.get(ad)
    if not sorgu:
        return []
    kayitlar = ara(sorgu, gun, en_fazla)
    if ad in KATEGORI_KELIMELER:
        kayitlar += dogrudan(KATEGORI_KELIMELER[ad], gun)
    return [{**k, "tur": "haber"} for k in _suz(kayitlar, gun, en_fazla)]


# Emtia/makro faktörü -> bağlam haberleri araması ("Neden düştü / yükseldi?" kutusunda; neden sayılmaz)
FAKTOR_ARAMA = {
    "brent": '"Brent petrol" OR "petrol fiyatları" OR OPEC',
    "dizel_marji": '"rafineri marjı" OR "motorin fiyatı" OR "dizel marjı" OR "Tüpraş marj"',
    "dogalgaz": '"doğalgaz fiyatları" OR "TTF doğalgaz" OR "BOTAŞ zam" OR "LNG fiyatları"',
    "ons_altin": '"ons altın" OR "altın fiyatları"',
    "ons_gumus": '"gümüş fiyatları" OR "ons gümüş"',
    "usdtry": '"dolar/TL" OR "kur politikası" OR "TCMB rezerv"',
    "dolar_endeksi": '"dolar endeksi" OR DXY',
    "abd_reel_faiz": '"ABD tahvil faizi" OR "reel faiz" Fed',
    "abd_2y": 'Fed faiz kararı OR "Fed beklentisi"',
    "vix": '"küresel piyasalar" risk iştahı OR VIX',
}


def faktor_haberleri(anahtarlar: list[str], gun: int = 30, en_fazla: int = 20) -> list[dict]:
    sorgular = [FAKTOR_ARAMA[a] for a in anahtarlar if a in FAKTOR_ARAMA]
    if not sorgular:
        return []
    kayitlar = []
    for q in sorgular:
        kayitlar += _getir(q, gun)
    return [{**k, "tur": "baglam"} for k in _suz(kayitlar, gun, en_fazla)]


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


# Hisse haberleri için ek kaynaklar (Mustafa 14.12.2026, aracı kurum akışı haberleri için çeşitlendirme).
# Yalnız RSS başlığı, kaynak, tarih, bağlantı; robots.txt RSS'i engellemiyor (yoklama 14.12.2026).
HISSE_RSS = {
    "Borsagündem": "https://www.borsagundem.com.tr/rss",
    "Rotaborsa": "https://www.rotaborsa.com/feed",
    "Foreks": "https://www.foreks.com/rss/",
}
# Hisse bazlı Google Haberler aramasına eklenen aracı kurum akışı ifadeleri
ARACI_SORGU = '(BofA OR "Bank of America" OR "aracı kurum" OR "en çok alan" OR "yabancı kurum" OR AKD OR takas)'
_RSS_ONBELLEK: dict[str, tuple[float, list[dict]]] = {}
RSS_SURE = 1800


def hisse_rss(okuyucu=None, simdi: float | None = None) -> list[dict]:
    """Ek akışların tüm başlıkları (30 dk bellekte; bütün hisseler aynı kopyayı süzer)."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    simdi = time.time() if simdi is None else simdi
    okuyucu = okuyucu or _oku
    eksik = [ad for ad in HISSE_RSS if simdi - _RSS_ONBELLEK.get(ad, (-1e9, []))[0] > RSS_SURE]
    if eksik:
        with ThreadPoolExecutor(max_workers=len(eksik)) as h:
            for ad, kayit in zip(eksik, h.map(lambda a: okuyucu(HISSE_RSS[a]), eksik)):
                _RSS_ONBELLEK[ad] = (simdi, [{**k, "kaynak": k["kaynak"] if k["kaynak"] != "–" else ad} for k in kayit])
    return [k for ad in HISSE_RSS for k in _RSS_ONBELLEK.get(ad, (0, []))[1]]


def hisse(kod: str, sirket_adi: str | None = None, gun: int = 14, en_fazla: int = 15) -> list[dict]:
    """Başlığında hisse kodu ya da şirketin kısa adı geçen haber başlıkları: Google Haberler (genel + aracı kurum
    akışı araması) ve ek RSS akışları (Borsagündem, Rotaborsa, Foreks)."""
    parcalar = [f'"{kod.upper()}"']
    ilk = None
    if sirket_adi:
        kelimeler = [w for w in sirket_adi.replace(".", " ").split()
                     if w.upper() not in {"A.Ş", "AŞ", "A", "Ş", "T.A.Ş", "TİC", "SAN", "VE", "LTD", "ŞTİ"}]
        kisa = " ".join(kelimeler)[:40].strip()
        ilk = kelimeler[0] if kelimeler else None
        if kisa:
            parcalar.append(f'"{kisa}"')
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as h:
        genel = h.submit(ara, " OR ".join(parcalar), gun, en_fazla * 2)
        araci = h.submit(ara, f'"{kod.upper()}" {ARACI_SORGU}', gun, en_fazla)
        ek = h.submit(hisse_rss)
        kayitlar = genel.result() + araci.result() + [{**k, "tur": "haber"} for k in ek.result()]
    kayitlar = _suz([k for k in kayitlar if baslikta_geciyor(k.get("baslik", ""), kod, ilk)], gun, en_fazla * 2)
    return kayitlar[:en_fazla]
