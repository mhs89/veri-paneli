"""Kuzey Borsa'nın bilinen alımlarında göstergeler ne diyordu? (10 Ara 2026, kullanıcı sorusu: "söylediği hisseleri
doğru zamanda nasıl aldı?"). BETİMLEYİCİ inceleme, kural sınaması değildir: örneklem 2-3 olay, sonuç yalnız fikir verir;
ortak bir iz çıkarsa ayrıca ön kayıtla ve rastgele kıyasla sınanır.

Her olay günü (config/kuzey_alimlari.yaml) o gün bilinen veriyle, en likit 100 hisse içindeki yüzdeliğiyle:
değerleme (adil değere uzaklık, K1 alım kuralını geçti mi, kaçıncı aday), bilanço (reel faaliyet/net kâr büyümesi,
NB/FAVÖK), teknik (200g ortalama, 40 hafta ortalamaya uzaklık, 52 hafta zirve/dibe uzaklık, 26 hafta getiri, haftalık
RSI), sektör gücü (sektörün 26 hafta göreli getirisi sırası), sürücü (Brent/çelik 26 hafta) ve sonraki 3/6/12 ay getiri.
Pencereyle verilen olayda fiyat verilmemişse (alım: pencerenin en düşük, satış: en yüksek kapanışı) seçilir; bu
"kusursuz zamanlama" varsayımıdır, raporda işaretlenir.

    python -m src.kuzey_alimlari -> raporlar/kuzey_alimlari_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src import alfa_testi as at
from src import kuzey_testi as kz

KOK = Path(__file__).resolve().parent.parent


def olaylari_oku(yol: Path | None = None) -> list[dict]:
    return yaml.safe_load((yol or KOK / "config" / "kuzey_alimlari.yaml").read_text(encoding="utf-8"))["olaylar"]


def olay_gunu(g: pd.DataFrame, olay: dict) -> tuple[pd.Timestamp | None, str]:
    """Olayın günü ve nasıl bulunduğu."""
    if olay.get("tarih"):
        t = pd.Timestamp(olay["tarih"])
        k = g[g.index <= t]
        return (k.index[-1] if len(k) else None), "tarih verildi"
    a, b = (pd.Timestamp(x) for x in olay["pencere"])
    k = g[(g.index >= a) & (g.index <= b)]["Close"]
    if k.empty:
        return None, "pencerede veri yok"
    if olay.get("fiyat"):
        return (k - float(olay["fiyat"])).abs().idxmin(), f"pencerede {olay['fiyat']} TL'ye en yakın kapanış"
    if olay.get("tur") == "sat":
        return k.idxmax(), "fiyat bilinmiyor: pencerenin EN YÜKSEK kapanışı (kusursuz zamanlama varsayımı)"
    return k.idxmin(), "fiyat bilinmiyor: pencerenin EN DÜŞÜK kapanışı (kusursuz zamanlama varsayımı)"


def parabolik_sar(y: pd.Series, d: pd.Series, adim: float = 0.02, maks: float = 0.2) -> pd.Series:
    """Klasik Parabolic SAR (Wilder). y: yüksek, d: düşük. Dönüş: her gün SAR değeri."""
    y, d = y.to_numpy(float), d.to_numpy(float)
    n = len(y)
    sar = np.full(n, np.nan)
    if n < 3:
        return pd.Series(sar)
    yukari, af, ep, sar[0] = True, adim, y[0], d[0]
    for i in range(1, n):
        s = sar[i - 1] + af * (ep - sar[i - 1])
        if yukari:
            s = min(s, d[i - 1], d[i - 2] if i > 1 else d[i - 1])
            if d[i] < s:
                yukari, s, ep, af = False, ep, d[i], adim
            elif y[i] > ep:
                ep, af = y[i], min(af + adim, maks)
        else:
            s = max(s, y[i - 1], y[i - 2] if i > 1 else y[i - 1])
            if y[i] > s:
                yukari, s, ep, af = True, ep, y[i], adim
            elif d[i] < ep:
                ep, af = d[i], min(af + adim, maks)
        sar[i] = s
    return pd.Series(sar)


def grafik_gostergeleri(g: pd.DataFrame, endeks: pd.Series | None, t: pd.Timestamp) -> dict:
    """Kuzey Borsa'nın grafiğindeki göstergeler (Matriks ekranı, 10.12.2026 kullanıcı ekran görüntüsü): Bollinger (20, 2),
    kısa/uzun hareketli ortalama (9/21 gün varsayıldı), Parabolic SAR, endekse göre göreli güç."""
    g = g[g.index <= t]
    k = g["Close"]
    out = {"bollinger_b": np.nan, "ort9_ustu_21": None, "sar_alti": None, "endekse_gore_ort_ustu": None,
           "endekse_gore_63g": np.nan}
    if len(k) >= 30:
        o, sd = k.tail(20).mean(), k.tail(20).std()
        out["bollinger_b"] = float((k.iloc[-1] - (o - 2 * sd)) / (4 * sd)) if sd > 0 else np.nan
        out["ort9_ustu_21"] = bool(k.tail(9).mean() > k.tail(21).mean())
        y = g["High"] if "High" in g else k
        d = g["Low"] if "Low" in g else k
        sar = parabolik_sar(y.tail(250), d.tail(250))
        out["sar_alti"] = bool(sar.iloc[-1] < k.iloc[-1])      # SAR fiyatın altında = yükselen trend
    if endeks is not None and len(k) >= 70:
        e = endeks[endeks.index <= t].reindex(k.index).ffill()
        oran = (k / e).dropna()
        if len(oran) >= 70:
            out["endekse_gore_ort_ustu"] = bool(oran.iloc[-1] > oran.tail(50).mean())
            out["endekse_gore_63g"] = float(oran.iloc[-1] / oran.iloc[-64] - 1)
    return out


def teknik(g: pd.DataFrame, t: pd.Timestamp) -> dict:
    k = g["Close"][g.index <= t]
    h = k.resample("W-FRI").last().dropna()
    out = {"ort40h_uzaklik": float(k.iloc[-1] / h.tail(40).mean() - 1) if len(h) >= 40 else np.nan,
           "zirve52_uzaklik": float(k.iloc[-1] / k.tail(252).max() - 1) if len(k) >= 252 else np.nan,
           "dip52_uzaklik": float(k.iloc[-1] / k.tail(252).min() - 1) if len(k) >= 252 else np.nan}
    if len(h) > 15:
        d = h.diff()
        yu, as_ = d.clip(lower=0).ewm(alpha=1 / 14).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
        out["rsi_haftalik"] = float(100 - 100 / (1 + yu.iloc[-1] / as_.iloc[-1])) if as_.iloc[-1] > 0 else 100.0
    else:
        out["rsi_haftalik"] = np.nan
    return out


def ileri(g: pd.DataFrame, t: pd.Timestamp, ay: int) -> float | None:
    k = g["Close"]
    a, b = k[k.index <= t], k[k.index <= t + pd.DateOffset(months=ay)]
    if not len(a) or k.index[-1] < t + pd.DateOffset(months=ay) - pd.Timedelta(days=7):
        return None
    return float(b.iloc[-1] / a.iloc[-1] - 1)


def yuzdelik(seri: pd.Series, kod: str) -> float | None:
    s = pd.to_numeric(seri, errors="coerce").dropna()
    return float((s.drop(kod) < s.loc[kod]).mean()) if kod in s.index and len(s) > 1 else None


GOSTERGELER = [  # (sütun, ad, biçim)
    ("potansiyel", "Adil değere uzaklık (potansiyel)", "y"), ("aday_sirasi", "K1 alım adayları içinde sırası", "s"),
    ("al", "K1 alım kuralını geçti mi", "b"), ("reel_faaliyet", "Reel faaliyet kârı büyümesi", "y"),
    ("reel_net", "Reel net kâr büyümesi", "y"), ("net_borc_favok", "Net borç / FAVÖK", "x"),
    ("getiri26", "Son 26 hafta getiri", "y"), ("gg26", "Son 26 hafta BIST 100'e göre", "y"),
    ("ort_ustu", "200 günlük ortalamanın üstünde", "b"), ("ort40h_uzaklik", "40 haftalık ortalamaya uzaklık", "y"),
    ("zirve52_uzaklik", "52 hafta zirvesine uzaklık", "y"), ("dip52_uzaklik", "52 hafta dibinden uzaklık", "y"),
    ("rsi_haftalik", "Haftalık RSI", "x"), ("sektor_sirasi", "Sektörün 26 hafta göreli gücü sırası", "s"),
    ("surucu", "Emtia sürücüsü (26 hafta)", "t"),
    ("bollinger_b", "Bollinger %B (0 alt bant, 1 üst bant)", "x"), ("ort9_ustu_21", "Kısa ortalama uzunun üstünde (9/21 gün)", "b"),
    ("sar_alti", "Parabolic SAR fiyatın altında (yükselen trend)", "b"),
    ("endekse_gore_ort_ustu", "Endekse göre güç 50 günlük ortalamasının üstünde", "b"),
    ("endekse_gore_63g", "Endekse göre son 3 ay", "y"),
]


def _bicim(v, b):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return {"y": lambda x: f"%{x*100:+.0f}", "b": lambda x: "evet" if x else "hayır", "x": lambda x: f"{x:.1f}",
            "s": str, "t": str}[b](v)


def olay_satiri(df: pd.DataFrame, kod: str, g: pd.DataFrame, t: pd.Timestamp, sektor: pd.Series, seriler: dict) -> dict:
    df = df.copy()
    en = df.attrs.get("endeks")
    tk = pd.DataFrame({k: {**teknik(gg, t), **grafik_gostergeleri(gg, en, t)}
                       for k, gg in ((k, df.attrs["gunluk"][k]) for k in df.index)}).T
    df = df.join(tk)
    sek = pd.Series({k: sektor.get(k) for k in df.index})
    guc = pd.to_numeric(df["gg26"], errors="coerce").groupby(sek).median().dropna().sort_values(ascending=False)
    satir = {"likit_sira": int(df.loc[kod, "likit_sira"]) + 1 if kod in df.index else None}
    if kod not in df.index:
        return satir
    aday = df[df["al"].astype(bool)].sort_values("potansiyel", ascending=False)
    for c, _, _ in GOSTERGELER:
        if c in df:
            satir[c] = df.loc[kod, c]
            if c not in ("al", "ort_ustu", "ort9_ustu_21", "sar_alti", "endekse_gore_ort_ustu"):
                satir[c + "_yuzdelik"] = yuzdelik(df[c], kod)
    satir["aday_sirasi"] = f"{list(aday.index).index(kod) + 1} / {len(aday)}" if kod in aday.index else f"– / {len(aday)}"
    s = sektor.get(kod)
    satir["sektor_sirasi"] = f"{list(guc.index).index(s) + 1} / {len(guc)} ({s})" if s in guc.index else f"– ({s})"
    d = at.surucu_lehte(seriler, s, t)
    satir["surucu"] = {True: "lehte", False: "aleyhte"}.get(d, "yok")
    return satir


def rapor(sonuclar: list[dict]) -> str:
    r = [f"# Kuzey Borsa alımlarında göstergeler ne diyordu? ({date.today():%d.%m.%Y})", "",
         "Betimleyici inceleme, kural sınaması değildir. Örneklem çok küçük (2-3 olay): buradan kural çıkarmak aşırı "
         "uydurma riskidir. Ortak bir iz varsa ayrıca ön kayıtla ve rastgele seçimle kıyaslanarak sınanır. "
         "Yüzdelik: o gün en likit 100 hisse içinde kaç hisseden yüksek. Bilgi amaçlıdır, yatırım tavsiyesi değildir.", ""]
    for s in sonuclar:
        o = s["olay"]
        r += [f"## {o['kod']} {({'al': 'alım', 'sat': 'satış'}).get(o['tur'], 'değerlendirme')}: "
              f"{s['t']:%d.%m.%Y}" if s.get("t") is not None else f"## {o['kod']}: gün bulunamadı", "",
              f"- Gün nasıl bulundu: {s.get('nasil', '–')}" + (" (tahmini olay)" if o.get("tahmin") else ""),
              f"- Kaynak: {o.get('kaynak', '–')}"]
        if s.get("t") is None:
            r.append("")
            continue
        x = s["satir"]
        r += [f"- Kapanış: {s['kapanis']:.2f} TL; likitlik sırası: {x.get('likit_sira', '–')}",
              "- Sonraki getiri: " + ", ".join(f"{ay} ay {_bicim(s['ileri'].get(ay), 'y')}" for ay in (3, 6, 12)), "",
              "| Gösterge | Değer | Likit 100 içinde yüzdelik |", "|---|---|---|"]
        for c, ad_, b in GOSTERGELER:
            yz = x.get(c + "_yuzdelik")
            r.append(f"| {ad_} | {_bicim(x.get(c), b)} | {'–' if yz is None else f'%{yz*100:.0f}'} |")
        r.append("")
    r += ["## Sınırlar", "",
          "- Olay tarihleri videolardan tahmin edildi; kesin tarih/fiyat gelince config/kuzey_alimlari.yaml güncellenir.",
          "- 2026 olayları kilitli dönemdedir: bu inceleme kural sınaması olmadığı için kilit açılmadı, ama buradan "
          "çıkan bir kural 2026'da ileri testte 'görülmüş' sayılır.",
          "- Paylaşılan alım/satım tarihleri gerçek işlem tarihleri olmayabilir (kullanıcı gözlemi: iyi kârda satıyor, "
          "takipçilere geç söylüyor). TUPRS satış tarihi bilinmiyor.",
          "- Kuzey Borsa'nın açıklamadığı (başarısız) alımlar bilinmiyor: yalnız kazananlara bakmak hayatta kalan yanlılığıdır."]
    return "\n".join(r)


def main() -> int:
    from src import veri

    olaylar = olaylari_oku()
    gunler = []
    for o in olaylar:
        try:
            g = veri.fiyat_gecmisi(o["kod"], "10y")
            t, nasil = olay_gunu(g, o)
        except Exception as e:
            t, nasil = None, f"veri alınamadı: {e}"
        gunler.append((t, nasil))
    tarihler = sorted({t for t, _ in gunler if t is not None})
    bugun = pd.Timestamp(date.today())
    _, _, _, gunluk, endeks, pay, mali, sektor, _, _, _ = kz.test_verisi("kuzey_alimlari", bitis_zorla=bugun,
                                                                        tarihler_zorla=tarihler)
    seriler = at.surucu_serileri()
    sonuclar = []
    for o, (t, nasil) in zip(olaylar, gunler):
        s = {"olay": o, "t": t, "nasil": nasil}
        if t is not None and o["kod"] in gunluk:
            df = kz.kesit_isaretli(t, gunluk, endeks, pay, mali, sektor)
            df.attrs["gunluk"] = gunluk
            df.attrs["endeks"] = endeks
            g = gunluk[o["kod"]]
            s.update(kapanis=float(g["Close"][g.index <= t].iloc[-1]),
                     ileri={ay: ileri(g, t, ay) for ay in (3, 6, 12)},
                     satir=olay_satiri(df, o["kod"], g, t, sektor, seriler))
        else:
            s["t"] = None
        sonuclar.append(s)
        print(f"[bilgi] {o['kod']} {o['tur']}: {t} ({nasil})", file=sys.stderr)
    metin = rapor(sonuclar)
    yol = KOK / "raporlar" / f"kuzey_alimlari_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
