"""Değerleme ve kârlılık oranlarını mali tablolardan KENDİMİZ hesaplar; diğer kaynaklar yalnızca kontrol içindir.

Neden (10.12.2026): KTLEV'de F/K İş Yatırım'da 2,96, Yahoo'da 3,99 çıktı (%26 fark). Kaynaklar farklı dönem,
farklı kâr (ana ortaklık / toplam), farklı piyasa değeri ve TMS 29 birimi kullanıyor; hangisinin doğru olduğu
bilinmiyordu. Karar: oranlar tek tanımla, tek kaynaktan (İş Yatırım mali tabloları, bilançoyu da oradan alıyoruz)
ve TMS 29 ile tutarlı birimlerle bizde hesaplanır. Yahoo bağımsız kontrol kaynağıdır; fark eşiği aşılırsa uyarı.
Borsa MCP borsapy ile aynı kaynaktan beslendiği için bağımsız kontrol sayılmaz.

TANIMLAR (son 12 ay = SOY; birikimli tablodan: bu yıl birikimli + geçen yıl yıllık − geçen yıl aynı dönem)
  PD           İş Yatırım tarama ekranındaki piyasa değeri (fiyat × toplam pay)
  F/K          PD / SOY ana ortaklık net kârı (zararda negatif; skor zararı 1 puan sayar)
  Düz. F/K     PD / SOY düzeltilmiş net kâr. Düzeltme yalnızca açıkça esas faaliyet dışı ve tekrarlamayan kalemleri
               çıkarır (vergi etkisiyle, ana ortaklık payı oranında):
                 sanayi (XI_29): yatırım faaliyetlerinden gelir/gider (varlık ve iştirak satış kârı, yatırım amaçlı
                   gayrimenkul değer artışı gibi). Diğer faaliyet gelir/giderleri (vade farkı, kur farkı) ve finansman
                   kalemleri ÇIKARILMAZ: Türkiye'de çoğu şirkette tekrarlayan kalemlerdir.
                 finansman/kiralama/faktoring (XI_29K): sermaye piyasası işlemleri kârı, türev ve menkul değer zararları
                   (KTLEV 2026 ilk yarı: 25,9 milyar TL sermaye piyasası kârı).
                 banka ve sigorta: alım-satım ve yatırım geliri işin kendisi; düzeltme yapılmaz.
  PD/DD        PD / ana ortaklığa ait özkaynak (son çeyrek)
  FD/FAVÖK     (PD + net borç + azınlık payları) / SOY FAVÖK
               FAVÖK = brüt kâr − pazarlama − genel yönetim − Ar-Ge giderleri + amortisman (esas faaliyet; diğer
               faaliyet gelir/giderleri hariç). Net borç = finansal borçlar (kısa + uzun, kiralama dahil) − nakit −
               kısa vadeli finansal yatırımlar.
  Net borç/FAVÖK, FAVÖK marjı, net marj, cari oran, nakit dönüşümü (SOY işletme nakit akışı / SOY net kâr)
  ROE          SOY ana ortaklık net kârı / ortalama ana ortaklık özkaynağı (son çeyrek ve bir yıl önce)
  Büyüme       SOY satış ve SOY net kâr, bir yıl önceki SOY'a göre REEL (TMS 29 döneminde ikisi de aynı TL'ye
               çevrilir; döviz raporlayan şirketlerde yaklaşık)
  Finans şirketlerinde (banka, sigorta, finansman/kiralama/faktoring, aracı kurum, yatırım ortaklığı) FD/FAVÖK,
  net borç/FAVÖK, FAVÖK marjı, cari oran ve nakit dönüşümü TANIMSIZDIR (boş bırakılır): borç ve nakit müşteri ve
  fonlama kalemidir. Bu şirketler F/K, düzeltilmiş F/K, PD/DD, ROE ve kâr büyümesiyle değerlendirilir.

TMS 29 BİRİMİ: İş Yatırım geçmiş dönemi, onu yeniden sunan son raporun TL'siyle yazar (src/tms29.py, kayıt birimi).
Burada her şirketin KENDİ son raporu esas alınır (takvim tahmini değil): SOY'un üç bileşeni de son çeyrek TL'sindedir,
dönüşüm gerekmez. Bir yıl önceki SOY ve özkaynak TÜFE oranıyla son çeyrek TL'sine taşınır.
Enflasyon muhasebesi uygulamayanlarda (src/nominal.py: THYAO, EREGL..., banka, sigorta, finansman) rakamlar KAP'taki
haliyle kullanılır: SOY düz toplamdır, ROE'de iki özkaynak da defterdeki tutardır; TÜFE yalnız reel büyümede girer.

Kullanım (GitHub Actions, oranlar.yml, hafta içi sabah):
    python -m src.oranlar            -> data/oranlar.csv + raporlar/oran_farklari_<tarih>.md
    python -m src.oranlar KTLEV THYAO -> yalnızca bu hisseler (rapor ekrana)
Hazır veri paketi ve tarama evren_verisi() üzerinden data/oranlar.csv'yi okur (evrene_uygula).
"""
from __future__ import annotations

import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
CSV = KOK / "data" / "oranlar.csv"
TAZE_GUN = 4                  # bu kadar günden eski hesap kullanılmaz (hafta sonu + tatil payı)
ESIK = 0.25                   # kaynaklar arası göreli fark eşiği (F/K, PD/DD, FD/FAVÖK); üstü uyarı
ROE_ESIK = 0.05               # ROE için mutlak fark eşiği (5 puan)
FINANS_KOLU_PAYI = 0.20        # finans sektörü brüt kârı toplam brüt kârın bu payını aşarsa FAVÖK oranları tanımsız
TEK_SEFERLIK_ESIK = 0.30      # düzeltmenin net kârın en az %30'u olduğu hisse "tek seferlik kârı yüksek"
VERGI = {"sanayi": 0.25, "finans": 0.30, "gyo": 0.0}

# Skorda ve ekranlarda kullanılan, bizim hesapladığımız oran sütunları (evrendeki aynı adlı sütunun yerine geçer)
ORAN_SUTUNLARI = ["fk", "pddd", "fd_favok", "roe", "favok_marji", "net_marj"]
EK_SUTUNLAR = ["duz_fk", "net_borc_favok", "nakit_donusumu", "cari_oran", "satis_buyume_reel", "net_kar_buyume_reel",
               "tek_seferlik_pay", "finans_turu", "son_ceyrek", "tablo_formati", "oran_notu",
               "favok_soy", "net_borc", "azinlik",
               "fcf_soy", "esas_soy", "fin_parasal_soy", "favok_fin_karsilama",
               "net_soy", "ozkaynak"]   # Temel kartı defter değeri ve hisse başı kâr (14.12.2026)   # rapor satırları (TTKOM analizi, 12.12.2026)
