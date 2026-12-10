"""Altın (ons, gram), gümüş ve dolar/TL raporu: trend, dip/zirve, teknik göstergeler ve sinyal.

Sinyaller (haftalık grafik, kurallar config/emtia.yaml):
- "Alım bölgesi": düzeltme (52 haftalık zirveden en az %10 aşağıda) + haftalık RSI düşük + dönüş işareti
  (son haftalık kapanış 10 haftalık ortalamanın üstüne çıktı) VEYA yükselen trendde 40 haftalık üssel ortalamaya yakın.
- "Pahalı / bekle": haftalık RSI çok yüksek veya fiyat 40 haftalık üssel ortalamanın çok üstünde.
- "Trend yukarı" / "Trend aşağı" / "Nötr": diğer durumlar.
Dolar/TL için ayrıca reel kur: son 12 ayda dolar enflasyondan ne kadar az/çok arttı.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.

Kullanım:
    python -m src.emtia
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from src import teknik

KOK = Path(__file__).resolve().parent.parent


def ayarlari_oku() -> dict:
    with open(KOK / "config" / "emtia.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class Analiz:
    ad: str
    son: float
    degisim_1h: float | None
    degisim_1a: float | None
    degisim_1y: float | None
    zirveden: float           # 52 haftalık zirveden uzaklık (negatif)
    dipten: float             # 52 haftalık dipten uzaklık (pozitif)
    rsi_h: float
    ema10_ustunde: bool
    ema40_uzaklik: float      # fiyat / EMA40 - 1
    ema40_egim: float         # EMA40'ın 4 haftalık değişimi
    sinyal: str
    gerekce: str


def analiz_et(ad: str, haftalik: pd.Series, kural: dict) -> Analiz:
    k = haftalik.dropna()
    ema10, ema40 = teknik.ema(k, 10), teknik.ema(k, 40)
    rsi = teknik.rsi(k, 14)
    son = float(k.iloc[-1])
    son52 = k.tail(52)
    zirveden = son / float(son52.max()) - 1
    dipten = son / float(son52.min()) - 1
    ema40_uz = son / float(ema40.iloc[-1]) - 1 if pd.notna(ema40.iloc[-1]) else float("nan")
    egim = float(ema40.iloc[-1] / ema40.iloc[-5] - 1) if len(ema40.dropna()) > 5 else float("nan")
    r = float(rsi.iloc[-1])
    ema10_ust = son > float(ema10.iloc[-1])
    ema10_once_alt = len(k) > 1 and float(k.iloc[-2]) <= float(ema10.iloc[-2])

    d = lambda n: (son / float(k.iloc[-1 - n]) - 1) if len(k) > n else None
    sinyal, gerekce = "Nötr", "Belirgin bir sinyal yok."
    rsi_dip = float(rsi.tail(4).min())  # son 4 haftanın en düşük RSI'ı (dip haftası)
    dip_donus = (zirveden <= -kural["duzeltme_esigi"] and rsi_dip <= kural["rsi_dusuk"] + 5 and ema10_ust and ema10_once_alt)
    asiri_satim = zirveden <= -kural["duzeltme_esigi"] and r <= kural["rsi_dusuk"]
    destek = egim > 0 and 0 <= ema40_uz <= kural["destek_yakinlik"]
    if r >= kural["rsi_yuksek"] or ema40_uz >= kural["asiri_uzaklik"]:
        sinyal = "Pahalı / bekle"
        gerekce = (f"Haftalık RSI {r:.0f}" if r >= kural["rsi_yuksek"] else "") + \
                  (f"{'; ' if r >= kural['rsi_yuksek'] else ''}fiyat 40 haftalık üssel ortalamanın %{ema40_uz*100:.0f} üstünde"
                   if ema40_uz >= kural["asiri_uzaklik"] else "") + ". Yükseliş hızlı; geri çekilme beklemek daha iyi olabilir."
    elif dip_donus:
        sinyal = "Alım bölgesi (dipten dönüş)"
        gerekce = (f"Zirveden %{-zirveden*100:.0f} düşmüş, haftalık RSI {r:.0f}; bu hafta 10 haftalık ortalamanın üstüne çıktı "
                   "(dönüş işareti). Kademeli alım için uygun bölge.")
    elif asiri_satim:
        sinyal = "Dip arıyor (henüz dönüş yok)"
        gerekce = f"Zirveden %{-zirveden*100:.0f} düşmüş, haftalık RSI {r:.0f} (aşırı satım). Dönüş işareti için 10 haftalık ortalamanın üstüne çıkmasını bekleyin."
    elif destek:
        sinyal = "Alım bölgesi (trend desteği)"
        gerekce = f"Yükselen trendde, fiyat 40 haftalık üssel ortalamaya %{ema40_uz*100:.0f} uzaklıkta (destek)."
    elif egim > 0 and ema40_uz > 0:
        sinyal = "Trend yukarı"
        gerekce = f"40 haftalık üssel ortalama yükseliyor, fiyat ortalamanın %{ema40_uz*100:.0f} üstünde."
    elif egim < 0 and ema40_uz < 0:
        sinyal = "Trend aşağı"
        gerekce = f"40 haftalık üssel ortalama düşüyor, fiyat ortalamanın %{-ema40_uz*100:.0f} altında."
    # 1 yıl: makro raporuyla aynı tanım (takvim günüyle 365 gün önceki son kapanış)
    once = k[k.index <= k.index[-1] - pd.Timedelta(days=365)] if isinstance(k.index, pd.DatetimeIndex) else k.iloc[:0]
    d1y = son / float(once.iloc[-1]) - 1 if len(once) else d(52)
    # RSI sinyali kapalıysa (dolar: rsi_yuksek > 100) tabloda da gösterilmez, yanıltmasın
    r_goster = r if kural.get("rsi_yuksek", 70) <= 100 else float("nan")
    return Analiz(ad, son, d(1), d(4), d1y, zirveden, dipten, r_goster, ema10_ust, ema40_uz, egim, sinyal, gerekce)


def reel_kur_yorumu(usd_haftalik: pd.Series, enflasyon_12ay: float | None) -> str | None:
    """Dolar/TL son 12 ayda enflasyondan ne kadar farklı arttı (reel kur)."""
    k = usd_haftalik.dropna()
    if enflasyon_12ay is None or len(k) < 53:
        return None
    artis = float(k.iloc[-1] / k.iloc[-53] - 1)
    reel = (1 + artis) / (1 + enflasyon_12ay) - 1
    if reel <= -0.10:
        yorum = "TL reel olarak değer kazanmış: dolar enflasyona göre ucuz kalmış. Uzun vadede dolar için yukarı yönlü risk birikiyor."
    elif reel <= -0.05:
        yorum = "TL hafif reel değer kazanmış: dolar enflasyonun biraz gerisinde kalmış, görece ucuz."
    elif reel >= 0.10:
        yorum = "TL reel olarak değer kaybetmiş: dolar enflasyondan hızlı artmış, görece pahalı."
    else:
        yorum = "Dolar yaklaşık enflasyon kadar artmış; reel kur dengede."
    return (f"Son 12 ayda dolar/TL %{artis*100:.0f} arttı, enflasyon %{enflasyon_12ay*100:.0f}; reel değişim %{reel*100:+.0f}. {yorum}")


def _haftalik_seri(kod: str) -> pd.Series:
    import borsapy as bp
    df = bp.FX(kod).history(period="5y")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df["Close"].resample("W-FRI").last().dropna()


ONS_GRAM = 31.1035


def ons_turet(seriler: dict, gram: str = "gram-altin") -> pd.Series:
    """Ons ($) = gram fiyatı (TL) / dolar (TL) × 31,1035. Altın (gram-altin) ve gümüş (gram-gumus, XAG/USD)."""
    g, u = seriler[gram], seriler["USD"]
    return (g / u * ONS_GRAM).dropna()


def _enflasyon_12ay() -> float | None:
    try:
        import borsapy as bp
        son = bp.Inflation().latest("tufe")
        y = son.get("yearly_inflation") or son.get("YearlyInflation")
        return float(y) / 100 if y is not None else None
    except Exception as e:
        print(f"[uyari] enflasyon: {e}", file=sys.stderr)
        return None


def _y(v):
    return "–" if v is None or pd.isna(v) else f"{v:+.1%}"


def rapor(analizler: list[Analiz], ekler: list[str], ayar: dict) -> str:
    tablo = pd.DataFrame([{
        "Varlık": a.ad, "Son": f"{a.son:,.2f}", "1 hafta": _y(a.degisim_1h), "1 ay": _y(a.degisim_1a),
        "1 yıl": _y(a.degisim_1y), "52h zirveden": f"{a.zirveden:+.0%}", "Haftalık RSI": "–" if pd.isna(a.rsi_h) else f"{a.rsi_h:.0f}",
        "Sinyal": a.sinyal,
    } for a in analizler])
    detay = "\n".join(f"- **{a.ad} – {a.sinyal}:** {a.gerekce}" for a in analizler)
    ek = "\n".join(f"- {e}" for e in ekler if e)
    makro = "\n".join(f"- {m}" for m in ayar.get("makro_notlar", []))
    return f"""# Altın, gümüş ve dolar raporu – {date.today().isoformat()}

