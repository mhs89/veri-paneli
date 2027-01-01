"""KAP anlaşma büyüklüğü: yeni iş ilişkisi / sözleşme / ihale bildirimlerindeki tutarın piyasa değerine oranı.

Mustafa'nın isteği (14.12.2026, "KAP tutar oranını ekle"). YALNIZ BİLGİ: puan, takip listesi, sepet değişmez;
fiyat etkisi 25.12.2026'da ölçüldü (DURUM.md): %5'i geçen anlaşma tek başına alım nedeni değil.

    from src import kap_anlasma as ka
    ka.tutar_bul("... 58.600.000 ABD doları tutarında ...")  # (58600000.0, "USD", "…bağlam…")
    ka.oku()                                                # data/kap_anlasma.csv (gizli repo)
    ka.satir_metni(r)                                       # "Anlaşma tutarı = piyasa değerinin %2,1'i …"

Kaynak: KAP'ın herkese açık bildirim sayfaları (kap.org.tr/tr/Bildirim/<no>), yalnız okuma, düşük hızla.
Hisse bildirim listesi KAP'ta yaklaşık son 1 yılı gösterir; geriye doldurma bu kadar gider.
Komut: python -m src.kap_anlasma [--gun 35 | --tam]   (--tam: son 1 yıl)
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "kap_anlasma.csv"
DURUM = KOK / "data" / "kap_anlasma_durum.json"   # son taramanın zamanı (ekranda ve Veri sağlığında yazar)
OZET = KOK / "raporlar" / "kap_anlasma_ozet.txt"
SUTUNLAR = ["no", "tarih", "saat", "kod", "baslik", "tur", "tutar", "para", "kur", "tutar_tl",
            "piyasa_degeri_mn_tl", "oran", "kapanis_once", "kapanis_tarihi", "durum", "baglam", "kontrol", "asama"]
KAP_URL = "https://www.kap.org.tr/tr/Bildirim/{no}"
BASLIK = {"User-Agent": "Mozilla/5.0"}

# Başlığa göre tür; sıra önemli (özelden genele). "Özel Durum Açıklaması (Genel)" alınmaz: çoğu anlaşma değildir.
TURLER = [("Yeni iş ilişkisi", ["yeni iş ilişkisi"]), ("İhale", ["ihale"]), ("Sözleşme", ["sözleşme", "sipariş"])]

_PARA = [  # (kod, desen) sıra önemli: "ABD Doları" "Dolar"dan önce
    ("USD", r"ABD\s+Dolar[ıi]?|Amerikan\s+Dolar[ıi]?|USD|US\$|Dolar[ıi]?|\$"),
    ("EUR", r"Avro|Euro|EUR|€"),
    ("GBP", r"İngiliz\s+Sterlini|Sterlin|GBP|£"),
    ("TL", r"Türk\s+Liras[ıi]|TRY|TL|₺"),
]
_PARA_DESEN = "|".join(f"(?P<{k}>{d})" for k, d in _PARA)
_SAYI = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_OLCEK = r"milyar|milyon|bin"
# "1.880.900.000,- TL", "3.000.000.-EUR" ve "1.060.000 (BirMilyonAltmışBin) USD" yazımları (24.12.2026)
_KUYRUK = r"(?:,-{1,2}|\.-)?"
_YAZIYLA = r"(?:\([^()\d]{3,120}\)\s*)?"
_ONCE_SAYI = re.compile(rf"(?<![\d.,])(?P<sayi>{_SAYI}){_KUYRUK}\s*(?P<olcek>{_OLCEK})?\s*{_YAZIYLA}(?:{_PARA_DESEN})(?![A-Za-zçğıöşüÇĞİÖŞÜ])(?!\s*/)",
                        re.IGNORECASE)
_ONCE_PARA = re.compile(rf"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:{_PARA_DESEN})\s*(?P<sayi>{_SAYI})(?!\d|,\d{{3}})\s*(?P<olcek>{_OLCEK})?",
                        re.IGNORECASE)
_CARPAN = {"milyar": 1e9, "milyon": 1e6, "bin": 1e3}
EN_AZ_TUTAR_TL = 100_000   # bundan küçük "tutar" yanlış okumadır (ör. sayfa numarası)


def _kucuk(m: str) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


HARIC = ["özel durum açıklaması", "esas sözleşme", "sermaye", "halka arz", "genel kurul", "ana sözleşme"]
# İhale sonucu şirkette kalmadıysa (ya da iptal) anlaşma yoktur
IHALE_OLUMSUZ = ["uhdesinde kalmamış", "uhdesinde kalmadı", "uhdemizde kalmamış", "kazanılamamış", "kazanamamış",
                 "ihale iptal", "iptal edilmiştir", "iptal edildiği"]


def tur(baslik: str) -> str | None:
    b = _kucuk(baslik)
    if any(h in b for h in HARIC):
        return None
    for ad, anahtarlar in TURLER:
        if any(a in b for a in anahtarlar):
            return ad
    return None


def _sayi(metin: str) -> float:
    return float(metin.replace(".", "").replace(",", "."))


def _para(m: re.Match) -> str | None:
    return next((k for k, _ in _PARA if m.group(k)), None)


def _tutarlar(metin: str) -> list[tuple[int, float, str]]:
    """Metindeki bütün para tutarları: [(yer, tutar, para)]. İngilizce yazım (EUR 14,900,000) alınmaz."""
    adaylar = []
    for desen in (_ONCE_SAYI, _ONCE_PARA):
        for m in desen.finditer(metin or ""):
            para = _para(m)
            if not para:
                continue
            try:
                deger = _sayi(m.group("sayi")) * _CARPAN.get(_kucuk(m.group("olcek") or ""), 1)
            except ValueError:
                continue
            if deger > 0:
                adaylar.append((m.start(), deger, para))
    return adaylar


def tutar_bul(metin: str) -> tuple[float, str, str] | None:
    """Bildirim metnindeki ilk para tutarı: (tutar, para kodu, kısa bağlam). Yoksa None.

    İlk tutar alınır: bildirimlerde Türkçe metin önce gelir ve ilk tutar çoğunlukla anlaşmanın kendisidir."""
    adaylar = _tutarlar(metin)
    if not adaylar:
        return None
    bas, deger, para = min(adaylar)
    baglam = re.sub(r"\s+", " ", metin[max(0, bas - 80): bas + 60]).strip()
    return deger, para, baglam


def _temizle(t: str) -> str:
    t = (t.replace('\\"', '"').replace("\\n", " ").replace("\\r", " ").replace("\\u003c", "<")
         .replace("\\u003e", ">").replace("\\u0026", "&"))
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))


def bildirim_metni(sayfa: str) -> str:
    """Bildirim sayfasından form ve açıklama metni (Türkçe + İngilizce). Bulunamazsa boş."""
    d = _temizle(sayfa)
    bas = d.find("oda_")
    if bas < 0:
        return ""
    son = re.search(r'\s[0-9a-f]{1,3}:\["\$"', d[bas:])
    return d[bas: bas + (son.start() if son else 8000)][:8000]


# ---------------------------------------------------------------- tutar gerçekten yeni işin tutarı mı

TEMIZ = "temiz"
KONTROL = {   # neden doğrulanamadı -> ekrandaki açıklama
    "gider": "şirketin alacağı değil, ödeyeceği para",
    "ortaklik": "işte ortaklık var, tutarın tamamı şirketin olmayabilir",
    "yatirim": "yatırım harcaması, satış değil",
    "suren_is": "süren bir işin toplamı ya da ek tutarı, yeni iş değil",
    "iptal": "bildirimde iptal ya da fesih geçiyor",
    "on_anlasma": "henüz kesin sözleşme değil",
    "yinelenen": "şirketin daha yeni bir çerçeve sözleşmesi var, aynı işi kapsıyor olabilir",
    "cok_tutar": "bildirimde birbirinden farklı tutarlar var",
}
_KONTROL_DESEN = [(ad, re.compile(desen)) for ad, desen in (
    ("gider", r"futbolcu|basketbolcu|voleybolcu|teknik direktör|oyuncuya"),
    ("iptal", r"feshed|feshi\b|fesih|iptal edil|sona er(?:di|miş)"),
    ("on_anlasma", r"niyet mektub|niyet sözleşme|mutabakat zapt|ön protokol|ön sözleşme|ön anlaşma"),
    ("yatirim", r"yatırım yapıl|tutarında yatırım|yatırım tutar|yatırım bedel|yatırım harca"),
    ("suren_is", r"kesilen fatura|fatura\w* toplam|artışla|(?:iş|keşif) artış|ek sözleşme|zeyil|revize edil"),
    ("ortaklik", r"konsorsiyum|iş ortaklığı|ortak girişim|adi ortaklı"))]


def _alan(metin: str, ad: str) -> str:
    """KAP formundaki tek alanın metni ("oda_<ad>| ..."); yoksa boş."""
    bas = metin.find(f"oda_{ad}|")
    if bas < 0:
        return ""
    son = metin.find("oda_", bas + 4)
    return metin[bas + len(ad) + 5: son if son >= 0 else None]


def aciklama(metin: str) -> str:
    return _alan(metin, "ExplanationTextBlock") or metin


def kontrol(metin: str, tutar_tl: float, kur: dict[str, float]) -> str:
    """Bulunan tutar yeni işin şirkete kalan tutarı mı? 'temiz' ya da KONTROL'deki neden. Kuşkuda temiz denmez.

    24.12.2026: son 30 günün %5'i geçen 22 bildiriminde konsorsiyum toplamı, fabrika yatırımı ve süren işin fatura
    toplamı da "anlaşma" görünüyordu."""
    m = aciklama(metin)
    k = _kucuk(m)
    nitelik = _alan(metin, "NatureOfTheOtherPartyWithWhichNewBusinessRelationWillStart")
    if "(Supplier)" in nitelik and "(Customer)" not in nitelik:
        return "gider"
    pay = tutar_bul(_alan(metin, "ShareOfCompanyInTenderValue"))
    for ad, desen in _KONTROL_DESEN:
        if desen.search(k) and not (ad == "ortaklik" and pay):
            return ad
    for _, deger, para in _tutarlar(m):
        tl = deger * kur[para] if para in kur else None
        if tl and tl >= max(EN_AZ_TUTAR_TL, 0.05 * tutar_tl) and abs(tl / tutar_tl - 1) > 0.10:
            return "cok_tutar"
    return TEMIZ


ASAMA = {"ihale": "ihale, henüz sözleşme yok", "cerceve": "çerçeve sözleşme"}
_IMZALI = re.compile(r"imzalanmış|imzalamış|imzalandı|imza süreci[^.]{0,40}tamamlan|akdedil|sipariş[^.]{0,80}\b(?:al|iletil|ver)\w*mış")


def asama(metin: str) -> str:
    """'cerceve' | 'imzali' | 'ihale' | 'diger': ihale kazanmak sözleşme imzalamak değildir."""
    k = _kucuk(aciklama(metin))
    if _IMZALI.search(k):
        return "cerceve" if re.search(r"çerçeve (?:\w+ )?(?:sözleşme|anlaşma)", k) else "imzali"
    return "ihale" if "ihale" in k else "diger"


def _yeniden(is_, deneme: int = 4, bekle: float = 2.0):
    """KAP yoğunlukta istek reddedebilir: artan beklemeyle yeniden dener; son hatayı yükseltir."""
    for i in range(deneme):
        try:
            return is_()
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(bekle * 2 ** i)


def _getir(no: str, istemci=None, deneme: int = 4) -> str:
    import httpx
    c = istemci or httpx.Client(headers=BASLIK, timeout=10 if deneme == 1 else 25, follow_redirects=True)

    def al():
        r = c.get(KAP_URL.format(no=no))
        r.raise_for_status()
        if "oda_" not in r.text:  # hata sayfası 200 dönebilir
            raise RuntimeError("bildirim metni yok")
        return r.text
    return _yeniden(al, deneme=deneme)


def kurlar(baslangic: pd.Timestamp, paralar: tuple[str, ...] = ("USD", "EUR", "GBP")) -> dict[str, pd.Series]:
    """Günlük döviz/TL kapanışları (Yahoo). TL için kur 1."""
    import yfinance as yf
    sonuc = {}
    for para, sembol in (("USD", "USDTRY=X"), ("EUR", "EURTRY=X"), ("GBP", "GBPTRY=X")):
        if para not in paralar:
            continue
        try:
            df = yf.download(sembol, start=(baslangic - pd.Timedelta(days=10)).strftime("%Y-%m-%d"),
                             progress=False, auto_adjust=False)
            s = df["Close"]
            s = s.iloc[:, 0] if isinstance(s, pd.DataFrame) else s
            s.index = pd.to_datetime(s.index).tz_localize(None)
            sonuc[para] = s.dropna()
        except Exception as e:
            print(f"[uyari] kur {para}: {type(e).__name__}: {e}", file=sys.stderr)
    return sonuc


def _son_deger(seri: pd.Series | None, an: pd.Timestamp) -> tuple[float | None, pd.Timestamp | None]:
    if seri is None or seri.empty:
        return None, None
    s = seri[seri.index <= an]
    return (float(s.iloc[-1]), s.index[-1]) if len(s) else (None, None)


def kapanis_once(fiyat: pd.Series | None, zaman: datetime) -> tuple[float | None, pd.Timestamp | None]:
    """Bildirimden önceki son kapanış: seans kapanışından (18:00) önceki bildirimde bir önceki günün kapanışı."""
    if fiyat is None or fiyat.empty:
        return None, None
    gun = pd.Timestamp(zaman.date())
    sinir = gun if zaman.hour >= 18 else gun - pd.Timedelta(days=1)
    return _son_deger(fiyat, sinir)


def hesapla(b: dict, metin: str, kur: dict[str, pd.Series], pd_mn_simdi: float | None,
            fiyat: pd.Series | None) -> dict:
    """Tek bildirimin kaydı. b: {no, kod, baslik, zaman(datetime)}.

    Piyasa değeri (bildirimden önceki kapanışta) = bugünkü piyasa değeri × kapanış_önce / son kapanış
    (düzeltilmiş fiyatla; bedelsiz bölünmeyi hesaba katar, bedelli artırımdaki pay sayısı değişimini katmaz)."""
    z = b["zaman"]
    kayit = {"no": str(b["no"]), "tarih": z.strftime("%Y-%m-%d"), "saat": z.strftime("%H:%M"), "kod": b["kod"],
             "baslik": b["baslik"], "tur": tur(b["baslik"]), "durum": "tamam"}
    if not metin:
        return {**kayit, "durum": "sayfa_okunamadi"}
    kayit["asama"] = asama(metin)
    if kayit["tur"] == "İhale" and any(a in _kucuk(metin) for a in IHALE_OLUMSUZ):
        return {**kayit, "durum": "ihale_olumsuz"}
    bulunan = tutar_bul(metin)
    if not bulunan:
        return {**kayit, "durum": "tutar_yok"}
    tutar, para, baglam = bulunan
    pay = tutar_bul(_alan(metin, "ShareOfCompanyInTenderValue"))   # ortak girilen ihalede şirketin payı
    if pay:
        tutar, para = pay[:2]
    kayit.update(tutar=tutar, para=para, baglam=baglam[:150])
    kur_deger = 1.0 if para == "TL" else _son_deger(kur.get(para), pd.Timestamp(z.date()))[0]
    if kur_deger is None:
        return {**kayit, "durum": "kur_yok"}
    tutar_tl = tutar * kur_deger
    kayit.update(kur=round(kur_deger, 4), tutar_tl=round(tutar_tl))
    if tutar_tl < EN_AZ_TUTAR_TL:
        return {**kayit, "durum": "tutar_supheli"}
    kurlar_o_gun = {"TL": 1.0} | {p: v for p, s in kur.items() if (v := _son_deger(s, pd.Timestamp(z.date()))[0])}
    kayit.update(kontrol=kontrol(metin, tutar_tl, kurlar_o_gun))
    once, once_t = kapanis_once(fiyat, z)
    if once is not None:
        kayit.update(kapanis_once=round(once, 4), kapanis_tarihi=once_t.strftime("%Y-%m-%d"))
    if pd_mn_simdi is None or once is None or fiyat is None or fiyat.empty:
        return {**kayit, "durum": "pd_yok"}
    pd_mn = pd_mn_simdi * once / float(fiyat.iloc[-1])
    kayit.update(piyasa_degeri_mn_tl=round(pd_mn, 1), oran=round(tutar_tl / (pd_mn * 1e6), 6))
    return kayit


def canli(no: str, kod: str, baslik: str, zaman: datetime, pd_mn_simdi: float | None,
          fiyat: pd.Series | None) -> dict:
    """Kayda henüz girmemiş tek bildirim (uygulamada, son günler için): sayfayı okur, yalnız gereken kuru alır."""
    try:
        metin = bildirim_metni(_getir(no, deneme=1))  # uygulamada tek deneme: sayfa beklemesin
    except Exception:
        metin = ""
    bulunan = tutar_bul(metin)
    kur = kurlar(pd.Timestamp(zaman.date()), (bulunan[1],)) if bulunan and bulunan[1] != "TL" else {}
    return hesapla({"no": no, "kod": kod, "baslik": baslik, "zaman": zaman}, metin, kur, pd_mn_simdi, fiyat)


# ---------------------------------------------------------------- kayıt dosyası

def oku(yol: Path = DOSYA) -> pd.DataFrame:
    if not yol.exists():
        return pd.DataFrame(columns=SUTUNLAR)
    df = pd.read_csv(yol, dtype={"no": str, "kod": str})
    return df.reindex(columns=[*SUTUNLAR, *(c for c in df.columns if c not in SUTUNLAR)])


YARIM = ("sayfa_okunamadi", "kur_yok", "pd_yok")   # kaynak yanıt vermediği için eksik kalan satır; sonraki koşuda yeniden denenir


def kaydet(yeni: list[dict], yol: Path = DOSYA) -> pd.DataFrame:
    """Eskiyle birleştirir; aynı bildirim no varsa yenisi geçerli. Tarihe göre sıralı yazar."""
    eski = oku(yol)
    if len(eski):   # bu kez eksik kalan satır, önceden tam okunmuş kaydı silmesin
        okunmus = set(eski.loc[~eski["durum"].isin(YARIM), "no"].astype(str))
        yeni = [k for k in yeni if k["durum"] not in YARIM or str(k["no"]) not in okunmus]
    df = pd.concat([eski, pd.DataFrame(yeni, columns=SUTUNLAR)], ignore_index=True) if yeni else eski
    df = df.drop_duplicates("no", keep="last").sort_values(["tarih", "saat", "no"]).reindex(columns=SUTUNLAR)
    yol.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(yol, index=False)
    return df


# ---------------------------------------------------------------- gösterim

def _tr(x: float, basamak: int = 1) -> str:
    return f"{x:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tutar_metni(tutar: float, para: str) -> str:
    for esik, ek in ((1e9, "mlr"), (1e6, "mn")):
        if tutar >= esik:
            return f"{_tr(tutar / esik, 1)} {ek} {para}"
    return f"{_tr(tutar, 0)} {para}"


def oran_metni(oran: float) -> str:
    return f"%{_tr(oran * 100, 2 if oran < 0.01 else 1)}"


def satir_metni(r) -> str | None:
    """'Anlaşma tutarı = piyasa değerinin %2,1 (58,6 mn USD ≈ 2,5 mlr TL)'. Oran yoksa nedenini söyler."""
    get = r.get if isinstance(r, dict) else (lambda k, v=None: r[k] if k in r and pd.notna(r[k]) else v)
    oran, tutar, para = get("oran"), get("tutar"), get("para")
    if get("kontrol") in KONTROL and tutar is not None and pd.notna(tutar):
        return f"Bildirimdeki tutar {tutar_metni(tutar, para)}: {KONTROL[get('kontrol')]}"
    if oran is not None and pd.notna(oran):
        ek = f" ({tutar_metni(tutar, para)}" + (f" ≈ {tutar_metni(get('tutar_tl'), 'TL')})" if para != "TL" else ")")
        return f"Anlaşma tutarı = piyasa değerinin {oran_metni(oran)}{ek}"
    durum = get("durum")
    if durum == "tutar_yok":
        return "Anlaşma tutarı bildirimde okunamadı"
    if tutar is not None and pd.notna(tutar):
        return f"Anlaşma tutarı {tutar_metni(tutar, para)} (piyasa değerine oranlanamadı)"
    return None


def hisse_kayitlari(df: pd.DataFrame, kod: str, gun: int = 365) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=SUTUNLAR)
    sinir = (pd.Timestamp.today() - pd.Timedelta(days=gun)).strftime("%Y-%m-%d")
    s = df[(df["kod"] == kod) & (df["tarih"] >= sinir)]
    s = s[s["baslik"].map(lambda b: tur(b) is not None) & (s["durum"] != "ihale_olumsuz")]
    return s.sort_values(["tarih", "saat"], ascending=False)


BUYUK_GUN, BUYUK_ESIK = 30, 0.05


def buyukler(df: pd.DataFrame, bugun: date | None = None) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Son 30 günde piyasa değerinin %5'ini geçen anlaşmalar: (doğrulananlar, tutarı doğrulanamayanlar, tutarı okunamayan
    bildirim sayısı). Aynı şirketin aynı tutarlı bildirimleri (önce ihale, sonra sözleşme) tek satır, sonuncusu."""
    d = pd.DataFrame(df).reindex(columns=SUTUNLAR)
    sinir = ((bugun or date.today()) - timedelta(days=BUYUK_GUN)).isoformat()
    d = d[(d["tarih"].astype(str) >= sinir) & (d["durum"] != "ihale_olumsuz")]
    d = d[d["baslik"].map(lambda b: tur(str(b)) is not None).astype(bool)].sort_values(["tarih", "saat"])
    d["oran"] = pd.to_numeric(d["oran"], errors="coerce")
    tam = d[(d["durum"] == "tamam") & d["kontrol"].notna() & d["oran"].notna()]
    buyuk = tam[tam["oran"] > BUYUK_ESIK].drop_duplicates(["kod", "para", "tutar"], keep="last").sort_values("oran", ascending=False)
    cerceve = buyuk[(buyuk["kontrol"] == TEMIZ) & (buyuk["asama"] == "cerceve")].sort_values(["tarih", "saat"])
    buyuk.loc[cerceve.index[cerceve.duplicated("kod", keep="last")], "kontrol"] = "yinelenen"   # toplam ikinci kez sayılmasın
    temiz = buyuk["kontrol"] == TEMIZ
    return buyuk[temiz], buyuk[~temiz], len(d) - len(tam)


