"""Sektör karşılaştırmalı şirket raporu ve "kriterlerimize uyuyor mu" kontrolü.

Kaynaklar (borsapy üzerinden):
- İş Yatırım gelişmiş hisse arama: sektör üyeleri ve tüm piyasanın F/K, PD/DD, FD/FAVÖK, ROE değerleri
- İş Yatırım mali tablolar: özkaynak, finansal borç, nakit, cari oran, kâr
- src.metrikler + src.temel_skor: bizim skor kartımız

Kullanım:
    python -m src.sirket_raporu THYAO      # raporu ekrana yazar
"""
from __future__ import annotations

import math
import re
import functools
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

import pandas as pd
import yaml

from src import carpan_gecmisi

KOK = Path(__file__).resolve().parent.parent
AYARLAR_YOLU = KOK / "config" / "arayuz.yaml"

# İş Yatırım tarama kriteri kimlikleri (borsapy CRITERIA_MAP ile aynı)
ORAN_KRITERLERI = {
    "fk": ("28", -1000, 10000),
    "pddd": ("30", -100, 1000),
    "fd_favok": ("29", -100, 1000),
    "roe": ("422", -200, 500),
    "piyasa_degeri": ("8", 0, 50_000_000),  # mn TL
    "temettu": ("33", 0, 100),
}
FIYAT_KRITERI = ("7", "0", "1000000", "False")

ORAN_ADLARI = {
    "fk": "F/K", "pddd": "PD/DD", "fd_favok": "FD/FAVÖK", "roe": "Özkaynak kârlılığı (ROE, %)",
    "piyasa_degeri": "Piyasa değeri (mn TL)", "temettu": "Temettü verimi (%)",
}


def ayarlari_oku(yol: Path = AYARLAR_YOLU) -> dict:
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------- yardımcılar

def normalize(metin: str) -> str:
    """Türkçe karakterleri sadeleştirip karşılaştırılabilir hale getirir."""
    tablo = str.maketrans("İIıŞşĞğÜüÖöÇç", "iiissgguuoocc")
    return re.sub(r"[^a-z0-9]", "", str(metin).translate(tablo).lower())


def normalize_metin(metin: str) -> str:
    """Türkçe karakterleri sadeleştirir, boşlukları korur ('TÜRK HAVA' -> 'turk hava')."""
    tablo = str.maketrans("İIıŞşĞğÜüÖöÇç", "iiissgguuoocc")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", str(metin).translate(tablo).lower())).strip()


