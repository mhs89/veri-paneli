"""Küresel piyasa kartı: dünya borsaları, dolar ve ABD faizleri, petrol, Türkiye, değerli metaller.

Yalnız BİLGİ amaçlıdır: hiçbir skora, kurala ya da karara girmez.

Kaynaklar (her kalem ayrı denenir; biri düşerse kart kalanlarla açılır):
  - Yahoo Finance (yfinance, tek toplu istek): S&P 500 vadeli, DAX, Nikkei, BTC, DXY, ABD 2 ve 10 yıllık faiz,
    EUR/USD, platin, paladyum; Brent ve BTC için yedek.
  - borsapy (uygulamanın üst şeridiyle aynı): BIST 100, dolar/TL, euro/TL, gram altın, gram gümüş, Brent.
    Ons altın ve ons gümüş borsapy'nin "ons" sembolünden DEĞİL, gram / dolar × 31,1035 ile türetilir
    (piyasa.ons_turet; kaynaktaki ons serisi tutarsız).
  - borsapy tahvil tablosu (doviz.com): Türkiye 2 ve 10 yıllık gösterge faiz.
  - TCMB politika faizi (borsapy): TLREF için ücretsiz, makinenin okuyabildiği bir kaynak doğrulanamadı;
    TLREF politika faizine çok yakın seyrettiği için yerine bu gösterilir ve adı açıkça yazılır.
  - ABD 2 yıllık faiz için Yahoo vadelisi yoksa FRED (DGS2, bir gün gecikmeli) denenir.

Faizlerde günlük değişim yüzde değil baz puan (bp) olarak verilir (%4,10 -> %4,15 = +5 bp).
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd

from src.piyasa import ons_turet

# (ad, grup, tür) - kart bu sırayla gösterir. tür: "fiyat" (günlük %) ya da "faiz" (günlük bp)
KALEMLER = [
    ("S&P 500 vadeli", "Küresel", "fiyat"),
    ("DAX", "Küresel", "fiyat"),
    ("Nikkei 225", "Küresel", "fiyat"),
    ("BIST 100", "Küresel", "fiyat"),
    ("Bitcoin ($)", "Küresel", "fiyat"),
    ("Dolar endeksi (DXY)", "Dolar ve ABD faizi", "fiyat"),
    ("ABD 2 yıllık faiz", "Dolar ve ABD faizi", "faiz"),
    ("ABD 10 yıllık faiz", "Dolar ve ABD faizi", "faiz"),
    ("EUR/USD", "Dolar ve ABD faizi", "fiyat"),
    ("Brent petrol ($)", "Petrol", "fiyat"),
    ("Dolar/TL", "Türkiye", "fiyat"),
    ("Euro/TL", "Türkiye", "fiyat"),
    ("TR 2 yıllık tahvil", "Türkiye", "faiz"),
    ("TR 10 yıllık tahvil", "Türkiye", "faiz"),
    ("TCMB politika faizi", "Türkiye", "faiz"),
    ("Ons altın ($)", "Değerli metaller", "fiyat"),
    ("Ons gümüş ($)", "Değerli metaller", "fiyat"),
    ("Platin ($)", "Değerli metaller", "fiyat"),
    ("Paladyum ($)", "Değerli metaller", "fiyat"),
    ("Altın/gümüş oranı", "Değerli metaller", "fiyat"),
]
GRUPLAR = list(dict.fromkeys(g for _, g, _ in KALEMLER))
TUR = {ad: tur for ad, _, tur in KALEMLER}

YAHOO = {  # ad -> Yahoo sembolü
    "S&P 500 vadeli": "ES=F", "DAX": "^GDAXI", "Nikkei 225": "^N225", "Bitcoin ($)": "BTC-USD",
    "Dolar endeksi (DXY)": "DX-Y.NYB", "ABD 2 yıllık faiz": "2YY=F", "ABD 10 yıllık faiz": "^TNX",
    "EUR/USD": "EURUSD=X", "Platin ($)": "PL=F", "Paladyum ($)": "PA=F",
    "Brent petrol ($)": "BZ=F",  # borsapy BRENT alınamazsa yedek
}
BORSAPY = {  # ad -> (kaynak, kod); piyasa.py ile aynı semboller
    "BIST 100": ("endeks", "XU100"), "Dolar/TL": ("fx", "USD"), "Euro/TL": ("fx", "EUR"),
    "Gram altın": ("fx", "gram-altin"), "Gram gümüş": ("fx", "gram-gumus"), "Brent petrol ($)": ("fx", "BRENT"),
}
ZAMAN_ASIMI = 12  # sn; kart sayfayı bundan uzun bekletmesin


def _uyar(ne: str, e: Exception) -> None:
    print(f"[uyari] küresel {ne}: {type(e).__name__}: {e}", file=sys.stderr)


# ---------------------------------------------------------------- hesap (ağsız, test edilir)

def satir(ad: str, seri: pd.Series | None, tur: str | None = None) -> dict | None:
    """Son değer + günlük değişim. Fiyatta oran (0,012 = %1,2), faizde baz puan."""
    if seri is None:
        return None
    s = pd.to_numeric(seri, errors="coerce").dropna()
    s = s[s > 0] if (tur or TUR.get(ad)) == "fiyat" else s
    if s.empty:
        return None
    tur = tur or TUR.get(ad, "fiyat")
    son = float(s.iloc[-1])
    onceki = float(s.iloc[-2]) if len(s) >= 2 else None
    r = {"ad": ad, "grup": next((g for a, g, _ in KALEMLER if a == ad), ""), "tur": tur, "deger": son,
         "degisim": None, "degisim_bp": None, "zaman": pd.Timestamp(s.index[-1]).to_pydatetime()}
    if onceki is not None:
        if tur == "faiz":
            r["degisim_bp"] = (son - onceki) * 100
        elif onceki:
            r["degisim"] = son / onceki - 1
    return r


def tek_degerli(ad: str, deger: float | None, degisim_puan: float | None = None) -> dict | None:
    """Geçmiş serisi olmayan faiz kalemi (tahvil tablosu, TCMB): değer ve puan cinsinden değişim."""
    if deger is None or pd.isna(deger):
        return None
    return {"ad": ad, "grup": next((g for a, g, _ in KALEMLER if a == ad), ""), "tur": "faiz",
            "deger": float(deger), "degisim": None,
            "degisim_bp": float(degisim_puan) * 100 if degisim_puan is not None and not pd.isna(degisim_puan) else None,
            "zaman": datetime.now()}


def yahoo_ayikla(df: pd.DataFrame, semboller: list[str]) -> dict[str, pd.Series]:
    """yf.download çıktısından sembol -> günlük kapanış serisi (tek ve çok sembollü biçimin ikisi de)."""
    sonuc: dict[str, pd.Series] = {}
    if df is None or getattr(df, "empty", True):
        return sonuc
    for sembol in semboller:
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if ("Close", sembol) in df.columns:
                    s = df[("Close", sembol)]
                elif (sembol, "Close") in df.columns:
                    s = df[(sembol, "Close")]
                else:
                    continue
            else:
                if len(semboller) != 1 or "Close" not in df.columns:
                    continue
                s = df["Close"]
            s = pd.to_numeric(s, errors="coerce").dropna()
            if not s.empty:
                idx = pd.to_datetime(s.index)
                s.index = idx.tz_localize(None) if idx.tz is not None else idx
                sonuc[sembol] = s
        except Exception:
            continue
    return sonuc


def kart_verisi(seriler: dict[str, pd.Series], tahvil: dict[str, tuple] | None = None,
                politika: float | None = None) -> list[dict]:
    """Toplanan serilerden kartın satırları (KALEMLER sırasıyla; alınamayan kalem atlanır)."""
    s = dict(seriler)
    # Türetilenler: ons = gram / dolar × 31,1035; altın/gümüş oranı = gram altın / gram gümüş
    for ons, gram in (("Ons altın ($)", "Gram altın"), ("Ons gümüş ($)", "Gram gümüş")):
        if gram in s and "Dolar/TL" in s and ons not in s:
            try:
                s[ons] = ons_turet(s[gram], s["Dolar/TL"])
            except Exception as e:
                _uyar(ons, e)
    if "Gram altın" in s and "Gram gümüş" in s:
        g, gu = s["Gram altın"], s["Gram gümüş"]
        oran = (g / gu.reindex(g.index, method="ffill")).replace([float("inf"), float("-inf")], float("nan")).dropna()
        s["Altın/gümüş oranı"] = oran
    tahvil = tahvil or {}
    sonuc = []
    for ad, _, tur in KALEMLER:
        try:
            if ad in tahvil:
                r = tek_degerli(ad, *tahvil[ad])
            elif ad == "TCMB politika faizi":
                r = tek_degerli(ad, politika)
            else:
                r = satir(ad, s.get(ad), tur)
        except Exception as e:
            _uyar(ad, e)
            r = None
        if r:
            sonuc.append(r)
    return sonuc


# ---------------------------------------------------------------- veri toplama (ağ)

def _yahoo(semboller: list[str]) -> dict[str, pd.Series]:
    import yfinance as yf

    df = yf.download(semboller, period="10d", interval="1d", progress=False, threads=True,
                     auto_adjust=False, timeout=ZAMAN_ASIMI)
    return yahoo_ayikla(df, semboller)


def _borsapy(kaynak: str, kod: str) -> pd.Series:
    from src.piyasa import _seri

    return _seri(kaynak, kod)


TAHVIL_AD = {"2Y": "TR 2 yıllık tahvil", "10Y": "TR 10 yıllık tahvil"}


def _tahvil() -> dict[str, tuple]:
    """Önce borsapy, boş ya da hatalıysa kendi okuyucumuz (src.tahvil; borsapy 14.12.2026'da sayfayı okuyamadı)."""
    sonuc = {}
    try:
        import borsapy as bp

        df = bp.bonds()
        for _, r in df.iterrows():
            ad = TAHVIL_AD.get(str(r.get("maturity", "")).upper())
            if ad:
                sonuc[ad] = (pd.to_numeric(r.get("yield"), errors="coerce"),
                             pd.to_numeric(r.get("change"), errors="coerce"))
    except Exception as e:
        _uyar("tahvil (borsapy)", e)
    if not sonuc:
        from src import tahvil

        sonuc = {TAHVIL_AD[v]: d for v, d in tahvil.oku(ZAMAN_ASIMI).items() if v in TAHVIL_AD}
    return sonuc


# ---------------------------------------------------------------- genel risk havası (yalnız bilgi)
# Eşikler bilgi cümlesi içindir, test edilmiş sinyal değildir. Yön: risk iştahını artıran hareket +1.
RISK_OLCUT = (  # (ad, alan, eşik, risk iştahı yönü, artınca/azalınca ifade)
    ("S&P 500 vadeli", "degisim", 0.003, +1, ("dünya vadelileri artıda", "dünya vadelileri ekside")),
    ("Dolar endeksi (DXY)", "degisim", 0.002, -1, ("dolar güçleniyor", "dolar zayıflıyor")),
    ("ABD 10 yıllık faiz", "degisim_bp", 3.0, -1, ("ABD faizi yükseliyor", "ABD faizi düşüyor")),
    ("TR 2 yıllık tahvil", "degisim_bp", 10.0, -1, ("TL faizi yükseliyor", "TL faizi düşüyor")),
    ("Ons altın ($)", "degisim", 0.005, -1, ("altına talep var", "altın geriliyor")),
)
BIST_GECIKME_NOTU = ("Testimize göre (14.12.2026) dünyadaki hareket BIST'e ancak ertesi açılışta ve az yansıyor; "
                     "al-sat işareti değildir.")


def risk_havasi(satirlar: list[dict]) -> str | None:
    """Kart satırlarından tek cümlelik genel hava: olumlu / temkinli / karışık ve nedenleri."""
    bul = {k.get("ad"): k for k in satirlar or []}
    puan, ifadeler, sayilan = 0, [], 0
    for ad, alan, esik, yon, (art, az) in RISK_OLCUT:
        v = (bul.get(ad) or {}).get(alan)
        if v is None or pd.isna(v):
            continue
        sayilan += 1
        if abs(v) < esik:
            continue
        puan += yon if v > 0 else -yon
        ifadeler.append(art if v > 0 else az)
    if sayilan < 3:
        return None
    hava = "risk iştahı yüksek" if puan >= 2 else "temkinli" if puan <= -2 else "karışık"
    neden = f" ({', '.join(ifadeler)})" if ifadeler else " (belirgin hareket yok)"
    return f"Genel hava bugün {hava}{neden}. {BIST_GECIKME_NOTU}"


def _politika() -> float | None:
    from src import resmi_veri

    d = resmi_veri.durum()["politika"]
    return d["deger"] if d["hal"] == "guncel" else None


def _fred_dgs2() -> pd.Series:
    """ABD 2 yıllık faiz (FRED DGS2, günlük, ~1 gün gecikmeli). Anahtarsız CSV."""
    import io
    import urllib.request

    istek = urllib.request.Request("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2",
                                   headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(istek, timeout=ZAMAN_ASIMI) as y:
        df = pd.read_csv(io.BytesIO(y.read()))
    df.columns = ["tarih", "deger"]
    s = pd.Series(pd.to_numeric(df["deger"], errors="coerce").values, index=pd.to_datetime(df["tarih"])).dropna()
    return s.tail(15)


def topla() -> list[dict]:
    """Tüm kaynakları paralel çeker (her biri kendi zaman aşımıyla); düşen kaynak kartı düşürmez."""
    seriler: dict[str, pd.Series] = {}
    tahvil: dict[str, tuple] = {}
    politika = None
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="kuresel") as h:
        f_yahoo = h.submit(_yahoo, list(YAHOO.values()))
        f_bp = {ad: h.submit(_borsapy, *k) for ad, k in BORSAPY.items()}
        f_tahvil = h.submit(_tahvil)
        f_politika = h.submit(_politika)
        for ad, f in f_bp.items():
            try:
                s = f.result(timeout=ZAMAN_ASIMI * 2)
                if s is not None and not s.empty:
                    seriler[ad] = s
            except Exception as e:
                _uyar(ad, e)
        try:
            y = f_yahoo.result(timeout=ZAMAN_ASIMI * 2)
            for ad, sembol in YAHOO.items():
                if sembol in y and ad not in seriler:  # borsapy'de olan (Brent) önce gelir
                    seriler[ad] = y[sembol]
        except Exception as e:
            _uyar("yahoo", e)
        try:
            tahvil = f_tahvil.result(timeout=ZAMAN_ASIMI * 2)
        except Exception as e:
            _uyar("tahvil", e)
        try:
            politika = f_politika.result(timeout=ZAMAN_ASIMI * 2)
        except Exception as e:
            _uyar("TCMB", e)
    if "ABD 2 yıllık faiz" not in seriler:
        try:
            seriler["ABD 2 yıllık faiz"] = _fred_dgs2()
        except Exception as e:
            _uyar("FRED DGS2", e)
    if "Bitcoin ($)" not in seriler:
        try:
            import borsapy as bp

            df = bp.Crypto("BTCUSDT").history(period="5d")
            idx = pd.to_datetime(df.index)
            seriler["Bitcoin ($)"] = pd.Series(df["Close"].values,
                                               index=idx.tz_localize(None) if idx.tz is not None else idx)
        except Exception as e:
            _uyar("BTC yedek", e)
    return kart_verisi(seriler, tahvil, politika)


if __name__ == "__main__":
    for r in topla():
        print(r)
