"""Teknik seviyeler: destek / direnç, hareketli ortalamalar, alım bölgesi mi, aşağı yön riski.

Kullanım:
    from src import seviyeler
    seviyeler.analiz("THYAO")              # veriyi kendisi çeker
    seviyeler.seviye_analizi(gunluk_df)    # elinizdeki günlük OHLC ile (test edilebilir çekirdek)

6-12 aylık vade için haftalık grafik esas alınır; günlük 50/200 ortalamalar bilgi olarak verilir.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import pandas as pd

from src import teknik

UZAK_ESIK = 0.25   # "Pahalı / uzak" ve giriş kartındaki "ortalamadan uzak" eşiği (tek yerde)
YAKINLIK = 0.04      # fiyat desteğin en fazla %4 üstündeyse "desteğe yakın"
KUME = 0.03          # birbirine %3'ten yakın dip/tepeler tek seviye sayılır
PENCERE = 3          # haftalık dip/tepe: iki yanındaki 3 haftadan düşük/yüksek


def _donus_noktalari(seri: pd.Series, dip: bool, pencere: int = PENCERE) -> list[float]:
    s = seri.dropna()
    noktalar = []
    for i in range(pencere, len(s) - pencere):
        komsu = s.iloc[i - pencere:i + pencere + 1]
        if (dip and s.iloc[i] == komsu.min()) or (not dip and s.iloc[i] == komsu.max()):
            noktalar.append(float(s.iloc[i]))
    return noktalar


def _kumele(degerler: list[float], esik: float = KUME) -> list[tuple[float, int]]:
    """Yakın seviyeleri birleştirir. Dönüş: (seviye, kaç kez test edildi)."""
    kumeler: list[list[float]] = []
    for d in sorted(degerler):
        if kumeler and d <= kumeler[-1][0] * (1 + esik):
            kumeler[-1].append(d)
        else:
            kumeler.append([d])
    return [(sum(k) / len(k), len(k)) for k in kumeler]


def seviye_analizi(gunluk: pd.DataFrame) -> dict:
    """Günlük OHLC'den (en az ~1 yıl) teknik seviye özeti."""
    hf = teknik.haftaliga_cevir(gunluk)
    k = hf["Close"]
    fiyat = float(k.iloc[-1])
    gk = gunluk["Close"]
    ort50 = float(gk.rolling(50).mean().iloc[-1]) if len(gk) >= 50 else None
    ort200 = float(gk.rolling(200).mean().iloc[-1]) if len(gk) >= 200 else None
    ema10h = float(teknik.ema(k, 10).iloc[-1])
    # Tek 40 haftalık ortalama: basit ortalama (teknik.ortalama_40h); kapı, giriş teyidi ve ekran aynı sayıyı kullanır
    ort40h = float(teknik.ortalama_40h(k).iloc[-1]) if len(k) >= 40 else None
    rsi = float(teknik.rsi(k).iloc[-1])
    atr = float(teknik.atr(hf).iloc[-1])

    son = hf.tail(104)  # 2 yıl
    destek_adaylari = _kumele(_donus_noktalari(son["Low"], dip=True))
    direnc_adaylari = _kumele(_donus_noktalari(son["High"], dip=False))
    # Hareketli ortalamalar da dinamik destek/direnç sayılır
    destekler = sorted([(s, n) for s, n in destek_adaylari if s < fiyat], key=lambda x: -x[0])[:3]
    direncler = sorted([(s, n) for s, n in direnc_adaylari if s > fiyat], key=lambda x: x[0])[:3]
    if not direncler and len(son):
        direncler = [(float(son["High"].max()), 1)] if son["High"].max() > fiyat else []

    ilk_destek = destekler[0][0] if destekler else None
    ort_destek = max([o for o in (ort200, ort40h) if o and o < fiyat], default=None)
    # Olası düşüş: en yakın destek ile 2 ATR'den hangisi daha yakınsa
    atr_hedef = fiyat - 2 * atr
    asagi_hedef = max([x for x in (ilk_destek, atr_hedef) if x], default=atr_hedef)
    yukari_hedef = direncler[0][0] if direncler else None

    trend_yukari = ort200 is not None and fiyat > ort200 and (ort50 or 0) > ort200
    trend_asagi = ort200 is not None and fiyat < ort200 and ort50 is not None and ort50 < ort200
    ortalamadan = fiyat / ort40h - 1 if ort40h else 0.0
    destege_yakin = (ilk_destek is not None and fiyat <= ilk_destek * (1 + YAKINLIK)) or \
                    (ort_destek is not None and fiyat <= ort_destek * (1 + YAKINLIK))

    if trend_asagi:
        bolge, yorum = "Trend aşağı", (
            "Fiyat 200 günlük ortalamanın altında ve 50 günlük ortalama da 200'ün altında. "
            f"Aşağı gitmeye devam edebilir; bir sonraki destek {asagi_hedef:.2f}. Dönüş işareti (200 günlüğün "
            "üstüne çıkış) gelmeden alım için acele edilmemeli.")
    elif rsi >= 70 or ortalamadan >= UZAK_ESIK:
        bolge, yorum = "Pahalı / uzak", (
            f"Fiyat 40 haftalık ortalamanın %{ortalamadan*100:.0f} üstünde, haftalık RSI {rsi:.0f}. "
            f"Kısa vadede geri çekilme olabilir; {asagi_hedef:.2f} civarına çekilme daha iyi alım noktası olur.")
    elif trend_yukari and destege_yakin:
        bolge, yorum = "Alım bölgesi", (
            "Yükselen trendde fiyat desteğe yakın. Desteğin altında haftalık kapanış olmadıkça "
            "risk/ödül alım için uygun.")
    elif trend_yukari:
        bolge, yorum = "Trend yukarı (desteğe uzak)", (
            f"Trend yukarı ama fiyat desteğin epey üstünde. Kademeli alım veya {asagi_hedef:.2f} civarına "
            "geri çekilmeyi beklemek düşünülebilir.")
    else:
        bolge, yorum = "Kararsız", (
            "Fiyat ortalamaların arasında; net trend yok. Destek ve direnç arasında dalgalanabilir.")

    return {
        "fiyat": fiyat, "ort50g": ort50, "ort200g": ort200, "ema10h": ema10h, "ort40h": ort40h,
        "veri_tarihi": pd.Timestamp(gunluk.index[-1]).to_pydatetime(),
        "rsi_haftalik": rsi, "atr_haftalik": atr,
        "destekler": [{"seviye": round(s, 2), "test": n, "uzaklik": s / fiyat - 1} for s, n in destekler],
        "direncler": [{"seviye": round(s, 2), "test": n, "uzaklik": s / fiyat - 1} for s, n in direncler],
        "asagi_hedef": round(asagi_hedef, 2), "asagi_risk": asagi_hedef / fiyat - 1,
        "yukari_hedef": round(yukari_hedef, 2) if yukari_hedef else None,
        "yukari_potansiyel": yukari_hedef / fiyat - 1 if yukari_hedef else None,
        "bolge": bolge, "yorum": yorum,
    }



