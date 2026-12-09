"""EMA 20/50 kesişimi piyasaya giriş kapısı olarak işe yarar mı? (40 haftalık ortalama kapısıyla kıyas)

Kullanıcı sorusu (09.12.2026): internette sık geçen günlük EMA 20/50 stratejisi "piyasaya girmek için doğru
zaman mı?" ekranında bizim kuralımızdan iyi mi?
  - Giriş: EMA20, EMA50'yi yukarı keser ve fiyat ikisinin de üstündedir. Geri çekilmede EMA20/50'ye dokunup
    tepki alınca yeniden giriş.
  - Çıkış: EMA20, EMA50'nin altına iner veya kapanış EMA50'nin altına iner.
Mevcut kural: BIST 100 haftalık kapanışı 40 haftalık ortalamasının üstündeyse kapı açık (src/geri_test.py).

Ön kayıt: config/on_kayit.yaml → ema_kapi_testi (sonuçlara bakmadan önce yazıldı).

İki bölüm:
  A. Endeks zamanlaması (asıl soru, uzun geçmiş 2005+): kapı açıkken BIST 100'de, kapalıyken katılım
     fonunda (fon verisi yokken TÜFE kadar). Her giriş/çıkışta işlem maliyeti. Ölçümler: yıllık ve reel getiri,
     en büyük düşüş, giriş sayısı, yanlış sinyal (20 işlem günü içinde kapanan / zararla kapanan), 6 ve 12 aylık
     pencerelerde enflasyonu yenme, kapı açıldığında endeksin dipten ne kadar yükselmiş olduğu, rastgele kapı
     kıyası (aynı giriş sayısı ve piyasada kalma oranı), Deflated Sharpe.
  B. Hisse portföyü: mevcut momentum kuralları (geri_test) aynı, yalnızca piyasa kapısı değişir.

    python -m src.ema_kapi_testi   -> raporlar/ema_kapi_testi_<tarih>.md
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "ema_kapi_testi"
BASLANGIC = "2005-01-01"
GELISTIRME_BITIS = "2025-12-31"
ALT_DONEMLER = [("2006-01-01", "2012-12-31"), ("2013-01-01", "2019-12-31"), ("2020-01-01", "2025-12-31")]
GIRIS_MALIYETI = 0.002 + 0.003   # komisyon + kayma (geri_test ile aynı)
CIKIS_MALIYETI = 0.002
KISA_OMUR_GUN = 20               # bu kadar işlem günü içinde kapanan sinyal "kısa ömürlü" (testere)
EZME = 0.10
PENCERE_ADIM = 20                # işlem günü: yaklaşık her ay yeni başlangıç
UFUKLAR = [(126, "6 ay"), (252, "12 ay")]
ANA = "40h ortalama (mevcut kural)"
EMA = "EMA 20/50 (resimdeki kural)"


# ----------------------------------------------------------------- kapılar
def ema(seri: pd.Series, n: int) -> pd.Series:
    return seri.ewm(span=n, adjust=False, min_periods=n).mean()


def kapi_40h(kapanis: pd.Series, hafta: int = 40, ustel: bool = False) -> pd.Series:
    """Günlük seri: o günün kapanışında bilinen haftalık kapı. Cuma kapanışında hesaplanır, sonraki
    Cuma'ya kadar aynı kalır (src/geri_test.py ile aynı mantık; ustel=True 40 haftalık üstel ortalama)."""
    h = kapanis.resample("W-FRI").last().dropna()
    ort = h.ewm(span=hafta, adjust=False, min_periods=hafta).mean() if ustel else h.rolling(hafta, min_periods=hafta).mean()
    acik = (h > ort) & ort.notna()
    # Haftanın son işlem günü Cuma değilse (tatil) değer o güne yazılır; ileriye taşınır
    son_gun = kapanis.groupby(kapanis.index.to_period("W-FRI")).apply(lambda s: s.index[-1])
    acik.index = [son_gun.get(t.to_period("W-FRI"), t) for t in acik.index]
    return acik.reindex(kapanis.index).ffill().fillna(False).astype(bool)