VERI_SUTUNLARI = ["veri_durumu", "veri_notu", "kap_no", "kap_tarih", "kap_bayrak",
                   "kap_kar_degisim"]   # KAP kontrolü (src/kap_denetimi.py)
FAIZ_KARSILAMA_TAVAN = 99.0   # net finansman gideri yoksa FAVÖK/finansman gideri bu değerle yazılır   # adil aralık FD/FAVÖK modeli aynı tanımı kullansın
KARSILASTIRMA = {"fk": "F/K", "pddd": "PD/DD", "fd_favok": "FD/FAVÖK", "roe": "ROE"}
# Yahoo bu şirketlerde döviz raporlama nedeniyle oranları yanlış birimle verir (capraz_kontrol.py ile aynı liste)
DOVIZ_RAPORLAYAN = {"THYAO", "PGSUS", "ENKAI", "TAVHL", "CLEBI"}
FINANS_SEKTOR = {"banka": "Banka", "sigorta": "Sigorta", "finansman": "Finansal kiralama/faktoring"}


# ---------------------------------------------------------------- kalem eşleme

def _norm(metin) -> str:
    """Eşleştirme için: büyük/küçük harf ve ı/i farkı yok sayılır (Roma rakamları 'XVI.' de eşleşsin)."""
    s = str(metin).lower().replace("i̇", "i").replace("ı", "i").replace("â", "a")
    return re.sub(r"\s+", " ", s).strip()


# Kalem -> aday adlar (normalize edilmiş, tablodaki satır adının BAŞI eşleşir). Sıra önemlidir: ilk bulunan alınır.
# "ilk" kalemlerde aynı ad birden çok kez geçiyorsa ilki (bilanço bölümü) alınır; TOPLA'dakiler toplanır.
KALEMLER = {
    "sanayi": {
        "satis": ["satış gelirleri"],
        "brut": ["brüt kar (zarar)", "ticari faaliyetlerden brüt kar (zarar)"],
        "finans_brut": ["finans sektörü faaliyetlerinden brüt kar (zarar)"],
        "pazarlama": ["pazarlama, satış ve dağıtım giderleri"],
        "genel_yonetim": ["genel yönetim giderleri"],
        "arge": ["araştırma ve geliştirme giderleri"],
        "amortisman": ["amortisman giderleri"],
        "yat_gelir": ["yatırım faaliyetlerinden gelirler"],
        "yat_gider": ["yatırım faaliyetlerinden giderler"],
        "vergi_oncesi": ["sürdürülen faaliyetler vergi öncesi karı"],
        "donem_kari": ["dönem karı (zararı)"],
        "ana_net": ["ana ortaklık payları"],
        "ozkaynak_ana": ["ana ortaklığa ait özkaynaklar"],
        "ozkaynak": ["özkaynaklar"],
        "fin_borc": ["finansal borçlar"],
        "nakit": ["nakit ve nakit benzerleri"],
        "fin_yatirim_kv": ["finansal yatırımlar"],
        "donen": ["dönen varlıklar"],
        "kvy": ["kısa vadeli yükümlülükler"],
        "cfo": ["işletme faaliyetlerinden kaynaklanan net nakit"],
        "capex": ["sabit sermaye yatırımları"],
        "fcf_isy": ["serbest nakit akım"],
        # İş Yatırım TMS 29 net parasal kazancı/kaybını ayrı satır vermiyor; finansal gelir/gider ve "vergi öncesi
        # diğer" satırlarının içinde (kalem listesi TTKOM/BIMAS, 12.12.2026). Bu üçü birlikte "finansman ve parasal etki".
        "fin_gelir": ["(esas faaliyet dışı) finansal gelirler"],
        "fin_gider": ["(esas faaliyet dışı) finansal giderler"],
        "vo_diger": ["vergi öncesi diğer gelir ve giderler"],
    },
    "finansman": {   # XI_29K: finansman, kiralama, faktoring, tasarruf finansman
        "ana_net": ["net dönem karı (zararı)"],
        "donem_kari": ["xii. sürdürülen faaliyetler dönem net k/z"],
        "vergi_oncesi": ["x. sürdürülen faaliyetler vergi öncesi k/z"],
        "ozkaynak_ana": ["ana ortaklığa ait özkaynaklar"],
        "ozkaynak": ["özkaynaklar"],
        "spk_kar": ["3.5 sermaye piyasası işlemleri kar"],
        "deger_dusus": ["6.1 menkul değerler değer düşüş gideri"],
        "turev_zarar": ["6.3 türev finansal işlemlerden zarar"],
        "esas_gelir": ["i. esas faaliyet gelirleri"],
    },
    "banka": {       # UFRS banka
        "ana_net": ["23.1 grubun karı", "xxiii. net dönem karı", "xxv. net dönem karı",
                    "xviii. net dönem karı"],   # katılım bankası (ALBRK)
        "vergi_oncesi": ["xv. sürdürülen faaliyetler vergi öncesi k/z"],
        # Katılım bankası (ALBRK) bilançosunda toplam satırı tekil "ÖZKAYNAK" (tanı 14.12.2026); en sona
        "ozkaynak_ana": ["xvi. özkaynaklar", "özkaynaklar", "özkaynak"],
        "ozkaynak": ["xvi. özkaynaklar", "özkaynaklar", "özkaynak"],
    },
    "sigorta": {     # UFRS sigorta / emeklilik
        "ana_net": ["n- dönem net karı veya zararı", "3- dönem net kar veya zararı", "dönem net karı"],
        "ozkaynak_ana": ["özsermaye toplamı"],
        "ozkaynak": ["özsermaye toplamı"],
    },
}
TOPLA = {"fin_borc"}
AKIS = {"satis", "brut", "finans_brut", "pazarlama", "genel_yonetim", "arge", "amortisman", "yat_gelir", "yat_gider", "vergi_oncesi",
        "donem_kari", "ana_net", "cfo", "capex", "fcf_isy", "fin_gelir", "fin_gider", "vo_diger", "spk_kar", "deger_dusus", "turev_zarar", "esas_gelir"}


