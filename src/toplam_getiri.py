"""Temettü dahil (toplam) getiri: hisse başına haftalık temettü katkısı (11 Ara 2026).

Eski testler yalnız fiyat getirisine bakıyordu. Temettü veren hisselerde bu, getiriyi yılda birkaç puan eksik
gösterir ve temettü verimi gibi fikirleri haksız biçimde geride bırakır. Bu modül her hisse için haftalık
"temettü katkısı" d_t üretir: o hafta dağıtılan temettünün bir önceki fiyata oranı. Toplam getiri
(1 + fiyat getirisi) × (1 + d_t × NET_ORAN) − 1 olur.

İki kaynak:
  1. TradingView (birincil): aynı hissenin bölünmeye göre düzeltilmiş ve temettüye göre de düzeltilmiş günlük
     serileri istenir (vendor/borsapy yaması, KAYNAK.md). İki serinin günlük getiri oranı temettüyü verir;
     bölünme düzeltmesi ikisinde aynı olduğundan orana girmez (ölçek sorunu yok).
  2. İş Yatırım (yedek): hisse başı brüt temettü (nominal 1 TL paya göre) ve bedelsiz artırımlar. Fiyatlar
     sonraki bedelsizlere göre geriye doğru düzeltilmiş olduğu için temettü, o günkü düzeltilmemiş fiyata
     bölünür: düzeltilmemiş fiyat = düzeltilmiş fiyat × (sonraki bedelsizlerin çarpanı).
Akıl sağlığı: tek haftada %15'ten büyük katkı veri hatası sayılıp atılır (sayısı raporlanır). Kendi
fiyat düzeltmemiz (veri.kurumsal_islem_duzelt) büyük bir temettü düşüşünü zaten "sermaye işlemi" sayıp
geçmişi düzelttiyse aynı temettü ikinci kez eklenmez.

Vergi: bireysel temettü stopajı %15 kabul edildi (2021 sonu - 2024 sonu %10'du; ihtiyatlı tarafta kalır).
Endeksin toplam getirisi bilinmiyor: BIST 100 için o haftanın en likit 100 hissesinin işlem tutarı ağırlıklı
ortalama temettü katkısı fiyat endeksine eklenir (tahmin, raporda böyle yazılır).
"""
from __future__ import annotations

import sys
import time

import numpy as np
import pandas as pd

NET_ORAN = 0.85          # temettüden %15 stopaj sonrası kalan
AZAMI_KATKI = 0.15       # bir haftada bundan büyük temettü katkısı veri hatası sayılır
GURULTU = 0.001          # yuvarlama gürültüsü: %0,1'den küçük oran temettü sayılmaz


# ----------------------------------------------------------------- saf hesaplar (ağsız, test edilir)
def tv_katkisi(bolunme: pd.Series, temettulu: pd.Series, duzeltilmis: pd.Series | None = None) -> pd.Series:
    """Günlük kapanışlar (aynı hisse). Dönüş: haftalık (Cuma) brüt temettü katkısı.

    bolunme: yalnız bölünmeye göre düzeltilmiş ham seri; temettulu: temettüye göre de düzeltilmiş seri;
    duzeltilmis: bizim kurumsal_islem_duzelt sonrası seri (verilirse, düzeltmenin yuttuğu temettü atılır)."""
    ortak = bolunme.index.intersection(temettulu.index)
    if len(ortak) < 2:
        return pd.Series(dtype=float)
    a = bolunme.reindex(ortak).astype(float)
    b = temettulu.reindex(ortak).astype(float)
    ra, rb = a.pct_change(fill_method=None), b.pct_change(fill_method=None)
    d = ((1 + rb) / (1 + ra) - 1).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    d = d.where(d > GURULTU, 0.0)
    if duzeltilmis is not None:
        rc = duzeltilmis.reindex(ortak).astype(float).pct_change(fill_method=None)
        # Bizim düzeltme o gün fiyattaki düşüşü sildiyse (rc, ham getiriden belirgin yüksek) temettü zaten içeride
        yutuldu = (rc - ra) > 0.5 * d
        d = d.where(~(yutuldu & (d > 0)), 0.0)
    return haftaliga(d)


def haftaliga(gunluk_katki: pd.Series) -> pd.Series:
    if gunluk_katki.empty:
        return gunluk_katki
    return (1 + gunluk_katki).resample("W-FRI").prod() - 1


def bedelsiz_carpani(artirim: pd.DataFrame | None, tarih: pd.Timestamp) -> float:
    """tarih'ten sonra (o gün dahil) yapılan bedelsiz artırımların çarpanı (ör. %100 bedelsiz -> 2)."""
    if artirim is None or artirim.empty:
        return 1.0
    sut = [c for c in ("BonusFromCapital", "BonusFromDividend") if c in artirim]
    if not sut:
        return 1.0
    oran = artirim[sut].apply(pd.to_numeric, errors="coerce").fillna(0.0).sum(axis=1)
    idx = pd.to_datetime(artirim.index)
    sonraki = oran[(idx >= tarih) & (oran.values > 0)]
    return float(np.prod(1 + sonraki.values / 100.0)) if len(sonraki) else 1.0


