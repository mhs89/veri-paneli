"""Bilgi etiketleri: "Dinlenmiş büyük", "Kaymağı yenmiş", "Spekülatif / sert hareketli", "Düşen bıçak" ve diğerleri.

Yalnızca bilgi içindir; skora, sıralamaya ve al/sat kurallarına GİRMEZ.
Kaynak: raporlar/kazanan_analizi_*.md (2020-2025'te BIST'i yenen hisselerin hareket öncesi özellikleri).
Eşikler etiketlerin geçmiş sonucuna bakılmadan önce sabitlendi (08.12.2026); geçmiş sonuç aynı raporda yazılır.

Tanımlar (hepsi yalnızca o gün bilinen fiyatlarla; "endekse göre" = BIST 100'e göre göreceli getiri):
- Büyük: piyasa değerine göre BIST'in ilk 30 şirketi. Küçük: 101. sıra ve sonrası.
- Kaymağı yenmiş: büyük; son 3 yılda endeksi %40+ geçmiş (araştırmada büyük 30'un en çok kazandıran üçte birinin
  sınırı ortalama bu civardı) ve son 12 ayda hâlâ endeksin gerisinde değil (henüz dinlenmemiş). Araştırmada bu grup
  sonraki 12 ayda diğer büyüklerin gerisinde kaldı. Marj zirvede ya da kendi geçmişine göre pahalıysa açıklamaya eklenir.
- Dinlenmiş büyük: büyük; 4 yıl önce ile 2 yıl önce arasında endeksi %40+ geçmiş, son 2 yılda ise endeksin
  gerisinde ya da yatay (THYAO tipi: 2021-23'te koştu, sonra yerinde saydı).
- Spekülatif / sert hareketli: küçük ve şunlardan biri: yıllık oynaklık %70+, son 6 ayda endeksin %100+ önünde,
  son 3 ayda (63 işlem günü) 8 ya da daha fazla gün %9.5+ (tavan/taban yakını) hareket. Halka açıklık oranının
  geçmişi olmadığı için tanımda yok.
- Değer tuzağı: ucuz görünüyor (F/K, PD/DD) ama kârlılık ya da kalite zayıf. Canlıda skor kartının değer tuzağı
  kuralı kullanılır; geçmiş testte aynı fikrin geçmiş verili sürümü (src/temel_test.py deger_tuzagi:
  değerleme en iyi %40 ve ROE ya da Piotroski en kötü %30).
- Düşen bıçak (11.12.2026, MAVI örneği): fiyat son 6 ayda (126 işlem günü) BIST 100'ün gerisinde VE 200 günlük
  ortalamasının altında VE son 12 ay net kâr, bir yıl önceki son 12 aya göre enflasyondan arındırılmış olarak düşük.
  Tanım src/temel_test.py dusen_bicak ile aynıdır; geçmiş sonucu raporlar/temel_test_*.md "Düşen bıçak filtresi"
  bölümünde. TÜFE yüklenemezse (enflasyon düzeltmesi yapılamazsa) etiket verilmez. Skora girmez.
- Ana ad (12.12.2026, kullanıcı isteği "Her hisseye bir isim verelim"): her hisse tam bir ana ad alır, çakışma yok.
  Fiyat güçlü = 6 ayda endeksin önünde VE 200 günlük ortalamanın üstünde; zayıf = ikisinin de tersi; diğeri karışık.
  Sıra: Spekülatif (yukarıdaki kural) > Düşen bıçak (kâr düşüyor, fiyat zayıf) > Potansiyelli (kâr artıyor, fiyat
  güçlü) > Sabır isteyen (kâr artıyor, fiyat güçlü değil) > Fiyat kârın önünde (kâr düşüyor ama fiyat zayıf değil;
  12.12.2026'ya kadar "İzlemede") > Veri eksik (fiyat ya da reel kâr hesaplanamadı).
  Yalnız Düşen bıçak geçmiş testten geçti (raporlar/temel_test_2026-12-11.md); Potansiyelli ve Sabır isteyen
  henüz ayrıca sınanmadı. Bilgi içindir, skora girmez.
- Bilanço sürprizi: son açıklanan çeyreğin tek çeyrek net kârı pozitif; geçen yılın aynı çeyreğinin en az 1.5 katı
  (geçen yıl zarar idiyse kâra geçmesi yeter) ve önceki 4 çeyreğin ortalamasının en az 1.3 katı.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BUYUK_SIRA, KUCUK_SIRA = 30, 100
KAYMAK_GG36, DINLENMIS_ONCE, DINLENMIS_GG24 = 0.40, 0.40, 0.0
SPEK_OYNAKLIK, SPEK_GG6, SPEK_SINIR, SINIR_HAREKET = 0.70, 1.0, 8, 0.095
SURPRIZ_YILLIK, SURPRIZ_TREND = 1.5, 1.3
SON_CEYREK: dict[str, tuple[int, int]] = {}   # temel_canli'nin kullandığı çeyrek (etiket denetimi okur)

ETIKETLER = {
    "Kaymağı yenmiş": "Büyük şirket; son 3 yılda endeksi çok geçti ve hâlâ dinlenmedi. Geçmişte bu tip büyükler "
                      "sonraki yıl çoğunlukla diğer büyüklerin gerisinde kaldı.",
    "Dinlenmiş büyük": "Büyük şirket; geçmişte endeksi çok geçti, son 2 yıldır endeksin gerisinde ya da yatay.",
    "Spekülatif / sert hareketli": "Küçük şirket; çok oynak, kısa sürede aşırı yükselmiş ya da sık tavan/taban "
                                   "hareketi var. Fiyat hızlı ve sert dönebilir.",
    "Değer tuzağı": "Ucuz görünüyor ama kârlılık ya da kalite zayıf; ucuzluğun bir nedeni olabilir.",
    "Düşen bıçak": "Fiyat hem endeksin hem kendi ortalamasının altında, kâr da enflasyondan arındırılınca geriliyor. "
                   "Değerleme ucuz görünse de ucuzluğun nedeni kârın düşmesi olabilir; düşüş sürebilir.",
    "Potansiyelli": "Kâr enflasyondan arındırılınca artıyor, fiyat da hem endeksin hem kendi ortalamasının üstünde.",
    "Sabır isteyen": "Kâr enflasyondan arındırılınca artıyor ama fiyat henüz toparlanmadı.",
    "Fiyat kârın önünde": "Kâr enflasyondan arındırılınca geriliyor ama fiyat zayıf değil (6 ayda endeksin önünde ya da "
                          "200 günlük ortalamanın üstünde); fiyat kârdaki düşüşü henüz yansıtmıyor olabilir.",
    "Veri eksik": "Fiyat ya da enflasyondan arındırılmış kâr değişimi hesaplanamadı; etiket verilemedi.",
    "Bilanço sürprizi": "Son çeyrek kârı hem geçen yılın aynı çeyreğinin hem de son dönem ortalamasının belirgin üstünde.",
}


def _net_serisi(v: dict, kod: str | None = None) -> dict:
    """Net kâr serisi. Enflasyon muhasebesi uygulamayanlarda (banka, sigorta, finansman; kod verilirse THYAO gibi listedekiler)
    rakamlar KAP'taki haliyle, çevrilmeden kullanılır (src/nominal.py)."""
    from src import nominal
    from src import temel_test as tt

    return nominal.seriyi_duzelt(kod, v.get("_grup"), tt._seri(v, "net"), tt.ESKI_ARSIV_CEKIM)


