"""İleri kayıt için ek ölçümler (18.12.2026, Mustafa'nın "kararları değiştirmeden kayıt mekanizmasını hazırla" isteği).

Yalnız okur ve ölçer: ileri_kayit.py'nin kayıtlarına, seçimlerine ve 2027 ön kayıt kararına dokunmaz.
Her liste için aylık kayıtlar zincirlenir: bir kaydın listesi bir sonraki kayda kadar eşit ağırlıkla tutulur.
  - Toplam getiri: fiyat + temettü (toplam_getiri katkısı, %15 stopaj sonrası). Fiyat getirisi de yazılır.
  - Maliyet: her liste değişiminde değişen pay × %0,4 (alış+satış, adil_test.MALIYET); ilk girişte yarısı.
  - Fiyatı kesilen hisse (durma, borsadan çıkış) son fiyatında tutulur; duyarlılık satırında %30 kayıp sayılır.
  - TWR = zincir getirisi; dış nakit akışı olmadığından XIRR = yıllık TWR (xirr ile ayrıca hesaplanır).
  - Reel getiri Fisher ile: (1 + nominal) / (1 + TÜFE) − 1.
  - Kıyas: BIST 100 ve BIST 30 fiyat endeksi (temettü hariç; raporda böyle yazılır).
Çıktı: raporlar/ileri_olcum.json ve kısa özet raporlar/ileri_olcum_ozet.txt.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

MALIYET = 0.004
NET_ORAN = 0.85
AYRILIS = -0.30
KESIK_HAFTA = 3          # son veri haftasından bu kadar önce fiyatı biten hisse "kesilmiş" sayılır
OZET_LISTELER = ("Takip listesi (mevcut skor)", "Sepet", "M2 ilk 10")


def _liste(k: dict, ad: str) -> list[str]:
    return list((k.get("listeler") or {}).get(ad) or [])


def _bas(k: dict, ad: str) -> pd.Timestamp:
    return pd.Timestamp((k.get("liste_hafta") or {}).get(ad, k["hafta"]))


def donemler(ks: list[dict], ad: str, idx: pd.DatetimeIndex) -> list[tuple[list[str], pd.Timestamp, pd.Timestamp]]:
    """(hisseler, başlangıç haftası, bitiş haftası); son dönem verinin son haftasına kadar."""
    ks = sorted((k for k in ks if ad in (k.get("listeler") or {})), key=lambda k: k["tarih"])
    out = []
    for i, k in enumerate(ks):
        a = _bas(k, ad)
        b = _bas(ks[i + 1], ad) if i + 1 < len(ks) else idx[-1]
        if a in idx and b > a and _liste(k, ad):
            out.append((_liste(k, ad), a, idx[idx <= b][-1]))
    return out


def hisse_degeri(kapanis: pd.DataFrame, katki: pd.DataFrame | None, kodlar: list[str], a, b,
                 toplam: bool, ayrilis: float | None) -> pd.DataFrame:
    """Hisse başına a=1 olan değer serisi (a..b). Fiyatı biten hisse son değerinde kalır;
    ayrilis verilirse ve fiyat verinin sonundan KESIK_HAFTA önce bittiyse kesildiği haftadan sonra (1+ayrilis) ile çarpılır."""
    k = [x for x in kodlar if x in kapanis and pd.notna(kapanis.at[a, x])]
    p = kapanis.loc[a:b, k]
    r = p.ffill().pct_change(fill_method=None).fillna(0.0)
    if toplam and katki is not None:
        d = katki.reindex(index=p.index, columns=k).fillna(0.0)
        d.iloc[0] = 0.0
        r = (1 + r) * (1 + d * NET_ORAN) - 1
    v = (1 + r).cumprod()
    if ayrilis is not None:
        son_veri = kapanis.index[-1]
        for x in k:
            s = kapanis[x].loc[a:].last_valid_index()
            if s is not None and s < b and (kapanis.index > s).sum() >= KESIK_HAFTA and s < son_veri:
                v.loc[v.index > s, x] *= 1 + ayrilis
    return v


def portfoy(ks: list[dict], ad: str, kapanis: pd.DataFrame, katki: pd.DataFrame | None = None,
            toplam: bool = True, maliyet: bool = True, ayrilis: float | None = None) -> pd.Series:
    """Haftalık portföy değeri (ilk kayıt haftası = 1)."""
    deger, parcalar, onceki = 1.0, [], None
    for kodlar, a, b in donemler(ks, ad, kapanis.index):
        v = hisse_degeri(kapanis, katki, kodlar, a, b, toplam, ayrilis)
        if v.shape[1] == 0:
            continue
        if maliyet:
            degisen = 1.0 if onceki is None else len(set(v.columns) - onceki) / len(v.columns)
            deger *= 1 - MALIYET * degisen * (0.5 if onceki is None else 1.0)
        seri = deger * v.mean(axis=1)
        parcalar.append(seri if not parcalar else seri.iloc[1:])
        deger, onceki = float(seri.iloc[-1]), set(v.columns)
    return pd.concat(parcalar) if parcalar else pd.Series(dtype=float)


def maks_dusus(v: pd.Series) -> float | None:
    return float((v / v.cummax() - 1).min()) if len(v) > 1 else None


def oynaklik(v: pd.Series) -> float | None:
    r = v.pct_change().dropna()
    return float(r.std() * np.sqrt(52)) if len(r) >= 8 else None


def xirr(akislar: list[tuple[pd.Timestamp, float]]) -> float | None:
    """Tarihli nakit akışları (yatırım eksi, değer artı) için yıllık iç verim; ikiye bölme ile."""
    if len(akislar) < 2 or not any(a < 0 for _, a in akislar) or not any(a > 0 for _, a in akislar):
        return None
    t0 = min(t for t, _ in akislar)
    yil = [((t - t0).days / 365.25, a) for t, a in akislar]
    if max(y for y, _ in yil) <= 0:
        return None

    def f(r):
        return sum(a / (1 + r) ** y for y, a in yil)

    lo, hi = -0.99, 100.0
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(200):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(lo) * f(m) > 0 else (lo, m)
    return float((lo + hi) / 2)


def degisimler(ks: list[dict], ad: str) -> list[dict]:
    ks = sorted((k for k in ks if ad in (k.get("listeler") or {})), key=lambda k: k["tarih"])
    out, onceki = [], None
    for k in ks:
        su = set(_liste(k, ad))
        out.append({"tarih": k["tarih"], "giren": sorted(su - (onceki or set())),
                    "cikan": sorted((onceki or set()) - su), "hisse": len(su)})
        onceki = su
    return out


def olc(ks: list[dict], ad: str, kapanis, katki, endeks: pd.Series, bist30: pd.Series | None,
        tufe: pd.Series) -> dict:
    v = portfoy(ks, ad, kapanis, katki)
    if len(v) < 2:
        return {"liste": ad, "hafta": 0, "degisimler": degisimler(ks, ad)}
    a, b = v.index[0], v.index[-1]
    twr = float(v.iloc[-1] - 1)
    yil = (b - a).days / 365.25
    tf = float(tufe.loc[b] / tufe.loc[a] - 1) if pd.notna(tufe.get(a)) and pd.notna(tufe.get(b)) else None

    def endeks_g(s):
        if s is None or a not in s.index or b not in s.index or pd.isna(s.loc[a]) or pd.isna(s.loc[b]):
            return None
        return float(s.loc[b] / s.loc[a] - 1)

    fiyat = portfoy(ks, ad, kapanis, katki, toplam=False, maliyet=False)
    kesik = portfoy(ks, ad, kapanis, katki, ayrilis=AYRILIS)
    return {"liste": ad, "baslangic": a.date().isoformat(), "bitis": b.date().isoformat(), "hafta": len(v) - 1,
            "twr": twr, "twr_yillik": float((1 + twr) ** (1 / yil) - 1) if yil >= 1 else None,
            "xirr": xirr([(a, -1.0), (b, float(v.iloc[-1]))]) if yil >= 1 else None,
            "fiyat_getirisi_maliyetsiz": float(fiyat.iloc[-1] - 1) if len(fiyat) else None,
            "kesik_hisse_eksi30": float(kesik.iloc[-1] - 1) if len(kesik) else None,
            "tufe": tf, "reel_fisher": float((1 + twr) / (1 + tf) - 1) if tf is not None else None,
            "maks_dusus": maks_dusus(v), "oynaklik_yillik": oynaklik(v),
            "bist100": endeks_g(endeks), "bist30": endeks_g(bist30),
            "seri": {t.date().isoformat(): round(float(x), 6) for t, x in v.items()},
            "degisimler": degisimler(ks, ad)}


def _y(v):
    return "–" if v is None else f"%{v * 100:+.1f}"


def ozet(sonuc: list[dict], bugun: date) -> list[str]:
    satir = [f"İleri kayıt ek ölçüm ({bugun.isoformat()}): toplam getiri (temettü dahil, maliyet düşülmüş), Fisher reel."]
    for s in sonuc:
        if s["liste"] not in OZET_LISTELER:
            continue
        if not s.get("hafta"):
            satir.append(f"{s['liste']}: henüz ölçülecek dönem yok.")
            continue
        son = s["degisimler"][-1] if s["degisimler"] else {}
        satir.append(f"{s['liste']} ({s['baslangic']}'ten {s['hafta']} hafta): TWR {_y(s['twr'])}, reel {_y(s['reel_fisher'])}, "
                     f"maks düşüş {_y(s['maks_dusus'])}, BIST 30 {_y(s['bist30'])}, BIST 100 {_y(s['bist100'])}; "
                     f"son kayıtta {len(son.get('giren', []))} giren, {len(son.get('cikan', []))} çıkan.")
    satir.append("Fiyatı kesilen hisse son fiyatında tutulur (duyarlılık: %30 kayıp, json'da). Endeksler temettü hariç.")
    satir.append("Bu ölçüm kararları değiştirmez; 2027 ön kayıt kararı ileri_kayit.donem_degerlendir ile verilir.")
    satir.append("Veri: borsapy haftalık kapanış (XUTUM + 2015 sonrası çıkanlar), temettü TradingView/İş Yatırım, TÜFE TÜİK.")
    satir.append("Yatırım tavsiyesi değildir.")
    return satir


def bist30_serisi(baslangic: str, idx: pd.DatetimeIndex) -> pd.Series | None:
    try:
        import borsapy as bp

        from src import geri_test, veri
        from src import sinyal_testi as st
        s = st.tam_seri(lambda: geri_test._haftalik(veri._standartlastir(
            st.uzun_tarihce(bp.Index("XU030"), baslangic, "XU030")))["Close"], baslangic, "XU030")
        return s.reindex(idx)
    except Exception as e:  # kıyas alınamazsa ölçüm yine yazılır
        print(f"[uyari] BIST 30 serisi alınamadı: {type(e).__name__}: {e}")
        return None


def yaz(ks: list[dict], kapanis, katki, endeks, tufe, kok: Path, listeler, bugun: date | None = None) -> list[str]:
    bugun = bugun or date.today()
    b30 = bist30_serisi(str(kapanis.index[0].date()), kapanis.index)
    sonuc = [olc(ks, ad, kapanis, katki, endeks, b30, tufe) for ad in listeler]
    satir = ozet(sonuc, bugun)
    (kok / "raporlar").mkdir(exist_ok=True)
    (kok / "raporlar" / "ileri_olcum.json").write_text(
        json.dumps({"tarih": bugun.isoformat(), "listeler": sonuc}, ensure_ascii=False, indent=1), encoding="utf-8")
    (kok / "raporlar" / "ileri_olcum_ozet.txt").write_text("\n".join(satir) + "\n", encoding="utf-8")
    return satir