def isy_katkisi(temettu: pd.Series | None, artirim: pd.DataFrame | None, kapanis: pd.Series) -> pd.Series:
    """İş Yatırım temettüsünden haftalık brüt katkı. temettu: tarih -> hisse başı brüt TL (nominal 1 TL paya);
    kapanis: geriye doğru düzeltilmiş günlük (veya haftalık) kapanış."""
    if temettu is None or not len(temettu):
        return pd.Series(dtype=float)
    k = kapanis.dropna().sort_index()
    out = {}
    for t, tutar in temettu.items():
        t = pd.Timestamp(t)
        once = k[k.index < t]
        if not len(once) or not (tutar and tutar > 0):
            continue
        ham = float(once.iloc[-1]) * bedelsiz_carpani(artirim, t)
        if ham > 0:
            out[t] = out.get(t, 0.0) + float(tutar) / ham
    if not out:
        return pd.Series(dtype=float)
    s = pd.Series(out).sort_index()
    return haftaliga(s)


def temizle(katki: pd.DataFrame, azami: float = AZAMI_KATKI) -> tuple[pd.DataFrame, int]:
    """Akıl sağlığı: azami'den büyük haftalık katkıyı atar. (temiz, atılan sayısı)"""
    k = katki.fillna(0.0).clip(lower=0.0)
    asiri = k > azami
    return k.mask(asiri, 0.0), int(asiri.to_numpy().sum())


def toplam_getiri(getiri: pd.DataFrame, katki: pd.DataFrame, net_oran: float = NET_ORAN) -> pd.DataFrame:
    """Haftalık fiyat getirisi + net temettü katkısı (aynı index/kolonlara hizalanır)."""
    d = katki.reindex(index=getiri.index, columns=getiri.columns).fillna(0.0) * net_oran
    return (1 + getiri) * (1 + d) - 1


def endeks_toplam(endeks: pd.Series, katki: pd.DataFrame, agirlik: pd.DataFrame, net_oran: float = NET_ORAN) -> pd.Series:
    """BIST 100 toplam getiri tahmini: fiyat endeksi × (1 + ağırlıklı ortalama net temettü katkısı).
    agirlik: haftalık, o hafta endeks vekili sayılan hisselere ağırlık (satır toplamı 1), bir önceki haftadan."""
    g = endeks.pct_change(fill_method=None)
    w = agirlik.reindex(index=g.index, columns=katki.columns).fillna(0.0)
    d = (w * katki.reindex(index=g.index).fillna(0.0)).sum(axis=1) * net_oran
    r = ((1 + g.fillna(0.0)) * (1 + d) - 1)
    s = (1 + r).cumprod() * float(endeks.dropna().iloc[0])
    return s.where(endeks.notna().cumsum() > 0)


def kaynak_karsilastir(tv: dict[str, pd.Series], isy: dict[str, pd.Series]) -> dict:
    """İki kaynakta da temettüsü olan hisse-yıllarında yıllık katkı toplamlarının oranı (İş Yatırım / TV)."""
    oranlar = []
    for k in set(tv) & set(isy):
        a = tv[k].groupby(tv[k].index.year).sum()
        b = isy[k].groupby(isy[k].index.year).sum()
        ortak = a.index.intersection(b.index)
        for y in ortak:
            if a[y] > 0.002 and b[y] > 0.002:
                oranlar.append(b[y] / a[y])
    if not oranlar:
        return {"hisse_yil": 0}
    o = np.array(oranlar)
    return {"hisse_yil": len(o), "oran_ortanca": float(np.median(o)),
            "yakin_pay": float(np.mean(np.abs(o - 1) <= 0.25))}


# ----------------------------------------------------------------- veri (ağ)
class _Temettulu:
    """uzun_tarihce'ye verilecek nesne: history çağrısına adjustment='dividends' ekler."""

    def __init__(self, ticker):
        self.t = ticker

    def history(self, **kw):
        return self.t.history(adjustment="dividends", **kw)