def _tek_ceyrek(v: dict, y: int, c: int, kod: str | None = None) -> float | None:
    """Yıl başından birikimli net kârdan tek çeyrek net kâr (TMS 29 döneminde aynı TL birimine çevrilerek)."""
    from src import temel_test as tt
    from src import tms29

    return tms29.tek_ceyrek(_net_serisi(v, kod), y, c, cekim=tt.ESKI_ARSIV_CEKIM)


def bilanco_surprizi(v: dict, y: int, c: int, kod: str | None = None) -> tuple[bool | None, str]:
    """v: temel_test.mali_veri çıktısı; (y, c): o gün açıklanmış son çeyrek. (sonuç, açıklama); veri yoksa None."""
    from src import temel_test as tt

    son = _tek_ceyrek(v, y, c, kod)
    gecen = _tek_ceyrek(v, *tt.onceki(y, c, 4), kod)
    onceki4 = [_tek_ceyrek(v, *tt.onceki(y, c, k), kod) for k in range(1, 5)]
    if son is None or gecen is None or any(x is None for x in onceki4):
        return None, ""
    ort = float(np.mean(onceki4))
    yillik = son > 0 and (son >= SURPRIZ_YILLIK * gecen if gecen > 0 else True)
    trend = son > 0 and (son >= SURPRIZ_TREND * ort if ort > 0 else True)
    oran = lambda a, b: f"{a / b:.1f} katı" if b > 0 else "zarardan kâra"
    return bool(yillik and trend), (f"{y} {c}. çeyrek net kârı geçen yılın aynı çeyreğinin {oran(son, gecen)}, "
                                    f"önceki 4 çeyrek ortalamasının {oran(son, ort)}.")