def son_tarama(yol: Path = DURUM) -> str | None:
    """Kaydın KAP'tan en son yenilendiği gün (YYYY-AA-GG)."""
    try:
        return json.loads(yol.read_text(encoding="utf-8"))["tarih"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def no_bul(url: str | None) -> str | None:
    m = re.search(r"/Bildirim/(\d+)", url or "")
    return m.group(1) if m else None


# ---------------------------------------------------------------- toplu iş (Actions)

SAYAC: dict[str, int] = {}
PARCA = 150


def _say(ad: str) -> None:
    SAYAC[ad] = SAYAC.get(ad, 0) + 1


def _liste(gun: int) -> list[dict]:
    """Bütün şirketlerin son `gun` gündeki özel durum açıklamaları, KAP'ın bildirim sorgusundan.

    24.12.2026'ya kadar günlük iş genel akış sayfasını okuyordu (yalnız günün son bildirimleri: yeni anlaşmaların çoğu
    kayda girmiyordu), cumartesi işi de hisse hisse soruyordu (116 hissenin listesi alınamıyordu). Sorgu okunamazsa iş
    hata verir: eksik liste tam sayılmaz."""
    bit = datetime.now().date()
    a, sonuc = bit - timedelta(days=gun), []
    while a <= bit:
        b = min(a + timedelta(days=11), bit)
        sonuc += _liste_sor(a, b)
        a = b + timedelta(days=1)
    return sonuc


def _liste_sor(bas: date, bit: date) -> list[dict]:
    import httpx

    from src.kap_denetimi import LISTE_URL

    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers={**BASLIK, "Content-Type": "application/json", "Accept": "application/json",
                                                       "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                       json={"fromDate": bas.isoformat(), "toDate": bit.isoformat(), "mkkMemberOidList": [],
                             "disclosureClass": "ODA", "subjectList": []})
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list):
            raise ValueError(f"KAP listesi beklenmeyen yanıt: {str(j)[:80]}")
        return j
    time.sleep(1)
    j = _yeniden(al, deneme=6)
    if len(j) >= 2000 and bit > bas:   # KAP bir sorguda en çok 2000 satır verir
        orta = bas + (bit - bas) // 2
        return _liste_sor(bas, orta) + _liste_sor(orta + timedelta(days=1), bit)
    return [{"kodlar": [k.strip() for k in str(x["stockCodes"]).split(",") if k.strip()], "baslik": str(x.get("subject") or "").strip(),
             "url": KAP_URL.format(no=x["disclosureIndex"]), "tarih_saat": str(x["publishDate"])}
            for x in j if str(x.get("stockCodes") or "").strip()]