def tablo_turu(df: pd.DataFrame, grup: str | None) -> str:
    """İş Yatırım tablo formatından finans türü: sanayi | banka | sigorta | finansman."""
    adlar = {_norm(i) for i in df.index} if df is not None else set()
    if grup == "XI_29K" or any(a.startswith(_norm("vi. finansman kredileri")) or a.startswith(_norm("vi. faktoring"))
                               for a in adlar):
        return "finansman"
    if any(_norm("sigortacılık teknik karşılıkları") in a or a == _norm("özsermaye toplamı") for a in adlar):
        return "sigorta"
    if grup in ("UFRS", "UFRS_K") or any(a.startswith(_norm("i. mevduat")) for a in adlar):
        return "banka"
    return "sanayi"


def kalemleri_ayikla(df: pd.DataFrame, tur: str) -> dict[str, dict[str, float]]:
    """İş Yatırım tablosu (satır: kalem, sütun: '2026Q3') -> {kalem: {'2026Q3': değer}}."""
    sonuc: dict[str, dict[str, float]] = {}
    if df is None or df.empty:
        return sonuc
    adlar = [_norm(i) for i in df.index]
    donemler = [q for q in (_q(c) for c in df.columns) if q]
    en_yeni = _anahtar(max(donemler)) if donemler else None
    for ad, adaylar in KALEMLER[tur].items():
        yedek = None
        for aday in adaylar:
            # Toplanan kalemde ad TAM eşleşir: "Finansal Borçlardaki Değişim" (nakit akışı) borca ekleniyordu, net borç
            # ve FD/FAVÖK sanayi şirketlerinin %85'inde yanlıştı (KAP karşılaştırması, 22.12.2026).
            idx = [i for i, a in enumerate(adlar) if (a == _norm(aday) if ad in TOPLA else a.startswith(_norm(aday)))]
            if not idx:
                continue
            satirlar = df.iloc[idx if ad in TOPLA else idx[:1]].apply(pd.to_numeric, errors="coerce")
            deger = satirlar.sum(min_count=1) if ad in TOPLA else satirlar.iloc[0]
            degerler = {str(k): float(v) for k, v in deger.dropna().items()}
            # Satır var ama boş ya da en yeni çeyrekte boşsa (ALBRK'de "23.1 Grubun Karı", 14.12.2026) sıradaki
            # adaya bakılır; hiçbiri en yeni çeyreği taşımıyorsa ilk dolu satır kalır (eski davranış).
            if degerler and (en_yeni is None or en_yeni in degerler):
                yedek = None
                sonuc[ad] = degerler
                break
            if degerler and yedek is None:
                yedek = degerler
        if yedek is not None and ad not in sonuc:
            sonuc[ad] = yedek
    return sonuc


# ---------------------------------------------------------------- dönem ve birim yardımcıları

def _q(metin: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{4})Q([1-4])", str(metin))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _anahtar(q: tuple[int, int]) -> str:
    return f"{q[0]}Q{q[1]}"


def son_ceyrek(kalemler: dict) -> tuple[int, int] | None:
    """Ana kalemlerin (net kâr ve özkaynak) birlikte dolu olduğu en yeni çeyrek."""
    net, oz = kalemler.get("ana_net") or {}, kalemler.get("ozkaynak_ana") or kalemler.get("ozkaynak") or {}
    ortak = [q for q in (_q(k) for k in net if k in oz) if q]
    return max(ortak) if ortak else None


def kayit_birimi(ad: str, q: tuple[int, int], son: tuple[int, int]) -> tuple[int, int]:
    """Kaynağın q sütunundaki rakamı hangi çeyrek sonunun TL'siyle yazdığı. Gelir ve nakit kalemi, onu yeniden sunan son
    raporun TL'sindedir (tms29.kayit_birimi). BİLANÇO kalemi yalnız yıl sonunda yeniden sunulur: ara dönem bilançosu kendi
    gününün TL'sinde kalır (22.12.2026, KAP ile 265 hisse: 262'sinde Eylül 2025 özkaynağı hiç büyütülmemiş). Önceden o da
    bugünün TL'si sayılıyordu; bir yıl önceki özkaynak küçük kaldığı için ROE yüksek çıkıyordu."""
    from src import tms29

    return q if ad not in AKIS and q[1] != 4 else tms29.kayit_birimi(*q, son=son)


def _deger(kalemler: dict, ad: str, q: tuple[int, int], hedef: tuple[int, int], son: tuple[int, int],
           nominal: bool = False):
    """Kalemin q dönemi değeri, hedef çeyrek sonu TL'sinde. Kayıt birimi şirketin kendi son raporudur.
    nominal: enflasyon muhasebesi uygulamayan şirket (src/nominal.py); rakam KAP'taki haliyle döner, çevrilmez."""
    from src import tms29

    v = (kalemler.get(ad) or {}).get(_anahtar(q))
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if nominal:
        return float(v)
    birim = kayit_birimi(ad, q, son)
    if not tms29.tms29_mu(*hedef):
        return float(v) if birim == q else None
    if birim == hedef:
        return float(v)
    k = tms29.carpan(hedef, birim)
    return float(v) * k if k else None


def soy(kalemler: dict, ad: str, t: tuple[int, int], son: tuple[int, int], hedef: tuple[int, int] | None = None,
        nominal: bool = False):
    """Son 12 ay (t dönemi itibarıyla), hedef çeyrek sonu TL'sinde (verilmezse t). nominal: bileşenler çevrilmeden
    toplanır; yalnız toplam, t'den hedefe TÜFE ile taşınır (reel büyüme için)."""
    from src import tms29

    hedef = hedef or t
    donemler = (t,) if t[1] == 4 else (t, (t[0] - 1, 4), (t[0] - 1, t[1]))
    p = [_deger(kalemler, ad, q, hedef, son, nominal) for q in donemler]
    if None in p:
        return None
    toplam = p[0] if len(p) == 1 else p[0] + p[1] - p[2]
    if nominal and hedef != t:
        k = tms29.carpan(hedef, t)
        return toplam * k if k else None
    return toplam


def _bol(a, b):
    if a is None or b is None or b == 0 or any(isinstance(x, float) and math.isnan(x) for x in (a, b)):
        return None
    return a / b


def _r(v, n: int = 4):
    return None if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else round(float(v), n)


# ---------------------------------------------------------------- hesap (saf, testli)