def reel_kar_degisim(v: dict, y: int, c: int, kod: str | None = None) -> float | None:
    """Son 12 ay net kârın bir yıl önceki son 12 aya göre reel değişimi. TÜFE yoksa None (nominal kıyas yanıltır)."""
    from src import temel_test as tt
    from src import tms29

    once = tt.onceki(y, c, 4)
    k = tms29.carpan((y, c), once)
    if k is None and tms29.yukle():
        k = tms29.carpan((y, c), once)
    if k is None:
        return None
    s = _net_serisi(v, kod)
    net = tms29.ttm(s, y, c, cekim=tt.ESKI_ARSIV_CEKIM)
    net0 = tms29.ttm(s, *once, cekim=tt.ESKI_ARSIV_CEKIM)
    return tt.reel_kar_degisim(net, net0, (y, c), once)


def dusen_bicak(o: dict) -> bool | None:
    """o: fiyat_olcumleri + 'reel_kar'. Üç koşul birden; biri hesaplanamazsa None."""
    gg6, ort, kar = _v(o, "gg6"), o.get("ort200_ustu"), _v(o, "reel_kar")
    if gg6 is None or ort is None or kar is None:
        return None
    return bool(gg6 < 0 and not ort and kar < 0)


def _goreceli(k: pd.Series, e: pd.Series, gun: int, bitis: int = 0) -> float | None:
    """[-1-bitis-gun, -1-bitis] aralığında hisse / endeks - 1 (işlem günü sayısıyla)."""
    if len(k) <= gun + bitis or len(e) <= gun + bitis:
        return None
    a, b = -1 - bitis - gun, -1 - bitis
    v = float((k.iloc[b] / k.iloc[a]) / (e.iloc[b] / e.iloc[a]) - 1)
    return None if np.isnan(v) or np.isinf(v) else v


def fiyat_olcumleri(kapanis: pd.Series, endeks: pd.Series) -> dict:
    """Günlük kapanış (o güne kadar) ve BIST 100 serisinden etiket ölçüleri."""
    e = endeks.dropna()
    e = e[~e.index.duplicated(keep="last")]
    k = kapanis.dropna()
    k = k[~k.index.duplicated(keep="last")]
    ee = e.reindex(k.index).ffill().dropna()
    k = k.reindex(ee.index)
    r = k.pct_change().tail(63)
    return {
        "gg6": _goreceli(k, ee, 126), "gg12": _goreceli(k, ee, 252), "gg24": _goreceli(k, ee, 504),
        "gg36": _goreceli(k, ee, 756), "gg_once": _goreceli(k, ee, 504, bitis=504),
        "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252)) if len(k) > 60 else None,
        "sinir_gun63": int((r.abs() >= SINIR_HAREKET).sum()) if len(r) >= 40 else None,
        "ort200_ustu": bool(k.iloc[-1] > k.tail(200).mean()) if len(k) >= 200 else None,
    }


def _v(o: dict, k: str):
    v = o.get(k)
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


