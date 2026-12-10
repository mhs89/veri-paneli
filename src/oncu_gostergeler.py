"""Bilanço öncesi öncü göstergeler (kurallarla, yapay zekâ yok).

Bilanço açıklanmadan önce bilinen verilerden "bu çeyrek iyi gelebilir mi" ipuçları:
  1. Sektör üretimi: hissenin bağlı olduğu TÜİK sanayi üretimi kolunun yıllık değişimi (EVDS).
  2. Yolcu geliri: hava yolu yolcu gelirlerinin yıllık değişimi (ödemeler dengesi, EVDS) — THYAO, PGSUS, TAVHL.
  3. Kur etkisi: şirketin geçmiş satışlarının reel kura duyarlılığı x son çeyreğin reel kur değişimi.
  4. Marj ivmesi: son açıklanan çeyreğin brüt marjı eksi bir yıl önceki aynı çeyreğinkinin farkı.

Göstergeler skoru ve kararı ETKİLEMEZ; işe yarayıp yaramadıkları src/oncu_test.py ile ölçülür.

Veri: config/oncu_gostergeler.yaml (eşleme), data/oncu/ceyreklik_evds.csv (çeyreklik yıllık % değişimler).
EVDS_API_KEY ortam değişkeni varsa `guncelle()` dosyayı EVDS'den yeniler; yoksa kayıtlı dosya kullanılır.

    from src import oncu_gostergeler as og
    og.hisse_gostergeleri("EREGL")  -> {"sektor": {...}, "kur": {...}, "marj": {...}}
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent
AYAR = KOK / "config" / "oncu_gostergeler.yaml"
EVDS_DOSYA = KOK / "data" / "oncu" / "ceyreklik_evds.csv"
ARSIV = KOK / "data" / "mali_arsiv"
EVDS_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"


# ----------------------------------------------------------------- ayar ve veri
def ayarlar() -> dict:
    with open(AYAR, encoding="utf-8") as f:
        return yaml.safe_load(f)


def hisse_serisi(kod: str, ayar: dict | None = None) -> str | None:
    """Hissenin bağlı olduğu seri kodu (ör. EREGL -> C24); eşlemede yoksa None."""
    ayar = ayar or ayarlar()
    for seri, hisseler in (ayar.get("eslesme") or {}).items():
        if kod in hisseler:
            return seri
    return None


def evds_tablosu(dosya: Path = EVDS_DOSYA) -> pd.DataFrame:
    """Çeyreklik tablo: indeks '2026Q2' gibi, sütunlar seri kodları (yıllık % değişim), TUFE ve USD dahil."""
    return pd.read_csv(dosya, index_col="ceyrek")


def ceyrek_adi(y: int, c: int) -> str:
    return f"{y}Q{c}"


def onceki(y: int, c: int, n: int = 1) -> tuple[int, int]:
    for _ in range(n):
        y, c = (y, c - 1) if c > 1 else (y - 1, 4)
    return y, c


def mali_oku(kod: str, arsiv: Path = ARSIV) -> dict:
    """data/mali_arsiv/<kod>.json (temel_test arşivi; yıl başından birikimli akış kalemleri). Yoksa {}."""
    f = Path(arsiv) / f"{kod}.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tek_ceyrek(v: dict, kalem: str, y: int, c: int) -> float | None:
    """Birikimli veriden tek çeyrek değeri (Q1 = birikimli; Qn = birikimli(n) - birikimli(n-1));
    TMS 29 döneminde birikimli(n-1) önce n. çeyrek sonu TL'sine çevrilir (src/tms29.py)."""
    from src import temel_test as tt
    from src import tms29

    return tms29.tek_ceyrek(tt._seri(v, kalem), y, c, cekim=tt.ESKI_ARSIV_CEKIM)


# ----------------------------------------------------------------- hesaplar
def reel_buyume(simdi: float | None, gecen: float | None, tufe_yuzde: float | None) -> float | None:
    """Yıllık reel büyüme: (simdi/gecen)/(1+enflasyon) - 1. Geçen yıl değeri pozitif değilse None."""
    if simdi is None or gecen is None or tufe_yuzde is None or gecen <= 0 or np.isnan(tufe_yuzde):
        return None
    return (simdi / gecen) / (1 + tufe_yuzde / 100) - 1


def reel_kur(evds: pd.DataFrame, q: str) -> float | None:
    """Dolar/TL'nin yıllık değişiminin enflasyondan arındırılmışı (pozitif = TL reel değer kaybetti)."""
    if q not in evds.index:
        return None
    u, t = evds.at[q, "USD"], evds.at[q, "TUFE"]
    if pd.isna(u) or pd.isna(t):
        return None
    return (1 + u / 100) / (1 + t / 100) - 1