def _sayi(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _bol(a, b) -> float | None:
    a, b = _sayi(a), _sayi(b)
    if a is None or not b:
        return None
    return a / b


# ---------------------------------------------------------------- sektör ve oranlar

def _saglayici():
    from borsapy._providers.isyatirim_screener import get_screener_provider

    return get_screener_provider()


def sektorler() -> list[dict]:
    """[{'id': '0001', 'name': 'Bankacılık'}, ...]"""
    return [s for s in _saglayici().get_sectors() if s.get("id") and s.get("name")]


def sektor_uyeleri(sektor_id: str) -> pd.DataFrame:
    sonuc = _saglayici().screen(criterias=[FIYAT_KRITERI], sector=sektor_id)
    df = pd.DataFrame(sonuc or [], columns=None)
    if df.empty:
        return pd.DataFrame(columns=["symbol", "name"])
    return df[["symbol", "name"]].drop_duplicates("symbol")


def deger_sutunu(df: pd.DataFrame, kriter_id: str) -> str | None:
    """Tek kriterli bir aramada değeri taşıyan sütunu bulur (sütun adı kaynağa göre değişebiliyor)."""
    adaylar = [c for c in df.columns if str(c).startswith("criteria_")]
    for c in adaylar:
        if str(c) == f"criteria_{kriter_id}" or str(c).endswith(f"_{kriter_id}"):
            return c
    sayisal = [c for c in adaylar if pd.to_numeric(df[c], errors="coerce").notna().any()]
    return sayisal[-1] if len(sayisal) == 1 else (sayisal[-1] if sayisal else None)


def piyasa_oranlari() -> pd.DataFrame:
    """Tüm BIST için F/K, PD/DD, FD/FAVÖK, ROE, piyasa değeri, temettü (index: hisse kodu).

    Her oran ayrı istenir: bir oranı boş olan hisse (ör. bankada FD/FAVÖK) diğerlerinden düşmesin.
    """
    prov = _saglayici()
    parcalar = []
    for ad, (kid, alt, ust) in ORAN_KRITERLERI.items():
        try:
            df = pd.DataFrame(prov.screen(criterias=[(kid, str(alt), str(ust), "False")]) or [])
        except Exception as e:  # tek oran gelmezse rapor yine çıkar
            print(f"[uyari] {ad} oranı alınamadı: {e}", file=sys.stderr)
            continue
        if df.empty:
            continue
        sutun = deger_sutunu(df, kid)
        if sutun is None:
            continue
        s = pd.to_numeric(df.set_index("symbol")[sutun], errors="coerce").rename(ad)
        parcalar.append(s[~s.index.duplicated()])
    return pd.concat(parcalar, axis=1) if parcalar else pd.DataFrame()


def sektor_bul(kod: str, ipucu: str | None = None, liste: list[dict] | None = None,
               uyeler_fn=None) -> tuple[str | None, pd.DataFrame]:
    """Hissenin İş Yatırım sektörünü ve sektördeki tüm şirketleri döndürür.

    `ipucu` (KAP sektör adı) benzer bir İş Yatırım sektörüne denk gelirse önce o denenir.
    """
    liste = liste if liste is not None else sektorler()
    uyeler_fn = uyeler_fn or sektor_uyeleri
    kod = kod.upper()
    if ipucu:
        n = normalize(ipucu)
        liste = sorted(liste, key=lambda s: 0 if (normalize(s["name"]) in n or n in normalize(s["name"])) else 1)
    for s in liste:
        try:
            uyeler = uyeler_fn(s["id"])
        except Exception:
            continue
        if kod in set(uyeler["symbol"]):
            return s["name"], uyeler
    return None, pd.DataFrame(columns=["symbol", "name"])


def tek_kaynak(oranlar: pd.DataFrame, evren_df: pd.DataFrame | None) -> pd.DataFrame:
    """F/K, PD/DD, FD/FAVÖK ve ROE'yi taramayla aynı kaynaktan alır: evrendeki değer (src/oranlar.py'nin son 12 ay
    hesabı, yoksa İş Yatırım). Hem şirket hem emsaller aynı hattan gelir (TTKOM analizi, 12.12.2026)."""
    if evren_df is None or evren_df.empty or oranlar is None or oranlar.empty:
        return oranlar
    o = oranlar.copy()
    ortak = o.index.intersection(evren_df.index)
    for ad, carpan in (("fk", 1.0), ("pddd", 1.0), ("fd_favok", 1.0), ("roe", 100.0)):   # rapor ROE'yi yüzde tutar
        if ad not in evren_df:
            continue
        yeni = pd.to_numeric(evren_df.loc[ortak, ad], errors="coerce") * carpan
        if ad not in o:
            o[ad] = float("nan")
        o.loc[ortak, ad] = yeni.where(yeni.notna(), pd.to_numeric(o.loc[ortak, ad], errors="coerce"))
    return o


def eksi_ozkaynak(oranlar: pd.DataFrame) -> pd.Series:
    """PD/DD'si eksi, yani özkaynağı eksi satırlar. Orada kârlılık (kâr / özkaynak) anlamsızdır: zarar edenin oranı artı,
    kâr edeninki eksi çıkar (NETAS %31, 28.12.2026)."""
    if "pddd" not in oranlar:
        return pd.Series(False, index=oranlar.index)
    return pd.to_numeric(oranlar["pddd"], errors="coerce") <= 0


def sektor_medyanlari(oranlar: pd.DataFrame) -> dict[str, float | None]:
    """Sektör medyanı. F/K, PD/DD, FD/FAVÖK'te zarar eden/negatif değerler hariç tutulur."""
    sonuc = {}
    for ad in ORAN_KRITERLERI:
        if ad not in oranlar:
            sonuc[ad] = None
            continue
        s = oranlar[ad].dropna()
        if ad in ("fk", "pddd", "fd_favok"):
            s = s[s > 0]
        if ad == "roe":
            s = s[~eksi_ozkaynak(oranlar).loc[s.index]]
        sonuc[ad] = float(s.median()) if len(s) else None
    return sonuc


# ---------------------------------------------------------------- mali tablolar

# Banka / finans / sigorta tablolarındaki madde numarası: "XVI. ", "16.1 ", "   13.1 ", "III - ", "A- ", "1.1- "
_NUMARA = re.compile(r"^\s*(?:[IVXL]+\s*[.\-]|[A-Z]\s*-|\d+(?:\.\d+)*\s*[.\-]?)\s*(?=\S)")


def kalem(df: pd.DataFrame, *adaylar: str, topla: bool = False, sutun: int = 0) -> float | None:
    """Mali tablodan bir kalemin değerini bulur. Önce tam eşleşme, sonra 'ile başlayan'; bulunamazsa
    aynısını madde numarası atılmış adlarla dener (banka tablosunda '16.1 Ödenmiş Sermaye').

    topla=True: aynı adlı tüm satırları toplar (ör. kısa + uzun vadeli 'Finansal Borçlar').
    """
    if df is None or df.empty or sutun >= len(df.columns):
        return None
    adlar = [normalize(i) for i in df.index]
    sade = [normalize(_NUMARA.sub("", str(i))) for i in df.index]
    col = df.iloc[:, sutun]
    for kural, liste in (("tam", adlar), ("baslar", adlar), ("tam", sade), ("baslar", sade)):
        for aday in adaylar:
            n = normalize(aday)
            idx = [i for i, a in enumerate(liste) if (a == n if kural == "tam" else a.startswith(n))]
            degerler = [_sayi(col.iloc[i]) for i in idx]
            degerler = [d for d in degerler if d is not None]
            if degerler:
                return sum(degerler) if topla else degerler[0]
    return None


def donem_coz(sutun) -> tuple[int, int] | None:
    """'2026Q3' -> (2026, 3). Çeyrek sütunu değilse None."""
    m = re.fullmatch(r"(\d{4})Q([1-4])", str(sutun))
    return (int(m[1]), int(m[2])) if m else None


def ceyreklestir(degerler: list[float | None], sutunlar, nominal: bool = False) -> list[float | None]:
    """İş Yatırım çeyreklik gelir/nakit tablolarında değerler yıl başından birikimlidir
    (Q2 = 6 aylık, Q3 = 9 aylık, Q4 = yıllık). Her çeyreği yalnızca o çeyreğe ait tutara çevirir:
    Qn − Q(n−1) (aynı yıl). Önceki çeyreği olmayan dönem None olur. Sütunlar çeyrek değilse dokunmaz.

    TMS 29 dönemi (2023Q4 sonrası): her rapor kendi dönem sonunun TL'siyle yazıldığı için Q(n−1) önce
    TÜFE oranıyla Qn sonunun TL'sine taşınır (src/tms29.tek_ceyrek). Basit çıkarma tek çeyrek satış ve kârı
    %8-19 şişkin gösteriyordu (en çok 4. çeyrekte). TÜFE yüklenmemişse eski basit hesap kullanılır.
    nominal: enflasyon muhasebesi uygulamayan şirket (df.attrs['nominal'], src/nominal.py): düz fark.
    """
    from src import tms29

    donemler = [donem_coz(c) for c in sutunlar]
    if not donemler or any(d is None for d in donemler):
        return list(degerler)
    seri = {tms29.anahtar(*d): v for d, v in zip(donemler, degerler)}
    if nominal:
        seri["_nominal"] = True
    return [tms29.tek_ceyrek(seri, *d) for d in donemler]


def _seri(df: pd.DataFrame, *adaylar: str, adet: int = 4) -> list[float]:
    if df is None or df.empty:
        return []
    out = []
    for i in range(min(adet, len(df.columns))):
        v = kalem(df, *adaylar, sutun=i)
        if v is not None:
            out.append(v)
    return out


def bilanco_ozeti(bilanco: pd.DataFrame, gelir_yillik: pd.DataFrame | None = None,
                  gelir_ceyrek: pd.DataFrame | None = None, banka: bool = False) -> dict:
    """Mali tablolardan rapor için gereken rakamlar (TL)."""
    o: dict = {"donem": str(bilanco.columns[0]) if bilanco is not None and len(bilanco.columns) else None}
    o["toplam_varlik"] = kalem(bilanco, "TOPLAM VARLIKLAR", "Toplam Aktifler", "AKTİF TOPLAMI")
    o["ozkaynak"] = kalem(bilanco, "Özkaynaklar", "ÖZKAYNAKLAR", "Toplam Özkaynaklar")
    o["ana_ortaklik_ozkaynak"] = kalem(bilanco, "Ana Ortaklığa Ait Özkaynaklar")
    o["ozkaynak_1y_once"] = kalem(bilanco, "Özkaynaklar", "ÖZKAYNAKLAR", "Toplam Özkaynaklar", sutun=4)
    if not banka:
        o["donen_varlik"] = kalem(bilanco, "Dönen Varlıklar")
        o["kv_yukumluluk"] = kalem(bilanco, "Kısa Vadeli Yükümlülükler")
        o["nakit"] = kalem(bilanco, "Nakit ve Nakit Benzerleri")
        o["finansal_yatirim"] = kalem(bilanco, "Finansal Yatırımlar") or 0.0  # ilk satır: kısa vadeli
        o["finansal_borc"] = kalem(bilanco, "Finansal Borçlar", topla=True)
        kv_fb = kalem(bilanco, "Finansal Borçlar")   # ilk satır: kısa vadeli (İş Yatırım düzeni)
        if kv_fb is not None and o["finansal_borc"] and 0 <= kv_fb <= o["finansal_borc"]:
            o["kv_finansal_borc"] = kv_fb
            o["kv_borc_payi"] = kv_fb / o["finansal_borc"]   # yalnız bilgi satırı, puana girmez (13.12.2026)
        if o["finansal_borc"] is not None and o["nakit"] is not None:
            o["net_borc"] = o["finansal_borc"] - o["nakit"] - (o["finansal_yatirim"] or 0)
        o["cari_oran"] = _bol(o["donen_varlik"], o["kv_yukumluluk"])
        o["net_borc_ozkaynak"] = _bol(o.get("net_borc"), o["ozkaynak"])
        o["borc_ozkaynak"] = _bol(o["finansal_borc"], o["ozkaynak"])
    o["ozkaynak_orani"] = _bol(o["ozkaynak"], o["toplam_varlik"])
    if o["ozkaynak"] and o["ozkaynak_1y_once"]:
        o["ozkaynak_buyume_1y"] = o["ozkaynak"] / o["ozkaynak_1y_once"] - 1

    if gelir_yillik is not None and not gelir_yillik.empty:
        o["yil"] = str(gelir_yillik.columns[0])
        satis = _seri(gelir_yillik, "Satış Gelirleri", "Hasılat", adet=2)
        net = _seri(gelir_yillik, "Ana Ortaklık Payları", "DÖNEM KARI (ZARARI)", "Net Dönem Karı", adet=2)
        if satis:
            o["satis"] = satis[0]
        if len(satis) == 2 and satis[1]:
            o["satis_buyume"] = satis[0] / satis[1] - 1
        if net:
            o["net_kar"] = net[0]
        if len(net) == 2 and net[1]:
            o["net_kar_onceki"] = net[1]
        if satis and net and satis[0]:
            o["net_marj"] = net[0] / satis[0]
    if gelir_ceyrek is not None and not gelir_ceyrek.empty and not banka:
        ham = [kalem(gelir_ceyrek, "FAALİYET KARI (ZARARI)", "Esas Faaliyet Karı", "Net Faaliyet Kar/Zararı",
                     sutun=i) for i in range(len(gelir_ceyrek.columns))]
        fk = [v for v in ceyreklestir(ham, gelir_ceyrek.columns, bool(gelir_ceyrek.attrs.get("nominal"))) if v is not None][:4]
        if fk:
            o["faaliyet_kari_son4"] = fk
    return o


GRUP_SANAYI, GRUP_FINANS, GRUP_FINANS_DIGER = "XI_29", "UFRS", "XI_29K"
# İş Yatırım'da "UFRS" = konsolide OLMAYAN (solo), "UFRS_K" = konsolide UFRS (kart sayfası etiketi, tanı 14.12.2026).
# Diğer hisseler gibi bankalar/sigortalar da önce konsolide; yoksa (ör. VAKBN) solo.
GRUP_FINANS_K = "UFRS_K"
BANKA_GRUPLARI = (GRUP_FINANS_K, GRUP_FINANS)
FINANS_GRUPLARI = (GRUP_FINANS_K, GRUP_FINANS, GRUP_FINANS_DIGER)
CEYREK_ADEDI = 12
_UZUN_ONBELLEK: dict = {}
_UZUN_SURE = 6 * 3600
# Başarısız istekler de kısa süre hatırlanır: İş Yatırım bir hisse için hata verirken (ör. ASTOR, 10.12.2026)
# aynı tablo her bölüm için 3 format x 2 yol yeniden isteniyor, her deneme 30 sn'ye kadar sürebiliyordu.
_HATA_SURE = 20 * 60
_GRUP_HATA: dict = {}  # (kod, grup) -> (zaman, hata metni)


def _grup_hatali_mi(kod: str | None, grup: str, saat=None) -> str | None:
    import time

    if not isinstance(kod, str):
        return None
    kayit = _GRUP_HATA.get((kod.upper(), grup))
    if kayit and (saat or time.time)() - kayit[0] < _HATA_SURE:
        return kayit[1]
    return None


def _istek_hatasi_mi(hata: Exception) -> bool:
    """İsteğin kendisi başarısız (ağ, zaman aşımı, sunucu reddi). 'Bu formatta veri yok' yanıtı sayılmaz."""
    adlar = {c.__name__ for c in type(hata).__mro__}
    return bool(adlar & {"APIError", "RateLimitError", "HTTPError", "TimeoutException", "TimeoutError",
                         "ConnectionError", "JSONDecodeError"})


def _grup_hatasi_kaydet(kod: str | None, grup: str, hata: Exception, saat=None) -> None:
    import time

    if isinstance(kod, str) and _istek_hatasi_mi(hata):
        _GRUP_HATA[(kod.upper(), grup)] = ((saat or time.time)(), type(hata).__name__)


def _grup_sirasi(banka: bool) -> tuple[str, ...]:
    return ((GRUP_FINANS_K, GRUP_FINANS, GRUP_SANAYI, GRUP_FINANS_DIGER) if banka
            else (GRUP_SANAYI, GRUP_FINANS_K, GRUP_FINANS, GRUP_FINANS_DIGER))


def istenecek_donemler(simdi, adet: int) -> list[tuple[int, int]]:
    """İstenecek [(yıl, ay)], en yeni ilk. borsapy ile aynı takvim, tek fark: yıl sonu tablosu Mart yerine Şubat başında
    istenir (erken açıklayanların bilançosu bir ay beklemesin). Kaynakta henüz olmayan dönem boş gelir ve atılır."""
    y, ay = simdi.year, simdi.month
    y, a = ((y - 1, 9) if ay == 1 else (y - 1, 12) if ay <= 5 else (y, 3) if ay <= 8 else (y, 6) if ay <= 11 else (y, 9))
    out = []
    while len(out) < adet:
        out.append((y, a))
        y, a = (y, a - 3) if a > 3 else (y - 1, 12)
    return out


def uzun_ceyrekler(kod: str, grup: str, adet: int = CEYREK_ADEDI) -> pd.DataFrame:
    """İş Yatırım'dan `adet` çeyreklik tablo (en yeni ilk sütunda).

    Kaynak tek istekte en çok 4 dönem verir (borsapy de 4 döndürür); 4'erli istekleri yan yana ekler.
    Tablo; bilanço, gelir ve nakit akışını birlikte içerir. Değerler gelir/nakitte birikimlidir.
    """
    import time

    anahtar = (kod.upper(), grup, adet)
    kayit = _UZUN_ONBELLEK.get(anahtar)
    if kayit and time.time() - kayit[0] < _UZUN_SURE:
        return kayit[1].copy()
    onceki = _grup_hatali_mi(kod, grup)
    if onceki:
        raise RuntimeError(f"{kod} {grup}: az önce {onceki} verdi, {_HATA_SURE // 60} dk yeniden denenmez")
    from datetime import datetime

    from borsapy._providers.isyatirim import get_isyatirim_provider

    p = get_isyatirim_provider()
    donemler = istenecek_donemler(datetime.now(), adet)
    parcalar: list[pd.DataFrame] = []
    for i in range(0, len(donemler), 4):
        try:
            df = p._fetch_financial_table(symbol=kod.upper(), table_name="", financial_group=grup,
                                          periods=donemler[i:i + 4])
        except Exception as e:
            if not parcalar:  # ilk istek bile gelmediyse bu format bu hisse için bir süre denenmez
                _grup_hatasi_kaydet(kod, grup, e)
                raise
            break
        if df is None or df.empty:
            break
        parcalar.append(df)
    if not parcalar:
        sonuc = pd.DataFrame()
    else:
        # Aynı adlı kalemler (kısa/uzun vadeli 'Finansal Borçlar') olduğu için ad + kaçıncı tekrar ile eşlenir.
        # Kalem listesi yıldan yıla değişse de (katılım bankası ALBRK, tanı 14.12.2026) eski dönemler kaybolmaz;
        # önceden liste farklıysa ilk 4 çeyrekte kalınıyor, reel kâr büyümesi hesaplanamıyordu.
        def _anahtarli(d):
            ad = pd.Series([str(i) for i in d.index])
            return d.set_axis(pd.MultiIndex.from_arrays([ad, ad.groupby(ad).cumcount()]), axis=0)
        ilk = _anahtarli(parcalar[0])
        sonuc = pd.concat([ilk] + [_anahtarli(d).reindex(ilk.index) for d in parcalar[1:]], axis=1)
        sonuc.index = parcalar[0].index
        sonuc = sonuc.loc[:, ~sonuc.columns.duplicated()].dropna(axis=1, how="all")
    from src import nominal, tms29
    sonuc = nominal.tabloyu_duzelt(kod, grup, sonuc)   # enflasyon muhasebesi uygulamayanlar: KAP'taki rakamlar
    if tms29.yuklu_mu() or not nominal.listede_mi(kod):   # TÜFE gelmediyse yıl sonu boş kaldı: saklama, yeniden dene
        _UZUN_ONBELLEK[anahtar] = (time.time(), sonuc)
    return sonuc.copy()


def tablo_getir(ticker, tur: str, ceyreklik: bool, banka: bool) -> tuple[pd.DataFrame, str | None, str | None]:
    """Mali tabloyu getirir; bir tablo formatı boş dönerse sıradakini dener.

    İş Yatırım'da sanayi şirketleri XI_29, bankalar UFRS_K (konsolide; yoksa UFRS solo), diğer finans şirketleri (katılım/tasarruf finansman,
    faktoring, leasing…) XI_29K formatındadır. Çeyreklikte 12 çeyrek istenir (kaynak birikimli verir;
    çeyreğe çevirmek için `ceyreklestir`). Dönüş: (tablo, kullanılan_format, hata_metni).
    """
    from src import nominal

    fn = {"bilanco": ticker.get_balance_sheet, "gelir": ticker.get_income_stmt, "nakit": ticker.get_cashflow}[tur]
    kod = getattr(ticker, "_symbol", None)
    hatalar = []
    for grup in _grup_sirasi(banka):
        onceki = _grup_hatali_mi(kod, grup)
        if onceki:  # bu format bu hisse için az önce hata verdi: yeniden 30 sn beklenmez
            hatalar.append(f"{grup}: {onceki} (önbellekte)")
            continue
        if ceyreklik and isinstance(kod, str):
            try:
                df = uzun_ceyrekler(kod, grup)
                if not df.empty:
                    return df, grup, None
            except Exception as e:  # özel yol bozulursa borsapy'nin kendi (4 çeyreklik) yoluna düş
                print(f"[uyari] {kod} {grup} uzun çeyrek: {type(e).__name__}: {e}", file=sys.stderr)
        try:
            df = fn(quarterly=ceyreklik, financial_group=grup)
            if isinstance(df, pd.DataFrame) and not df.empty:
                return (nominal.tabloyu_duzelt(kod, grup, df) if isinstance(kod, str) else df), grup, None
            hatalar.append(f"{grup}: boş")
        except Exception as e:
            hatalar.append(f"{grup}: {type(e).__name__}")
            _grup_hatasi_kaydet(kod, grup, e)
    return pd.DataFrame(), None, "; ".join(hatalar)


def mali_tablolar(kod: str, banka: bool) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    import borsapy as bp

    t = bp.Ticker(kod)
    sonuc = []
    for tur, ceyrek in (("bilanco", True), ("gelir", False), ("gelir", True)):
        df, _, hata = tablo_getir(t, tur, ceyrek, banka)
        if hata:
            print(f"[uyari] {kod} mali tablo ({tur}): {hata}", file=sys.stderr)
        sonuc.append(df)
    return tuple(sonuc)


# ---------------------------------------------------------------- yorum

@dataclass
class Madde:
    baslik: str
    durum: str          # iyi | orta | zayif | bilinmiyor
    metin: str


def _yuzde(v: float | None, isaret: bool = False) -> str:
    if v is None:
        return "–"
    return f"%{v*100:+.0f}".replace("%+", "+%").replace("%-", "-%") if isaret else f"%{v*100:.0f}"


def _tl(v: float | None) -> str:
    if v is None:
        return "–"
    a = abs(v)
    if a >= 1e9:
        s = f"{v/1e9:,.1f} milyar TL"
    elif a >= 1e6:
        s = f"{v/1e6:,.0f} milyon TL"
    else:
        s = f"{v:,.0f} TL"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _sayi_metni(v: float | None, basamak: int = 1) -> str:
    return "–" if v is None else f"{v:.{basamak}f}".replace(".", ",")


EKSI_OZKAYNAK = "Özkaynağı eksi"
EKSI_HUCRE = "özkaynak eksi"


def oran_yorumu(ad: str, deger: float | None, medyan: float | None, esik: float) -> Madde:
    etiket = ORAN_ADLARI[ad]
    if deger is None:
        return Madde(etiket, "bilinmiyor", "Veri alınamadı.")
    if ad == "fk" and deger <= 0:
        return Madde(etiket, "zayif", f"{etiket}: Zararda. Şirket son 12 ayda zarar etmiş, bu oran anlamlı değil.")
    if ad == "fd_favok" and deger <= 0:
        return Madde(etiket, "zayif", f"{etiket} {_sayi_metni(deger)}: FAVÖK'ü negatif, bu oran anlamlı değil.")
    if ad == "pddd" and deger <= 0:     # eksi oran "sektöre göre ucuz" sayılıyordu (NETAS, 28.12.2026)
        return Madde(etiket, "zayif", f"{etiket}: {EKSI_OZKAYNAK}. Borçları varlıklarından fazla, bu oran anlamlı değil.")
    if medyan is None:
        return Madde(etiket, "bilinmiyor", f"{etiket} {_sayi_metni(deger)}; sektör ortalaması hesaplanamadı.")
    fark = deger / medyan - 1
    if ad == "pddd" and deger < 1:
        ek = " Piyasa değeri, defterdeki özkaynağının altında."
    else:
        ek = ""
    if fark <= -esik:
        return Madde(etiket, "iyi", f"{etiket} {_sayi_metni(deger)}, sektör ortalaması {_sayi_metni(medyan)}. Sektöre göre {_yuzde(-fark)} daha ucuz.{ek}")
    if fark >= esik:
        return Madde(etiket, "zayif", f"{etiket} {_sayi_metni(deger)}, sektör ortalaması {_sayi_metni(medyan)}. Sektöre göre {_yuzde(fark)} daha pahalı.{ek}")
    return Madde(etiket, "orta", f"{etiket} {_sayi_metni(deger)}, sektör ortalaması {_sayi_metni(medyan)}. Sektörle aynı seviyede.{ek}")


def _kademe(deger: float | None, iyi: float, orta: float, yuksek_iyi: bool) -> str:
    if deger is None:
        return "bilinmiyor"
    if yuksek_iyi:
        return "iyi" if deger >= iyi else ("orta" if deger >= orta else "zayif")
    return "iyi" if deger <= iyi else ("orta" if deger <= orta else "zayif")


FINANS_SEKTORLERI = ("Banka", "Sigorta", "Aracı kurum", "Finansal kiralama/faktoring", "Yatırım ortaklığı")
# FAVÖK'ün anlamlı olmadığı sektörler (adil_aralik.FAVOKSUZ ile aynı + GYO): FD/FAVÖK yorumlanmaz.
FAVOKSUZ_SEKTORLER = FINANS_SEKTORLERI + ("Holding", "GYO")


def gyo_mu(sektor) -> bool:
    """GYO'da F/K değerleme kazancıyla (ve vergi istisnasıyla) şişer; yalnız bilgi olarak gösterilir (13.12.2026)."""
    t = str(sektor or "").replace("İ", "i").replace("I", "ı").lower()
    return "gyo" in t or "gayrimenkul yatırım" in t


def gyo_fk_maddesi(deger: float | None) -> Madde:
    etiket = ORAN_ADLARI["fk"]
    sayi = "Zararda" if deger is not None and deger <= 0 else _sayi_metni(deger)
    return Madde(etiket, "bilinmiyor", f"{etiket} {sayi}: yalnız bilgi. GYO'larda kâr büyük ölçüde gayrimenkul "
                                       "değer artışından gelir, F/K yanıltır; değerlemede PD/DD esas alınır.")


def oran_kriterleri(r) -> tuple[str, ...]:
    """Raporda yorumlanan çarpanlar. Akıl sağlığı denetimi (09.12.2026): aracı kurum, faktoring ve yatırım
    ortaklığında FD/FAVÖK "sektöre göre %90 ucuz" diye yorumlanıyordu."""
    return ("fk", "pddd") if r.banka or r.sektor in FAVOKSUZ_SEKTORLER else ("fk", "pddd", "fd_favok")
ENFLASYON_KIYASI_SEKTORLERI = ("Banka", "Sigorta")


def bilanco_yorumu(b: dict, roe: float | None, roe_medyan: float | None, enflasyon: float,
                   esikler: dict, banka: bool, sektor: str | None = None) -> list[Madde]:
    """roe ve roe_medyan YÜZDE gelir (İş Yatırım: 25 = %25). ROE–enflasyon kıyası yalnızca bankalarda ve
    sigortalarda yapılır: TMS 29 uygulayan şirketlerde özkaynak enflasyona göre şiştiği için yanıltıcıdır.
    Finans şirketlerinde (sigorta, aracı kurum, faktoring) cari oran anlamlı değildir."""
    finans = banka or sektor in FINANS_SEKTORLERI
    maddeler = []

    # Özkaynak
    oo = b.get("ozkaynak_orani")
    durum = _kademe(oo, esikler["ozkaynak_orani"]["iyi"], esikler["ozkaynak_orani"]["orta"], True)
    if banka and oo is not None:
        durum = "orta"  # bankalarda özkaynak/aktif doğal olarak düşüktür
    metin = f"Özkaynak {_tl(b.get('ozkaynak'))}"
    if oo is not None:
        metin += f"; varlıkların {_yuzde(oo)}'i özkaynakla finanse ediliyor"
    if b.get("ozkaynak_buyume_1y") is not None:
        metin += f"; son 1 yılda {_yuzde(b['ozkaynak_buyume_1y'], True)} değişti (enflasyon beklentisi {_yuzde(enflasyon)})"
    if banka:
        metin += ". Bankalarda bu oran doğal olarak düşüktür; asıl ölçü sermaye yeterlilik oranıdır"
    maddeler.append(Madde("Özkaynak", durum, metin + "."))

    # Borç: finans şirketlerinde (aracı kurum, faktoring, sigorta, yatırım ortaklığı) borç ve nakit işin kendisidir
    # (müşteri varlıkları, fonlama); "net nakit / borç yükü" sanayi ölçütü yanıltır (denetim 09.12.2026).
    if not finans:
        nbo = b.get("net_borc_ozkaynak")
        if b.get("net_borc") is not None and b["net_borc"] < 0:
            maddeler.append(Madde("Borç durumu", "iyi", f"Net nakit pozisyonunda: nakit ve yatırımlar finansal borçtan {_tl(-b['net_borc'])} fazla."))
        elif nbo is not None:
            d = _kademe(nbo, esikler["net_borc_ozkaynak"]["iyi"], esikler["net_borc_ozkaynak"]["orta"], False)
            aciklama = {"iyi": "borç yükü düşük", "orta": "borç yükü orta", "zayif": "borç yükü yüksek"}[d]
            maddeler.append(Madde("Borç durumu", d, f"Net finansal borç {_tl(b.get('net_borc'))}, özkaynağın {_yuzde(nbo)}'i kadar; {aciklama}."))
        else:
            maddeler.append(Madde("Borç durumu", "bilinmiyor", "Finansal borç veya nakit kalemi okunamadı."))
        kvp = b.get("kv_borc_payi")
        if kvp is not None and maddeler and maddeler[-1].baslik == "Borç durumu" and b.get("finansal_borc"):
            maddeler[-1].metin += f" Finansal borcun {_yuzde(kvp)}'i bir yıl içinde ödenecek (kısa vadeli)."
        co = b.get("cari_oran")
        d = _kademe(co, esikler["cari_oran"]["iyi"], esikler["cari_oran"]["orta"], True)
        aciklama = {"iyi": "kısa vadeli borçlarını rahat öder", "orta": "kısa vadeli borçlarını karşılıyor ama tampon az",
                    "zayif": "kısa vadeli borçları dönen varlıklarından fazla", "bilinmiyor": "hesaplanamadı"}[d]
        maddeler.append(Madde("Kısa vadeli ödeme gücü", d, f"Cari oran {_sayi_metni(co, 2)}: {aciklama}."))

    # Kârlılık
    if roe is not None:
        r = roe / 100
        rm = roe_medyan / 100 if roe_medyan is not None else None
        metin = f"Özkaynak kârlılığı (ROE) {_yuzde(r)}"
        if rm is not None:
            metin += f", sektör ortalaması {_yuzde(rm)}"
        if banka or sektor in ENFLASYON_KIYASI_SEKTORLERI:
            d = "iyi" if r >= enflasyon + 0.05 else ("orta" if r >= enflasyon - 0.05 else "zayif")
            metin += f". Enflasyon beklentisi {_yuzde(enflasyon)}; ROE bunun {'üstünde' if r > enflasyon else 'altında'}."
        elif rm is not None:
            d = "iyi" if r >= rm + 0.05 else ("orta" if r >= rm - 0.05 else "zayif")
            metin += (f". Sektörün {'üstünde' if r > rm else 'altında'} (enflasyon muhasebesi nedeniyle ROE enflasyonla "
                      "kıyaslanmaz).")
        else:
            d = "iyi" if r >= 0.15 else ("orta" if r > 0 else "zayif")
            metin += "."
        maddeler.append(Madde("Kârlılık", d, metin))
    net = b.get("net_kar")
    if net is not None:
        d = "iyi" if net > 0 and (b.get("net_kar_onceki") is None or net >= b["net_kar_onceki"]) else ("orta" if net > 0 else "zayif")
        metin = f"{b.get('yil', 'Son yıl')} net kâr {_tl(net)}"
        if b.get("net_kar_onceki") is not None:
            metin += f" (önceki yıl {_tl(b['net_kar_onceki'])})"
        if b.get("satis_buyume") is not None:
            metin += f"; satışlar {_yuzde(b['satis_buyume'], True)} değişti (nominal)"
        maddeler.append(Madde("Kâr ve satışlar", d, metin + "."))
    fk4 = b.get("faaliyet_kari_son4") or []
    if fk4:
        zarar = sum(1 for v in fk4 if v < 0)
        maddeler.append(Madde("Son 4 çeyrek faaliyet kârı", "iyi" if zarar == 0 else "zayif",
                              "Son 4 çeyreğin hepsinde faaliyet kârı var." if zarar == 0 else f"Son 4 çeyreğin {zarar} tanesinde faaliyet zararı var."))
    return maddeler


# ---------------------------------------------------------------- kriter kontrolü

GRUP_ACIKLAMA = {
    "p_degerleme": "Değerleme (ucuzluk)", "p_kalite": "Kârlılık ve kalite", "p_bilanco": "Bilanço sağlamlığı", "p_trend_goreceli_guc": "Trend / BIST100'e göre güç",
    "p_asagi_yon_riski": "Düşük risk", "p_fon_yabanci_akisi": "Fon / yabancı akışı", "p_kurum_hedef_revizyon": "Kurum hedef revizyonu", "p_makro_sektor": "Sektör trendi",
}


def kriter_karari(skor_sonucu: dict, esikler: dict) -> tuple[str, str]:
    """(durum, açıklama). durum: uygun | sinirda | uygun_degil | elendi | veri_yok"""
    neden = skor_sonucu.get("elenme_nedeni") or ""
    if skor_sonucu.get("on_filtre") and skor_sonucu.get("skor") is None and neden:
        return "veri_yok", f"{neden}; güvenilir karar verilemiyor."
    if not skor_sonucu.get("on_filtre"):
        return "elendi", f"Ön filtreden geçemedi: {skor_sonucu.get('elenme_nedeni') or 'neden belirtilmedi'}."
    skor, kapsam = skor_sonucu.get("skor"), skor_sonucu.get("veri_kapsami") or 0
    if skor is None or kapsam < esikler["min_veri_kapsami"]:
        return "veri_yok", f"Verilerin yalnızca %{kapsam*100:.0f}'i gelebildi; güvenilir karar verilemiyor."
    if skor >= esikler["uygun_skor"]:
        return "uygun", f"Skor {skor:.2f} / 5. Eşik {esikler['uygun_skor']}; kriterlerimize uyuyor."
    if skor >= esikler["sinirda_skor"]:
        return "sinirda", f"Skor {skor:.2f} / 5. Uygun eşiği {esikler['uygun_skor']}; sınırda, izlemeye değer."
    return "uygun_degil", f"Skor {skor:.2f} / 5. Eşik {esikler['uygun_skor']}; kriterlerimize uymuyor."


# ---------------------------------------------------------------- rapor

@dataclass
class Rapor:
    kod: str
    ad: str | None = None
    sektor: str | None = None
    banka: bool = False
    oranlar: dict = field(default_factory=dict)
    medyanlar: dict = field(default_factory=dict)
    sektor_tablosu: pd.DataFrame = field(default_factory=pd.DataFrame)
    sektor_sira: dict = field(default_factory=dict)
    bilanco: dict = field(default_factory=dict)
    oran_maddeleri: list[Madde] = field(default_factory=list)
    bilanco_maddeleri: list[Madde] = field(default_factory=list)
    skor: dict = field(default_factory=dict)
    karar: tuple[str, str] = ("veri_yok", "")
    metrik: dict = field(default_factory=dict)
    uyarilar: list[str] = field(default_factory=list)
    sektor_kaynak: str = ""
    alt_sektor: str | None = None   # asıl işe göre alt grup (config/alt_sektor.yaml); kıyas bu grupla yapılır
    medyan_kaynak: str = ""   # sektör ortalamasının hangi emsallerden hesaplandığı


def endeks_emsalleri(kod: str) -> tuple[str | None, pd.DataFrame]:
    """İş Yatırım sektörü bulunamazsa yedek: BIST sektör endeksinin üyeleri, endeks yoksa aynı sektör grubu."""
    bos = pd.DataFrame(columns=["symbol", "name"])
    try:
        from src import evren, sektor_durumu

        ad, endeks = sektor_durumu.sektor_bul(kod)
        harita = None
        if not ad:  # sektör endeksinde yoksa elle / şirket adından eşleme (yalnızca sektör kıyası için)
            from src import sektor_eslesme

            try:
                import borsapy as bp

                adlar = {str(r["ticker"]).upper(): str(r.get("name") or "") for _, r in bp.companies().iterrows()}
            except Exception:
                adlar = {}
            harita = sektor_eslesme.tamamla(evren.sektor_haritasi(), adlar, [kod])
            ad, endeks = harita.get(kod.upper()), None
        if not ad:
            return None, bos
        if endeks:
            uyeler = set(evren.endeks_uyeleri(endeks))
        else:  # sektör endeksi yoksa aynı sektör grubundaki tüm hisseler
            uyeler = {k for k, v in (harita or evren.sektor_haritasi()).items() if v == ad}
        uyeler = sorted(uyeler | {kod.upper()})
        if len(uyeler) < 2:
            return None, bos
        return ad, pd.DataFrame({"symbol": uyeler, "name": [None] * len(uyeler)})
    except Exception as e:
        print(f"[uyari] {kod} sektör endeksi yedeği: {e}", file=sys.stderr)
        return None, bos


def sektor_tablosu(kod: str, uyeler: pd.DataFrame, oranlar: pd.DataFrame, adet: int) -> pd.DataFrame:
    t = uyeler.set_index("symbol").join(oranlar, how="left")
    if "piyasa_degeri" in t:
        t = t.sort_values("piyasa_degeri", ascending=False)
    ust = t.head(adet)
    if kod in t.index and kod not in ust.index:
        ust = pd.concat([ust, t.loc[[kod]]])
    return ust


@functools.lru_cache(maxsize=1)
def _kap_adlari() -> dict[str, str]:
    """KAP şirket adları (bir kez indirilir). Testlerde ağa çıkılmaz."""
    if "pytest" in sys.modules:
        return {}
    try:
        import borsapy as bp

        return {str(r["ticker"]).strip().upper(): str(r.get("name") or "").strip() for _, r in bp.companies().iterrows()}
    except Exception:
        return {}


def sirket_adi_doldur(t: pd.DataFrame, adlar=None) -> pd.DataFrame:
    """Sektör tablosunda boş (yok, None ya da '') şirket adlarını KAP listesinden doldurur."""
    t = t.copy()
    if "name" not in t:
        t["name"] = None
    bos = t["name"].isna() | (t["name"].astype(str).str.strip().isin(["", "None", "nan"]))
    if bos.any():
        if adlar is None:
            adlar = _kap_adlari()
        elif callable(adlar):   # ad listesi yalnız gerekirse indirilsin
            adlar = adlar() or _kap_adlari()
        t.loc[bos, "name"] = [adlar.get(str(k).upper()) or None for k in t.index[bos]]
    return t


def sektor_tablosu_bicimle(t: pd.DataFrame) -> pd.DataFrame:
    """Rapor (markdown) için: zarar eden şirkette F/K 'Zararda' yazılır, sayılar 2 basamak."""
    t = t.copy()
    for c in t.columns:
        if c != "name" and pd.api.types.is_numeric_dtype(t[c]):
            t[c] = t[c].round(2)
    if "fk" in t:
        t["fk"] = [("Zararda" if pd.notna(v) and v <= 0 else v) for v in t["fk"]]
    return t


def rapor_guncelle(r):
    """Önbellekteki eski rapor nesnesini bugünkü Rapor sınıfına taşır; yeni alanlar varsayılanla dolar.

    Hazır veri paketi bellekte 30 dk tutulur. Kod güncellenince modül yeniden yüklenir ama bellekteki raporlar eski
    sınıfın nesnesi kalır ve yeni alan (ör. alt_sektor) okununca AttributeError verir (12.12.2026, KTLEV)."""
    if isinstance(r, Rapor):
        return r
    try:
        alanlar = {f.name for f in fields(Rapor)}
        return Rapor(**{k: v for k, v in vars(r).items() if k in alanlar})
    except Exception:
        return r


ALT_SEKTOR_MIN_EMSAL = 1  # hisse dışında oranı olan en az 1 şirket yoksa BIST sektörüyle kıyaslanır


def kisa_alt_sektor(ad: str | None) -> str | None:
    """'Elektrik ekipmanı (trafo, şalt, pano, kablo)' -> 'Elektrik ekipmanı' (başlık şeridi için)."""
    return ad.split(" (")[0].strip() if isinstance(ad, str) else None


def alt_sektor_emsalleri(kod: str, uyeler: pd.DataFrame, oranlar: pd.DataFrame,
                         alt: dict[str, str] | None = None) -> tuple[pd.DataFrame, str | None]:
    """Şirketin asıl işine göre emsalleri (config/alt_sektor.yaml). BIST sektörü geniş olabilir: ASTOR (trafo, şalt)
    resmi sınıfta "Metal eşya, makine"dedir; burada trafo ve elektrik ekipmanı üreticileriyle kıyaslanır.
    Hisse alt grupta değilse ya da grupta oranı olan yeterli şirket yoksa BIST sektör üyeleri aynen döner.
    Yalnızca rapordaki oran kıyası içindir; skor ve tarama BIST sektörünü kullanmaya devam eder."""
    if alt is None:
        from src import adil_aralik as aa

        alt = aa.alt_sektor_haritasi()
    grup = alt.get(kod)
    if not grup or oranlar is None or oranlar.empty:
        return uyeler, None
    digerleri = [k for k, g in alt.items() if g == grup and k != kod and k in oranlar.index]
    if len(digerleri) < ALT_SEKTOR_MIN_EMSAL:
        return uyeler, None
    adlar = dict(zip(uyeler["symbol"], uyeler["name"])) if not uyeler.empty and "name" in uyeler else {}
    kodlar = [kod] + digerleri
    return pd.DataFrame({"symbol": kodlar, "name": [adlar.get(k) for k in kodlar]}), grup


EMSAL_BUYUKLUK_KAT = 10.0
EMSAL_MIN = 3


def benzer_buyuklukte_emsaller(kod: str, tum: pd.DataFrame, adet: int) -> tuple[pd.DataFrame, str]:
    """Sektör ortalaması için emsaller: piyasa değeri şirketin 1/10'u ile 10 katı arasındakiler; bunlar
    3'ten azsa sektörün en büyük `adet` şirketi (sektör tablosunda gösterilenler).

    Akıl sağlığı denetimi (09.12.2026): ortalama tüm sektörden alınınca TUPRS 200 kat, THYAO 38 kat, MPARK 46 kat
    küçük şirketlerle kıyaslanıyordu; "sektöre göre %90 ucuz" gibi yorumlar bu yüzden yanıltıcıydı.
    """
    digerleri = tum.drop(index=kod, errors="ignore")
    if "piyasa_degeri" not in tum or kod not in tum.index or pd.isna(tum.at[kod, "piyasa_degeri"]) \
            or tum.at[kod, "piyasa_degeri"] <= 0:
        return digerleri, f"Sektör ortalaması: sektördeki {len(digerleri)} şirket."
    pdg = float(tum.at[kod, "piyasa_degeri"])
    p = pd.to_numeric(digerleri["piyasa_degeri"], errors="coerce")
    yakin = digerleri[(p >= pdg / EMSAL_BUYUKLUK_KAT) & (p <= pdg * EMSAL_BUYUKLUK_KAT)]
    if len(yakin) >= EMSAL_MIN:
        return yakin, (f"Sektör ortalaması: piyasa değeri şirketin 1/10'u ile 10 katı arasındaki "
                       f"{len(yakin)} şirket ({', '.join(map(str, yakin.index[:8]))}{'…' if len(yakin) > 8 else ''}).")
    buyuk = digerleri.loc[p.sort_values(ascending=False).index[:adet]]
    return buyuk, (f"Sektör ortalaması: benzer büyüklükte yeterli şirket yok; sektörün en büyük {len(buyuk)} şirketi "
                   f"({', '.join(map(str, buyuk.index[:8]))}{'…' if len(buyuk) > 8 else ''}).")


SEKTOR_MIN_SIRKET = 5   # gruptaki şirket (kendisi dahil) bundan azsa "sektöre göre ucuz" ve sıra yazılmaz
KENDI_GECMIS = {"fk": "fk_tarihsel_ort", "fd_favok": "fd_favok_tarihsel_ort"}   # son 5 yıl, src/carpan_gecmisi.py


def kendi_gecmisi_yorumu(ad: str, deger: float | None, kendi: float | None, esik: float, n: int,
                         donem: str = "") -> Madde:
    """Grupta az şirket varken (TTKOM gibi) sektör kıyası yerine şirketin kendi geçmiş ortalamasıyla kıyas."""
    etiket = ORAN_ADLARI[ad]
    if deger is None:
        return Madde(etiket, "bilinmiyor", "Veri alınamadı.")
    if ad in ("fk", "fd_favok", "pddd") and deger <= 0:
        return oran_yorumu(ad, deger, None, esik)
    az = f"Grupta yalnızca {n} şirket var, sektör kıyası yapılmadı"
    if not kendi or kendi <= 0:
        return Madde(etiket, "bilinmiyor", f"{etiket} {_sayi_metni(deger)}. {az}; şirketin geçmiş ortalaması da yok.")
    fark = deger / kendi - 1
    durum, yon = (("iyi", f"kendi geçmişine göre {_yuzde(-fark)} daha ucuz") if fark <= -esik else
                  ("zayif", f"kendi geçmişine göre {_yuzde(fark)} daha pahalı") if fark >= esik else
                  ("orta", "kendi geçmişiyle aynı seviyede"))
    return Madde(etiket, durum, f"{etiket} {_sayi_metni(deger)}, {donem + ' ortalaması' if donem else 'şirketin geçmiş ortalaması'} {_sayi_metni(kendi)}: "
                                f"{yon}. {az}.")


def grup_sayisi(ad: str, tum: pd.DataFrame) -> int:
    """Oranı geçerli olan grup şirketi sayısı (kendisi dahil; F/K, PD/DD, FD/FAVÖK'te pozitifler)."""
    if ad not in tum:
        return 0
    s = pd.to_numeric(tum[ad], errors="coerce").dropna()
    return int((s > 0).sum()) if ad != "roe" else len(s)


def sektor_siralamasi(kod: str, tablo_tum: pd.DataFrame) -> dict:
    """Hissenin sektördeki sırası: F/K ve PD/DD'de ucuzdan pahalıya, ROE'de yüksekten düşüğe."""
    sira = {}
    for ad, artan in (("fk", True), ("pddd", True), ("fd_favok", True), ("roe", False)):
        if ad not in tablo_tum or kod not in tablo_tum.index or pd.isna(tablo_tum.at[kod, ad]):
            continue
        s = tablo_tum[ad].dropna()
        s = s[~eksi_ozkaynak(tablo_tum).loc[s.index]] if ad == "roe" else s[s > 0]
        if kod not in s.index:
            continue
        sirali = s.sort_values(ascending=artan)
        if len(sirali) < SEKTOR_MIN_SIRKET:   # 2-3 şirketlik grupta "1. sırada" yanıltıcı (TTKOM analizi)
            continue
        sira[ad] = (list(sirali.index).index(kod) + 1, len(sirali))
    return sira


def olustur(kod: str, oranlar: pd.DataFrame | None = None, sektor_listesi: list[dict] | None = None,
            evren_df: pd.DataFrame | None = None, skor_hesapla: bool = True, ilerleme=None) -> Rapor:
    """Tek hisse için tam rapor. `oranlar`, `sektor_listesi` ve `evren_df` önbellekten verilebilir.

    Skor, taramayla aynı olsun diye doğrudan tarama.puanla ile hesaplanır (tek kaynak).
    `evren_df` (src.evren.evren_verisi) verilirse puanlar tüm BIST'e göre sektör içi sıralamayla çıkar.
    """
    from src import metrikler, tarama, temel_skor

    def adim(oran: float, metin: str) -> None:
        if ilerleme:
            try:
                ilerleme(oran, metin)
            except Exception:
                pass

    kod = kod.upper().strip()
    ayar = ayarlari_oku()
    kurallar = temel_skor.kurallari_oku()
    try:  # son açıklanan TÜFE daha yüksekse onu kullanır (getiri modülü, tek kaynak)
        from src import getiri

        enflasyon = getiri.varsayimlari_guncelle(dict(kurallar["getiri_varsayimlari"]))["enflasyon_12ay"]
    except Exception:
        enflasyon = kurallar["getiri_varsayimlari"]["enflasyon_12ay"]
    r = Rapor(kod=kod, banka=kod in metrikler.BANKALAR)

    if skor_hesapla:
        adim(0.30, "Puan kartı: şirket bilgileri")
        try:
            df = tarama.puanla([kod], evren_df=evren_df)
            r.skor = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in df.iloc[0].to_dict().items()}
            r.metrik = r.skor
            r.karar = kriter_karari(r.skor, ayar["kriter_karari"])
        except Exception as e:
            r.uyarilar.append(f"Skor hesaplanamadı: {e}")

    if oranlar is None:
        oranlar = metrikler._guvenli(piyasa_oranlari, pd.DataFrame(), etiket="piyasa oranları")
    if oranlar is None or oranlar.empty:
        r.uyarilar.append("Sektör oranları (İş Yatırım) alınamadı.")
        oranlar = pd.DataFrame()

    oranlar = tek_kaynak(oranlar, evren_df)
    adim(0.78, "Sektör kıyası")
    ipucu = r.metrik.get("sektor")
    sektor, uyeler = metrikler._guvenli(lambda: sektor_bul(kod, ipucu, sektor_listesi),
                                        (None, pd.DataFrame(columns=["symbol", "name"])), etiket=f"{kod} sektör")
    r.sektor = sektor or ipucu
    ad_satiri = uyeler[uyeler["symbol"] == kod]["name"] if not uyeler.empty else []
    r.ad = ad_satiri.iloc[0] if len(ad_satiri) else None
    if r.sektor and "banka" in normalize(r.sektor):
        r.banka = True
    if not sektor:
        sektor, uyeler = endeks_emsalleri(kod)
        if sektor:
            r.sektor = sektor
            r.sektor_kaynak = f"Emsaller: {sektor} sektöründeki şirketler (BIST sektör endeksi ya da şirket adına göre eşleme)."
        else:
            r.uyarilar.append("Hissenin sektörü bulunamadı; sektör kıyası yapılamadı.")

    uyeler, r.alt_sektor = metrikler._guvenli(lambda: alt_sektor_emsalleri(kod, uyeler, oranlar), (uyeler, None),
                                              etiket=f"{kod} alt sektör")
    if r.alt_sektor:
        r.sektor_kaynak = (f"Emsaller şirketin asıl işine göre: {r.alt_sektor} "
                           f"({', '.join(uyeler['symbol'])}). BIST sınıfı: {r.sektor or '–'}."
                           + (" Grupta tek emsal var; kıyas yalnızca yön gösterir." if len(uyeler) == 2 else ""))
    if not oranlar.empty:
        r.oranlar = {k: (_sayi(oranlar.at[kod, k]) if kod in oranlar.index and k in oranlar else None) for k in ORAN_KRITERLERI}
    if not uyeler.empty and not oranlar.empty:
        tum = uyeler.set_index("symbol").join(oranlar, how="left")
        emsal, r.medyan_kaynak = benzer_buyuklukte_emsaller(kod, tum, ayar["sektor_karsilastirma"]["gosterilecek_rakip"])
        r.medyanlar = sektor_medyanlari(emsal)
        r.sektor_kaynak = f"{r.sektor_kaynak} {r.medyan_kaynak}".strip()  # ekranda sektör tablosunun altında görünür
        r.sektor_tablosu = sirket_adi_doldur(
            sektor_tablosu(kod, uyeler, oranlar, ayar["sektor_karsilastirma"]["gosterilecek_rakip"]))
        r.sektor_sira = sektor_siralamasi(kod, tum)

    esik = ayar["sektor_karsilastirma"]["ucuz_pahali_esigi"]
    satir = (evren_df.loc[kod].to_dict() if evren_df is not None and kod in evren_df.index else {}) | {
        k: v for k, v in r.metrik.items() if v is not None}
    tum = uyeler.set_index("symbol").join(oranlar, how="left") if not uyeler.empty and not oranlar.empty else None
    r.oran_maddeleri = []
    for a in oran_kriterleri(r):
        n = grup_sayisi(a, tum) if tum is not None else 0
        if a in ("fk", "pddd", "fd_favok") and n < SEKTOR_MIN_SIRKET:
            r.medyanlar[a] = None
            r.oran_maddeleri.append(kendi_gecmisi_yorumu(a, r.oranlar.get(a), _sayi(satir.get(KENDI_GECMIS.get(a))),
                                                         esik, n, carpan_gecmisi.donem_metni(satir.get(f"{KENDI_GECMIS.get(a)}_bas"), satir.get(f"{KENDI_GECMIS.get(a)}_son"))))
        else:
            r.oran_maddeleri.append(oran_yorumu(a, r.oranlar.get(a), r.medyanlar.get(a), esik))
        if a == "fk" and (gyo_mu(r.sektor) or gyo_mu(r.alt_sektor)):
            r.oran_maddeleri[-1] = gyo_fk_maddesi(r.oranlar.get(a))

    adim(0.86, "Bilanço ve gelir tablosu")
    bil, gy, gc = mali_tablolar(kod, r.banka)
    if bil.empty:
        r.uyarilar.append("Bilanço alınamadı.")
    r.bilanco = bilanco_ozeti(bil, gy, gc, r.banka) if not bil.empty else {}
    roe = None if (r.oranlar.get("pddd") or 0) < 0 else r.oranlar.get("roe")      # özkaynak eksiyse kârlılık oranı anlamsız
    r.bilanco_maddeleri = bilanco_yorumu(r.bilanco, roe, r.medyanlar.get("roe"),
                                         enflasyon, ayar["bilanco_esikleri"], r.banka, r.sektor)
    if not r.banka and r.sektor not in FINANS_SEKTORLERI:
        r.bilanco_maddeleri += nakit_ve_faaliyet_maddeleri(satir)
    return r