def kapi_ema(kapanis: pd.Series, kisa: int = 20, uzun: int = 50, fiyat_teyidi: bool = True) -> pd.Series:
    """Resimdeki kural. fiyat_teyidi=True: açılış için EMA20 > EMA50 ve kapanış > EMA20 (dolayısıyla > EMA50);
    kapanış: EMA20 < EMA50 veya kapanış < EMA50. Kapı kapalıyken trend hâlâ yukarıysa (EMA20 > EMA50) fiyat
    EMA20'nin üstüne dönünce yeniden açılır (geri çekilme girişi). fiyat_teyidi=False: yalnızca EMA20 > EMA50."""
    k, u = ema(kapanis, kisa), ema(kapanis, uzun)
    if not fiyat_teyidi:
        return ((k > u) & u.notna()).astype(bool)
    c, kv, uv = kapanis.to_numpy(), k.to_numpy(), u.to_numpy()
    acik = np.zeros(len(c), dtype=bool)
    durum = False
    for i in range(len(c)):
        if np.isnan(uv[i]) or np.isnan(kv[i]):
            durum = False
        elif durum:
            durum = not (kv[i] < uv[i] or c[i] < uv[i])
        else:
            durum = kv[i] > uv[i] and c[i] > kv[i] and c[i] > uv[i]
        acik[i] = durum
    return pd.Series(acik, index=kapanis.index)


def kapilar(kapanis: pd.Series) -> dict[str, pd.Series]:
    return {
        ANA: kapi_40h(kapanis),
        "40h üstel ortalama": kapi_40h(kapanis, ustel=True),
        EMA: kapi_ema(kapanis),
        "Yalnız EMA20 > EMA50": kapi_ema(kapanis, fiyat_teyidi=False),
        "Hep piyasada (kapısız)": pd.Series(True, index=kapanis.index),
    }


# ----------------------------------------------------------------- A. endeks zamanlaması
def zamanla(kapanis: pd.Series, kapi: pd.Series, nakit_r: pd.Series,
            giris: float = GIRIS_MALIYETI, cikis: float = CIKIS_MALIYETI) -> pd.Series:
    """Kapı t günü kapanışında açıksa t+1 günü endeks getirisi, değilse nakit getirisi. Pozisyon değişen
    günlerde maliyet düşülür. Değer serisi (1'den başlar)."""
    poz = kapi.shift(1, fill_value=False).astype(bool)
    r = kapanis.pct_change().fillna(0.0)
    n = nakit_r.reindex(kapanis.index).fillna(0.0)
    g = np.where(poz, r, n)
    onceki = poz.shift(1, fill_value=False)
    maliyet = np.where(poz & ~onceki, giris, 0.0) + np.where(~poz & onceki, cikis, 0.0)
    return pd.Series(np.cumprod((1 + g) * (1 - maliyet)), index=kapanis.index)


def sinyaller(kapanis: pd.Series, kapi: pd.Series, bas=None, bit=None,
              giris: float = GIRIS_MALIYETI, cikis: float = CIKIS_MALIYETI) -> pd.DataFrame:
    """Her kapı açılışı bir işlem: açılış günü kapanışından kapanış günü kapanışına (maliyet dahil).
    Ayrıca kapı açıldığında endeks önceki kapalı dönemin dibinden ne kadar yükselmişti."""
    k = kapi.astype(bool).to_numpy()
    c = kapanis.to_numpy()
    idx = kapanis.index
    satirlar, ac, son_kapanis = [], None, 0
    for i in range(1, len(k) + 1):
        simdi = k[i] if i < len(k) else False
        if i < len(k) and simdi and not k[i - 1]:
            ac = i
        elif ac is not None and (i == len(k) or (not simdi and k[i - 1])):
            kap = i if i < len(k) else len(k) - 1
            dip = float(np.nanmin(c[son_kapanis:ac + 1])) if ac >= son_kapanis else c[ac]
            satirlar.append({"Açıldı": idx[ac], "Kapandı": idx[kap], "Süre (gün)": kap - ac,
                             "Getiri": c[kap] / c[ac] * (1 - giris) * (1 - cikis) - 1,
                             "Dipten açılışa": c[ac] / dip - 1,
                             "Açık kaldı mı": i == len(k)})
            son_kapanis, ac = kap, None
    s = pd.DataFrame(satirlar)
    if s.empty:
        return s
    if bas is not None:
        s = s[s["Açıldı"] >= pd.Timestamp(bas)]
    if bit is not None:
        s = s[s["Açıldı"] <= pd.Timestamp(bit)]
    return s.reset_index(drop=True)