def _zaman(s: str) -> datetime | None:
    for bicim in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            return datetime.strptime(s[:19].strip(), bicim)
        except ValueError:
            continue
    return None


def adaylar(ham: list[dict], bilinen: set[str]) -> list[dict]:
    sonuc, gorulen = [], set()
    for x in ham:
        no, z = no_bul(x.get("url")), _zaman(x.get("tarih_saat") or "")
        if not no or not z or no in bilinen or no in gorulen or not tur(x.get("baslik")):
            continue
        gorulen.add(no)
        sonuc.append({"no": no, "kod": x["kod"], "baslik": x["baslik"], "zaman": z})
    return sonuc


BEKLE_DK = (1, 3, 10, 20, 40)   # kaynak yanıt vermezse denemeler arası dakika (toplam 74); iş 170 dakikaya kadar sürebilir
EN_AZ_PD = 450                  # İş Yatırım bundan az hissenin piyasa değerini verdiyse yanıt yarımdır (olağanı 600 dolayı)


def _kaynak(ad: str, al):
    """Kaynağı alır; alınamazsa uzun aralıklarla yeniden dener. Sonunda da olmazsa hata verir: kayda hiçbir şey yazılmaz,
    ekranda son sağlam kayıt kendi tarihiyle kalır (18.12 ve 24.12.2026'da ilk zaman aşımında duruyordu)."""
    for i, dk in enumerate((*BEKLE_DK, None)):
        try:
            return al()
        except Exception as e:
            if dk is None:
                raise RuntimeError(f"{ad} {i + 1} denemede de alınamadı, kayıt değiştirilmedi") from e
            print(f"[uyari] {ad}: {type(e).__name__}: {str(e)[:120]}; {dk} dk sonra yeniden denenecek", file=sys.stderr)
            _say(f"{ad} yeniden denendi")
            time.sleep(dk * 60)


