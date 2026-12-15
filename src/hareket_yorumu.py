"""Hisse raporu bilgi satırı: son 1 ayda fiyat adil değer aralığına mı gidiyor, yoksa spekülatif mi koşuyor?

Mustafa 14.12.2026: "o anki fiyattan spek hareket mi yoksa ederine mi gidiyor anlasak raporda". Yalnız bilgi;
puanı, takip listesini ve sepeti etkilemez, satış ya da alış zamanı söylemez.

Eşikler 14.12.2026'da sonuçlara bakmadan sabitlendi (config/on_kayit.yaml, hareket_yorumu); sonradan değişmez.
  - Pencere: son 21 işlem günü (yaklaşık 1 ay). Adil aralık bugünkü aralıktır (bir ayda az değiştiği varsayılır).
  - Uzaklık: fiyat aralığın içindeyse 0; altındaysa (alt − fiyat) / alt; üstündeyse (fiyat − üst) / üst.
  - "Aralığa yaklaşıyor" (15.12.2026'ya kadar adı "Ederine gidiyor"): 1 ay önce aralığın dışındaydı, uzaklık en az 5 puan azaldı ve fiyat aralığın öbür
    tarafına geçmedi.
  - "Spekülatif olabilir": 1 ay önce zaten aralığın üstündeydi, 1 ayda en az %20 yükseldi, aralıktan daha da
    uzaklaştı, RSI(14) >= 70 VE son 21 günün ortalama hacmi önceki dönemin en az 1,5 katı, ve bu sürede önemli
    bir KAP bildirimi yok (finansal rapor, sermaye artırımı, kâr payı, geri alım, birleşme/devralma, yeni iş,
    özel durum, ortak işlemi).
  - Diğer her durum "Belirsiz" (nedeniyle).
Değişiklik (ön kayıt hareket_yorumu_duzeltme, 14.12.2026): "Spekülatif olabilir" için 1 ay önce aralığın üstünde
olmak artık şart değil; şimdi üstünde, >= %20 yükselmiş ve ya 1 ay önce üstünde değildi ya da daha da uzaklaştı.
Belirsiz satırı eksik şartları adıyla yazar.
"""
from __future__ import annotations

import pandas as pd

GUN = 21
YAKLASMA = 0.05
SPEK_GETIRI = 0.20
RSI_ESIK = 70.0
HACIM_ESIK = 1.5
KAP_ONEM_MIN = 60
# Etiket adı (15.12.2026, Mustafa): eski "Ederine gidiyor" "düşecek" diye okunuyordu; ölçüt aynı, yalnız ad değişti.
YAKLASIYOR = "Aralığa yaklaşıyor"
KAP_HARIC = ("Borsa tedbiri",)   # tedbir hareketin nedeni değil sonucudur
NOT = ("Yalnız bilgi: bu satır satış ya da alış zamanı söylemez. Spekülatif yükselişler bazen uzun sürer; "
       "aralığa yaklaşan fiyat da aralığı aşabilir. Yatırım tavsiyesi değildir.")


def uzaklik(fiyat: float, alt: float, ust: float) -> float:
    if fiyat < alt:
        return (alt - fiyat) / alt
    if fiyat > ust:
        return (fiyat - ust) / ust
    return 0.0


def _taraf(fiyat: float, alt: float, ust: float) -> int:
    return -1 if fiyat < alt else (1 if fiyat > ust else 0)


def onemli_kap(olaylar: list[dict] | None) -> list[dict]:
    """hareket_analizi.olay_siniflandir ile sınıflanmış KAP olaylarından önemli olanlar."""
    return [o for o in (olaylar or []) if o.get("tur") == "kap" and not o.get("sonuc")
            and (o.get("onem") or 0) >= KAP_ONEM_MIN and o.get("etiket") not in KAP_HARIC]


def _yuzde(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "") + f"%{abs(v) * 100:.0f}"


def yorumla(kapanis: pd.Series | None, alt: float | None, ust: float | None, rsi: float | None = None,
            hacim_orani: float | None = None, kap: list[dict] | None = None) -> dict:
    """Dönüş: {'etiket': 'Aralığa yaklaşıyor' | 'Spekülatif olabilir' | 'Belirsiz', 'metin', 'getiri'}."""
    k = kapanis.dropna() if kapanis is not None else pd.Series(dtype=float)
    if len(k) <= GUN:
        return {"etiket": "Belirsiz", "metin": "Son 1 ayın fiyat verisi yok.", "getiri": None}
    p0, p1 = float(k.iloc[-1 - GUN]), float(k.iloc[-1])
    getiri = p1 / p0 - 1
    bas = f"Son 1 ayda {_yuzde(getiri)}"
    if not alt or not ust or alt <= 0:
        return {"etiket": "Belirsiz", "metin": f"{bas}; adil aralık hesaplanamadığı için yorum yapılamıyor.",
                "getiri": getiri}
    u0, u1 = uzaklik(p0, alt, ust), uzaklik(p1, alt, ust)
    t0, t1 = _taraf(p0, alt, ust), _taraf(p1, alt, ust)
    yer = {-1: "aralığın altında", 0: "aralığın içinde", 1: "aralığın üstünde"}
    durum = f"{bas}; fiyat 1 ay önce {yer[t0]}, şimdi {yer[t1]}"
    if t0 != 0 and u1 <= u0 - YAKLASMA and t1 != -t0:
        yon = "yukarıdan inerek" if t0 == 1 else "aşağıdan çıkarak"
        return {"etiket": YAKLASIYOR, "getiri": getiri,
                "metin": f"{durum}: son 1 ayda {yon} adil aralığa yaklaştı. Bu geçmiş hareketi anlatır, "
                         "yönün süreceğini söylemez."}
    if t1 == 1 and getiri >= SPEK_GETIRI and (t0 != 1 or u1 > u0):
        eksik = []
        if rsi is None or rsi < RSI_ESIK:
            eksik.append(f"RSI {rsi:.0f}" if rsi is not None else "RSI bilinmiyor")
        if hacim_orani is None or hacim_orani < HACIM_ESIK:
            eksik.append(f"hacim olağanın {hacim_orani:.1f} katı" if hacim_orani is not None else "hacim bilinmiyor")
        haber = onemli_kap(kap)
        if haber:
            return {"etiket": "Belirsiz", "getiri": getiri,
                    "metin": f"{durum} ve uzaklaşıyor, ama arkasında KAP bildirimi var ({haber[0].get('etiket')}); "
                             "yükseliş habere dayanıyor olabilir."}
        if not eksik:
            return {"etiket": "Spekülatif olabilir", "getiri": getiri,
                    "metin": f"{durum} ve hızla uzaklaşıyor; RSI {rsi:.0f}, hacim olağanın {hacim_orani:.1f} katı, "
                             "arkasında önemli bir KAP bildirimi yok."}
        return {"etiket": "Belirsiz", "getiri": getiri,
                "metin": f"{durum} ve uzaklaşıyor, ama aşırılık işaretleri tam değil ({', '.join(eksik)}; "
                         f"şart RSI >= {RSI_ESIK:.0f} ve hacim >= {HACIM_ESIK:.1f} kat)."}
    neden = ""
    if t1 == 1 and getiri < SPEK_GETIRI:
        neden = f" (spekülatif sayılmak için 1 ayda en az %{SPEK_GETIRI * 100:.0f} yükseliş gerekir)"
    elif t1 == 1 and t0 == 1 and u1 <= u0:
        neden = " ve aralıktan uzaklaşmıyor"
    return {"etiket": "Belirsiz", "metin": f"{durum}{neden}.", "getiri": getiri}
