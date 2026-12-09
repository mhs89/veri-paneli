"""Veri güvenilirliği kuralları ve veto bantları (skorlamadan önce uygulanır).

Bazı oranlar Türkiye'de sık görülen muhasebe durumlarında yanıltıcıdır; bu durumda o oran puanlanmaz
(eksik veri gibi nötr kalır) ya da toplam skor tavanla sınırlanır ("en fazla izle").
Fikir: zikreddindurmuss/bist-hisse-puanlama (MIT) "veri güvenilirlik kuralları" ve veto bantları; kurallar
bizim veriye göre yeniden yazıldı.

V1. Kârın çoğu esas faaliyet dışı: esas faaliyet kârı / vergi öncesi kâr < 0,5 (TMS 29 parasal kazancı,
    finansal gelir, iştirak/satış kârı gibi tek seferlik kalemler). F/K ve ROE puanlanmaz.
    Örnek: KTLEV 2026 ilk yarı, kârın çoğu tek seferlik "sermaye piyasası işlemleri kârı" (F/K ~3 yanıltıcı).
V2. Negatif özkaynak (PD/DD ≤ 0): PD/DD puanlanmaz; skor tavanı (en fazla 3).
V3. Negatif FAVÖK (FD/FAVÖK ≤ 0): FD/FAVÖK ve net borç/FAVÖK puanlanmaz; skor tavanı.
    Not: sektör içi sıralamada negatif PD/DD ve FD/FAVÖK eskiden "en ucuz" sayılıp 5 puan alabiliyordu.
Finans şirketlerinde (banka, sigorta, holding vb.) V1 uygulanmaz: kârın faaliyet dışı kısmı işin kendisidir.

V1 kapsamı geniş (09.12.2026 arşivinde 288 şirketin 55'i: perakendeciler BIMAS, MGROS, SOKM parasal kazanç;
GYO'lar değer artışı). Geri testle ölçülmeden skoru değiştirmesin diye config/kurallar.yaml
`veri_guvenilirligi.esas_faaliyet_v1`: "uyari" (yalnızca not, varsayılan) veya "uygula" (F/K, ROE puanlanmaz).
V2 ve V3 her zaman uygulanır (negatif değerin "en ucuz" sayılması hata düzeltmesidir).
"""
from __future__ import annotations

ESAS_FAALIYET_ESIGI = 0.5


def v1_modu(kurallar: dict | None = None) -> str:
    if kurallar is None:
        from src.temel_skor import kurallari_oku
        kurallar = kurallari_oku()
    return str((kurallar.get("veri_guvenilirligi") or {}).get("esas_faaliyet_v1", "uyari"))


def uygula(m: dict, finans: bool = False, v1: str = "uygula") -> tuple[dict, list[str], bool]:
    """m'nin kopyasını döndürür: (düzeltilmiş metrikler, notlar, veto_tavan). v1: "uygula" veya "uyari"."""
    m = dict(m)
    notlar: list[str] = []
    veto = False
    pay = m.get("esas_faaliyet_payi")
    if not finans and pay is not None and pay < ESAS_FAALIYET_ESIGI:
        if v1 == "uygula":
            m["fk"], m["roe"] = None, None
        notlar.append(f"Kârın yalnızca %{max(pay, 0)*100:.0f}'i esas faaliyetten (parasal kazanç, finansal gelir "
                      "veya tek seferlik kalem ağırlıklı): F/K ve ROE "
                      + ("puanlanmadı" if v1 == "uygula" else "yanıltıcı olabilir"))
    pddd = m.get("pddd")
    if pddd is not None and pddd <= 0:
        m["pddd"] = None
        veto = True
        notlar.append("Negatif özkaynak: PD/DD puanlanmadı, skor en fazla 3")
    fdf = m.get("fd_favok")
    if fdf is not None and fdf <= 0:
        m["fd_favok"], m["net_borc_favok"] = None, None
        veto = True
        notlar.append("Negatif FAVÖK: FD/FAVÖK ve net borç/FAVÖK puanlanmadı, skor en fazla 3")
    return m, notlar, veto