def uzun_veri_toplam(evren: list[str], baslangic: str, es_zamanli: int = 8, tekrar: int = 0, bekle: float = 20.0):
    """sinyal_testi.uzun_veri'nin temettülü hali. Dönüş: (fiyatlar, endeks, enflasyon, katki, bilgi).

    fiyatlar: haftalık OHLCV (bizim düzeltmemizle; borsadan çıkanlar 2015 sonundan eklenir),
    katki: haftalık brüt temettü katkısı (hisse kolonları), bilgi: kaynak sayıları ve karşılaştırma.
    tekrar: kaynağın reddettiği ya da boş döndüğü hisseler bu kadar tur daha, tek tek istenir; yine inmeyen bilgi["inmeyen"]'de."""
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import geri_test, veri
    from src import sinyal_testi as st

    inmeyen: set[str] = set()

    def bir(kod):
        try:
            tk = bp.Ticker(kod)
            ham = veri._standartlastir(st.uzun_tarihce(tk, baslangic, kod))
            if not len(ham):
                inmeyen.add(kod)
            if len(ham) <= 200:
                return kod, None, None
            duz = veri.kurumsal_islem_duzelt(ham, kod)
            h = geri_test._haftalik(duz)
            tvk = None
            try:
                tem = veri._standartlastir(st.uzun_tarihce(_Temettulu(tk), baslangic, kod))
                if len(tem) > 200:
                    tvk = tv_katkisi(ham["Close"], tem["Close"], duz["Close"])
            except Exception as e:
                print(f"[bilgi] {kod} temettülü seri alınamadı: {type(e).__name__}", file=sys.stderr)
            return kod, h, tvk
        except Exception as e:
            print(f"[uyari] {kod} uzun fiyat: {type(e).__name__}: {e}", file=sys.stderr)
            inmeyen.add(kod)
            return kod, None, None

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        sonuc = list(h.map(bir, evren))
    for tur in range(tekrar):       # kaynak yoğunken reddeder (TradingView 429, 23.12.2026): bekleyip tek tek yeniden
        if not inmeyen:
            break
        time.sleep(bekle * (tur + 1))
        eksik = sorted(inmeyen)
        inmeyen.clear()
        yeni = {k: bir(k) for k in eksik}
        sonuc = [yeni.get(s[0], s) for s in sonuc]
    fiyatlar = {k: v for k, v, _ in sonuc if v is not None}
    tv = {k: d for k, v, d in sonuc if v is not None and d is not None}
    st.fiyatlar_ekle_cikanlar(fiyatlar)
    endeks = st.tam_seri(lambda: geri_test._haftalik(veri._standartlastir(
        st.uzun_tarihce(bp.Index("XU100"), baslangic, "XU100")))["Close"], baslangic, "XU100")

    def _tufe():
        t = bp.Inflation().tufe(start=baslangic)
        t.index = pd.to_datetime(t.index).tz_localize(None)
        return t
    tufe = st.tam_seri(_tufe, baslangic, "TÜFE")
    enflasyon = (1 + tufe["MonthlyInflation"].sort_index() / 100).cumprod().resample("W-FRI").last().ffill()

    isy, artirimlar = isy_verisi(sorted(fiyatlar))
    isy_k = {k: isy_katkisi(isy.get(k), artirimlar.get(k), fiyatlar[k]["Close"]) for k in fiyatlar if k in isy}
    isy_k = {k: v for k, v in isy_k.items() if len(v)}
    katki, kaynak = {}, {"TradingView": 0, "İş Yatırım": 0, "yok": 0}
    for k in fiyatlar:
        a, b = tv.get(k), isy_k.get(k)
        if a is not None and a.sum() > 0:
            katki[k], kaynak_ad = a, "TradingView"
        elif b is not None and b.sum() > 0:
            katki[k], kaynak_ad = b, "İş Yatırım"
        else:
            kaynak_ad = "yok"
        kaynak[kaynak_ad] += 1
    idx = endeks.index
    kat = pd.DataFrame({k: v.reindex(idx, fill_value=0.0) for k, v in katki.items()}, index=idx)
    kat, atilan = temizle(kat)
    bilgi = {"inmeyen": sorted(inmeyen), "kaynak": kaynak, "atilan": atilan, "karsilastirma": kaynak_karsilastir(tv, isy_k),
             "tv_denenen": sum(1 for _, v, _ in sonuc if v is not None), "tv_gelen": len(tv)}
    return fiyatlar, endeks, enflasyon, kat, bilgi


def isy_verisi(kodlar) -> tuple[dict[str, pd.Series], dict[str, pd.DataFrame]]:
    """İş Yatırım: hisse başı brüt temettü ve sermaye artırımları (aynı uç noktadan, önbellekli)."""
    import borsapy as bp
    from concurrent.futures import ThreadPoolExecutor

    def tek(k):
        tem = art = None
        try:
            tk = bp.Ticker(k)
            d = tk.dividends
            if d is not None and not d.empty and "Amount" in d:
                s = pd.to_numeric(d["Amount"], errors="coerce").dropna()
                s.index = pd.to_datetime(s.index).tz_localize(None)
                tem = s.groupby(level=0).sum().sort_index()
            a = tk.splits
            if a is not None and not a.empty:
                a = a.copy()
                a.index = pd.to_datetime(a.index).tz_localize(None)
                art = a.sort_index()
        except Exception:
            pass
        return k, tem, art
    with ThreadPoolExecutor(max_workers=8) as h:
        sonuc = list(h.map(tek, kodlar))
    return ({k: t for k, t, _ in sonuc if t is not None}, {k: a for k, _, a in sonuc if a is not None})