def etiketle(o: dict, sira: float | None) -> list[str]:
    """o: fiyat_olcumleri (+ isteğe bağlı marj_zirve, pddd_kendi). sira: piyasa değeri sırası (1 = en büyük)."""
    if sira is None or (isinstance(sira, float) and np.isnan(sira)):
        return []
    sonuc = []
    gg12, gg24, gg36, once = _v(o, "gg12"), _v(o, "gg24"), _v(o, "gg36"), _v(o, "gg_once")
    if sira <= BUYUK_SIRA:
        dinlenmis = once is not None and gg24 is not None and once >= DINLENMIS_ONCE and gg24 <= DINLENMIS_GG24
        if dinlenmis:
            sonuc.append("Dinlenmiş büyük")
        elif gg36 is not None and gg12 is not None and gg36 >= KAYMAK_GG36 and gg12 >= 0:
            sonuc.append("Kaymağı yenmiş")
    elif sira > KUCUK_SIRA:
        oyn, gg6, sinir = _v(o, "oynaklik"), _v(o, "gg6"), _v(o, "sinir_gun63")
        if ((oyn is not None and oyn >= SPEK_OYNAKLIK) or (gg6 is not None and gg6 >= SPEK_GG6)
                or (sinir is not None and sinir >= SPEK_SINIR)):
            sonuc.append("Spekülatif / sert hareketli")
    return sonuc


def etiketle_temel(deger_tuzagi: bool | None, surpriz: bool | None) -> list[str]:
    return (["Değer tuzağı"] if deger_tuzagi is True else []) + (["Bilanço sürprizi"] if surpriz is True else [])


def fiyat_durumu(o: dict) -> str | None:
    """'güçlü': 6 ayda endeksin önünde VE 200 günlük ortalamanın üstünde; 'zayıf': ikisinin de tersi;
    'karışık': biri öyle biri böyle. Veri yoksa None."""
    gg6, ort = _v(o, "gg6"), o.get("ort200_ustu")
    if gg6 is None or ort is None:
        return None
    if gg6 > 0 and ort:
        return "güçlü"
    if gg6 < 0 and not ort:
        return "zayıf"
    return "karışık"


def ana_etiket(o: dict, yan: list[str] | None = None) -> str:
    """Her hisseye tek bir ana ad (12.12.2026, kullanıcı isteği). Sıra önemlidir, ikisi birden verilmez:
    1. Spekülatif / sert hareketli (yan etiketlerde varsa), 2. Düşen bıçak, 3. Potansiyelli, 4. Sabır isteyen,
    5. Fiyat kârın önünde (kâr düşüyor, fiyat zayıf değil), 6. Veri eksik (fiyat ya da reel kâr yok; kâr değişimi
    tam sıfırsa da)."""
    if yan and "Spekülatif / sert hareketli" in yan:
        return "Spekülatif / sert hareketli"
    fd, kar = fiyat_durumu(o), _v(o, "reel_kar")
    if fd is None or kar is None or kar == 0:
        return "Veri eksik"
    if kar < 0:
        return "Düşen bıçak" if fd == "zayıf" else "Fiyat kârın önünde"
    return "Potansiyelli" if fd == "güçlü" else "Sabır isteyen"


def tum_etiketler(o: dict, sira, deger_tuzagi: bool | None, surpriz: bool | None) -> list[str]:
    """Önce ana ad, sonra (onunla çakışmayan) bilgi etiketleri."""
    yan = etiketle(o, sira) + etiketle_temel(deger_tuzagi, surpriz)
    ana = ana_etiket(o, yan)
    if ana == "Düşen bıçak" and "Değer tuzağı" in yan:
        # Kartta iki uyarı yan yana durmasın: değer tuzağı bilgisi düşen bıçağın açıklamasına eklenir
        o["deger_tuzagi_da"] = True
        yan = [t for t in yan if t != "Değer tuzağı"]
    return [ana] + [t for t in yan if t != ana]