def _tam_kurlar(baslangic: pd.Timestamp) -> dict[str, pd.Series]:
    k = kurlar(baslangic)
    eksik = [p for p in ("USD", "EUR", "GBP") if k.get(p) is None or k[p].empty]
    if eksik:
        raise ValueError(f"kur yok: {', '.join(eksik)}")
    return k


def _tam_piyasa_degerleri() -> dict[str, float]:
    p = _piyasa_degerleri()
    if len(p) < EN_AZ_PD:
        raise ValueError(f"yarım yanıt, yalnız {len(p)} hisse")
    return p


def _piyasa_degerleri() -> dict[str, float]:
    from src.evren import _ekran
    ham = _ekran("market_cap")
    from borsapy._providers.isyatirim_screener import get_screener_provider
    kimlik = get_screener_provider().CRITERIA_MAP.get("market_cap")
    sutun = next(c for c in (f"criteria_{kimlik}", "market_cap") if c in ham.columns)
    s = pd.to_numeric(ham.set_index("symbol")[sutun], errors="coerce").dropna()
    return s[(s > 0) & ~s.index.duplicated()].to_dict()


def calistir(gun: int = 35, tam: bool = False, yeniden: bool = False) -> dict:
    from src.veri import fiyat_gecmisi, gercek_fiyat

    # Kaynaklar önce, eksiksiz alınır; kayda ancak hepsi geldikten sonra dokunulur
    pdler = _kaynak("İş Yatırım", _tam_piyasa_degerleri)
    ham = _kaynak("KAP listesi", lambda: _liste(365 if tam else gun))
    if not ham:
        raise RuntimeError("KAP listesi boş geldi, kayıt değiştirilmedi")
    eski = oku()
    gecerli = eski["baslik"].map(lambda b: tur(b) is not None) if len(eski) else pd.Series(dtype=bool)
    if len(eski) and not gecerli.all():  # tür kuralı daraldıysa eski satırları ayıkla
        eski = eski[gecerli]
        eski.to_csv(DOSYA, index=False)
    if yeniden:
        eski = eski.iloc[0:0]
    for x in ham:   # birden çok kodlu şirkette (ör. ISATR, ISBTR, ISCTR) piyasa değeri bilinen kod
        x["kod"] = next((k for k in x["kodlar"] if k in pdler), x["kodlar"][0])
    # Okunamayanlar, kuru ya da piyasa değeri eksik kalanlar ve tutarı henüz kontrol edilmemiş eski satırlar yeniden okunur
    eksik = eski["durum"].isin(YARIM) | (eski["durum"].isin(["tamam", "tutar_yok", "tutar_supheli"]) & eski["asama"].isna())
    bilinen = set(eski.loc[~eksik, "no"].astype(str))
    liste = adaylar(ham, bilinen)
    print(f"aday bildirim: {len(liste)} (taranan {len(ham)})")
    if not liste:
        df = kaydet([])
        return ozet_yaz(df, 0, len(ham), tam)
    kur = _kaynak("döviz kuru", lambda: _tam_kurlar(pd.Timestamp(min(b["zaman"] for b in liste).date())))
    fiyatlar = {}
    for kod in sorted({b["kod"] for b in liste}):
        try:
            fiyatlar[kod] = _yeniden(lambda: gercek_fiyat(fiyat_gecmisi(kod, "2y"), kod)["Close"], deneme=2)   # geçmiş piyasa değeri
        except Exception:
            fiyatlar[kod] = None
    def isle(b):
        try:
            metin = bildirim_metni(_getir(b["no"]))  # her istek yeni bağlantı: ortak bağlantı kopuyordu
        except Exception as e:
            _say(f"sayfa_{type(e).__name__}")
            metin = ""
        time.sleep(1.0)
        return hesapla(b, metin, kur, pdler.get(b["kod"]), fiyatlar.get(b["kod"]))

    yeni: list[dict] = []
    with ThreadPoolExecutor(max_workers=2) as h:
        for i in range(0, len(liste), PARCA):  # parça parça kaydet: iş yarıda kesilse de okunan kalır
            parca = list(h.map(isle, liste[i:i + PARCA]))
            yeni += parca
            kaydet(parca)
            print(f"{min(i + PARCA, len(liste))}/{len(liste)} bildirim işlendi")
    df = oku()
    return ozet_yaz(df, len(yeni), len(ham), tam)