def hesapla(kalemler: dict, tur: str, piyasa_degeri: float | None, sektor: str | None = None,
            nominal: bool = False) -> dict:
    """Tek hissenin oranları. kalemler: kalemleri_ayikla() çıktısı; piyasa_degeri TL.
    nominal: tablo.attrs['nominal'] (enflasyon muhasebesi uygulamayan şirket, src/nominal.py).

    Döndürür: ORAN_SUTUNLARI + EK_SUTUNLAR ve ara büyüklükler (net_soy, duz_net_soy, favok_soy, net_borc...).
    Hesaplanamayan değer None; finans şirketlerinde tanımsız oranlar None.
    """
    from src import temel_skor, tms29

    notlar: list[str] = []
    L = son_ceyrek(kalemler)
    pdg = piyasa_degeri if piyasa_degeri and piyasa_degeri > 0 else None
    finans_sektor = temel_skor.finans_grubu_mu(sektor) or tur != "sanayi"
    sonuc: dict = {"finans_turu": tur if tur != "sanayi" else ("finans (sektör)" if finans_sektor else "sanayi"),
                   "son_ceyrek": _anahtar(L) if L else None}
    if L is None:
        sonuc["oran_notu"] = "Mali tabloda net kâr / özkaynak bulunamadı"
        return sonuc
    yil_once = (L[0] - 1, L[1])

    def d(ad, q=L):
        return _deger(kalemler, ad, q, L, L, nominal)

    def s(ad, t=L):
        return soy(kalemler, ad, t, L, hedef=L, nominal=nominal)

    net = s("ana_net")
    if net is None and tur == "sanayi":
        net = s("donem_kari")
        if net is not None:
            notlar.append("ana ortaklık payı yok, toplam dönem kârı kullanıldı")
    oz = d("ozkaynak_ana")
    if oz is None:
        oz = d("ozkaynak")
    oz0 = d("ozkaynak_ana", yil_once)
    if oz0 is None:
        oz0 = d("ozkaynak", yil_once)

    # Tek seferlik / esas faaliyet dışı (vergi öncesi, SOY)
    if tur == "sanayi":
        bilesen = [s("yat_gelir"), s("yat_gider")]
    elif tur == "finansman":
        bilesen = [s("spk_kar"), s("deger_dusus"), s("turev_zarar")]
    else:
        bilesen = []
    duz_net = None
    tek_vo = None
    if net is not None and tur in ("sanayi", "finansman"):
        bilinen = [b for b in bilesen if b is not None]
        tek_vo = sum(bilinen) if bilinen else 0.0
        gyo = "gyo" in _norm(sektor or "")
        vergi = VERGI["gyo"] if gyo else (VERGI["finans"] if tur == "finansman" else VERGI["sanayi"])
        toplam = s("donem_kari")
        ana_oran = _bol(net, toplam) if toplam and net and toplam > 0 and net > 0 else 1.0
        ana_oran = min(max(ana_oran, 0.0), 1.0) if ana_oran is not None else 1.0
        duz_net = net - tek_vo * (1 - vergi) * ana_oran
    elif net is not None:
        notlar.append("bankada/sigortada tek seferlik ayrıştırma yapılmaz")

    sonuc.update({
        "net_soy": _r(net, 0), "duz_net_soy": _r(duz_net, 0), "tek_seferlik_vo_soy": _r(tek_vo, 0),
        "ozkaynak": _r(oz, 0), "piyasa_degeri": _r(pdg, 0),
        "fk": _r(_bol(pdg, net), 2) if net else None,
        "duz_fk": _r(_bol(pdg, duz_net), 2) if duz_net else None,
        "pddd": _r(_bol(pdg, oz), 2) if oz else None,
        "tek_seferlik_pay": _r(_bol(net - duz_net, abs(net)), 3) if net and duz_net is not None else None,
    })
    oz_ort = (oz + oz0) / 2 if oz is not None and oz0 is not None and oz > 0 and oz0 > 0 else oz
    sonuc["roe"] = _r(_bol(net, oz_ort), 4) if oz_ort and oz_ort > 0 else None

    # Kâr büyümesi (reel): iki SOY de son çeyrek TL'sinde
    if tms29.tms29_mu(*L) and not tms29.yuklu_mu():
        notlar.append("TÜFE yok, reel büyüme hesaplanmadı")
        net0 = satis0 = None
    else:
        net0 = s("ana_net", yil_once)
        satis0 = s("satis", yil_once) if tur == "sanayi" else None
    sonuc["net_kar_buyume_reel"] = (_r((net - net0) / abs(net0), 3)
                                    if net is not None and net0 else None)

    if tur != "sanayi" or finans_sektor:
        for k in ("fd_favok", "net_borc_favok", "favok_marji", "net_marj", "cari_oran", "nakit_donusumu",
                  "satis_buyume_reel"):
            sonuc[k] = None
        # Aracı kurumda "satış" menkul kıymet alım-satım hacmidir; marj da anlamsız (ISMEN %0,4)
        notlar.append("finans şirketi: FD/FAVÖK, net borç ve cari oran tanımsız")
    else:
        satis, brut, amort = s("satis"), s("brut"), s("amortisman")
        giderler = [s(k) for k in ("pazarlama", "genel_yonetim", "arge")]
        esas = brut + sum(-abs(g) for g in giderler if g is not None) if brut is not None else None
        favok = esas + abs(amort) if esas is not None and amort is not None else None
        borc, nakit, fy = d("fin_borc"), d("nakit"), d("fin_yatirim_kv")
        net_borc = borc - (nakit or 0) - (fy or 0) if borc is not None or nakit is not None else None
        if net_borc is None and nakit is not None:
            net_borc = -nakit - (fy or 0)
        azinlik = max((d("ozkaynak") or 0) - (oz or 0), 0.0) if d("ozkaynak") is not None and oz is not None else 0.0
        fd = pdg + net_borc + azinlik if pdg and net_borc is not None else None
        cfo = s("cfo")
        capex = s("capex")
        # Serbest nakit akışı = işletme nakit akışı − |yatırım harcaması|; kalem yoksa İş Yatırım'ın kendi satırı
        fcf = cfo - abs(capex) if cfo is not None and capex is not None else s("fcf_isy")
        fg, fgd, vod = s("fin_gelir"), s("fin_gider"), s("vo_diger")
        fin_net = fg + fgd if fg is not None and fgd is not None else None   # işaretli: + kazanç, − gider
        sonuc.update({
            "fcf_soy": _r(fcf, 0), "esas_soy": _r(esas, 0),
            "fin_parasal_soy": _r(fin_net + (vod or 0.0), 0) if fin_net is not None else None,
            # FAVÖK / net finansman gideri; finansman tarafı net kazançsa (gider yok) karşılama sınırsız sayılır
            "favok_fin_karsilama": (_r(_bol(favok, -fin_net), 2) if fin_net is not None and fin_net < 0 and favok
                                    else (FAIZ_KARSILAMA_TAVAN if fin_net is not None and favok and favok > 0 else None)),
            "satis_soy": _r(satis, 0), "favok_soy": _r(favok, 0), "net_borc": _r(net_borc, 0), "azinlik": _r(azinlik, 0),
            "fd_favok": _r(_bol(fd, favok), 2) if fd and favok else None,
            "net_borc_favok": _r(_bol(net_borc, favok), 2) if favok and favok > 0 and net_borc is not None else None,
            "favok_marji": _r(_bol(favok, satis), 4) if satis and satis > 0 and favok is not None else None,
            "net_marj": _r(_bol(net, satis), 4) if satis and satis > 0 and net is not None else None,
            "cari_oran": _r(_bol(d("donen"), d("kvy")), 2),
            "nakit_donusumu": _r(_bol(cfo, net), 2) if net and net > 0 and cfo is not None else None,
            "satis_buyume_reel": _r(satis / satis0 - 1, 3) if satis and satis0 and satis0 > 0 else None,
        })
        if satis is None or satis <= 0:
            notlar.append("satış yok")
        # Finans kolu olan şirkette (KCHOL, DOHOL, AHGAZ) FAVÖK bankacılık gelirini ve giderini içerir, o kolun borcu
        # (mevduat) ise finansal borçlarda değildir: FD/FAVÖK ve net borç/FAVÖK tanımsız sayılır.
        fb = s("finans_brut")
        if fb and brut and abs(fb) > FINANS_KOLU_PAYI * abs(brut):
            for k in ("fd_favok", "net_borc_favok", "favok_marji", "favok_fin_karsilama"):
                sonuc[k] = None
            notlar.append("finans kolu var: FD/FAVÖK, net borç/FAVÖK ve FAVÖK marjı tanımsız")
    if pdg is None:
        notlar.append("piyasa değeri yok")
    if net is not None and net <= 0:
        notlar.append("son 12 ay zarar")
    sonuc["oran_notu"] = "; ".join(notlar)
    return sonuc