def brut_marj(v: dict, y: int, c: int) -> float | None:
    s, b = tek_ceyrek(v, "satis", y, c), tek_ceyrek(v, "brut", y, c)
    if s is None or b is None or s <= 0:
        return None
    return b / s


def marj_ivmesi(v: dict, y: int, c: int) -> float | None:
    """Tek çeyrek brüt marjı eksi bir yıl önceki aynı çeyreğinki (yüzde puan / 100)."""
    a, b = brut_marj(v, y, c), brut_marj(v, *onceki(y, c, 4))
    return None if a is None or b is None else a - b


def satis_reel_buyume(v: dict, evds: pd.DataFrame, y: int, c: int) -> float | None:
    q = ceyrek_adi(y, c)
    tufe = evds.at[q, "TUFE"] if q in evds.index else None
    return reel_buyume(tek_ceyrek(v, "satis", y, c), tek_ceyrek(v, "satis", *onceki(y, c, 4)), tufe)


def kur_duyarliligi(v: dict, evds: pd.DataFrame, y: int, c: int, min_ceyrek: int = 8) -> float | None:
    """Şirketin reel satış büyümesinin reel kura eğimi; yalnızca (y, c) ve öncesi çeyrekler kullanılır.

    Pozitif: TL değer kaybettiğinde satışları reel olarak büyüyen (döviz geliri ağırlıklı) şirket.
    """
    xs, ys = [], []
    yy, cc = y, c
    for _ in range(24):
        g, k = satis_reel_buyume(v, evds, yy, cc), reel_kur(evds, ceyrek_adi(yy, cc))
        if g is not None and k is not None and abs(g) < 3:
            xs.append(k)
            ys.append(g)
        yy, cc = onceki(yy, cc)
    if len(xs) < min_ceyrek or np.std(xs) == 0:
        return None
    return float(np.polyfit(xs, ys, 1)[0])


def kur_etkisi(v: dict, evds: pd.DataFrame, y: int, c: int, sinyal_ceyrek: tuple[int, int] | None = None,
               min_ceyrek: int = 8) -> float | None:
    """Kur duyarlılığı (son açıklanan (y, c)'ye kadar) x sinyal çeyreğinin reel kur değişimi."""
    b = kur_duyarliligi(v, evds, y, c, min_ceyrek)
    k = reel_kur(evds, ceyrek_adi(*(sinyal_ceyrek or (y, c))))
    return None if b is None or k is None else b * k


def sektor_degisimi(evds: pd.DataFrame, seri: str, q: str) -> float | None:
    if seri not in evds.columns or q not in evds.index:
        return None
    d = evds.at[q, seri]
    return None if pd.isna(d) else float(d)


# ----------------------------------------------------------------- canlı özet
def son_veri_ceyregi(evds: pd.DataFrame, seri: str) -> str | None:
    s = evds[seri].dropna() if seri in evds.columns else pd.Series(dtype=float)
    return s.index[-1] if len(s) else None


def hisse_gostergeleri(kod: str, bugun: date | None = None, evds: pd.DataFrame | None = None,
                       v: dict | None = None, ayar: dict | None = None) -> dict:
    """Bir hisse için bugün bilinen öncü göstergeler (bilgi amaçlı). Her alan veri yoksa None."""
    ayar = ayar or ayarlar()
    if evds is None:  # veri dosyası yoksa (ör. açık repo, gizli veri inmemiş) göstergeler boş kalır
        evds = evds_tablosu() if EVDS_DOSYA.exists() else pd.DataFrame(index=pd.Index([], name="ceyrek"))
    v = v if v is not None else mali_oku(kod)
    sonuc: dict = {"kod": kod, "sektor": None, "kur": None, "marj": None}

    seri = hisse_serisi(kod, ayar)
    if seri:
        q = son_veri_ceyregi(evds, seri)
        if q:
            sonuc["sektor"] = {"seri": seri, "ad": ayar["seriler"][seri]["ad"], "ceyrek": q,
                               "degisim": sektor_degisimi(evds, seri, q),
                               "toplam_sanayi": sektor_degisimi(evds, "BCD", q) if seri != "YOLCU_GELIR" else None}

    son = _son_aciklanan(v)
    if son:
        y, c = son
        m = marj_ivmesi(v, y, c)
        if m is not None:
            sonuc["marj"] = {"ceyrek": ceyrek_adi(y, c), "ivme": m, "marj": brut_marj(v, y, c)}
        kq = son_veri_ceyregi(evds, "USD")
        if kq:
            b = kur_duyarliligi(v, evds, y, c, ayar.get("kur_min_ceyrek", 8))
            k = reel_kur(evds, kq)
            if b is not None and k is not None:
                sonuc["kur"] = {"duyarlilik": b, "reel_kur": k, "ceyrek": kq, "etki": b * k}
    return sonuc