def yillik(deger: pd.Series) -> float:
    d = deger.dropna()
    yil = (d.index[-1] - d.index[0]).days / 365.25
    return float((d.iloc[-1] / d.iloc[0]) ** (1 / yil) - 1) if yil > 0 and len(d) > 1 else np.nan


def dusus(deger: pd.Series) -> float:
    d = deger.dropna()
    return float((d / d.cummax() - 1).min()) if len(d) else np.nan


def ozet_satiri(ad: str, deger: pd.Series, kapi: pd.Series, kapanis: pd.Series, tufe: pd.Series, bas, bit) -> dict:
    d = deger.loc[bas:bit]
    t = tufe.reindex(d.index).ffill()
    yl = (d.index[-1] - d.index[0]).days / 365.25
    # Dönem sonunda kesilir: dönemden sonra kapanan işlem "açık kaldı" sayılır, sonrası görülmez
    sg = sinyaller(kapanis.loc[:bit], kapi.loc[:bit], bas, bit)
    tam = sg[~sg["Açık kaldı mı"]] if len(sg) else sg
    reel = (1 + yillik(d)) / (1 + yillik(t)) - 1 if t.notna().all() else np.nan
    return {"Kapı": ad, "Yıllık getiri": yillik(d), "Reel yıllık (TÜFE üstü)": reel,
            "En büyük düşüş": dusus(d), "Piyasada": float(kapi.shift(1, fill_value=False).loc[bas:bit].mean()),
            "Giriş sayısı": len(sg), "Yılda giriş": len(sg) / yl if yl > 0 else np.nan,
            "20 günde kapanan": float((tam["Süre (gün)"] <= KISA_OMUR_GUN).mean()) if len(tam) else np.nan,
            "Zararla kapanan": float((tam["Getiri"] < 0).mean()) if len(tam) else np.nan,
            "İşlem başı ortanca": float(tam["Getiri"].median()) if len(tam) else np.nan}


def pencereler(degerler: dict[str, pd.Series], tufe: pd.Series, fon: pd.Series | None, durum: pd.Series,
               bas, bit, adim: int = PENCERE_ADIM) -> pd.DataFrame:
    """Her `adim` işlem gününde başlayan 6/12 aylık pencereler: her kapının getirisi, TÜFE ve fon.
    durum: başlangıç gününde 40h kapısı açık mı (bugünkü gibi 'piyasa düşüşte' başlangıçları ayırmak için)."""
    idx = next(iter(degerler.values())).index
    t = tufe.reindex(idx).ffill()
    f = fon.reindex(idx).ffill() if fon is not None else None
    secili = [j for j, d in enumerate(idx) if pd.Timestamp(bas) <= d <= pd.Timestamp(bit)][::adim]
    satirlar = []
    for j in secili:
        for h, u in UFUKLAR:
            if j + h >= len(idx) or idx[j + h] > pd.Timestamp(bit):   # pencere kilitli döneme taşmasın
                continue
            satir = {"Başlangıç": idx[j], "Ufuk": u, "40h başta": "açık" if bool(durum.iloc[j]) else "kapalı",
                     "TÜFE": t.iloc[j + h] / t.iloc[j] - 1,
                     "Fon": (f.iloc[j + h] / f.iloc[j] - 1) if f is not None and pd.notna(f.iloc[j]) else np.nan}
            for ad, d in degerler.items():
                satir[ad] = d.iloc[j + h] / d.iloc[j] - 1
            satirlar.append(satir)
    return pd.DataFrame(satirlar)


def pencere_ozeti(p: pd.DataFrame, adlar, alt_kume: str | None = None) -> pd.DataFrame:
    if p.empty:
        return p
    if alt_kume:
        p = p[p["40h başta"] == alt_kume]
    satirlar = []
    for u in [u for _, u in UFUKLAR]:
        g = p[p["Ufuk"] == u]
        if g.empty:
            continue
        for ad in adlar:
            reel = (1 + g[ad]) / (1 + g["TÜFE"]) - 1
            satirlar.append({"Ufuk": u, "Kapı": ad, "Pencere": len(g), "Ortanca getiri": float(g[ad].median()),
                             "Enflasyonu yenen": float((reel > 0).mean()),
                             f"Açık farkla yenen (reel > %{EZME*100:.0f})": float((reel > EZME).mean()),
                             "Hep piyasadayı yenen": float((g[ad] > g["Hep piyasada (kapısız)"]).mean()),
                             "En kötü": float(g[ad].min())})
    return pd.DataFrame(satirlar)