Bilgi amaçlıdır, yatırım tavsiyesi değildir. Sinyaller haftalık grafiğe göredir ve 6–12 aylık bakış içindir.

{tablo.to_markdown(index=False)}

## Ne diyor?

{detay}

{ek}

## Takip edilecek makro etkenler

{makro}

## Sinyaller nasıl okunur

- **Alım bölgesi (dipten dönüş):** Belirgin düşüşten sonra fiyat 10 haftalık ortalamanın üstüne döndü. Kademeli alım için uygun.
- **Dip arıyor:** Düşüş derin ve aşırı satım var ama dönüş işareti henüz yok. Acele etmeyin.
- **Alım bölgesi (trend desteği):** Yükselen trendde fiyat 40 haftalık üssel ortalamaya yaklaştı.
- **Pahalı / bekle:** Yükseliş çok hızlı (RSI {ayar['sinyal']['rsi_yuksek']}+ veya ortalamadan %{ayar['sinyal']['asiri_uzaklik']*100:.0f}+ uzak).
- **Trend yukarı / aşağı:** 40 haftalık üssel ortalamanın yönü ve fiyatın ona göre konumu.
"""


def neden_bolumu() -> str:
    """'Neden düştü / yükseldi?': etkenlerin ölçülen katkısı (src/faktor_ayristirma.py). Hata raporu durdurmaz."""
    try:
        from src import faktor_ayristirma as fa
        fayar = fa.ayarlari_oku()
        anahtarlar = sorted({a for t in (fayar.get("emtia") or {}).values() for a in [t["hedef"], *t.get("faktorler", [])]})
        seriler = fa.seriler_getir(anahtarlar, fayar)
        satirlar = []
        for varlik in fayar.get("emtia") or {}:
            for gun, ad in ((7, "Son 1 hafta"), (30, "Son 1 ay")):
                r = fa.emtia_aciklamasi(varlik, seriler, gun, fayar)
                if r:
                    satirlar.append(f"- **{varlik}, {ad.lower()}:** {r['ozet']}")
        if not satirlar:
            return ""
        return ("\n## Neden düştü / yükseldi?\n\nEtkenler: dolar endeksi, ABD reel ve 2 yıllık faiz (Fed beklentisi), "
                "korku endeksi (VIX). Katkılar son 2 yılın haftalık verisiyle ölçülür; ilişki zayıfsa "
                "'açıklanamadı' yazılır.\n\n" + "\n".join(satirlar) + "\n")
    except Exception as e:
        print(f"[uyari] neden bölümü: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def main() -> int:
    ayar = ayarlari_oku()
    analizler, seriler = [], {}
    for v in ayar["varliklar"]:
        try:
            turet = v.get("turet")
            seriler[v["kod"]] = (ons_turet(seriler, turet if isinstance(turet, str) else "gram-altin") if turet
                                 else _haftalik_seri(v["kod"]))
            analizler.append(analiz_et(v["ad"], seriler[v["kod"]], {**ayar["sinyal"], **(v.get("sinyal") or {})}))
        except Exception as e:
            print(f"[uyari] {v['ad']}: {type(e).__name__}: {e}", file=sys.stderr)
    ekler = []
    if "USD" in seriler:
        ekler.append(reel_kur_yorumu(seriler["USD"], _enflasyon_12ay()))
    if "gram-altin" in seriler and "gram-gumus" in seriler:
        oran = (seriler["gram-altin"] / seriler["gram-gumus"]).dropna()
        if len(oran):
            ort = float(oran.tail(260).mean())
            ekler.append(f"Altın/gümüş oranı {oran.iloc[-1]:.0f} (5 yıllık ortalama {ort:.0f}). "
                         + ("Gümüş altına göre ucuz." if oran.iloc[-1] > ort * 1.1 else
                            "Gümüş altına göre pahalı." if oran.iloc[-1] < ort * 0.9 else "Oran ortalamaya yakın."))
    sira = {"Ons altın ($)": 0, "Gram altın (TL)": 1, "Ons gümüş ($)": 2, "Gram gümüş (TL)": 3, "Dolar/TL": 4}
    analizler.sort(key=lambda a: sira.get(a.ad, 9))
    metin = rapor(analizler, ekler, ayar) + neden_bolumu()
    d = KOK / "raporlar"
    (d / "emtia_son.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