def giris_zamani(s: dict, piyasa_rejimi: str | None = None) -> dict:
    """Kriterlere uyan bir hisse için kurallı giriş zamanı (6-12 ay vade, haftalık; bilgi amaçlı).

    Kurallar geri testteki alım kuralının aynısıdır (src/geri_test.py, 2020-2025):
      1. Piyasa kapısı: BIST 100 40 haftalık ortalamasının üstünde (config/kurallar.yaml → piyasa_rejimi).
      2. Teknik teyit: hisse 40 haftalık ortalamasının üstünde (teyit seviyesi).
    Ek olarak gösterilir (puana ve karara girmez): giriş bölgesi = ilk destek ile %4 üstü; fiyat ortalamanın
    %25'ten fazla üstündeyse "uzak", geri çekilme beklenir.
    Günlük "Teknik" sekmesindeki osilatör sayımı bu kurala girmez (vade için fazla kısa).
    Döndürür: {"durum": "uygun" | "bekle" | "bilinmiyor", "baslik", "aciklama", "teyit_seviyesi",
               "giris_alt", "giris_ust", "piyasa_acik"}.
    """
    fiyat = s.get("fiyat")
    teyit = s.get("ort40h")
    destekler = s.get("destekler") or []
    ilk = destekler[0]["seviye"] if destekler else None
    if ilk is None and teyit and fiyat and teyit < fiyat:
        ilk = teyit
    giris_alt = round(ilk, 2) if ilk else None
    giris_ust = round(ilk * (1 + YAKINLIK), 2) if ilk else None
    sonuc = {"teyit_seviyesi": round(teyit, 2) if teyit else None, "giris_alt": giris_alt, "giris_ust": giris_ust,
             "piyasa_acik": None if piyasa_rejimi in (None, "bilinmiyor") else piyasa_rejimi == "yukselis"}
    f = lambda v: f"{v:.2f}"
    bolge_metni = f" Giriş bölgesi {f(giris_alt)}–{f(giris_ust)} (ilk destek ve %4 üstü)." if giris_alt else ""
    # Kapı kapalıyken bu bir alım bölgesi değil, kapı açılırsa izlenecek koşullu seviyedir
    kosullu_metni = (f" Kapı açılırsa izlenecek koşullu seviye: {f(giris_alt)}–{f(giris_ust)} (ilk destek ve %4 üstü); "
                     "şu an alım bölgesi değildir." if giris_alt else "")
    if not fiyat or not teyit:
        return {**sonuc, "durum": "bilinmiyor", "baslik": "⚪ Giriş zamanı hesaplanamadı",
                "aciklama": "40 haftalık ortalama için yeterli fiyat geçmişi yok."}

    if fiyat <= teyit:
        teknik = (f"Teknik toparlanma bekleniyor: fiyat {f(fiyat)}, 40 haftalık ortalama {f(teyit)}. "
                  f"Haftalık kapanış {f(teyit)} üstüne çıkarsa teknik teyit gelir.")
        teknik_tamam = False
    else:
        uzaklik = fiyat / teyit - 1
        teknik_tamam = True
        if uzaklik >= UZAK_ESIK:
            teknik = (f"Teknik teyit var ama fiyat 40 haftalık ortalamanın %{uzaklik*100:.0f} üstünde; "
                      "geri çekilme beklemek daha iyi giriş verebilir.")
        else:
            teknik = f"Teknik teyit var: fiyat 40 haftalık ortalamanın ({f(teyit)}) üstünde."

    if sonuc["piyasa_acik"] is False:
        return {**sonuc, "durum": "bekle", "kosullu": True, "baslik": "🔴 Yeni alım yok: piyasa kapısı kapalı",
                "aciklama": ("BIST 100 40 haftalık ortalamasının altında; kurala göre yeni alım yok, para katılım fonunda "
                             "bekler. Kapı açılırsa hisse için: " + teknik + kosullu_metni)}
    if not teknik_tamam:
        return {**sonuc, "durum": "bekle", "baslik": "🟡 Bekle: teknik toparlanma bekleniyor",
                "aciklama": teknik + bolge_metni}
    if fiyat / teyit - 1 >= UZAK_ESIK:
        return {**sonuc, "durum": "bekle", "baslik": "🟡 Bekle: fiyat ortalamadan uzak", "aciklama": teknik + bolge_metni}
    piyasa = "" if sonuc["piyasa_acik"] else " Piyasa yönü bilinmiyor; BIST 100'ü ayrıca kontrol edin."
    return {**sonuc, "durum": "uygun", "baslik": "✅ Giriş koşulları sağlanıyor",
            "aciklama": teknik + piyasa + bolge_metni}


def analiz(kod: str) -> dict:
    from src import veri

    return seviye_analizi(veri.fiyat_gecmisi(kod, "2y"))


def metin(s: dict) -> str:
    """Rapora / karta konacak kısa Türkçe özet."""
    f = lambda v: f"{v:.2f}" if v is not None else "–"
    d = ", ".join(f"{x['seviye']:.2f} (%{x['uzaklik']*100:+.0f})" for x in s["destekler"]) or "–"
    r = ", ".join(f"{x['seviye']:.2f} (%{x['uzaklik']*100:+.0f})" for x in s["direncler"]) or "–"
    return (f"**{s['bolge']}.** {s['yorum']}\n\n"
            f"- Destekler: {d}\n- Dirençler: {r}\n"
            f"- Ortalamalar: 50 gün {f(s['ort50g'])}, 200 gün {f(s['ort200g'])}, 40 hafta {f(s.get('ort40h'))}\n"
            f"- Olası düşüş: {f(s['asagi_hedef'])} (%{s['asagi_risk']*100:+.0f}); "
            f"ilk direnç: {f(s['yukari_hedef'])}")