# ---------------------------------------------------------------- kaynak karşılaştırması

def sapma(a, b) -> float | None:
    """Göreli fark |a/b − 1|. İşaretleri farklıysa (biri zarar) 1 sayılır."""
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if any(math.isnan(x) or math.isinf(x) for x in (a, b)) or a == 0 or b == 0:
        return None
    if (a > 0) != (b > 0):
        return 1.0
    return abs(a / b - 1)


def _fark(oran: str, hesap, kaynak) -> float | None:
    if oran == "roe":
        try:
            a, b = float(hesap), float(kaynak)
        except (TypeError, ValueError):
            return None
        return None if math.isnan(a) or math.isnan(b) else abs(a - b)
    return sapma(hesap, kaynak)


def _esik(oran: str) -> float:
    return ROE_ESIK if oran == "roe" else ESIK


def karsilastir(satir: dict) -> dict:
    """satir: hesap oranları + <oran>_isy + <oran>_yahoo. Fark sütunları, durum ve açıklama ekler."""
    sonuc: dict = {}
    uyarilar: list[str] = []
    yahoo_guvenilir = satir.get("kod") not in DOVIZ_RAPORLAYAN
    for oran, ad in KARSILASTIRMA.items():
        for kaynak, kad in (("isy", "İş Yatırım"), ("yahoo", "Yahoo")):
            if kaynak == "yahoo" and not yahoo_guvenilir:
                continue
            f = _fark(oran, satir.get(oran), satir.get(f"{oran}_{kaynak}"))
            sonuc[f"fark_{oran}_{kaynak}"] = _r(f, 3)
            if f is not None and f > _esik(oran):
                h, k = satir.get(oran), satir.get(f"{oran}_{kaynak}")
                fmt = (lambda v: f"%{float(v) * 100:.1f}") if oran == "roe" else (lambda v: f"{float(v):.2f}")
                uyarilar.append(f"{ad} {kad} {fmt(k)} / bizim {fmt(h)}")
    isy = any((sonuc.get(f"fark_{o}_isy") or 0) > _esik(o) for o in KARSILASTIRMA)
    yah = any((sonuc.get(f"fark_{o}_yahoo") or 0) > _esik(o) for o in KARSILASTIRMA)
    if satir.get("fk") is None and satir.get("pddd") is None:
        durum = "hesaplanamadı"
    elif isy and yah:
        durum = "iki kaynak da farklı"
    elif isy:
        durum = "İş Yatırım farklı"
    elif yah:
        durum = "Yahoo farklı"
    else:
        durum = "tutarlı"
    sonuc["kaynak_durumu"] = durum
    sonuc["kaynak_uyarisi"] = "; ".join(uyarilar)
    return sonuc


# ---------------------------------------------------------------- veri toplama (ağ; Actions)

def _grup_sirasi(sektor: str | None) -> tuple[str, ...]:
    from src import sirket_raporu as sr

    s = _norm(sektor or "")
    if "banka" in s or "sigorta" in s:
        return (sr.GRUP_FINANS_K, sr.GRUP_FINANS, sr.GRUP_FINANS_DIGER, sr.GRUP_SANAYI)
    if "kiralama" in s or "faktoring" in s:
        return (sr.GRUP_FINANS_DIGER, sr.GRUP_SANAYI, sr.GRUP_FINANS_K, sr.GRUP_FINANS)
    return (sr.GRUP_SANAYI, sr.GRUP_FINANS_DIGER, sr.GRUP_FINANS_K, sr.GRUP_FINANS)