def ozet_yaz(df: pd.DataFrame, yeni: int, taranan: int, tam: bool) -> dict:
    durum = df["durum"].value_counts().to_dict() if len(df) else {}
    oran = pd.to_numeric(df.get("oran"), errors="coerce").dropna() if len(df) else pd.Series(dtype=float)
    o = {"toplam": len(df), "yeni": yeni, "taranan": taranan, "durum": durum,
         "tur": df["tur"].value_counts().to_dict() if len(df) else {},
         "oran_ortanca": float(oran.median()) if len(oran) else None,
         "oran_5_ustu": int((oran >= 0.05).sum()), "oran_20_ustu": int((oran >= 0.20).sum()),
         "ilk_tarih": df["tarih"].min() if len(df) else None}
    b_temiz, b_kuskulu, b_okunamayan = buyukler(df)
    satirlar = [
        f"KAP anlaşma kaydı ({datetime.now():%d.%m.%Y %H:%M}, {'tam tarama' if tam else 'günlük'}). Kaynak: kap.org.tr "
        f"bildirim sayfaları; kur Yahoo; piyasa değeri İş Yatırım × fiyat oranı.",
        f"Kayıtta {o['toplam']} bildirim (ilk {o['ilk_tarih']}); bu koşuda yeni {yeni}, taranan bildirim {taranan}.",
        f"Tür: {o['tur']}",
        f"Durum: {durum} (tutar_yok = metinde tutar okunamadı). Erişim: {SAYAC or 'hatasız'}",
        f"Oran ortancası: {oran_metni(o['oran_ortanca']) if o['oran_ortanca'] is not None else '-'}; "
        f"%5 ve üstü {o['oran_5_ustu']}, %20 ve üstü {o['oran_20_ustu']}. Son {BUYUK_GUN} günde %5'i geçen: {len(b_temiz)} "
        f"doğrulandı, {len(b_kuskulu)} doğrulanamadı; tutarı okunamayan {b_okunamayan}.",
        "Yalnız bilgi; puan/takip listesi/sepet değişmez. Fiyat etkisi 25.12.2026'da ölçüldü: tek başına alım nedeni değil.",
        "Yatırım tavsiyesi değildir.",
    ]
    OZET.parent.mkdir(parents=True, exist_ok=True)
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    DURUM.write_text(json.dumps({"tarih": f"{datetime.now():%Y-%m-%d}", "saat": f"{datetime.now():%H:%M}"}), encoding="utf-8")
    OZET.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print("\n".join(satirlar))
    return o


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--gun", type=int, default=35)
    a.add_argument("--tam", action="store_true")
    a.add_argument("--yeniden", action="store_true", help="kayıttakileri de yeniden oku (kural değişince)")
    g = a.parse_args()
    calistir(gun=g.gun, tam=g.tam, yeniden=g.yeniden)