KAR_KALITESI_ESIK = 0.80


def nakit_ve_faaliyet_maddeleri(m: dict) -> list[Madde]:
    """Son 12 ay: esas faaliyet kârı, finansman + parasal etki, serbest nakit akışı, kâr kalitesi, FAVÖK / net
    finansman gideri (src/oranlar.py ile aynı tablo ve TMS 29 dönüşümü; TTKOM analizi, 12.12.2026)."""
    maddeler = []
    esas, fin = _sayi(m.get("esas_soy")), _sayi(m.get("fin_parasal_soy"))
    if esas is not None:
        metin = f"Son 12 ayda esas faaliyet kârı {_tl(esas)}"
        if fin is not None:
            metin += (f"; finansman ve parasal etki {_tl(fin)} (TMS 29 net parasal kazanç/kaybı dahil, "
                      "kaynak tablo bunu ayrı satır olarak vermiyor)")
        maddeler.append(Madde("Esas faaliyet ve finansman", "iyi" if esas > 0 else "zayif", metin + "."))
    fcf = _sayi(m.get("fcf_soy"))
    if fcf is not None:
        maddeler.append(Madde("Serbest nakit akışı", "iyi" if fcf > 0 else "zayif",
                              f"Son 12 ayda serbest nakit akışı {_tl(fcf)} (işletme nakit akışı − yatırım harcaması)."
                              + ("" if fcf > 0 else " Yatırım harcaması işletmeden gelen nakdi aşıyor.")))
    kk, net = _sayi(m.get("nakit_donusumu")), _sayi(m.get("net_soy"))
    if kk is not None:
        if kk < KAR_KALITESI_ESIK:
            maddeler.append(Madde("Kâr kalitesi", "zayif",
                                  f"İşletme nakit akışı son 12 ay net kârın {_sayi_metni(kk, 2)} katı (0,80'in altında). "
                                  "Kârın bir kısmı nakde dönmüyor; TMS 29 parasal kazanç gibi nakitsiz kalemler kârı "
                                  "şişiriyor olabilir."))
        else:
            maddeler.append(Madde("Kâr kalitesi", "iyi" if kk >= 1 else "orta",
                                  f"İşletme nakit akışı son 12 ay net kârın {_sayi_metni(kk, 2)} katı."))
    elif net is not None and net <= 0:
        maddeler.append(Madde("Kâr kalitesi", "bilinmiyor", "Son 12 ay zarar olduğu için kâr kalitesi hesaplanmadı."))
    ks = _sayi(m.get("favok_fin_karsilama"))
    if ks is not None:
        from src import oranlar as _o

        if ks >= _o.FAIZ_KARSILAMA_TAVAN:
            maddeler.append(Madde("FAVÖK / finansman gideri", "iyi",
                                  "Son 12 ayda finansman tarafı net gider değil (finansal gelirler giderleri karşılıyor)."))
        else:
            maddeler.append(Madde("FAVÖK / finansman gideri", _kademe(ks, 4.0, 2.0, True),
                                  f"FAVÖK net finansman giderini {_sayi_metni(ks, 1)} kat karşılıyor "
                                  "(parasal kazanç/kayıp dahil net tutar)."))
    return maddeler