def rastgele_kapi(kapi: pd.Series, adet: int = 500, tohum: int = 7) -> list[pd.Series]:
    """Aynı açık/kapalı dönem uzunlukları karıştırılarak kurulan rastgele kapılar: giriş sayısı ve
    piyasada kalma oranı aynı, yalnızca zamanlama rastgele."""
    k = kapi.astype(bool).to_numpy()
    if len(k) == 0:
        return []
    sinir = np.flatnonzero(np.diff(k.astype(int))) + 1
    parcalar = np.split(k, sinir)
    acik = [len(p) for p in parcalar if p[0]]
    kapali = [len(p) for p in parcalar if not p[0]]
    ilk = bool(k[0])
    rng = np.random.default_rng(tohum)
    sonuc = []
    for _ in range(adet):
        a, b = rng.permutation(acik), rng.permutation(kapali)
        dizi, ia, ib, durum = [], 0, 0, ilk
        while ia < len(a) or ib < len(b):
            if durum and ia < len(a):
                dizi.append(np.ones(a[ia], dtype=bool)); ia += 1
            elif not durum and ib < len(b):
                dizi.append(np.zeros(b[ib], dtype=bool)); ib += 1
            durum = not durum
        sonuc.append(pd.Series(np.concatenate(dizi)[:len(k)], index=kapi.index))
    return sonuc


def rastgele_yuzdelik(kapanis, kapi, nakit_r, bas, bit, adet: int = 500) -> dict | None:
    k = kapi.loc[bas:bit]
    if k.nunique() < 2:
        return None
    kp = kapanis.loc[bas:bit]
    nr = nakit_r.reindex(kp.index)
    strateji = yillik(zamanla(kp, k, nr))
    rastgele = np.array([yillik(zamanla(kp, r, nr)) for r in rastgele_kapi(k, adet)])
    return {"strateji": strateji, "rastgele_medyan": float(np.median(rastgele)),
            "rastgele_p90": float(np.quantile(rastgele, 0.9)), "yuzdelik": float((rastgele < strateji).mean()),
            "gecti": float((rastgele < strateji).mean()) >= 0.90, "adet": adet}


# ----------------------------------------------------------------- B. hisse portföyü
def haftalik_kapi(gunluk_kapi: pd.Series, haftalik_index: pd.DatetimeIndex) -> pd.Series:
    """Günlük kapının her haftanın son işlem günündeki değeri, haftalık (W-FRI) indekse."""
    h = gunluk_kapi.astype(bool).resample("W-FRI").last()
    return h.reindex(haftalik_index).ffill().fillna(False).astype(bool)


# ----------------------------------------------------------------- rapor yardımcıları
def _y(v, isaret: bool = False) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.0f}" if isaret else f"%{v*100:.0f}"


def _tablo(t: pd.DataFrame, isaretli=()) -> str:
    t = t.copy()
    for c in t.columns:
        if c in ("Giriş sayısı", "Pencere", "Süre (gün)", "İşlem sayısı", "Kapı kapanınca satış", "Ort. tutma (hafta)"):
            t[c] = t[c].map(lambda v: "–" if pd.isna(v) or isinstance(v, str) and not v else
                            v if isinstance(v, str) else f"{v:.0f}")
        elif c == "Yılda giriş":
            t[c] = t[c].map(lambda v: "–" if pd.isna(v) else f"{v:.1f}")
        elif t[c].dtype.kind == "f":
            t[c] = t[c].map(lambda v, c=c: _y(v, c in isaretli))
        elif t[c].dtype.kind == "M":
            t[c] = t[c].dt.strftime("%d.%m.%Y")
    return t.to_markdown(index=False)


ISARETLI = ("Yıllık getiri", "Reel yıllık (TÜFE üstü)", "En büyük düşüş", "İşlem başı ortanca", "Ortanca getiri",
            "En kötü", "Getiri", "Dipten açılışa", "Ortanca dipten")


