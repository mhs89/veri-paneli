"""Piyasa özeti: BIST 100, döviz, altın, gümüş, petrol için son değer ve günlük değişim (uygulamanın üst şeridi)."""
from __future__ import annotations

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

ONS_GRAM = 31.1035
KALEMLER = [  # (ad, grup, kaynak, kod)
    ("BIST 100", "Borsa", "endeks", "XU100"),
    ("Dolar/TL", "Döviz", "fx", "USD"),
    ("Euro/TL", "Döviz", "fx", "EUR"),
    ("Gram altın", "Emtia", "fx", "gram-altin"),
    ("Ons altın ($)", "Emtia", "turet", "ons"),
    ("Gram gümüş", "Emtia", "fx", "gram-gumus"),
    ("Ons gümüş ($)", "Emtia", "turet", "ons-gumus"),   # XAG/USD
    ("Brent petrol ($)", "Emtia", "fx", "BRENT"),
]


TURET_KAYNAK = {"ons": "gram-altin", "ons-gumus": "gram-gumus"}  # türetilen ons ($) -> gram (TL) kaynağı


def ons_turet(gram_tl: pd.Series, usd_tl: pd.Series) -> pd.Series:
    """Ons ($) = gram fiyatı (TL) / dolar (TL) × 31,1035. Altın ve gümüş için aynı formül."""
    return (gram_tl / usd_tl.reindex(gram_tl.index, method="ffill") * ONS_GRAM).dropna()


# Döviz, maden ve petrol önce TradingView'den (BIST endeksleriyle aynı kaynak, gün içinde canlı).
# canlidoviz'in günlük serisi 11.12.2026'da yarım saat boyunca hiç değişmedi ve günlük değişimi
# tutarsızdı (gram altın -%3,28 iken haberlerde -%0,48); o yüzden yalnızca yedek.
TV_SEMBOL = {  # kod -> (borsa, sembol)
    "USD": ("FX", "USDTRY"), "EUR": ("FX", "EURTRY"), "BRENT": ("TVC", "UKOIL"),
    "XAU": ("OANDA", "XAUUSD"), "XAG": ("OANDA", "XAGUSD"),
}
GRAM_TV = {"gram-altin": "XAU", "gram-gumus": "XAG"}  # gram (TL) = ons ($) × dolar (TL) / 31,1035


def _gunluk(df: pd.DataFrame) -> pd.Series:
    """Günlük kapanış serisi, gün tarihine göre (saat ve saat dilimi atılır)."""
    idx = pd.to_datetime(df.index)
    if idx.tz is not None:
        idx = idx.tz_convert("Europe/Istanbul").tz_localize(None)
    s = pd.Series(df["Close"].values, index=idx.normalize()).dropna()
    return s[~s.index.duplicated(keep="last")]


_TV_ONBELLEK: dict[str, tuple[float, pd.Series]] = {}
_TV_KILIT = threading.Lock()
_TV_KILITLER: dict[str, threading.Lock] = {}
TV_SAKLA_SN = 60  # gram altın, gram gümüş ve dolar kutusu aynı dolar serisini ayrı ayrı istemesin


def _tv(kod: str, donem: str = "1mo", baslangic: str | None = None) -> pd.Series:
    from borsapy._providers.tradingview import get_tradingview_provider

    anahtar = f"{kod}:{donem}:{baslangic}"
    with _TV_KILIT:
        kilit = _TV_KILITLER.setdefault(anahtar, threading.Lock())
    with kilit:  # aynı anda isteyen iş parçacıkları tek istek atsın
        kayit = _TV_ONBELLEK.get(anahtar)
        if kayit and time.monotonic() - kayit[0] < TV_SAKLA_SN:
            return kayit[1].copy()
        borsa, sembol = TV_SEMBOL[kod]
        bas = pd.Timestamp(baslangic).to_pydatetime() if baslangic else None
        s = _gunluk(get_tradingview_provider().get_history(sembol, period=donem, interval="1d",
                                                           start=bas, exchange=borsa))
        _TV_ONBELLEK[anahtar] = (time.monotonic(), s)
    return s.copy()


def gram_turet(ons_usd: pd.Series, usd_tl: pd.Series) -> pd.Series:
    """Gram (TL) = ons ($) × dolar (TL) / 31,1035."""
    return (ons_usd * usd_tl.reindex(ons_usd.index, method="ffill") / ONS_GRAM).dropna()