KARAR_BASLIK = {
    "uygun": "✅ Kriterlerimize uyuyor", "sinirda": "🟡 Sınırda", "uygun_degil": "❌ Kriterlerimize uymuyor",
    "elendi": "⛔ Ön filtrede elendi", "veri_yok": "❔ Veri yetersiz",
}
DURUM_ISARET = {"iyi": "🟢", "orta": "🟡", "zayif": "🔴", "bilinmiyor": "⚪"}


def ozet_cumle(r: Rapor) -> str:
    """Raporun en üstündeki tek paragraflık özet."""
    def ad(m: Madde) -> str:
        return m.baslik if "/" in m.baslik else m.baslik.lower()

    iyi = [ad(m) for m in r.oran_maddeleri + r.bilanco_maddeleri if m.durum == "iyi"]
    zayif = [ad(m) for m in r.oran_maddeleri + r.bilanco_maddeleri if m.durum == "zayif"]
    alt_sektor = getattr(r, "alt_sektor", None)
    if alt_sektor:
        parca = [f"{r.kod}{' (' + r.ad + ')' if r.ad else ''}, asıl işine göre {alt_sektor} grubunda "
                 f"(BIST sınıfı: {r.sektor or '–'}); oranları bu grupla kıyaslandı."]
    else:
        parca = [f"{r.kod}{' (' + r.ad + ')' if r.ad else ''}, {r.sektor or 'sektörü bilinmeyen'} sektöründe."]
    if iyi:
        parca.append("Güçlü yanları: " + ", ".join(iyi) + ".")
    if zayif:
        parca.append("Zayıf yanları: " + ", ".join(zayif) + ".")
    if r.skor:
        parca.append(KARAR_BASLIK[r.karar[0]].split(" ", 1)[1] + ".")
    return " ".join(parca)