def aciklama(etiket: str, o: dict) -> str:
    """Etiketin neden verildiğini rakamla anlatan tek cümle."""
    y = lambda v: f"%{v*100:+.0f}" if v is not None else "–"
    if etiket == "Kaymağı yenmiş":
        ek = []
        if o.get("marj_zirve") is True:
            ek.append("kâr marjı kendi geçmişine göre zirvede")
        if _v(o, "pddd_kendi") is not None and o["pddd_kendi"] >= 1.5:
            ek.append(f"PD/DD kendi 3 yıllık ortancasının {o['pddd_kendi']:.1f} katı")
        return (f"Son 3 yılda endekse göre {y(_v(o, 'gg36'))}, son 12 ayda {y(_v(o, 'gg12'))}"
                + (f"; {', '.join(ek)}" if ek else "") + ".")
    if etiket == "Dinlenmiş büyük":
        return f"4-2 yıl önce endekse göre {y(_v(o, 'gg_once'))}, son 2 yılda {y(_v(o, 'gg24'))}."
    if etiket == "Spekülatif / sert hareketli":
        p = []
        if _v(o, "oynaklik") is not None and o["oynaklik"] >= SPEK_OYNAKLIK:
            p.append(f"yıllık oynaklık %{o['oynaklik']*100:.0f}")
        if _v(o, "gg6") is not None and o["gg6"] >= SPEK_GG6:
            p.append(f"6 ayda endekse göre {y(o['gg6'])}")
        if _v(o, "sinir_gun63") is not None and o["sinir_gun63"] >= SPEK_SINIR:
            p.append(f"son 3 ayda {o['sinir_gun63']} gün %9.5+ hareket")
        return ", ".join(p).capitalize() + "."
    if etiket == "Bilanço sürprizi":
        return o.get("surpriz_aciklama", "")
    if etiket in ("Potansiyelli", "Sabır isteyen", "Fiyat kârın önünde", "Veri eksik"):
        kar, gg6, ort = _v(o, "reel_kar"), _v(o, "gg6"), o.get("ort200_ustu")
        p = []
        if kar is not None:
            p.append(f"son 12 ay reel net kâr {y(kar)}")
        if gg6 is not None:
            p.append(f"6 ayda endekse göre {y(gg6)}")
        if ort is not None:
            p.append("fiyat 200 günlük ortalamanın " + ("üstünde" if ort else "altında"))
        if kar is None:
            p.append("reel kâr değişimi hesaplanamadı")
        return (", ".join(p) + ".").capitalize() if p else ""
    if etiket == "Düşen bıçak":
        return (f"Son 6 ayda endekse göre {y(_v(o, 'gg6'))}, fiyat 200 günlük ortalamanın altında; son 12 ay net kâr "
                f"enflasyondan arındırılınca bir yıl öncesine göre {y(_v(o, 'reel_kar'))}."
                + (" Skor kartına göre ayrıca kârlılık ya da kalite zayıf (değer tuzağı)." if o.get("deger_tuzagi_da") else ""))
    if etiket == "Değer tuzağı":
        return "Değerleme ucuz, kârlılık ya da kalite zayıf (skor kartındaki değer tuzağı kuralı)."
    return ""


def piyasa_degeri_sirasi(evren_df: pd.DataFrame | None) -> dict[str, int]:
    """evren.evren_verisi() çıktısından hisse -> piyasa değeri sırası (1 = en büyük)."""
    if evren_df is None or "piyasa_degeri_mn_tl" not in evren_df:
        return {}
    s = pd.to_numeric(evren_df["piyasa_degeri_mn_tl"], errors="coerce").dropna()
    return {k: int(v) for k, v in s.rank(ascending=False, method="first").items()}


def hisse_olcumleri(kod: str, endeks: pd.Series | None = None, surpriz: bool = True) -> dict | None:
    """Tek hissenin etiket ölçüleri (fiyat + reel kâr + bilanço sürprizi 'surpriz'). Veri alınamazsa None."""
    from src import veri

    try:
        g = veri.fiyat_gecmisi(kod, "5y")
        e = endeks if endeks is not None else veri.endeks_gecmisi("XU100", "5y")["Close"]
    except Exception:
        return None
    o = fiyat_olcumleri(g["Close"], e)
    o["surpriz"], o["surpriz_aciklama"], o["reel_kar"] = temel_canli(kod, surpriz)
    return o


def hisse_etiketleri(kod: str, sira: int | None, endeks: pd.Series | None = None,
                     deger_tuzagi: bool | None = None, surpriz: bool = True) -> list[dict]:
    """Tek hisse için (arayüz): [{'etiket', 'aciklama', 'ne_demek'}]. Veri alınamazsa boş liste.
    deger_tuzagi: skor kartındaki (temel_skor.degerlendir) 'deger_tuzagi' değeri."""
    o = hisse_olcumleri(kod, endeks, surpriz)
    if o is None:
        return []
    return [{"etiket": t, "aciklama": aciklama(t, o), "ne_demek": ETIKETLER[t]}
            for t in tum_etiketler(o, sira, deger_tuzagi, o["surpriz"])]