# ----------------------------------------------------------------- veri
def veri_al():
    """Günlük BIST 100 (2005+), günlük TÜFE endeksi, katılım fonu ve nakit getirisi."""
    import borsapy as bp

    from src import katilim_fonu, veri

    x = veri._standartlastir(bp.Index("XU100").history(start=BASLANGIC))
    x = veri.kurumsal_islem_duzelt(x, "XU100")    # Temmuz 2020'deki 100'e bölme düzeltilmemişse
    kapanis = x["Close"].dropna()
    tufe_ham = bp.Inflation().tufe(start=BASLANGIC)
    tufe_ham.index = pd.to_datetime(tufe_ham.index).tz_localize(None)
    aylik = tufe_ham["MonthlyInflation"].sort_index() / 100
    tufe_ay = (1 + aylik).cumprod()
    tufe = tufe_ay.reindex(tufe_ay.index.union(kapanis.index)).ffill().reindex(kapanis.index)
    kod, fon = katilim_fonu.seri("KTV", BASLANGIC)
    fon_g = fon.reindex(fon.index.union(kapanis.index)).ffill().reindex(kapanis.index) if fon is not None else None
    # Nakit: fon varsa fonun günlük getirisi, öncesinde TÜFE kadar (reel sıfır)
    nakit_r = tufe.pct_change().fillna(0.0)
    if fon_g is not None:
        fr = fon_g.pct_change()
        nakit_r = fr.where(fr.notna() & fon_g.shift(1).notna(), nakit_r)
    fon_notu = f"{kod} ({fon.index[0]:%m.%Y}'den beri)" if fon is not None else "alınamadı"
    return kapanis, tufe, fon_g, nakit_r.fillna(0.0), fon_notu