def skor_uyarilari(skor: dict) -> list[str]:
    """Değer tuzağı ve kırmızı bayrak uyarıları (skor kartından)."""
    out = []
    if skor.get("deger_tuzagi"):
        out.append("Değer tuzağı riski: ucuz görünüyor ama kalite veya trend zayıf.")
    out += [f"Kırmızı bayrak: {b.strip()}" for b in str(skor.get("kirmizi_bayraklar") or "").split(";") if b.strip()]
    return out


def markdown(r: Rapor) -> str:
    satirlar = [f"# {r.kod} şirket raporu", "", ozet_cumle(r), ""]
    if r.skor:
        satirlar += ["## Kriterlerimize uyuyor mu?", "", f"**{KARAR_BASLIK[r.karar[0]]}.** {r.karar[1]}", ""]
        satirlar += [f"- ⚠️ {u}" for u in skor_uyarilari(r.skor)]
        for k, ad in GRUP_ACIKLAMA.items():
            v = r.skor.get(k)
            satirlar.append(f"- {ad}: {'–' if v is None else f'{v:.1f} / 5'}")
        satirlar.append("")
    satirlar += [f"## Değerleme: sektörle kıyas ({r.sektor or '–'})", ""]
    satirlar += [f"- {DURUM_ISARET[m.durum]} **{m.baslik}:** {m.metin}" for m in r.oran_maddeleri]
    if r.medyan_kaynak:
        satirlar.append(f"- {r.medyan_kaynak}")
    for ad, (s, n) in r.sektor_sira.items():
        satirlar.append(f"- {ORAN_ADLARI[ad]} sıralaması: sektördeki {n} şirket içinde {s}. {'(1 = en ucuz)' if ad != 'roe' else '(1 = en kârlı)'}")
    satirlar += ["", f"## Bilanço ({r.bilanco.get('donem') or '–'})", ""]
    satirlar += [f"- {DURUM_ISARET[m.durum]} **{m.baslik}:** {m.metin}" for m in r.bilanco_maddeleri]
    if not r.sektor_tablosu.empty:
        t = sektor_tablosu_bicimle(r.sektor_tablosu).rename(columns={**ORAN_ADLARI, "name": "Şirket"})
        satirlar += ["", "## Sektördeki büyük şirketler", "", t.to_markdown()]
    if r.uyarilar:
        satirlar += ["", "## Uyarılar", ""] + [f"- {u}" for u in r.uyarilar]
    satirlar += ["", "_Veriler İş Yatırım, KAP ve TradingView'dan borsapy ile alınır; gecikmeli veya hatalı olabilir. Yatırım tavsiyesi değildir._"]
    return "\n".join(satirlar)