def tablo_al(kod: str, sektor: str | None = None, adet: int = 12) -> tuple[pd.DataFrame, str | None]:
    """İş Yatırım çeyreklik tablosu (bilanço + gelir + nakit birlikte, gelir birikimli) ve formatı.

    12 çeyrek (4'erli üç istek): bir yıl önceki son 12 ay için 9 çeyrek gerekir; 9 istenince son tek dönemlik
    istek düşüyor ve reel büyüme hiç hesaplanamıyordu (ilk tam çalışma, 10.12.2026)."""
    from src import sirket_raporu as sr

    for grup in _grup_sirasi(sektor):
        try:
            df = sr.uzun_ceyrekler(kod, grup, adet=adet)
        except Exception as e:
            print(f"[uyari] {kod} {grup} mali tablo: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        if df is not None and not df.empty:
            return df, grup
    return pd.DataFrame(), None


def yahoo_oranlari(kodlar: list[str], es_zamanli: int = 6) -> dict[str, dict]:
    import yfinance as yf

    def bir(kod):
        try:
            i = yf.Ticker(f"{kod}.IS").info or {}
        except Exception:
            return kod, {}
        return kod, {"fk_yahoo": i.get("trailingPE"), "pddd_yahoo": i.get("priceToBook"),
                     "fd_favok_yahoo": i.get("enterpriseToEbitda"), "roe_yahoo": i.get("returnOnEquity"),
                     "pd_yahoo": i.get("marketCap")}

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        return dict(h.map(bir, kodlar))


def evren_hesapla(ev: pd.DataFrame, kodlar: list[str] | None = None, es_zamanli: int = 8,
                  yahoo: bool = True, kap: dict | None = None) -> pd.DataFrame:
    """Evrendeki (İş Yatırım tarama ekranı) her hisse için oranları hesaplar, kaynaklarla karşılaştırır.

    kap: kap_denetimi.topla çıktısı ({kod: raporlar}). Verilirse her hissenin satış, kâr, borç ve özkaynağı KAP raporuyla
    karşılaştırılır (veri_durumu); tutmayan ya da boş gelende KAP'tan hesaplanan oranlar yazılır."""
    from src import tms29

    if not tms29.yuklu_mu():
        tms29.yukle()
    kodlar = list(kodlar or ev.index)

    def bir(kod):
        satir = ev.loc[kod] if kod in ev.index else pd.Series(dtype=object)
        sektor = satir.get("sektor") if isinstance(satir.get("sektor"), str) else None
        pd_mn = satir.get("piyasa_degeri_mn_tl")
        pdg = float(pd_mn) * 1e6 if pd_mn is not None and not pd.isna(pd_mn) else None
        df, grup = tablo_al(kod, sektor)
        ky, nominal = {}, bool(df.attrs.get("nominal"))
        if df.empty:
            from src import nominal as _n
            h, nominal = {"oran_notu": "mali tablo alınamadı"}, _n.listede_mi(kod)
        else:
            tur = tablo_turu(df, grup)
            ky = kalemleri_ayikla(df, tur)
            h = hesapla(ky, tur, pdg, sektor, nominal=nominal)
        if kap is not None:
            from src import kap_denetimi
            h, ek = kap_denetimi.kontrol(kod, h, ky, kap.get(kod), pdg, sektor, nominal)
            h = {**h, **ek}
        h["tablo_formati"] = grup
        return kod, h

    sonuc: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=es_zamanli) as havuz:
        for i, (kod, h) in enumerate(havuz.map(bir, kodlar), 1):
            sonuc[kod] = h
            if i % 50 == 0:
                print(f"[oranlar] {i}/{len(kodlar)}", flush=True)
    yh = yahoo_oranlari(kodlar) if yahoo else {}
    satirlar = []
    for kod in kodlar:
        e = ev.loc[kod] if kod in ev.index else pd.Series(dtype=object)
        s = {"kod": kod, "sektor": e.get("sektor"), "bist100": bool(e.get("bist100")) if "bist100" in e else None,
             **sonuc.get(kod, {})}
        for o in ORAN_SUTUNLARI:
            s[f"{o}_isy"] = e.get(o)
        for k, v in (yh.get(kod) or {}).items():
            s[k] = v
        if s.get("roe_yahoo") is not None and abs(float(s["roe_yahoo"])) > 5:   # yüzde gelirse orana çevir
            s["roe_yahoo"] = float(s["roe_yahoo"]) / 100
        if not isinstance(s.get("sektor"), str) and s.get("finans_turu") in FINANS_SEKTOR:
            s["sektor"] = FINANS_SEKTOR[s["finans_turu"]]
        s.update(karsilastir(s))
        satirlar.append(s)
    df = pd.DataFrame(satirlar).set_index("kod")
    df["tarih"] = date.today().isoformat()
    return df


# ---------------------------------------------------------------- kayıt ve evrene uygulama

def kaydet(df: pd.DataFrame, yol: Path = CSV) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(yol, encoding="utf-8")


