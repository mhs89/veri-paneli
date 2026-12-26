"""Gram altın dip/alım bölgesi testi: "dip mi, şimdi alınır mı?" sorusu kurala dökülebilir mi?

Amaç (10.12.2026): altın ve dolar için "dip mi?" kararı sezgiye değil, sınanmış bir kurala dayansın.

Gram altın = ons ($) x dolar/TL / 31,1035. İki ayrı motor var: ons (dünya) ve kur (Türkiye). Kurallar
ön kayıtlıdır (config/on_kayit.yaml, altin_dip_testi, 10.12.2026); parametreler sonuçtan önce sabit:
  K1 Derin düşüş     : gram 52 haftalık zirvesinden en az %15 aşağı ("sezgiyle dip alımı"nın kurala dökülmüşü)
  K2 Düşüş + dönüş   : son 13 haftada K1 koşulu oluşmuş VE gram 10 haftalık ortalamanın üstüne çıkmış
  K3 40h kapı        : gram 40 haftalık ortalamanın altından üstüne geçmiş (projenin trend kuralı)
  K4 Ons kapısı      : ons 40 haftalık ortalamasının altından üstüne geçmiş (kur etkisi ayrılmış trend)
Aynı kural 13 hafta içinde ikinci sinyal vermez. Sinyal haftasının kapanışında alınır, 26 ve 52 hafta tutulur.

Ölçüt: aynı sayıda rastgele haftada alımın 2000 tekrarına karşı ortalama getiri yüzdeliği (en az %90, iki ufukta),
12 ayda TÜFE'yi yenme oranı rastgeleden yüksek, en az 8 bağımsız sinyal. Yalnız çıkışı 2025 sonuna kadar
biten girişler ölçülür; 2026 kilitli (bugünkü durum ayrıca gösterilir).

    python -m src.altin_dip_testi                 -> raporlar/altin_dip_testi_<tarih>.md
    python -m src.altin_dip_testi --csv dosya.csv -> çevrimdışı (sütunlar: tarih, gram, usd)
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ONS_GRAM = 31.1035
UFUKLAR = [(26, "6 ay"), (52, "12 ay")]
OLCUM_SONU = pd.Timestamp("2025-12-31")
BEKLEME = 13
YEN, YEN_R = "TÜFE'yi yenme", "Rastgele TÜFE'yi yenme"
RASTGELE_ADET = 2000
ESIK = 0.90
EN_AZ_SINYAL = 8
KURALLAR = {
    "K1": "Derin düşüş (52h zirveden %15+ aşağı)",
    "K2": "Düşüş + dönüş (son 13 haftada %15+ düşüş, 10h ortalama üstüne çıkış)",
    "K3": "40h kapı (gram 40h ortalamanın üstüne geçiş)",
    "K4": "Ons kapısı (ons 40h ortalamanın üstüne geçiş)",
}


# ----------------------------------------------------------------- veri
def haftalik(df: pd.DataFrame) -> pd.DataFrame:
    """Günlük gram ve usd -> haftalık (cuma) son kapanış; ons türetilir."""
    h = df[["gram", "usd"]].sort_index().resample("W-FRI").last().dropna()
    h["ons"] = h["gram"] / h["usd"] * ONS_GRAM
    return h


def veri_topla(bas: str = "2005-01-01") -> pd.DataFrame:
    """Günlük gram altın (TL) ve dolar/TL. Önce borsapy; daha eskisi yfinance (GC=F x TRY=X) ile tamamlanır."""
    seri = {}
    try:
        import borsapy as bp

        for ad, kod in (("gram", "gram-altin"), ("usd", "USD")):
            s = bp.FX(kod).history(start=bas)["Close"]
            s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
            seri[ad] = pd.to_numeric(s, errors="coerce")
    except Exception as e:
        print(f"[uyari] borsapy altın/dolar: {e}", file=sys.stderr)
    df = pd.DataFrame(seri).dropna() if seri else pd.DataFrame(columns=["gram", "usd"])
    if df.empty or df.index[0] > pd.Timestamp(bas) + pd.Timedelta(days=400):
        try:
            import yfinance as yf

            y = yf.download(["GC=F", "TRY=X"], start=bas, progress=False, auto_adjust=False)["Close"]
            y.index = pd.to_datetime(y.index).tz_localize(None).normalize()
            y = y.dropna()
            eski = pd.DataFrame({"gram": y["GC=F"] * y["TRY=X"] / ONS_GRAM, "usd": y["TRY=X"]})
            if not df.empty:
                ortak = eski.index.intersection(df.index)[:20]
                if len(ortak):   # birleşme noktasında seviye farkı varsa eski seri ölçeklenir
                    eski["gram"] *= float((df.loc[ortak, "gram"] / eski.loc[ortak, "gram"]).median())
                    eski["usd"] *= float((df.loc[ortak, "usd"] / eski.loc[ortak, "usd"]).median())
                eski = eski[eski.index < df.index[0]]
            df = pd.concat([eski, df]).sort_index()
        except Exception as e:
            print(f"[uyari] yfinance altın/dolar: {e}", file=sys.stderr)
    if df.empty:
        raise RuntimeError("altın/dolar verisi alınamadı")
    return df


def csv_oku(yol: str) -> pd.DataFrame:
    df = pd.read_csv(yol)
    df.columns = [c.lower() for c in df.columns]
    t = "tarih" if "tarih" in df.columns else df.columns[0]
    df[t] = pd.to_datetime(df[t])
    df = df.set_index(t).rename(columns={"gram-altin": "gram"})
    return df[["gram", "usd"]].apply(pd.to_numeric, errors="coerce").dropna()


# ----------------------------------------------------------------- kurallar
def kosullar(h: pd.DataFrame) -> pd.DataFrame:
    """Her hafta her kuralın koşulu (bekleme uygulanmadan)."""
    g, o = h["gram"], h["ons"]
    zirve = g.rolling(52, min_periods=52).max()
    derin = (g <= zirve * 0.85) & zirve.notna()
    ort10 = g.rolling(10, min_periods=10).mean()
    yakin_derin = derin.rolling(BEKLEME, min_periods=1).max().astype(bool)
    ort40 = g.rolling(40, min_periods=40).mean()
    ons40 = o.rolling(40, min_periods=40).mean()
    ust = (g > ort40) & ort40.notna()
    ons_ust = (o > ons40) & ons40.notna()
    return pd.DataFrame({
        "K1": derin,
        "K2": yakin_derin & (g > ort10) & ort10.notna(),
        "K3": ust & ~ust.shift(1, fill_value=True) & ort40.shift(1).notna(),
        "K4": ons_ust & ~ons_ust.shift(1, fill_value=True) & ons40.shift(1).notna(),
    }, index=h.index)


def sinyaller(kosul: pd.Series, bekleme: int = BEKLEME) -> list[pd.Timestamp]:
    """Koşulun doğru olduğu haftalar; bir sinyalden sonra `bekleme` hafta yeni sinyal yok."""
    out, son = [], None
    idx = list(kosul.index)
    for i, t in enumerate(idx):
        if not kosul.iloc[i]:
            continue
        if son is not None and i - son < bekleme:
            continue
        out.append(t)
        son = i
    return out


def ileri_getiri(g: pd.Series, ufuk: int) -> pd.Series:
    return g.shift(-ufuk) / g - 1


def tufe_carpani(tufe_aylik: pd.Series | None, idx: pd.DatetimeIndex, ufuk: int) -> pd.Series | None:
    """Her haftadan ufuk hafta sonrasına kadar TÜFE (aylık oranlardan, ay bazında yaklaşık)."""
    if tufe_aylik is None or tufe_aylik.empty:
        return None
    endeks = (1 + tufe_aylik.sort_index()).cumprod()
    aylik = endeks.reindex(pd.date_range(endeks.index[0], idx[-1] + pd.Timedelta(days=400), freq="MS")).ffill()
    def deger(t):
        a = pd.Timestamp(t.year, t.month, 1)
        return aylik.get(a, np.nan)
    bas = pd.Series([deger(t) for t in idx], index=idx)
    bit = pd.Series([deger(t + pd.Timedelta(weeks=ufuk)) for t in idx], index=idx)
    r = bit / bas - 1
    son_ay = tufe_aylik.index.max()
    r[[t + pd.Timedelta(weeks=ufuk) > son_ay + pd.offsets.MonthEnd(0) for t in idx]] = np.nan
    return r


def rastgele_yuzdelik(strateji: float, havuz: np.ndarray, n: int, adet: int = RASTGELE_ADET,
                      tohum: int = 11) -> float | None:
    """Stratejinin ortalaması, havuzdan rastgele n haftalık ortalamaların yüzde kaçından iyi."""
    havuz = havuz[~np.isnan(havuz)]
    if n == 0 or len(havuz) < n:
        return None
    rng = np.random.default_rng(tohum)
    ort = np.array([rng.choice(havuz, n, replace=False).mean() for _ in range(adet)])
    return float((ort < strateji).mean())


def degerlendir(h: pd.DataFrame, tufe_aylik: pd.Series | None = None, olcum_sonu: pd.Timestamp = OLCUM_SONU
                ) -> tuple[pd.DataFrame, dict[str, list]]:
    """Her kural ve ufuk için özet; ayrıca her kuralın tüm sinyal tarihleri."""
    k = kosullar(h)
    g = h["gram"]
    satirlar, tarihler = [], {}
    for kod in KURALLAR:
        tum = sinyaller(k[kod])
        tarihler[kod] = tum
        for ufuk, ad in UFUKLAR:
            ig = ileri_getiri(g, ufuk)
            cikis_ok = pd.Series([t + pd.Timedelta(weeks=ufuk) <= olcum_sonu for t in g.index], index=g.index)
            gecerli = ig.notna() & cikis_ok
            sec = [t for t in tum if gecerli.get(t, False)]
            r = ig.reindex(sec)
            havuz = ig[gecerli].to_numpy(dtype=float)
            tufe = tufe_carpani(tufe_aylik, g.index, ufuk)
            yen = tufe_havuz = None
            if tufe is not None:
                yt = (ig > tufe)[gecerli & tufe.notna()]
                tufe_havuz = float(yt.mean()) if len(yt) else None
                ys = yt.reindex([t for t in sec if t in yt.index])
                yen = float(ys.mean()) if len(ys) else None
            yuz = rastgele_yuzdelik(float(r.mean()), havuz, len(sec)) if len(sec) else None
            satirlar.append({
                "Kural": kod, "Ufuk": ad, "Sinyal": len(sec),
                "Ort. getiri": float(r.mean()) if len(sec) else np.nan,
                "Medyan": float(r.median()) if len(sec) else np.nan,
                "En kötü": float(r.min()) if len(sec) else np.nan,
                "Rastgele ort.": float(np.nanmean(havuz)) if len(havuz) else np.nan,
                "Rastgeleden iyi": yuz,
                "TÜFE'yi yenme": yen, "Rastgele TÜFE'yi yenme": tufe_havuz,
            })
    return pd.DataFrame(satirlar), tarihler


def gecti_mi(ozet: pd.DataFrame, kod: str) -> bool:
    s = ozet[ozet["Kural"] == kod]
    if s.empty or (s["Sinyal"] < EN_AZ_SINYAL).any():
        return False
    if s["Rastgeleden iyi"].isna().any() or (s["Rastgeleden iyi"] < ESIK).any():
        return False
    y = s[s["Ufuk"] == "12 ay"].iloc[0]
    if y["TÜFE'yi yenme"] is None or y["Rastgele TÜFE'yi yenme"] is None:
        return False
    return bool(y["TÜFE'yi yenme"] > y["Rastgele TÜFE'yi yenme"])


def ayristirma(h: pd.DataFrame) -> pd.DataFrame:
    """Yıl yıl gram altın getirisi = ons katkısı x kur katkısı (açıklayıcı)."""
    y = h.resample("YE").last()
    r = pd.DataFrame({"Gram": y["gram"].pct_change(), "Ons ($)": y["ons"].pct_change(),
                      "Dolar/TL": y["usd"].pct_change()}).dropna()
    r.index = r.index.year
    return r


def bugunku_durum(h: pd.DataFrame) -> dict:
    """Bugün her kural ne diyor; ayrıca 40h ortalamalar ve 52h zirveye uzaklık."""
    k = kosullar(h)
    son = h.index[-1]
    son13 = k.iloc[-BEKLEME:]
    g, o = h["gram"], h["ons"]
    return {
        "tarih": son,
        "gram": float(g.iloc[-1]), "ons": float(o.iloc[-1]), "usd": float(h["usd"].iloc[-1]),
        "gram_40h": float(g.rolling(40).mean().iloc[-1]), "ons_40h": float(o.rolling(40).mean().iloc[-1]),
        "gram_10h": float(g.rolling(10).mean().iloc[-1]),
        "zirveden": float(g.iloc[-1] / g.rolling(52).max().iloc[-1] - 1),
        "kurallar": {kod: {"bu_hafta": bool(k[kod].iloc[-1]), "son_13_hafta": bool(son13[kod].any())}
                     for kod in KURALLAR},
    }


# ----------------------------------------------------------------- rapor
def _y(v) -> str:
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v * 100:+.1f}%"


def _o(v) -> str:
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"%{v * 100:.0f}"


def rapor(h: pd.DataFrame, tufe_aylik: pd.Series | None, kaynak: str, son_veri: pd.Timestamp | None = None) -> str:
    ozet, tarihler = degerlendir(h, tufe_aylik)
    d = bugunku_durum(h)
    s = [f"# Gram altın dip / alım bölgesi testi ({date.today():%d.%m.%Y})", "",
         f"Veri: {kaynak}; haftalık {h.index[0]:%m.%Y} - {h.index[-1]:%m.%Y}. Ölçülen girişler çıkışı 2025 sonuna "
         "kadar bitenler (2026 kilitli). Kurallar ön kayıtlı (config/on_kayit.yaml, 10.12.2026).", "",
         "## Sonuç", ""]
    for kod, ad in KURALLAR.items():
        s.append(f"- **{kod} {ad}:** {'GEÇTİ' if gecti_mi(ozet, kod) else 'geçmedi'}")
    s += ["", "Geçmesi için: iki ufukta da rastgele zamanlamaların en az %90'ından iyi, 12 ayda TÜFE'yi yenme oranı "
          "rastgeleden yüksek, en az 8 sinyal. Dört kural denendi; tek başına %90 zayıf kanıttır.", "",
          "## Kural kural", "",
          "| Kural | Ufuk | Sinyal | Ort. getiri | Medyan | En kötü | Rastgele ort. | Rastgeleden iyi | "
          "TÜFE'yi yenme | Rastgele TÜFE'yi yenme |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for _, r in ozet.iterrows():
        s.append(f"| {r['Kural']} | {r['Ufuk']} | {r['Sinyal']} | {_y(r['Ort. getiri'])} | {_y(r['Medyan'])} | "
                 f"{_y(r['En kötü'])} | {_y(r['Rastgele ort.'])} | {_o(r['Rastgeleden iyi'])} | "
                 f"{_o(r[YEN])} | {_o(r[YEN_R])} |")
    s += ["", "## Sinyal tarihleri", ""]
    for kod, tt in tarihler.items():
        s.append(f"- {kod}: " + (", ".join(f"{t:%d.%m.%Y}" for t in tt) or "yok"))
    s += ["", "## Bugün kurallar ne diyor?", "",
          f"Son veri {(son_veri or d['tarih']):%d.%m.%Y}: gram {d['gram']:,.0f} TL, ons {d['ons']:,.0f} $, dolar/TL {d['usd']:.2f}. "
          f"Gram 40h ortalama {d['gram_40h']:,.0f} TL, ons 40h ortalama {d['ons_40h']:,.0f} $, gram 52h zirveden "
          f"{_y(d['zirveden'])}.", ""]
    for kod, ad in KURALLAR.items():
        k = d["kurallar"][kod]
        durum = ("koşul şu an sağlanıyor" if k["bu_hafta"] else
                 ("koşul son 13 haftada sağlandı" if k["son_13_hafta"] else "koşul yok"))
        s.append(f"- {kod} {ad}: {durum}")
    s += ["", "## Gram altın nereden geldi? (ons ve kur payı, yıllık)", "",
          "| Yıl | Gram | Ons ($) | Dolar/TL |", "|---|---:|---:|---:|"]
    for yil, r in ayristirma(h).iterrows():
        s.append(f"| {yil} | {_y(r['Gram'])} | {_y(r['Ons ($)'])} | {_y(r['Dolar/TL'])} |")
    s += ["", "_Bilgi amaçlıdır, yatırım tavsiyesi değildir._", ""]
    return "\n".join(s)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--csv" in argv:
        df = csv_oku(argv[argv.index("--csv") + 1])
        kaynak = "yerel CSV"
    else:
        df = veri_topla()
        kaynak = "borsapy (gram-altin, USD), eksik eski yıllar yfinance GC=F x TRY=X"
    from src.getiri import aylik_tufe

    tufe = aylik_tufe(f"{df.index[0].year}-01-01")
    metin = rapor(haftalik(df), tufe, kaynak, df.index[-1])
    yol = KOK / "raporlar" / f"altin_dip_testi_{date.today():%Y-%m-%d}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