def main(argv: list[str]) -> int:
    kod = (argv[1] if len(argv) > 1 else "THYAO").upper()
    print(markdown(olustur(kod)))
    return 0


def temel_tablolar(kod: str, banka: bool) -> dict:
    """borsapy: özet bilgiler ve çeyreklik bilanço / gelir / nakit akışı tabloları (format yedekli)."""
    import borsapy as bp

    t = bp.Ticker(kod)
    info = {}
    for anahtar in ("trailingPE", "priceToBook", "enterpriseToEbitda", "marketCap", "floatShares", "netDebt",
                    "foreignRatio", "fiftyTwoWeekHigh", "fiftyTwoWeekLow"):
        try:
            info[anahtar] = t.info.get(anahtar)
        except Exception:
            info[anahtar] = None
    sonuc = {"info": info, "hatalar": {}, "format": None}
    for tur in ("bilanco", "gelir", "nakit"):
        df, grup, hata = tablo_getir(t, tur, True, banka)
        sonuc[tur] = df if not df.empty else None
        sonuc["format"] = sonuc["format"] or grup
        if hata:
            sonuc["hatalar"][tur] = hata
    # Finans formatındaysa (UFRS) satış/FAVÖK/cari oran gibi kalemler yoktur: karne buna göre
    sonuc["finans_formati"] = sonuc["format"] in FINANS_GRUPLARI
    return sonuc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