def beklenen_gun(simdi: pd.Timestamp | None = None) -> pd.Timestamp:
    """Taze bir günlük serinin son çubuğunun en az hangi gün olması gerektiği (İstanbul saati).

    Hafta içi bugün (gece 03:00'ten önce dün de olur), hafta sonu cuma."""
    simdi = simdi if simdi is not None else pd.Timestamp.now(tz="Europe/Istanbul").tz_localize(None)
    gun = simdi.normalize()
    if simdi.hour < 3:
        gun -= pd.Timedelta(days=1)
    while gun.weekday() >= 5:
        gun -= pd.Timedelta(days=1)
    return gun


def taze_mi(s: pd.Series | None, simdi: pd.Timestamp | None = None) -> bool:
    return s is not None and not s.dropna().empty and s.dropna().index[-1].normalize() >= beklenen_gun(simdi)


def _canlidoviz(kod: str, donem: str = "5d", baslangic: str | None = None) -> pd.Series:
    import borsapy as bp

    fx = bp.FX(kod)
    return _gunluk(fx.history(start=baslangic) if baslangic else fx.history(period=donem))


def _tv_serisi(kod: str, donem: str, baslangic: str | None = None) -> pd.Series | None:
    """TradingView'in verdiği seri (gram altın/gümüş ons × dolardan); bu kod TradingView'de yoksa None."""
    if kod in GRAM_TV:
        return gram_turet(_tv(GRAM_TV[kod], donem, baslangic), _tv("USD", donem, baslangic))
    if kod in TV_SEMBOL:
        return _tv(kod, donem, baslangic)
    return None


def fx_gecmis(kod: str, donem: str = "1y", baslangic: str | None = None) -> pd.Series:
    """Raporlar ve testler için döviz/maden/petrol günlük kapanışı (gün tarihli, saat dilimsiz).

    TradingView'in kapsadığı günler TradingView'den, ondan eski günler canlidoviz'den gelir.
    TradingView gelmezse ya da eskiyse canlidoviz'in daha yeni günleri eklenir. Hangi kaynağın
    kullanıldığı s.attrs["kaynak"] içindedir; son günün tazeliği taze_mi ile bakılır."""
    tv = None
    try:
        tv = _tv_serisi(kod, donem, baslangic)
        tv = tv if tv is not None and not tv.empty else None
    except Exception as e:
        print(f"[uyari] {kod} TradingView: {type(e).__name__}: {e}", file=sys.stderr)
    istenen_bas = pd.Timestamp(baslangic) if baslangic else None
    cd = None
    if (tv is None or not taze_mi(tv)
            or (istenen_bas is not None and tv.index[0] > istenen_bas + pd.Timedelta(days=10))
            or (istenen_bas is None and donem in ("5y", "max"))):
        try:
            cd = _canlidoviz(kod, donem, baslangic)
            cd = cd if not cd.empty else None
        except Exception as e:
            if tv is None:
                raise
            print(f"[uyari] {kod} canlidoviz: {type(e).__name__}: {e}", file=sys.stderr)
    if tv is None:
        if cd is None:
            raise ValueError(f"{kod} için veri yok")
        cd.attrs["kaynak"] = "canlidoviz"
        return cd
    parcalar = [tv]
    if cd is not None:
        parcalar = [cd[cd.index < tv.index[0]], tv, cd[cd.index > tv.index[-1]]]
    s = pd.concat([p for p in parcalar if not p.empty]).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    s.attrs["kaynak"] = "TradingView" if cd is None or s.index[-1] <= tv.index[-1] else "TradingView+canlidoviz"
    return s