# ----------------------------------------------------------------- çalıştırma
def bolum_a(kapanis, tufe, fon, nakit_r, kilit_acik: bool) -> tuple[list[str], dict]:
    from src import dogruluk

    kp = kapilar(kapanis)
    degerler = {ad: zamanla(kapanis, k, nakit_r) for ad, k in kp.items()}
    ilk = max(kapanis.index[0] + pd.Timedelta(days=400), pd.Timestamp("2006-01-01"))
    tam_bas, tam_bit = ilk.strftime("%Y-%m-%d"), GELISTIRME_BITIS
    md = ["## A. Endeks zamanlaması: kapı açıkken BIST 100, kapalıyken katılım fonu", "",
          f"Dönem {ilk:%d.%m.%Y} – 31.12.2025 (kural ayarı bu dönemde; 2026 kilitli). Kapı günün kapanışında "
          "okunur, işlem ertesi gün. Girişte %0,5 (komisyon + kayma), çıkışta %0,2 maliyet.", ""]
    tablo = pd.DataFrame([ozet_satiri(ad, degerler[ad], kp[ad], kapanis, tufe, tam_bas, tam_bit) for ad in kp])
    tablo.loc[len(tablo)] = {"Kapı": "TÜFE", "Yıllık getiri": yillik(tufe.loc[tam_bas:tam_bit])}
    md += ["### Tüm dönem", "", _tablo(tablo, ISARETLI), "",
           "\"20 günde kapanan\": kapı açıldıktan sonra 20 işlem günü (yaklaşık 1 ay) içinde yeniden kapandı "
           "(yatay piyasada testere). \"Zararla kapanan\": açılıştan kapanışa endeks, maliyet dahil, zararda.", ""]
    for b, s in ALT_DONEMLER:
        t = pd.DataFrame([ozet_satiri(ad, degerler[ad], kp[ad], kapanis, tufe, b, s) for ad in kp])
        md += [f"### {b[:4]}–{s[:4]}", "", _tablo(t[["Kapı", "Yıllık getiri", "Reel yıllık (TÜFE üstü)",
                                                   "En büyük düşüş", "Giriş sayısı", "Zararla kapanan"]], ISARETLI), ""]

    p = pencereler(degerler, tufe, fon, kp[ANA], tam_bas, tam_bit)
    adlar = list(kp)
    md += ["### 6 ve 12 aylık pencereler (her ay yeni başlangıç)", "",
           "Asıl başarı ölçütü: o gün başlasaydım 6 / 12 ay sonra enflasyonu açık farkla yener miydim?", "",
           _tablo(pencere_ozeti(p, adlar), ISARETLI), "",
           "#### Yalnız başlangıçta piyasa düşüşteyken (40h kapısı kapalı; bugünkü duruma benzer)", "",
           _tablo(pencere_ozeti(p, adlar, "kapalı"), ISARETLI), ""]

    # Teyit beklersem ne kadar kaçırırım
    satirlar = []
    for ad in (ANA, "40h üstel ortalama", EMA, "Yalnız EMA20 > EMA50"):
        s = sinyaller(kapanis.loc[:tam_bit], kp[ad].loc[:tam_bit], tam_bas, tam_bit)
        if len(s):
            satirlar.append({"Kapı": ad, "Giriş sayısı": len(s), "Ortanca dipten": float(s["Dipten açılışa"].median()),
                             "Ortanca süre (gün)": float(s["Süre (gün)"].median())})
    acilis = pd.DataFrame(satirlar)
    if len(acilis):
        acilis["Ortanca süre (gün)"] = acilis["Ortanca süre (gün)"].map(lambda v: f"{v:.0f}")
    md += ["### Kapı açıldığında endeks dipten ne kadar yükselmişti?", "",
           "Kapalı dönemin dibinden açılış gününe BIST 100 (nominal). Düşük = dibe yakın girer ama daha sık "
           "yanılır; yüksek = geç ama daha emin.", "", _tablo(acilis, ISARETLI) if len(acilis) else "–", ""]

    # Büyük dönüşlerde iki kapının açılış tarihleri
    s40 = sinyaller(kapanis.loc[:tam_bit], kp[ANA].loc[:tam_bit], tam_bas, tam_bit)
    sem = sinyaller(kapanis.loc[:tam_bit], kp[EMA].loc[:tam_bit], tam_bas, tam_bit)
    karsi = []
    for _, r in s40.iterrows():
        once = sem[(sem["Açıldı"] <= r["Açıldı"]) & (sem["Açıldı"] >= r["Açıldı"] - pd.Timedelta(days=200))]
        if len(once):
            e = once.iloc[0]
            karsi.append({"40h açıldı": r["Açıldı"], "EMA ilk açıldı": e["Açıldı"],
                          "Kaç gün önce": (r["Açıldı"] - e["Açıldı"]).days,
                          "Arada EMA girişi": len(once), "40h işlemi": r["Getiri"],
                          "EMA'nın o dönemdeki girişleri (toplam)": float(np.prod(1 + once["Getiri"]) - 1)})
    if karsi:
        kt = pd.DataFrame(karsi)
        kt["Kaç gün önce"] = kt["Kaç gün önce"].map(str)
        kt["Arada EMA girişi"] = kt["Arada EMA girişi"].map(str)
        md += ["### 40h kapısı her açıldığında EMA kapısı ne kadar önce açılmıştı?", "",
               "Son 200 gündeki EMA açılışları. \"Arada EMA girişi\" 1'den büyükse EMA o arada yanlış sinyal de verdi.",
               "", _tablo(kt, ("40h işlemi", "EMA'nın o dönemdeki girişleri (toplam)")), ""]

    # Şans ve aşırı uyum
    md += ["### Şans kontrolü: rastgele zamanlı kapılar", ""]
    sans = {}
    for ad in (ANA, "40h üstel ortalama", EMA, "Yalnız EMA20 > EMA50"):
        r = rastgele_yuzdelik(kapanis, kp[ad], nakit_r, tam_bas, tam_bit)
        sans[ad] = r
        if r:
            md.append(f"- **{ad}:** yıllık %{r['strateji']*100:.1f}; aynı giriş sayısı ve piyasada kalma süresiyle "
                      f"rastgele zamanlanmış {r['adet']} kapının **%{r['yuzdelik']*100:.0f}'inden** iyi "
                      f"(rastgele ortanca %{r['rastgele_medyan']*100:.1f}, ilk %10 eşiği %{r['rastgele_p90']*100:.1f}). "
                      f"Ölçüt %90: **{'geçti' if r['gecti'] else 'geçmedi'}**.")
    md += ["", "### Aşırı uyum kontrolü: Deflated Sharpe (çakışmayan 6 aylık dönemler, TÜFE üstü)", ""]
    dsr = {}
    for ad in (ANA, "40h üstel ortalama", EMA, "Yalnız EMA20 > EMA50", "Hep piyasada (kapısız)"):
        fazla = dogruluk.fazla_getiri(degerler[ad], tufe, tam_bas, tam_bit, 6)
        dogruluk.deneme_kaydet(TEST_ADI, ad, "6 ay", fazla)
        d = dogruluk.deflated_sharpe(fazla, dogruluk.deneme_sayisi(), dogruluk.sharpe_varyansi("6 ay"))
        dsr[ad] = d
        md.append(dogruluk.dsr_md(ad, d))
    md.append("")

    # Kilitli dönem
    md += ["### 2026 (kilitli dönem)", ""]
    if kilit_acik:
        dogruluk.kilit_acilisi_kaydet(TEST_ADI)
        t = pd.DataFrame([ozet_satiri(ad, degerler[ad], kp[ad], kapanis, tufe, "2026-01-01", None) for ad in kp])
        md += [_tablo(t, ISARETLI), ""]
    md += [dogruluk.kilit_md(TEST_ADI, kilit_acik), ""]

    # Bugünkü durum (sonuç değil, canlı bilgi)
    son = kapanis.index[-1]
    e20, e50 = ema(kapanis, 20).iloc[-1], ema(kapanis, 50).iloc[-1]
    md += ["### Bugünkü durum", "",
           f"{son:%d.%m.%Y} kapanışı {kapanis.iloc[-1]:,.0f}; EMA20 {e20:,.0f}, EMA50 {e50:,.0f}. " +
           "; ".join(f"{ad}: **{'açık' if bool(kp[ad].iloc[-1]) else 'kapalı'}**"
                     for ad in (ANA, "40h üstel ortalama", EMA, "Yalnız EMA20 > EMA50")) + ".", ""]

    ana = tablo.set_index("Kapı")
    pz = pencere_ozeti(p, adlar).set_index(["Ufuk", "Kapı"])
    olcut = {
        "reel_daha_yuksek": bool(ana.at[EMA, "Reel yıllık (TÜFE üstü)"] > ana.at[ANA, "Reel yıllık (TÜFE üstü)"]),
        "12ay_enf_yenme": bool(pz.at[("12 ay", EMA), "Enflasyonu yenen"] >= pz.at[("12 ay", ANA), "Enflasyonu yenen"]),
        "rastgele": bool(sans.get(EMA) and sans[EMA]["gecti"]),
        "dsr": bool(dsr.get(EMA) and dsr[EMA].get("dsr") is not None and dsr[EMA]["dsr"] >= 0.95),
    }
    return md, olcut