def _son_aciklanan(v: dict) -> tuple[int, int] | None:
    s = v.get("satis") or {}
    if not s:
        return None
    q = max(s)
    return int(q[:4]), int(q[-1])


def yorum_satirlari(g: dict) -> list[str]:
    """Göstergeleri sade Türkçe cümlelere çevirir (kural tabanlı)."""
    out = []
    s = g.get("sektor")
    if s and s.get("degisim") is not None:
        yon = "arttı" if s["degisim"] > 0 else "azaldı"
        ek = ""
        if s.get("toplam_sanayi") is not None:
            ek = f" (toplam sanayi %{s['toplam_sanayi']:+.1f})"
        out.append(f"{s['ad']} {s['ceyrek']} döneminde geçen yıla göre %{abs(s['degisim']):.1f} {yon}{ek}.")
    k = g.get("kur")
    if k:
        if k["duyarlilik"] > 0.3:
            tip = "geçmişte TL değer kaybettiğinde satışları reel olarak artmış (döviz geliri ağırlıklı)"
        elif k["duyarlilik"] < -0.3:
            tip = "geçmişte TL değer kaybettiğinde satışları reel olarak azalmış"
        else:
            tip = "satışları kura belirgin bir duyarlılık göstermemiş"
        yon = "reel olarak değer kaybetti" if k["reel_kur"] > 0 else "reel olarak değer kazandı"
        out.append(f"Şirketin {tip}; {k['ceyrek']} döneminde TL dolara karşı {yon} (%{k['reel_kur'] * 100:+.1f}).")
    m = g.get("marj")
    if m:
        yon = "yükseldi" if m["ivme"] > 0 else "düştü"
        out.append(f"Brüt marj {m['ceyrek']} çeyreğinde bir yıl öncesine göre {abs(m['ivme']) * 100:.1f} puan {yon} "
                   f"(%{m['marj'] * 100:.1f}).")
    return out


# ----------------------------------------------------------------- EVDS güncelleme
def evds_getir(seriler: list[str], bas: str, bit: str, anahtar: str, formul: str = "3") -> pd.DataFrame:
    """EVDS'den çeyreklik ortalama, yıllık % değişim (formulas=3) çeker. Ağ/anahtar gerekir."""
    import requests

    url = (f"{EVDS_URL}series={'-'.join(seriler)}&startDate={bas}&endDate={bit}&type=json"
           f"&frequency=4&aggregationTypes={'-'.join(['avg'] * len(seriler))}"
           f"&formulas={'-'.join([formul] * len(seriler))}")
    r = requests.get(url, headers={"key": anahtar}, timeout=60)
    r.raise_for_status()
    kayit = r.json().get("items", [])
    df = pd.DataFrame(kayit)
    if df.empty:
        return df
    df["ceyrek"] = df["Tarih"].astype(str).str.replace("-", "")  # "2026-Q2" -> "2026Q2"
    return df


def guncelle(anahtar: str | None = None, dosya: Path = EVDS_DOSYA) -> bool:
    """EVDS_API_KEY varsa çeyreklik tabloyu yeniler. Başarısızsa kayıtlı dosya olduğu gibi kalır."""
    anahtar = anahtar or os.environ.get("EVDS_API_KEY")
    if not anahtar:
        print("EVDS_API_KEY yok; kayıtlı veri kullanılıyor.")
        return False
    ayar = ayarlar()
    kodlar = {k: s["evds"] for k, s in ayar["seriler"].items()}
    kodlar["TUFE"] = "TP.FG.J0"
    try:
        df = evds_getir(list(kodlar.values()), "01-01-2015", date.today().strftime("%d-%m-%Y"), anahtar)
    except Exception as e:  # ağ, anahtar veya biçim hatası: eski veri kalır
        print(f"EVDS güncellenemedi: {e}")
        return False
    if df.empty:
        return False
    eski = evds_tablosu(dosya)
    yeni = pd.DataFrame(index=df["ceyrek"])
    for ad, kod in kodlar.items():
        sutun = kod.replace(".", "_") + "-3"
        if sutun in df.columns:
            yeni[ad] = pd.to_numeric(df[sutun].values, errors="coerce")
    birlesik = yeni.combine_first(eski)
    birlesik.index.name = "ceyrek"
    birlesik.round(2).to_csv(dosya)
    return True


def main() -> int:
    guncelle()
    for kod in sys.argv[1:] or ["EREGL", "THYAO", "FROTO"]:
        g = hisse_gostergeleri(kod)
        print(kod)
        for s in yorum_satirlari(g):
            print("  -", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