def _seri(kaynak: str, kod: str, donem: str = "1mo") -> pd.Series:
    """Kutunun günlük serisi. Döviz/maden/petrol: TradingView, eski ya da gelmezse canlidoviz yedeği;
    ikisi de eskiyse son günü daha yeni olan döner (kutu tarihini gösterir)."""
    import borsapy as bp

    if kaynak == "endeks":
        return _gunluk(bp.Index(kod).history(period="5d" if donem == "1mo" else donem))
    adaylar: list[pd.Series] = []
    try:
        if kod in GRAM_TV:
            s = gram_turet(_tv(GRAM_TV[kod], donem), _tv("USD", donem))
        elif kod in TV_SEMBOL:
            s = _tv(kod, donem)
        else:
            s = None
        if s is not None and not s.empty:
            s.attrs["kaynak"] = "TradingView"
            if taze_mi(s):
                return s
            adaylar.append(s)
    except Exception as e:
        print(f"[uyari] piyasa {kod} TradingView: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        s = _canlidoviz(kod, "5d" if donem == "1mo" else donem)
        if not s.empty:
            s.attrs["kaynak"] = "canlidoviz"
            adaylar.append(s)
    except Exception as e:
        if not adaylar:
            raise
        print(f"[uyari] piyasa {kod} canlidoviz: {type(e).__name__}: {e}", file=sys.stderr)
    if not adaylar:
        raise ValueError(f"{kod} için veri yok")
    return max(adaylar, key=lambda x: x.index[-1])  # eşitse önce gelen (TradingView)


def satir(ad: str, grup: str, seri: pd.Series) -> dict | None:
    s = seri.dropna()
    if s.empty:
        return None
    return {"ad": ad, "grup": grup, "deger": float(s.iloc[-1]),
            "degisim_gun": float(s.iloc[-1] / s.iloc[-2] - 1) if len(s) >= 2 else None,
            "zaman": s.index[-1].to_pydatetime(),
            # Borsa sabah 10'dan önce ve tatilde bugünü bilmez; eski uyarısı 7/24 işleyen kalemler için
            "eski": grup != "Borsa" and not taze_mi(s),
            "kaynak": seri.attrs.get("kaynak", "")}


def gecmis_onbellegini_bosalt(varliklar) -> int:
    """borsapy'nin döviz/maden geçmişi için tuttuğu 1 saatlik önbelleği bu varlıklar için boşaltır.

    Özet kutuları günlük seriyi (bugünün çubuğu gün içinde değişir) borsapy'den alıyor; borsapy aynı günün
    serisini 1 saat saklıyordu, uygulamanın kendi önbelleğiyle birlikte kutular 75 dakikaya kadar eski
    kalabiliyordu (11.12.2026). Silinen kayıt sayısını döndürür; hata olursa 0."""
    try:
        from borsapy.cache import get_cache

        onbellek = get_cache()
        varliklar = set(varliklar)
        onekler = ("canlidoviz:history:", "dovizcom:history:", "canlidoviz:current:", "dovizcom:current:")
        with onbellek._lock:
            silinecek = [k for k in onbellek._store
                         if k.startswith(onekler) and k.split(":")[2] in varliklar]
            for k in silinecek:
                del onbellek._store[k]
        return len(silinecek)
    except Exception:
        return 0


def ozet(endeks: pd.Series | None = None) -> list[dict]:
    """Kutuların son değeri ve günlük değişimi. Kalemler aynı anda istenir (önceden sırayla, ~8 istek).

    endeks verilirse BIST 100 için yeniden istek atılmaz: Özet'teki kapı kutusuyla aynı seri kullanılır,
    iki kutu aynı anda farklı BIST 100 değeri göstermez."""
    gercek = [(ad, grup, kaynak, kod) for ad, grup, kaynak, kod in KALEMLER if kaynak != "turet"]
    gecmis_onbellegini_bosalt(kod for _, _, kaynak, kod in gercek if kaynak == "fx")

    def al(kalem):
        ad, _, kaynak, kod = kalem
        if kod == "XU100" and endeks is not None and not endeks.dropna().empty:
            return kod, endeks.dropna()
        try:
            return kod, _seri(kaynak, kod)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=len(gercek), thread_name_prefix="piyasa") as havuz:
        seriler = {kod: s for kod, s in havuz.map(al, gercek) if s is not None}
    sonuc = []
    for ad, grup, kaynak, kod in KALEMLER:
        try:
            if kaynak == "turet":
                # Kaynağın ons serisi tutarsız çıktı; gram fiyat (TL) ve dolardan türetilir
                gram = seriler[TURET_KAYNAK[kod]]
                s = ons_turet(gram, seriler["USD"])
                s.attrs["kaynak"] = gram.attrs.get("kaynak", "")
            elif kod in seriler:
                s = seriler[kod]
            else:
                continue
            r = satir(ad, grup, s)
            if r:
                sonuc.append(r)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
    return sonuc