def oku(yol: Path = CSV, bugun: date | None = None, taze_gun: int = TAZE_GUN) -> pd.DataFrame | None:
    """Kaydedilmiş hesap; yoksa ya da eskiyse None (uyarıyla)."""
    if not yol.exists():
        return None
    try:
        df = pd.read_csv(yol, index_col="kod", encoding="utf-8")
    except Exception as e:
        print(f"[uyari] oranlar okunamadı: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    if df.empty or "tarih" not in df:
        return None
    t = pd.to_datetime(df["tarih"], errors="coerce").max()
    bugun = bugun or date.today()
    if pd.isna(t) or (bugun - t.date()).days > taze_gun:
        print(f"[uyari] oranlar.csv eski ({t}); İş Yatırım oranları kullanılacak", file=sys.stderr)
        return None
    return df


def evrene_uygula(ev: pd.DataFrame, hesap: pd.DataFrame | None) -> pd.DataFrame:
    """Evrendeki İş Yatırım oranlarının yerine bizim hesabı koyar (bulunamayan hissede İş Yatırım kalır).

    Eklenenler: <oran>_isy (kaynağın değeri), EK_SUTUNLAR, <oran>_yahoo, fark sütunları, kaynak_durumu,
    oran_kaynak ('hesap' | 'isy'). Sektörü olmayan finans şirketine (ör. KTLEV) tablo formatından sektör verilir.
    """
    from src import kap_denetimi

    ev = ev.copy()
    if hesap is None or hesap.empty:
        ev["oran_kaynak"] = "isy"
        ev["veri_durumu"], ev["veri_notu"] = kap_denetimi.OKUNAMADI, "günlük KAP kontrolü yapılmamış"
        return ev
    h = hesap.reindex(ev.index)
    hesaplandi = h["son_ceyrek"].notna() if "son_ceyrek" in h else pd.Series(False, index=ev.index)
    for o in ORAN_SUTUNLARI:
        if o not in ev:
            ev[o] = pd.NA
        ev[f"{o}_isy"] = ev[o]
        if o in h:
            yeni = pd.to_numeric(h[o], errors="coerce")
            # hesaplandıysa (finans şirketinde tanımsız = boş dahil) bizim değer; hesaplanamadıysa İş Yatırım
            isy = pd.to_numeric(ev[o], errors="coerce")
            ev[o] = yeni.where(hesaplandi, isy)
            if o in ("fk", "pddd", "roe"):
                # Bizim hesap var ama son 12 ay kâr/özkaynak kurulamadıysa (ALBRK: bir yıl önceki çeyrek kaynakta
                # yok, 14.12.2026) boş bırakmak yerine İş Yatırım'ın değeri; tanımsız oranlar (FD/FAVÖK) boş kalır.
                ev[o] = ev[o].where(ev[o].notna(), isy)
    ekler = EK_SUTUNLAR + [c for c in h.columns if c.endswith("_yahoo") or c.startswith("fark_")] + [
        "kaynak_durumu", "kaynak_uyarisi", *VERI_SUTUNLARI]
    for c in ekler:
        if c in h:
            ev[c] = h[c]
    durum = h["veri_durumu"] if "veri_durumu" in h else pd.Series(index=ev.index, dtype=object)
    ev["veri_durumu"] = durum.where(durum.notna(), kap_denetimi.OKUNAMADI)   # kontrol edilmemiş hisse listeye giremez
    if "piyasa_degeri" in h:
        # Oranların hesaplandığı piyasa değeri (TL); adil değerde bugünkü fiyata ölçek için (src/fiyat_olcek.py)
        ev["oran_pd_tl"] = pd.to_numeric(h["piyasa_degeri"], errors="coerce")
    ev["oran_kaynak"] = hesaplandi.map({True: "hesap", False: "isy"})
    if "tarih" in h:
        ev["oran_tarihi"] = h["tarih"]
    if "sektor" in ev and "finans_turu" in h:
        bos = ev["sektor"].isna() & h["finans_turu"].isin(list(FINANS_SEKTOR))
        ev.loc[bos, "sektor"] = h.loc[bos, "finans_turu"].map(FINANS_SEKTOR)
        if "sektor_grubu" in ev:
            ev.loc[bos, "sektor_grubu"] = ev.loc[bos, "sektor"]
    return ev


# ---------------------------------------------------------------- rapor

def _tr(v, n=2) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "–"
    if math.isnan(f):
        return "–"
    return f"{f:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _yuzde(v, n=0) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "–"
    return "–" if math.isnan(f) else "%" + _tr(f * 100, n)


def _not(r) -> str:
    parcalar = [str(r.get(k)) for k in ("kaynak_uyarisi", "oran_notu") if isinstance(r.get(k), str) and r.get(k)]
    return "; ".join(parcalar).replace("|", "/")


def en_buyuk_fark(df: pd.DataFrame) -> pd.Series:
    """Hisse başına göreli oran farklarının (F/K, PD/DD, FD/FAVÖK; İş Yatırım ve Yahoo) en büyüğü."""
    sut = [f"fark_{o}_{k}" for o in ("fk", "pddd", "fd_favok") for k in ("isy", "yahoo") if f"fark_{o}_{k}" in df]
    if not sut:
        return pd.Series(float("nan"), index=df.index)
    return df[sut].apply(pd.to_numeric, errors="coerce").max(axis=1)


def kap_bolumu(df: pd.DataFrame) -> list[str]:
    """Rakamı KAP ile karşılaştırılan hisseler; listeye giremeyenler ve KAP'tan düzeltilenler tek tek."""
    from src import kap_denetimi as kd

    d = df["veri_durumu"].fillna(kd.OKUNAMADI)
    sat = ["## KAP kontrolü", "", "Satış, net kâr, FAVÖK, net borç ve özkaynak şirketin KAP raporuyla karşılaştırıldı (sınır %"
           f"{kd.PAY * 100:.0f}). Tutmayan, boş gelen ya da okunamayan hisse takip listesine ve sepete girmez.", "",
           "Durum: " + ", ".join(f"{k} {v}" for k, v in d.value_counts().items()), ""]
    for baslik, sec in (("Listeye giremeyenler", ~d.isin(kd.KULLANILIR)), ("Rakamı KAP raporundan alınanlar", d.eq(kd.KAPTAN))):
        sat.append(f"**{baslik}:** " + ("; ".join(f"{k} ({n})" for k, n in df.loc[sec, "veri_notu"].items()) or "yok") + ".")
        sat.append("")
    return sat


def markdown(df: pd.DataFrame, simdi: datetime | None = None) -> str:
    simdi = simdi or datetime.now()
    n = len(df)
    hes = df["son_ceyrek"].notna() if "son_ceyrek" in df else pd.Series(False, index=df.index)
    fin = df.get("finans_turu", pd.Series(index=df.index, dtype=object)).fillna("").ne("sanayi") & hes
    sat = [f"# Kaynaklar arası oran farkları – {simdi:%Y-%m-%d}", "",
           "Oranlar İş Yatırım mali tablolarından **bizim tarafımızdan** hesaplandı (tanımlar en altta). İş Yatırım'ın "
           "tarama ekranındaki hazır oranlar ve Yahoo yalnızca kontrol içindir. Eşik: F/K, PD/DD, FD/FAVÖK için %"
           f"{ESIK * 100:.0f} göreli fark, ROE için {ROE_ESIK * 100:.0f} puan. Bilgi amaçlıdır, yatırım tavsiyesi değildir.",
           "", "## Özet", "",
           f"- Hisse: **{n}**, oranı hesaplanan: **{int(hes.sum())}** (finans şirketi {int(fin.sum())}), "
           f"hesaplanamayan: {int((~hes).sum())} (bunlarda İş Yatırım değeri kullanılır).", ""]
    sat += ["| Oran | Karşılaştırılan (İş Y.) | Eşik üstü (İş Y.) | Ortanca fark (İş Y.) | Karşılaştırılan (Yahoo) | "
            "Eşik üstü (Yahoo) | Ortanca fark (Yahoo) |", "|:--|--:|--:|--:|--:|--:|--:|"]
    for o, ad in KARSILASTIRMA.items():
        hucre = []
        for k in ("isy", "yahoo"):
            c = df.get(f"fark_{o}_{k}")
            c = pd.to_numeric(c, errors="coerce") if c is not None else pd.Series(dtype=float)
            fmt = (lambda v: _tr(v * 100, 1) + " puan") if o == "roe" else _yuzde
            hucre += [str(int(c.notna().sum())), str(int((c > _esik(o)).sum())),
                      fmt(c.median()) if c.notna().any() else "–"]
        sat.append(f"| {ad} | " + " | ".join(hucre) + " |")
    durum = df.get("kaynak_durumu", pd.Series(dtype=object)).value_counts()
    sat += ["", "Durum: " + ", ".join(f"{k} {v}" for k, v in durum.items()), ""]
    for o, ad in (("fk", "F/K"), ("pddd", "PD/DD")):
        c = pd.to_numeric(df.get(f"fark_{o}_isy"), errors="coerce") if f"fark_{o}_isy" in df else pd.Series(dtype=float)
        if c.notna().any():
            sat.append(f"- {ad}: bizim hesap İş Yatırım'la {int(c.notna().sum())} hissenin {int((c < 0.01).sum())} "
                       "tanesinde %1'den az farklı.")
    sat.append("")

    if "veri_durumu" in df:
        sat += kap_bolumu(df)

    # Sektör tablosu
    sat += ["## Sektörlere göre", "",
            "| Sektör | Hisse | Hesaplanan | F/K ortanca fark İş Y. | F/K ortanca fark Yahoo | PD/DD ortanca fark İş Y. "
            "| Eşik üstü (herhangi) |", "|:--|--:|--:|--:|--:|--:|--:|"]
    g = df.assign(_sek=df.get("sektor").fillna("diğer") if "sektor" in df else "diğer")
    for sek, p in sorted(g.groupby("_sek"), key=lambda x: -len(x[1])):
        ust = p.get("kaynak_durumu", pd.Series(dtype=object)).isin(["İş Yatırım farklı", "Yahoo farklı",
                                                                     "iki kaynak da farklı"]).sum()
        med = lambda c: _yuzde(pd.to_numeric(p.get(c), errors="coerce").median()) if c in p else "–"
        sat.append(f"| {sek} | {len(p)} | {int(p['son_ceyrek'].notna().sum()) if 'son_ceyrek' in p else 0} | "
                   f"{med('fark_fk_isy')} | {med('fark_fk_yahoo')} | {med('fark_pddd_isy')} | {int(ust)} |")
    sat.append("")

    def tablo(alt: pd.DataFrame, baslik: str, aciklama: str):
        nonlocal sat
        sat += [f"## {baslik}", "", aciklama, ""]
        if alt.empty:
            sat += ["Yok.", ""]
            return
        sat += ["| Hisse | Sektör | Son çeyrek | F/K bizim | F/K İş Y. | F/K Yahoo | Düz. F/K | PD/DD bizim | PD/DD İş Y. "
                "| PD/DD Yahoo | FD/FAVÖK bizim | FD/FAVÖK İş Y. | ROE bizim | ROE İş Y. | Not |",
                "|:--|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|:--|"]
        for kod, r in alt.iterrows():
            sat.append(f"| {kod} | {r.get('sektor') if isinstance(r.get('sektor'), str) else '–'} | "
                       f"{r.get('son_ceyrek') if isinstance(r.get('son_ceyrek'), str) else '–'} | "
                       f"{_tr(r.get('fk'))} | {_tr(r.get('fk_isy'))} | {_tr(r.get('fk_yahoo'))} | {_tr(r.get('duz_fk'))} | "
                       f"{_tr(r.get('pddd'))} | {_tr(r.get('pddd_isy'))} | {_tr(r.get('pddd_yahoo'))} | "
                       f"{_tr(r.get('fd_favok'))} | {_tr(r.get('fd_favok_isy'))} | {_yuzde(r.get('roe'))} | "
                       f"{_yuzde(r.get('roe_isy'))} | {_not(r)} |")
        sat.append("")

    b100 = df[df.get("bist100", pd.Series(False, index=df.index)).fillna(False).astype(bool)]
    fark = en_buyuk_fark(df)
    tablo(b100.loc[fark.reindex(b100.index).sort_values(ascending=False, na_position="last").index],
          "BIST 100: tüm hisseler", "En büyük kaynak farkına göre sıralı (F/K, PD/DD, FD/FAVÖK; İş Yatırım ve Yahoo).")
    disi = df.drop(index=b100.index)
    ust = fark.reindex(disi.index)
    tablo(disi.loc[ust[ust > ESIK].sort_values(ascending=False).index[:60]],
          "BIST 100 dışı: eşik üstü farkı olanlar (en büyük 60)", "")
    tek = pd.to_numeric(df.get("tek_seferlik_pay"), errors="coerce")
    tablo(df.loc[tek[tek.abs() >= TEK_SEFERLIK_ESIK].sort_values(ascending=False).index[:40]],
          "Kârında tek seferlik / esas faaliyet dışı payı yüksek olanlar",
          f"Düzeltme son 12 ay net kârın en az %{TEK_SEFERLIK_ESIK * 100:.0f}'i. Bu hisselerde F/K kârı olduğundan ucuz "
          "gösterir; düzeltilmiş F/K'ya bakın.")
    tablo(df[fin].sort_values("fark_fk_isy", ascending=False, na_position="last") if "fark_fk_isy" in df else df[fin],
          "Finans şirketleri", "Banka, sigorta, finansman/kiralama/faktoring ve finans sektöründeki XI_29 şirketleri. "
          "FD/FAVÖK, net borç ve cari oran tanımsız.")
    yok = df[~hes]
    sat += ["## Oranı hesaplanamayanlar", "",
            (", ".join(f"{k} ({r.get('oran_notu') or 'veri yok'})" for k, r in yok.iterrows()) or "Yok.") + ".", ""]
    sat += ["## Tanımlar", "", "```", "TANIMLAR" + (__doc__ or "").split("TANIMLAR", 1)[-1].split("Kullanım", 1)[0]
            .rstrip(), "```", ""]
    return "\n".join(sat)


def main(argv: list[str] | None = None) -> int:
    from src import evren

    argv = sys.argv[1:] if argv is None else argv
    ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
    kodlar = [a.upper() for a in argv] or None
    from src import kap_denetimi
    kap = kap_denetimi.topla(kodlar or list(map(str, ev.index)))
    df = evren_hesapla(ev, kodlar, kap=kap)
    metin = markdown(df)
    if kodlar:
        print(metin)
        return 0
    kaydet(df)
    yol = KOK / "raporlar" / f"oran_farklari_{date.today().isoformat()}.md"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin + "\n", encoding="utf-8")
    print(f"[oranlar] {len(df)} hisse, hesaplanan {int(df['son_ceyrek'].notna().sum())} -> {CSV} , {yol}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
