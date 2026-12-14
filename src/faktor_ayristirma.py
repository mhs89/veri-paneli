"""Emtia/makro faktör ayrıştırması (kurallarla; yapay zekâ yok). Yalnızca bilgi; kararı ETKİLEMEZ.

"Neden düştü / yükseldi?" kutusunda piyasa ve sektör payından sonra gelen adım: hissenin (ya da altın, gümüş,
dolar gibi bir varlığın) haftalık getirisi, piyasa (BIST 100) ve sektörüne uygun emtia/makro serileri üzerine
regresyonla açıklanır:

    hisse_getirisi = a + b_piyasa × BIST100_getirisi + b_1 × faktör_1 + b_2 × faktör_2 + hata

- Faktör "getiri" türündeyse haftalık yüzde değişim, "fark" türündeyse (rafineri marjı $/varil, faiz puanı, VIX)
  haftalık düzey farkı kullanılır.
- Dönem katkısı = b × faktörün dönemdeki değişimi (getiri: yüzde, fark: düzey farkı).
- Dürüstlük kuralı: faktör ancak hem kendi t istatistiği |t| ≥ 2 hem de faktörlerin uyuma (R²) kattığı artış
  en az 5 puan ise "anlamlı" sayılır ve katkısı hesaplanır. Değilse "açıklanamadı" denir; katkı uydurulmaz.
- Haftalık veri kullanılır: Borsa İstanbul 18:00'de kapanır, ABD vadelileri gece işlem görür; günlük veride
  aynı gün eşleşmez.

Seriler ve hangi hisseye hangi faktörün uygulanacağı config/faktorler.yaml dosyasındadır.

    from src import faktor_ayristirma as fa
    fa.ayristir(hisse_kapanis, endeks_kapanis, {"dizel_marji": {"seri": s, "tur": "fark", "ad": "...", "birim": "$/varil"}},
                bas=pd.Timestamp("2025-12-09"), bit=pd.Timestamp("2026-12-09"))
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

AYAR_DOSYASI = Path(__file__).resolve().parent.parent / "config" / "faktorler.yaml"
MIN_HAFTA = 30          # regresyon için en az bu kadar ortak hafta
T_ESIK = 2.0            # faktörün kendi anlamlılığı
R2_ARTIS_ESIK = 0.05    # faktörlerin uyuma kattığı en az artış (5 puan)


def ayarlari_oku(dosya: Path = AYAR_DOSYASI) -> dict:
    try:
        return yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def hisse_faktorleri(kod: str, alt_grup: str | None = None, sektor: str | None = None,
                     ayar: dict | None = None) -> list[str]:
    """Hisseye uygulanacak faktör anahtarları: önce hisse kodu, sonra iş modeli grubu, sonra BIST sektörü."""
    h = (ayar if ayar is not None else ayarlari_oku()).get("hisse") or {}
    for anahtar, deger in (("kod", (kod or "").upper()), ("alt_sektor", alt_grup), ("sektor", sektor)):
        liste = (h.get(anahtar) or {}).get(deger) if deger else None
        if liste:
            return list(liste)
    return []


def emsal_yok_notu(kod: str, ayar: dict | None = None) -> str | None:
    """Borsada gerçek emsali olmayan hisseler için açıklama (ör. TUPRS: tek rafineri)."""
    return ((ayar if ayar is not None else ayarlari_oku()).get("emsal_yok") or {}).get((kod or "").upper())


def _tz_siz(s: pd.Series) -> pd.Series:
    s = s.dropna()
    idx = pd.to_datetime(s.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    return pd.Series(s.to_numpy(dtype=float), index=idx.normalize()).sort_index()


def _naif(t) -> pd.Timestamp:
    """Saat dilimli tarihi saat dilimsiz güne çevirir (borsapy İstanbul, Yahoo New York saatiyle döner; karşılaştırma
    TypeError vermesin)."""
    t = pd.Timestamp(t)
    return (t.tz_localize(None) if t.tzinfo is not None else t).normalize()


def haftalik(s: pd.Series) -> pd.Series:
    return _tz_siz(s).resample("W-FRI").last().dropna()


def turet(bilesenler: dict[str, float], ham: dict[str, pd.Series]) -> pd.Series | None:
    """Doğrusal bileşim: {"HO=F": 42, "BZ=F": -1} -> 42×dizel($/galon) − Brent = dizel marjı ($/varil)."""
    parcalar = []
    for sembol, katsayi in bilesenler.items():
        s = ham.get(sembol)
        if s is None or s.dropna().empty:
            return None
        parcalar.append(_tz_siz(s) * float(katsayi))
    df = pd.concat(parcalar, axis=1, join="inner").dropna()
    return df.sum(axis=1) if not df.empty else None


def _degisim(s: pd.Series, tur: str) -> pd.Series:
    return s.pct_change() if tur == "getiri" else s.diff()


def _ols(y: np.ndarray, X: np.ndarray) -> dict:
    """Sabitli en küçük kareler: katsayılar, t istatistikleri ve R²."""
    n = len(y)
    A = np.column_stack([np.ones(n), X]) if X.size else np.ones((n, 1))
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    artik = y - A @ beta
    rss = float(artik @ artik)
    tss = float(((y - y.mean()) ** 2).sum())
    k = A.shape[1]
    sigma2 = rss / max(n - k, 1)
    try:
        se = np.sqrt(np.diag(sigma2 * np.linalg.inv(A.T @ A)))
    except np.linalg.LinAlgError:
        se = np.full(k, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = beta / se
    return {"beta": beta[1:], "t": t[1:], "r2": 1 - rss / tss if tss > 0 else 0.0}


def _deger(s: pd.Series, tarih: pd.Timestamp) -> float | None:
    s = _tz_siz(s)
    once = s[s.index <= _naif(tarih)]
    if once.empty:
        return None
    v = float(once.iloc[-1])
    return None if math.isnan(v) else v


def donem_degisimi(s: pd.Series, tur: str, bas: pd.Timestamp, bit: pd.Timestamp) -> dict | None:
    v0, v1 = _deger(s, bas), _deger(s, bit)
    if v0 is None or v1 is None or (tur == "getiri" and v0 == 0):
        return None
    return {"bas": v0, "bit": v1, "degisim": (v1 / v0 - 1) if tur == "getiri" else (v1 - v0)}


def ayristir(hedef: pd.Series, endeks: pd.Series | None, faktorler: dict[str, dict],
             bas: pd.Timestamp, bit: pd.Timestamp, min_hafta: int = MIN_HAFTA,
             kontrol: pd.Series | None = None) -> dict | None:
    """hedef: kapanış serisi (günlük ya da haftalık). faktorler: {anahtar: {seri, tur, ad, birim}}.
    kontrol: emsallerin ortanca fiyat endeksi; verilirse faktörün katkısı sektörün ötesinde ölçülür
    (sektör payı ayrıca hesaplandığı için emtia etkisi iki kez sayılmasın).
    Dönüş: {faktorler: [...], r2, r2_taban, r2_artis, hafta, beta_piyasa, anlamli, toplam_katki} ya da None."""
    if not faktorler or hedef is None or hedef.dropna().empty:
        return None
    bas, bit = _naif(bas), _naif(bit)
    faktorler = {a: f for a, f in faktorler.items()
                 if f and f.get("seri") is not None and not f["seri"].dropna().empty}
    if not faktorler:
        return None
    y = _degisim(haftalik(hedef), "getiri").rename("_y")
    sutunlar = [y]
    if endeks is not None and not endeks.dropna().empty:
        sutunlar.append(_degisim(haftalik(endeks), "getiri").rename("_piyasa"))
    if kontrol is not None and not kontrol.dropna().empty:
        sutunlar.append(_degisim(haftalik(kontrol), "getiri").rename("_sektor"))
    for anahtar, f in faktorler.items():
        sutunlar.append(_degisim(haftalik(f["seri"]), f.get("tur", "getiri")).rename(anahtar))
    df = pd.concat(sutunlar, axis=1, join="inner").replace([np.inf, -np.inf], np.nan).dropna()
    # Ayrıştırılan dönemden sonraki haftalar uyuma girmesin
    df = df[df.index <= bit + pd.Timedelta(days=6)]
    if len(df) < min_hafta:
        return None
    taban_sut = [c for c in ("_piyasa", "_sektor") if c in df]
    taban = _ols(df["_y"].to_numpy(), df[taban_sut].to_numpy()) if taban_sut else {"r2": 0.0, "beta": np.array([])}
    tum_sut = taban_sut + list(faktorler)
    tam = _ols(df["_y"].to_numpy(), df[tum_sut].to_numpy())
    r2_artis = tam["r2"] - taban["r2"]
    sonuc = []
    for i, anahtar in enumerate(faktorler, start=len(taban_sut)):
        f = faktorler[anahtar]
        b, t = float(tam["beta"][i]), float(tam["t"][i])
        anlamli = bool(abs(t) >= T_ESIK and r2_artis >= R2_ARTIS_ESIK)
        d = donem_degisimi(f["seri"], f.get("tur", "getiri"), bas, bit)
        katki = b * d["degisim"] if (anlamli and d is not None) else None
        sonuc.append({"anahtar": anahtar, "ad": f.get("ad", anahtar), "tur": f.get("tur", "getiri"),
                      "birim": f.get("birim", ""), "beta": b, "t": t, "anlamli": anlamli, "donem": d, "katki": katki})
    katkilar = [f["katki"] for f in sonuc if f["katki"] is not None]
    return {"faktorler": sonuc, "r2": tam["r2"], "r2_taban": taban["r2"], "r2_artis": r2_artis, "hafta": len(df),
            "beta_piyasa": float(tam["beta"][0]) if "_piyasa" in taban_sut else None,
            "sektor_kontrollu": "_sektor" in taban_sut,
            "anlamli": bool(katkilar), "toplam_katki": float(sum(katkilar)) if katkilar else None}


# ---------------------------------------------------------------- metin

def _yuzde(v: float | None) -> str:
    return "–" if v is None else f"%{v * 100:+.1f}".replace(".", ",").replace("%+", "+%").replace("%-", "-%")


def _sayi(v: float, basamak: int = 1) -> str:
    return f"{v:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def degisim_metni(f: dict) -> str:
    """'Dizel marjı 28,2 → 52,3 $/varil (+24,1)' ya da 'Brent petrol +%46,0'."""
    d = f.get("donem")
    if not d:
        return f"{f['ad']}: veri yok"
    if f["tur"] == "fark":
        fark = d["degisim"]
        isaret = "+" if fark >= 0 else "-"
        b = 2 if f.get("birim") == "puan" else 1
        return (f"{f['ad']} {_sayi(d['bas'], b)} → {_sayi(d['bit'], b)} {f.get('birim', '')}".rstrip()
                + f" ({isaret}{_sayi(abs(fark), b)})")
    return f"{f['ad']} {_yuzde(d['degisim'])}"


def ozet_metni(sonuc: dict | None) -> str:
    """Kısa açıklama: anlamlı faktörler ve katkıları ya da 'açıklanamadı'."""
    if not sonuc:
        return "Emtia/makro etkisi ölçülemedi (yeterli ortak veri yok)."
    anlamli = [f for f in sonuc["faktorler"] if f["katki"] is not None]
    uyum = f"uyum R² %{sonuc['r2'] * 100:.0f}, faktörlerin katkısı +{sonuc['r2_artis'] * 100:.0f} puan".replace(".", ",")
    if not anlamli:
        degisimler = "; ".join(degisim_metni(f) for f in sonuc["faktorler"])
        return (f"İlişki zayıf, açıklanamadı ({degisimler}; {uyum}, {sonuc['hafta']} hafta).")
    parcalar = [f"{degisim_metni(f)} → katkı {_yuzde(f['katki'])}" for f in anlamli]
    zayif = [f["ad"] for f in sonuc["faktorler"] if f["katki"] is None]
    metin = "; ".join(parcalar) + f" ({uyum}, {sonuc['hafta']} hafta)"
    if zayif:
        metin += f". {', '.join(zayif)} için ilişki zayıf"
    return metin + "."


# ---------------------------------------------------------------- veri

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={kod}"


def _fred(kod: str, yil: int = 3) -> pd.Series | None:
    """FRED serisi (anahtarsız CSV). Boş günler '.' olarak gelir."""
    import io
    import urllib.request
    istek = urllib.request.Request(FRED_CSV.format(kod=kod), headers={"User-Agent": "Mozilla/5.0 (veri-paneli)"})
    with urllib.request.urlopen(istek, timeout=10) as yanit:
        df = pd.read_csv(io.BytesIO(yanit.read()))
    df.columns = ["tarih", "deger"]
    s = pd.Series(pd.to_numeric(df["deger"], errors="coerce").to_numpy(), index=pd.to_datetime(df["tarih"])).dropna()
    return s[s.index >= pd.Timestamp.now() - pd.DateOffset(years=yil)]


def _yf(semboller: list[str], donem: str = "2y") -> dict[str, pd.Series]:
    import yfinance as yf
    sonuc: dict[str, pd.Series] = {}
    try:
        df = yf.download(semboller, period=donem, progress=False, auto_adjust=False, group_by="column", threads=False,
                         timeout=10)
        kapanis = df["Close"] if "Close" in df else None
        if isinstance(kapanis, pd.Series):
            kapanis = kapanis.to_frame(semboller[0])
        for s in semboller:
            if kapanis is not None and s in kapanis and kapanis[s].dropna().size:
                sonuc[s] = kapanis[s].dropna()
    except Exception:
        pass
    for s in semboller:  # toplu indirmede eksik kalanlar tek tek
        if s in sonuc:
            continue
        try:
            h = yf.Ticker(s).history(period=donem, auto_adjust=False, timeout=10)["Close"].dropna()
            if h.size:
                sonuc[s] = h
        except Exception:
            continue
    return {k: _tz_siz(v) for k, v in sonuc.items()}


# Toplam bekleme sınırı (14.12.2026, canlıda "Etkenler hesaplanıyor…" takılı kaldı): Yahoo ve FRED aynı anda
# istenir; süre dolunca gelen kadarıyla devam edilir, gelmeyen faktör atlanır. İş parçacıkları beklenmez.
TOPLAM_SURE = 25
_HAVUZ = None


def _havuz():
    global _HAVUZ
    if _HAVUZ is None:
        from concurrent.futures import ThreadPoolExecutor
        _HAVUZ = ThreadPoolExecutor(max_workers=6, thread_name_prefix="faktor")
    return _HAVUZ


def seriler_getir(anahtarlar: list[str], ayar: dict | None = None, yf_getir=None, fred_getir=None,
                  sure: float | None = TOPLAM_SURE) -> dict[str, dict]:
    """Faktör anahtarlarından {anahtar: {seri, tur, ad, birim}}. Alınamayan ya da süresinde gelmeyen faktör
    sessizce atlanır (sure: toplam bekleme, saniye; None = sınırsız)."""
    from concurrent.futures import wait
    ayar = ayar if ayar is not None else ayarlari_oku()
    tanimlar = ayar.get("seriler") or {}
    yf_getir = yf_getir or _yf
    fred_getir = fred_getir or _fred
    gereken = {s for a in anahtarlar for s in ([tanimlar.get(a, {}).get("yf")] + list((tanimlar.get(a, {}).get("formul") or {})))
               if s}
    havuz = _havuz()
    isler = {}
    if gereken:
        isler["yf"] = havuz.submit(yf_getir, sorted(gereken))
    for a in anahtarlar:
        t = tanimlar.get(a) or {}
        if t.get("fred") and not t.get("yf") and not t.get("formul"):
            isler[("fred", a)] = havuz.submit(fred_getir, t["fred"])
    if isler:
        wait(list(isler.values()), timeout=sure)

    def sonucu(anahtar):
        f = isler.get(anahtar)
        if f is None or not f.done():
            return None
        try:
            return f.result()
        except Exception:
            return None

    ham = sonucu("yf") or {}
    sonuc = {}
    for a in anahtarlar:
        t = tanimlar.get(a)
        if not t:
            continue
        seri = None
        try:
            if t.get("formul"):
                seri = turet(t["formul"], ham)
            elif t.get("yf"):
                seri = ham.get(t["yf"])
            elif t.get("fred"):
                seri = sonucu(("fred", a))
        except Exception:
            seri = None
        if seri is not None and not seri.dropna().empty:
            sonuc[a] = {"seri": seri, "tur": t.get("tur", "getiri"), "ad": t.get("ad", a), "birim": t.get("birim", "")}
    return sonuc


# ---------------------------------------------------------------- altın, gümüş, dolar

def emtia_aciklamasi(varlik: str, seriler: dict[str, dict], gun: int, ayar: dict | None = None,
                     bit: pd.Timestamp | None = None) -> dict | None:
    """Altın/gümüş/dolar için dönem hareketi ve etkenlerin tahmini katkısı.
    gun: takvim günü (7, 30, 91, 182, 365). Uyum için son 2 yılın haftalık verisi kullanılır."""
    ayar = ayar if ayar is not None else ayarlari_oku()
    tanim = (ayar.get("emtia") or {}).get(varlik)
    if not tanim or tanim["hedef"] not in seriler:
        return None
    hedef = seriler[tanim["hedef"]]["seri"]
    if hedef is None or hedef.dropna().empty:
        return None
    bit = _naif(bit) if bit is not None else _tz_siz(hedef).index[-1]
    bas = bit - pd.Timedelta(days=gun)
    hareket = donem_degisimi(hedef, "getiri", bas, bit)
    faktorler = {a: seriler[a] for a in tanim.get("faktorler", []) if a in seriler}
    sonuc = ayristir(hedef, None, faktorler, bas, bit, min_hafta=40) if faktorler else None
    beklenen = tanim.get("beklenen") or {}
    satirlar = []
    for f in (sonuc or {}).get("faktorler", []):
        yon = beklenen.get(f["anahtar"])
        d = f.get("donem")
        kural = None
        if yon and d and d["degisim"]:
            olumlu = (d["degisim"] > 0) == (yon > 0)
            kural = "genel kurala göre olumlu" if olumlu else "genel kurala göre olumsuz"
        satirlar.append({**f, "kural": kural})
    toplam = hareket["degisim"] if hareket else None
    katki = (sonuc or {}).get("toplam_katki")
    return {"varlik": varlik, "toplam": toplam, "bas": bas, "bit": bit, "satirlar": satirlar, "sonuc": sonuc,
            "aciklanamayan": (toplam - katki) if (toplam is not None and katki is not None) else None,
            "not": tanim.get("not"), "ozet": emtia_ozeti(varlik, toplam, sonuc)}


def emtia_ozeti(varlik: str, toplam: float | None, sonuc: dict | None) -> str:
    if toplam is None:
        return f"{varlik}: bu dönem için veri yok."
    if abs(toplam) < 0.01:
        return f"{varlik} bu dönemde belirgin hareket etmedi ({_yuzde(toplam)})."
    yon = "yükseldi" if toplam > 0 else "düştü"
    cumle = f"{varlik} {_yuzde(toplam)} {yon}."
    if not sonuc:
        return cumle + " Etkenlerin katkısı ölçülemedi (yeterli ortak veri yok)."
    anlamli = [f for f in sonuc["faktorler"] if f["katki"] is not None]
    if not anlamli:
        return cumle + (f" Etkenlerle ilişki son 2 yılda zayıf (uyum R² %{sonuc['r2'] * 100:.0f}); "
                        "hareketin nedeni bu verilerle açıklanamadı.")
    en = max(anlamli, key=lambda f: abs(f["katki"]))
    katki = sonuc["toplam_katki"]
    if katki * toplam < 0:
        cumle += (f" Ölçülen etkenler ters yönde ({_yuzde(katki)}) itti: {degisim_metni(en)}. "
                  f"Hareket bu etkenlerle açıklanamıyor.")
        return cumle
    cumle += (f" Ölçülen etkenler toplam {_yuzde(katki)} açıklıyor; en büyük pay: {degisim_metni(en)}, "
              f"katkı {_yuzde(en['katki'])}.")
    kalan = toplam - katki
    if abs(kalan) >= max(abs(toplam) * 0.5, 0.005):
        cumle += f" Kalan {_yuzde(kalan)} bu etkenlerle açıklanamadı."
    return cumle


def emsal_ortanca_endeksi(emsaller: dict[str, pd.Series]) -> pd.Series | None:
    """Emsallerin haftalık getirilerinin ortancasından fiyat endeksi (başlangıç 1)."""
    getiriler = [_degisim(haftalik(s), "getiri") for s in (emsaller or {}).values() if s is not None and s.dropna().size]
    if not getiriler:
        return None
    df = pd.concat(getiriler, axis=1).replace([np.inf, -np.inf], np.nan)
    ortanca = df.median(axis=1, skipna=True).dropna()
    return (1 + ortanca).cumprod() if not ortanca.empty else None


def kisa_metin(sonuc: dict | None) -> str:
    """Özet cümlesi için: anlamlı faktörlerin dönem değişimi ('Brent petrol +%42,4')."""
    return ", ".join(degisim_metni(f) for f in (sonuc or {}).get("faktorler", []) if f["katki"] is not None)
