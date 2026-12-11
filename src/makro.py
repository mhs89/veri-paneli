"""Günlük makro alarm: sert piyasa hareketleri ve yaklaşan önemli olaylar.

Savaş, siyasi kriz gibi olaylar ilk olarak dolar/TL, BIST 100, altın, petrol ve VIX'te
sert hareket olarak görünür. Bu modül bu hareketleri eşiklerle yakalar; olayın ne olduğunu
yorumlamak haftalık Claude görevinin işidir.

Kullanım:
    python -m src.makro      # rapor yazar; alarm varsa raporlar/ALARM.md oluşturur
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent


def ayarlari_oku() -> dict:
    with open(KOK / "config" / "makro.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def degisim_kontrol(kapanis: pd.Series, g: dict) -> dict:
    """Bir göstergenin günlük/haftalık değişimini eşiklerle karşılaştırır."""
    kapanis = kapanis.dropna()
    sonuc = {"ad": g["ad"], "son": float(kapanis.iloc[-1]), "alarm": []}
    sonuc.update(donem_degisimleri(kapanis))
    if "seviye_esik" in g:
        sonuc["gunluk"] = kapanis.iloc[-1] / kapanis.iloc[-2] - 1 if len(kapanis) >= 2 else None
        sonuc["haftalik"] = kapanis.iloc[-1] / kapanis.iloc[-6] - 1 if len(kapanis) >= 6 else None
        if sonuc["son"] >= g["seviye_esik"]:
            sonuc["alarm"].append(f"{g['ad']} {sonuc['son']:.1f} (eşik {g['seviye_esik']})")
        return sonuc
    gunluk = kapanis.iloc[-1] / kapanis.iloc[-2] - 1 if len(kapanis) >= 2 else None
    haftalik = kapanis.iloc[-1] / kapanis.iloc[-6] - 1 if len(kapanis) >= 6 else None
    sonuc.update(gunluk=gunluk, haftalik=haftalik)
    yon = g.get("yon", "iki")
    for ad, deger, esik in [("günlük", gunluk, g.get("gunluk_esik")), ("5 günlük", haftalik, g.get("haftalik_esik"))]:
        if deger is None or esik is None:
            continue
        tetik = (deger >= esik if yon == "yukari" else deger <= -esik if yon == "asagi" else abs(deger) >= esik)
        if tetik:
            sonuc["alarm"].append(f"{g['ad']} {ad} {deger:+.1%} (eşik ±{esik:.0%})")
    return sonuc


DONEMLER = [("1 ay", 30), ("3 ay", 91), ("6 ay", 182), ("1 yıl", 365)]


def donem_degisimleri(kapanis: pd.Series) -> dict:
    """1 ay, 3 ay, 6 ay, 1 yıl değişimi (takvim günüyle; o günden önceki son kapanışa göre)."""
    k = kapanis.dropna()
    son_t = k.index[-1]
    sonuc = {}
    for ad, gun in DONEMLER:
        once = k[k.index <= son_t - pd.Timedelta(days=gun)]
        sonuc[ad] = float(k.iloc[-1] / once.iloc[-1] - 1) if len(once) else None
    return sonuc


def _seri(g: dict) -> pd.Series:
    if g["kaynak"] == "yahoo":
        import yfinance as yf
        df = yf.Ticker(g["kod"]).history(period="2y")
    elif g["kaynak"] == "fx":
        # Döviz/altın/petrol: TradingView, eski günler ve yedek canlidoviz (11.12.2026: canlidoviz'in
        # takılı günlük serisi yanlış "gram altın -%3,3" alarmı verdirdi)
        from src.piyasa import fx_gecmis
        return fx_gecmis(g["kod"], "2y")
    else:
        import borsapy as bp
        df = bp.Index(g["kod"]).history(period="2y")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df["Close"]


def _taze(seri: pd.Series) -> bool:
    from src.piyasa import taze_mi
    return taze_mi(seri)


def takvim(ayar: dict) -> pd.DataFrame:
    import borsapy as bp
    t = ayar["takvim"]
    df = bp.economic_calendar(period="2w", country=t["ulkeler"], importance=t["onem"])
    if df is None or df.empty:
        return pd.DataFrame()
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None)
    bugun = pd.Timestamp(date.today())
    df = df[(df["Date"] >= bugun) & (df["Date"] <= bugun + timedelta(days=t["gun"]))]
    return takvim_turkce(df)


TAKVIM_BASLIKLARI = {"Date": "Tarih", "Time": "Saat", "Country": "Ülke", "Event": "Olay",
                     "Forecast": "Beklenti", "Previous": "Önceki"}
ULKELER = {"TR": "TR", "US": "ABD", "Turkey": "TR", "United States": "ABD", "Türkiye": "TR"}


def takvim_turkce(df: pd.DataFrame) -> pd.DataFrame:
    """Başlıklar Türkçe, tarih 09.12.2026 biçiminde, ülke kısaltması."""
    t = df[[c for c in TAKVIM_BASLIKLARI if c in df.columns]].copy()
    if "Date" in t:
        t["Date"] = pd.to_datetime(t["Date"]).dt.strftime("%d.%m.%Y")
    if "Time" in t:
        t["Time"] = t["Time"].astype(str).str.slice(0, 5)
    if "Country" in t:
        t["Country"] = t["Country"].map(lambda c: ULKELER.get(str(c), c))
    return t.fillna("–").rename(columns=TAKVIM_BASLIKLARI)


def calistir() -> tuple[str, list[str]]:
    ayar = ayarlari_oku()
    satirlar, alarmlar = [], []
    for g in ayar["gostergeler"]:
        try:
            seri = _seri(g)
            s = degisim_kontrol(seri, g)
            eski = g["kaynak"] == "fx" and not _taze(seri)
            if eski:  # bugünün verisi gelmediyse eski günlerin hareketiyle alarm verilmez
                s["alarm"] = []
        except Exception as e:
            print(f"[uyari] {g['ad']}: {type(e).__name__}: {e}", file=sys.stderr)
            satirlar.append({"Gösterge": g["ad"], "Son": "–", "Günlük": "–", "5 gün": "–",
                             **{ad: "–" for ad, _ in DONEMLER}, "Durum": "veri yok"})
            continue
        alarmlar += s["alarm"]
        satirlar.append({
            "Gösterge": s["ad"], "Son": f"{s['son']:,.2f}",
            "Günlük": f"{s['gunluk']:+.1%}" if s.get("gunluk") is not None else "–",
            "5 gün": f"{s['haftalik']:+.1%}" if s.get("haftalik") is not None else "–",
            **{ad: (f"{s[ad]:+.0%}" if s.get(ad) is not None else "–") for ad, _ in DONEMLER},
            "Durum": (f"eski veri ({pd.Timestamp(seri.dropna().index[-1]):%d.%m}), alarm bakılmadı" if eski
                      else "ALARM" if s["alarm"] else "normal"),
        })
    try:
        from src import beklentiler
        beklenti_md = beklentiler.bolum()
    except Exception as e:
        print(f"[uyari] beklentiler: {e}", file=sys.stderr)
        beklenti_md = "## Bu hafta ne bekleniyor\n\nBeklentiler alınamadı."

    try:
        from src import siyasi_takvim
        siyasi_md = siyasi_takvim.yaklasan_metni(180)
    except Exception as e:
        print(f"[uyari] siyasi takvim: {e}", file=sys.stderr)
        siyasi_md = "Siyasi takvim okunamadı."

    try:
        from src import dagilim_testi as dt
        ser, faiz, tufe_y, _, secimler, _, hacim, fon = dt.veri_topla("2024-01-01", fon_kayit=True)
        fiyat = pd.DataFrame(ser).ffill()
        giris_md = dt.bugunku_durum(dt.sinyaller(fiyat["hisse"], faiz, tufe_y, fiyat.get("dolar"), secimler, hacim, fon))
    except Exception as e:
        print(f"[uyari] giriş durumu: {e}", file=sys.stderr)
        giris_md = "Giriş durumu hesaplanamadı."

    durum = "**RİSK ALARMI:** " + "; ".join(alarmlar) if alarmlar else "Sert hareket yok."
    metin = f"""# Günlük makro kontrol – {date.today().isoformat()}

{durum}

{pd.DataFrame(satirlar).to_markdown(index=False)}

{beklenti_md}

## Piyasaya giriş durumu

{giris_md}

Ayrıntı ve geçmiş test: `raporlar/dagilim_testi_*.md`.

## Yaklaşan siyasi olaylar (180 gün)

{siyasi_md}

Alarm, piyasada sert bir hareket olduğunu gösterir; nedenini (savaş, siyasi kriz, faiz kararı)
haftalık yorum açıklar. Sektör etkileri: `config/makro.yaml`. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
    return metin, alarmlar


def main() -> int:
    metin, alarmlar = calistir()
    (KOK / "raporlar" / "makro_son.md").write_text(metin, encoding="utf-8")
    alarm_dosyasi = KOK / "raporlar" / "ALARM.md"
    if alarmlar:
        alarm_dosyasi.write_text(metin, encoding="utf-8")
    elif alarm_dosyasi.exists():
        alarm_dosyasi.unlink()
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