def bolum_b(kapanis_g: pd.Series) -> list[str]:
    from src import geri_test as gt
    from src.temel_skor import kurallari_oku

    kural = {**kurallari_oku()["geri_test"], "max_ort_uzaklik": 0.25}
    fiyatlar, endeks, karsilastirma, nakit, enflasyon = gt.veri_hazirla(kural)
    kp = kapilar(kapanis_g)
    varyantlar = [
        ("40h kapı, teyit bekle (mevcut kural)", {}, None),
        ("EMA 20/50 kapı, teyit bekle", {}, haftalik_kapi(kp[EMA], endeks.index)),
        ("EMA 20/50 kapı + kapanınca hepsini sat (resimdeki tam kural)", {"kapi_kapaninca_sat": True},
         haftalik_kapi(kp[EMA], endeks.index)),
        ("40h kapı + kapanınca hepsini sat", {"kapi_kapaninca_sat": True}, None),
        ("Kapısız (hemen al)", {"piyasa_kapisi": "hemen"}, None),
    ]
    md = ["## B. Hisse portföyü: aynı momentum kuralları, farklı piyasa kapısı", ""]
    for bas, bit in [("2018-01-01", "2025-12-31"), ("2020-01-01", "2025-12-31")]:
        satirlar = []
        for ad, ek, kapi in varyantlar:
            k2 = {**kural, **ek, "islem_baslangic": bas, "islem_bitis": bit}
            s = gt.simule_et(fiyatlar, endeks, k2, nakit_getiri=nakit, enflasyon=enflasyon, kapi_serisi=kapi)
            satir = gt.ozet(s, {}, strateji=ad).iloc[0].to_dict()
            if enflasyon is not None:
                for _, r in gt.ufuk_analizi(s, enflasyon, EZME).iterrows():
                    satir[f"Alımların enflasyonu yenme oranı ({r['Ufuk']})"] = r["Enflasyonu yenen"]
                e = enflasyon.loc[bas:bit]
                satir["Reel yıllık (TÜFE üstü)"] = (1 + satir["Yıllık getiri"]) / (1 + gt.yillik_getiri(e)) - 1
            nedenler = pd.Series([i.neden for i in s.islemler]).value_counts()
            satir["Kapı kapanınca satış"] = int(nedenler.get("piyasa kapısı kapandı", 0))
            satirlar.append(satir)
        t = pd.DataFrame(satirlar).drop(columns=["Toplam getiri", "Kazanan oranı"], errors="ignore")
        for ad in ("BIST 100", "Enflasyon (TÜFE)"):
            if ad in karsilastirma:
                sr = karsilastirma[ad].loc[bas:bit].dropna()
                t.loc[len(t)] = {"Strateji": ad, "Yıllık getiri": gt.yillik_getiri(sr), "En büyük düşüş": gt.en_buyuk_dusus(sr)}
        t = t.rename(columns={"Strateji": "Kapı"})
        md += [f"### {bas[:4]}–{bit[:4]}", "", _tablo(t, ISARETLI), ""]
    md += [f"Evren: her alım tarihinde o tarihteki hacme göre en likit {kural.get('likidite_ilk')} hisse "
           f"({len(fiyatlar)} hisse, bugün işlem görenler). Borsadan çıkanların arşivi (data/bulten) henüz dolmadığı "
           "için bu bölümde hayatta kalma yanılgısı var; iki kapı aynı evreni kullandığı için kıyas yine anlamlı. "
           "Hisse verisi en fazla 10 yıl geriye gidiyor; 40 haftalık ortalamalar dolsun diye 2018'den başlıyor. 2026 kilitli dönem bu bölümde yok.", ""]
    return md