def son_biten_ceyrek(bugun) -> tuple[int, int]:
    """Bugünden önce biten en yeni çeyrek."""
    c = (bugun.month - 1) // 3   # bu çeyrek henüz bitmedi
    return (bugun.year - 1, 4) if c == 0 else (bugun.year, c)


def canli_ceyrek(v: dict, bugun, geri: int = 2) -> tuple[int, int]:
    """Canlı etiketler için açıklanmış en yeni çeyrek: net kârı kaynakta olan en yeni çeyrek (son biten çeyrekten
    en çok `geri` çeyrek geriye). Geçmiş testlerin 75/100 günlük yayın gecikmesi canlıda kullanılmaz: o kural
    geçmişte sızıntıyı önler, bugün ise yayımlanmış bilançoyu bir çeyrek geç gösterir (13.12.2026, ALBRK: 3. çeyrek
    Kasım'da açıklanmışken etiketler 2. çeyrekten hesaplanıyordu). Hiçbiri yoksa testlerin kuralına düşer."""
    from src import temel_test as tt

    net = v.get("net") or {}
    q = son_biten_ceyrek(bugun)
    for _ in range(geri + 1):
        if net.get(tt.anahtar(*q)) is not None:
            return q
        q = tt.onceki(*q, 1)
    return tt.aciklanmis_son_ceyrek(bugun)


def temel_canli(kod: str, surpriz: bool = True) -> tuple[bool | None, str, float | None]:
    """Bugün için (bilanço sürprizi, açıklaması, reel kâr değişimi); İş Yatırım mali tabloları, temel_test arşivi."""
    from datetime import date

    from src import temel_test as tt

    bugun = date.today()
    aday = son_biten_ceyrek(bugun)
    ceyrekler = [tt.onceki(*aday, k) for k in range(9, -1, -1)]
    try:
        v = tt.mali_veri(kod, ceyrekler)
    except Exception:
        from src import kap_denetimi
        return None, "", kap_denetimi.kar_degisimi(kod)[1]
    y, c = canli_ceyrek(v, bugun)
    SON_CEYREK[kod] = (y, c)
    sp, ac = bilanco_surprizi(v, y, c, kod) if surpriz else (None, "")
    try:
        kar = reel_kar_degisim(v, y, c, kod)
    except Exception:
        kar = None
    from src import kap_denetimi
    kaptan, k = kap_denetimi.kar_degisimi(kod)   # kaynağın tablosu KAP ile tutmuyor ya da boş: kâr değişimi KAP'tan
    return sp, ac, k if kaptan else kar


def surpriz_canli(kod: str) -> tuple[bool | None, str]:
    """Bugün için bilanço sürprizi (İş Yatırım mali tabloları; temel_test arşivini kullanır)."""
    sp, ac, _ = temel_canli(kod)
    return sp, ac


def ekle(df: pd.DataFrame, sira: dict[str, int], surpriz: bool = True) -> pd.DataFrame:
    """Tarama tablosuna 'etiket' ve 'etiket_aciklama' sütunları ekler (bilgi; skora girmez).
    Değer tuzağı tablodaki 'deger_tuzagi' sütunundan (skor kartı) alınır."""
    from src import veri

    df = df.copy()
    df["etiket"], df["etiket_aciklama"] = "", ""
    try:
        e = veri.endeks_gecmisi("XU100", "5y")["Close"]
    except Exception:
        return df
    for i, kod in df["kod"].items():
        try:
            o = fiyat_olcumleri(veri.fiyat_gecmisi(kod, "5y")["Close"], e)
        except Exception:
            continue
        dt = bool(df.at[i, "deger_tuzagi"]) if "deger_tuzagi" in df and pd.notna(df.at[i, "deger_tuzagi"]) else None
        sp, o["surpriz_aciklama"], o["reel_kar"] = temel_canli(kod, surpriz)
        et = tum_etiketler(o, sira.get(kod), dt, sp)
        df.at[i, "etiket"] = ", ".join(et)
        df.at[i, "etiket_aciklama"] = " ".join(aciklama(t, o) for t in et)
    return df