def main() -> int:
    from src import dogruluk

    kilit_acik = dogruluk.kilit_acik_mi(TEST_ADI)
    kapanis, tufe, fon, nakit_r, fon_notu = veri_al()
    bugun = date.today().isoformat()
    md = [f"# EMA 20/50 kesişimi piyasa kapısı olarak – {bugun}", "",
          "Soru: \"Piyasaya girmek için doğru zaman mı?\" kararında günlük EMA 20/50 kesişimi, mevcut kuralımızdan "
          "(BIST 100 haftalık kapanışı 40 haftalık ortalamasının üstünde) daha iyi mi? Kurallar ve başarı ölçütü "
          "sonuçlardan önce config/on_kayit.yaml'a yazıldı. Stop yok; kapı kapalıyken para katılım fonunda "
          f"({fon_notu}; fon verisi başlamadan önce TÜFE kadar getiri varsayıldı). Yatırım tavsiyesi değildir.", "",
          "Kurallar:",
          "- **40h ortalama (mevcut):** BIST 100 Cuma kapanışı 40 haftalık basit ortalamasının üstündeyse açık.",
          "- **40h üstel ortalama:** aynısı, üstel ortalama ile (karşılaştırma için).",
          "- **EMA 20/50 (resimdeki):** EMA20 > EMA50 ve kapanış ikisinin de üstündeyse açılır; EMA20 < EMA50 "
          "veya kapanış < EMA50 olunca kapanır; trend sürerken fiyat EMA20 üstüne dönünce yeniden açılır.",
          "- **Yalnız EMA20 > EMA50:** fiyat teyidi olmadan sade kesişim.", ""]
    a_md, olcut = bolum_a(kapanis, tufe, fon, nakit_r, kilit_acik)
    hukum = all(olcut.values())
    md += ["## Hüküm (ön kayıttaki dört ölçüt)", "",
           f"- Reel yıllık getiri 40h kapısından yüksek: **{'evet' if olcut['reel_daha_yuksek'] else 'hayır'}**",
           f"- 12 aylık pencerelerde enflasyonu yenme oranı 40h'den düşük değil: **{'evet' if olcut['12ay_enf_yenme'] else 'hayır'}**",
           f"- Rastgele kapıların %90'ından iyi: **{'evet' if olcut['rastgele'] else 'hayır'}**",
           f"- Deflated Sharpe %95+: **{'evet' if olcut['dsr'] else 'hayır'}**",
           "", f"**Sonuç: EMA 20/50 kapısı ön kayıttaki ölçütle {'mevcut kuralın yerine geçmeyi hak ediyor' if hukum else 'mevcut kuralın yerine geçmeyi hak etmiyor'}.**", ""]
    md += a_md
    try:
        md += bolum_b(kapanis)
    except Exception as e:
        print(f"[uyari] hisse bölümü: {type(e).__name__}: {e}", file=sys.stderr)
        md += ["## B. Hisse portföyü", "", f"Hesaplanamadı: {type(e).__name__}.", ""]
    yol = KOK / "raporlar" / f"{TEST_ADI}_{bugun}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
