"""Akıl sağlığı denetimi: raporlardaki mantık hatalarını kullanıcıdan önce yakalar.

Kullanıcı şikâyeti (09.12.2026): hataları hep kendisi tek tek buluyordu (TAVHL/SISE holding sayılıyor,
"Neden düştü" emsalleri şirketten çok küçük, yabancı akışı biriminde hata, ROE %0,8 yerine %80, aracı
kuruma sanayi bilanço ölçütü...). Bu modül aynı TÜR hataları kural olarak arar; tek tek hisseye bakmaz.

Taranan hisseler: BIST 100 + izlenenler (takip listesi, favoriler, portföy; hazir_veri.hisse_listesi).
Kontroller (her biri bir "tür"):
  sektor     sektör ya da iş modeli uyumsuzluğu (skor ile bilgi ekranları farklı sektör kullanıyor,
             "holding" sayılan işletme şirketi, sektörü bulunamadığı için "diğer" grubunda puanlanan hisse)
  finansal   finansal şirkette uygunsuz ölçüt (FD/FAVÖK, net borç, cari oran)
  asiri      aşırı ya da imkânsız değer (ROE %200 üstü, negatif PD/DD, %100 üstü marj, payı aşan yabancı değişimi...)
  birim      birim hatası (rapordaki değer kaynaktakinin 100 katı / 100'de biri)
  emsal      emsal büyüklük uyumsuzluğu (sektör ortalaması şirketten 10 kat küçük şirketlerden)
  veri_yok   "veri yok" yüzünden nötr (3) puan alan kriter; karar bu yüzden değişiyorsa ciddiyet yüksek
  ayrisma    modeller arası büyük ayrışma (adil değer modelleri, skor ile adil aralık, skor ile kurumlar)
  kaynak     kaynaklar arası oran farkı: bizim mali tablodan hesapladığımız F/K, PD/DD, FD/FAVÖK, ROE ile İş Yatırım
             ve Yahoo arasında eşik üstü fark; kârın çoğu tek seferlik; oran hesaplanamadı (src/oranlar.py)

Çıktı: raporlar/denetim_YYYY-MM-DD.md. Bilgi amaçlıdır; puan ve kararı DEĞİŞTİRMEZ.

Kullanım:
    python -m src.akil_sagligi                       # canlı veri (Actions): hazır paket + eksik BIST 100 raporları
    python -m src.akil_sagligi --paket hazir.pkl.gz  # yalnızca hazır veri paketiyle (ağ gerekmez)
"""
from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

from src import sektor_eslesme

KOK = Path(__file__).resolve().parents[1]
TR = ZoneInfo("Europe/Istanbul")

# Finansal şirketler: FAVÖK, net borç ve cari oran bu şirketlerde anlamlı değil (müşteri varlıkları,
# kaldıraç işin kendisi). Holding ve GYO ayrıca: konsolide FAVÖK / değerleme kazancı.
FINANSAL = ("Banka", "Sigorta", "Aracı kurum", "Finansal kiralama/faktoring", "Yatırım ortaklığı")
FAVOK_ANLAMSIZ = FINANSAL + ("Holding", "GYO")
# Şirket adından kesin çıkan iş modelleri (ad kuralının geri kalanı "ticaret", "enerji" gibi genel sözcüklere
# dayanır, 10.12.2026 taramasında 256 likit hissede 33 yanlış alarm verdi; o yüzden yalnız bunlar denetlenir)
AD_KESIN = ("Banka", "Sigorta", "GYO", "Yatırım ortaklığı", "Finansal kiralama/faktoring", "Aracı kurum")
CIDDIYET_SIRA = {"yüksek": 0, "orta": 1, "düşük": 2}
TUR_ADI = {
    "sektor": "Sektör / iş modeli uyumsuzluğu",
    "finansal": "Finansal şirkette uygunsuz ölçüt",
    "asiri": "Aşırı ya da imkânsız değer",
    "birim": "Birim hatası",
    "emsal": "Emsal büyüklük uyumsuzluğu",
    "veri_yok": "Veri yok yüzünden nötr puan",
    "ayrisma": "Modeller arası büyük ayrışma",
    "kaynak": "Kaynaklar arası oran farkı",
}
GRUP_ADI = {
    "degerleme": "Değerleme", "kalite": "Kalite", "bilanco": "Bilanço", "trend_goreceli_guc": "Trend",
    "asagi_yon_riski": "Risk", "fon_yabanci_akisi": "Fon/yabancı akışı",
    "kurum_hedef_revizyon": "Kurum hedef revizyonu", "makro_sektor": "Sektör trendi",
}
SISTEMIK_ORAN = 0.5   # bir kural taranan hisselerin yarısından fazlasında tetikleniyorsa kök neden ortaktır
GENISLIK_MAX = 0.6   # adil aralık (üst − alt) / fiyat bundan genişse kullanılamaz (src/adil_aralik.py ile aynı)
EMSAL_KAT = 10.0      # şirket, sektör ortalamasını oluşturan emsallerin ortancasından 10 kat büyük/küçükse


@dataclass
class Bulgu:
    kod: str
    tur: str
    ciddiyet: str      # yüksek | orta | düşük
    kural: str         # kısa kural adı (sistemik gruplama için)
    aciklama: str
    nerede: str = ""   # hangi ekran / hesap etkileniyor


@dataclass
class Girdi:
    evren: pd.DataFrame                       # evren.evren_verisi(): tüm BIST oranları, sektor, bist100
    raporlar: dict = field(default_factory=dict)   # kod -> sirket_raporu.Rapor
    sirketler: dict = field(default_factory=dict)  # kod -> şirket adı
    kodlar: list = field(default_factory=list)     # denetlenecek hisseler (BIST 100 + izlenenler)


# ---------------------------------------------------------------- yardımcılar

def _s(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _yuzde(v: float) -> str:
    return ("-" if v < 0 else "") + f"%{abs(v) * 100:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _tr(v: float, basamak: int = 0) -> str:
    """Türkçe sayı: 3.073 / 3,47."""
    return f"{v:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _kucuk(metin: str) -> str:
    return str(metin or "").replace("İ", "i").replace("I", "ı").lower()


def _yaml(yol: Path) -> dict:
    try:
        return yaml.safe_load(yol.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def bilinen_sektorler() -> set[str]:
    from src.evren import SEKTOR_ENDEKSLERI
    return set(SEKTOR_ENDEKSLERI.values()) | {"Sağlık"}


def _satir(ev: pd.DataFrame, kod: str) -> dict:
    return ev.loc[kod].to_dict() if ev is not None and kod in ev.index else {}


# ---------------------------------------------------------------- kontroller (saf fonksiyonlar, testli)

def sektor_kontrolu(kod: str, ev_satir: dict, ad: str | None, elle: dict[str, str], rapor=None) -> list[Bulgu]:
    b: list[Bulgu] = []
    skor_sektor = ev_satir.get("sektor")
    skor_sektor = skor_sektor if isinstance(skor_sektor, str) and skor_sektor else None
    if kod in elle and skor_sektor and elle[kod] != skor_sektor:
        b.append(Bulgu(kod, "sektor", "yüksek", "skor_ile_bilgi_ekrani_farkli",
                       f"Skor hesabı hisseyi **{skor_sektor}** sektöründe puanlıyor, bilgi ekranları ise "
                       f"**{elle[kod]}** (elle eşleme). Değerleme ve sektör trendi puanı yanlış emsallerle hesaplanıyor.",
                       "Skor (sektör içi sıralama, sektör trendi)"))
    if skor_sektor == "Holding" and kod not in elle and ad and not any(
            s in _kucuk(ad) for s in ("holding", "yatırım", "yatirim", "girişim", "grup")):
        b.append(Bulgu(kod, "sektor", "orta", "holding_adi_yok",
                       f"Holding sayılıyor ama şirket adı ({ad}) holding değil; BIST yalnızca XHOLD endeksine "
                       "koyduğu için olabilir. İş modelini kontrol edip config/sektor_eslesme.yaml'a ekleyin.",
                       "Skor ve bilgi ekranları"))
    tahmin = sektor_eslesme.addan_sektor(ad) if ad else None
    if (kod not in elle and skor_sektor and tahmin in AD_KESIN and tahmin != skor_sektor
):
        b.append(Bulgu(kod, "sektor", "orta", "ad_sektor_uyusmuyor",
                       f"Şirket adı ({ad}) **{tahmin}** iş modelini gösteriyor, skor ise **{skor_sektor}** "
                       "sektöründe puanlıyor. Finans şirketleri ayrı ölçütlerle değerlenir; yanlış grupta oranlar "
                       "ve emsaller anlamsızlaşır. İş modelini kontrol edip config/sektor_eslesme.yaml'a ekleyin.",
                       "Skor (sektör içi sıralama), emsaller, adil aralık"))
    if not skor_sektor:
        b.append(Bulgu(kod, "sektor", "orta", "skor_sektoru_yok",
                       "Hisse hiçbir BIST sektör endeksinde yok; skor hesabında sektör içi sıralama \"diğer\" "
                       "grubundaki ilgisiz şirketlerle yapılıyor"
                       + (f" (bilgi ekranları: {elle[kod]})." if kod in elle else "."),
                       "Skor (sektör içi sıralama)"))
    if rapor is not None:
        rs = getattr(rapor, "sektor", None)
        ham = (getattr(rapor, "skor", None) or {}).get("sektor")
        bilinen = bilinen_sektorler()
        if isinstance(ham, str) and ham and ham not in bilinen:
            b.append(Bulgu(kod, "sektor", "düşük", "ham_sektor_adi",
                           f"Skor tablosunda sektör olarak kaynağın ham adı yazıyor (\"{ham}\"); rapor \"{rs}\" diyor.",
                           "Tarama raporu sektör sütunu"))
    return b


def finansal_kontrolu(kod: str, sektor: str | None, rapor=None) -> list[Bulgu]:
    b: list[Bulgu] = []
    if sektor not in FAVOK_ANLAMSIZ or rapor is None:
        return b
    banka = getattr(rapor, "banka", False)
    for m in getattr(rapor, "oran_maddeleri", []) or []:
        if m.baslik == "FD/FAVÖK" and m.durum != "bilinmiyor":
            b.append(Bulgu(kod, "finansal", "yüksek", "fdfavok_finansal",
                           f"{sektor} şirketinde FD/FAVÖK yorumlanıyor (\"{m.metin}\"). Bu şirketlerde FAVÖK "
                           "anlamlı değil; değerleme F/K ve PD/DD ile yapılmalı.", "Şirket raporu: oranlar"))
    if sektor in FINANSAL and not banka:
        for m in getattr(rapor, "bilanco_maddeleri", []) or []:
            if m.baslik in ("Borç durumu", "Kısa vadeli ödeme gücü") and m.durum != "bilinmiyor":
                b.append(Bulgu(kod, "finansal", "yüksek", "sanayi_bilanco_olcutu",
                               f"{sektor} şirketinde \"{m.baslik}\" sanayi şirketi gibi yorumlanıyor (\"{m.metin}\"). "
                               "Müşteri varlıkları ve kaldıraç işin kendisi; bu ölçüt yanıltır.",
                               "Şirket raporu: bilanço"))
        p = (getattr(rapor, "skor", None) or {}).get("p_bilanco")
        if p is not None and not (isinstance(p, float) and math.isnan(p)):
            b.append(Bulgu(kod, "finansal", "yüksek", "bilanco_puani_finansal",
                           f"Bilanço puanı {_tr(p, 1)}/5, net borç/FAVÖK ve cari orandan hesaplanıyor; {sektor} için "
                           "uygun ölçüt değil.", "Skor: bilanço grubu"))
    return b


def asiri_deger_kontrolu(kod: str, ev_satir: dict) -> list[Bulgu]:
    """evren değerleri İş Yatırım birimleriyle: roe/marj/temettü/yabancı payı ORAN (0,25 = %25)."""
    b: list[Bulgu] = []
    roe = _s(ev_satir.get("roe"))
    if roe is not None and abs(roe) > 2:
        b.append(Bulgu(kod, "asiri", "yüksek", "roe_imkansiz",
                       f"ROE {_yuzde(roe)}: özkaynak çok küçük ya da negatif olabilir veya birim hatası var. "
                       "Kalite puanı bu değere dayanıyorsa yanıltıcı.", "Skor: kalite, adil aralık (PD/DD–ROE)"))
    pddd = _s(ev_satir.get("pddd"))
    if pddd is not None and (pddd <= 0 or pddd > 50):
        b.append(Bulgu(kod, "asiri", "orta", "pddd_aykiri",
                       f"PD/DD {_tr(pddd, 2)}: {'negatif özkaynak' if pddd <= 0 else 'olağan dışı yüksek'}; "
                       "değerleme puanı ve PD/DD modeli bu hissede güvenilmez.", "Skor: değerleme"))
    fk = _s(ev_satir.get("fk"))
    if fk is not None and fk > 300:
        b.append(Bulgu(kod, "asiri", "düşük", "fk_asiri", f"F/K {_tr(fk)}: kâr sıfıra yakın, F/K anlamsız.",
                       "Skor: değerleme"))
    for alan, ad in (("net_marj", "Net marj"), ("favok_marji", "FAVÖK marjı")):
        v = _s(ev_satir.get(alan))
        if v is not None and abs(v) > 1:
            b.append(Bulgu(kod, "asiri", "orta", f"{alan}_imkansiz",
                           f"{ad} {_yuzde(v)}: satıştan büyük kâr (tek seferlik gelir ya da birim hatası).",
                           "Skor: kalite, adil aralık"))
    tv = _s(ev_satir.get("temettu_verimi"))
    if tv is not None and tv > 0.3:
        b.append(Bulgu(kod, "asiri", "orta", "temettu_asiri", f"Temettü verimi {_yuzde(tv)}: olağan dışı.",
                       "Skor: değerleme"))
    pot = _s(ev_satir.get("potansiyel_isy"))
    if pot is not None and pot > 3:
        b.append(Bulgu(kod, "asiri", "düşük", "hedef_potansiyel_asiri",
                       f"Kurum hedefine uzaklık {_yuzde(pot)}: hedef bayat ya da bölünme/bedelsiz düzeltilmemiş olabilir.",
                       "Hedefe uzaklık"))
    pay = _s(ev_satir.get("yabanci_payi"))
    if pay is not None and not 0 <= pay <= 1:
        b.append(Bulgu(kod, "birim", "yüksek", "yabanci_payi_aralik_disi",
                       f"Yabancı payı {pay}: 0–1 aralığının dışında (birim hatası).", "Skor: fon/yabancı akışı"))
    return b


def yabanci_birim_kontrolu(kod: str, ev_satir: dict) -> list[Bulgu]:
    """İş Yatırım'ın 1 aylık yabancı değişimi GÖRELİ yüzde değişimdir (tarama.yabanci_degisim_puan yüzde puana
    çevirir). Göreli değişim -%100'ün altında olamaz; çevrilen puan farkı da bugünkü payı ya da önceki payı
    0–%100 dışına çıkaramaz. Çıkıyorsa kaynak birimi değişmiş demektir."""
    from src.tarama import yabanci_degisim_puan

    pay = _s(ev_satir.get("yabanci_payi"))
    deg = _s(ev_satir.get("yabanci_degisim_1a_puan"))
    if pay is None or deg is None:
        return []
    puan = yabanci_degisim_puan(pay, deg)
    once = pay - puan if puan is not None else None
    if deg <= -100 or once is None or not -0.0005 <= once <= 1.0005:
        return [Bulgu(kod, "birim", "yüksek", "yabanci_degisim_birim",
                      f"Yabancı payı %{_tr(pay * 100, 1)}, 1 aylık göreli değişim %{_tr(deg, 2)}: önceki pay 0–%100 "
                      "dışına çıkıyor. Kaynağın birimi değişmiş olabilir.", "Skor: fon/yabancı akışı")]
    return []


def oran_kaynak_kontrolu(kod: str, ev_satir: dict) -> list[Bulgu]:
    """Bizim hesapladığımız oranlar (src/oranlar.py, evrene_uygula) kaynaklarla tutuyor mu, kâr temiz mi.

    evren satırında oran_kaynak sütunu yoksa hesap hiç uygulanmamıştır; bu durum raporda tek satırla yazılır
    (her hissede ayrı bulgu üretilmez)."""
    from src import oranlar

    if "oran_kaynak" not in ev_satir:
        return []
    b: list[Bulgu] = []
    if ev_satir.get("oran_kaynak") != "hesap":
        notu = ev_satir.get("oran_notu")
        b.append(Bulgu(kod, "kaynak", "orta", "oran_hesaplanamadi",
                       "Oranlar mali tablodan hesaplanamadı" + (f" ({notu})" if isinstance(notu, str) and notu else "")
                       + "; skor İş Yatırım'ın hazır oranlarını kullanıyor, çapraz kontrol yok.", "Skor: değerleme, kalite"))
        return b
    for oran, ad in oranlar.KARSILASTIRMA.items():
        esik = oranlar._esik(oran)
        bicim = (lambda v: _yuzde(v)) if oran == "roe" else (lambda v: _tr(v, 2))
        h = _s(ev_satir.get(oran))
        for kaynak, kad, ciddiyet in (("isy", "İş Yatırım", "orta"), ("yahoo", "Yahoo", "düşük")):
            f, k = _s(ev_satir.get(f"fark_{oran}_{kaynak}")), _s(ev_satir.get(f"{oran}_{kaynak}"))
            if f is not None and f > esik and h is not None and k is not None:
                b.append(Bulgu(kod, "kaynak", ciddiyet, f"oran_{kaynak}_farkli",
                               f"{ad}: bizim hesap {bicim(h)}, {kad} {bicim(k)} (fark "
                               + (f"{_tr(f * 100, 1)} puan" if oran == "roe" else _yuzde(f)) + "). Skor bizim hesabı "
                               "kullanıyor; dönem, kâr tanımı (ana ortaklık) ya da TMS 29 birimi farklı olabilir.",
                               "Skor: değerleme/kalite"))
    tek, fk, duz = _s(ev_satir.get("tek_seferlik_pay")), _s(ev_satir.get("fk")), _s(ev_satir.get("duz_fk"))
    if tek is not None and abs(tek) >= oranlar.TEK_SEFERLIK_ESIK and fk is not None:
        b.append(Bulgu(kod, "kaynak", "orta" if tek > 0 else "düşük", "tek_seferlik_kar",
                       f"Son 12 ay kârının {_yuzde(tek)}'i tek seferlik / esas faaliyet dışı kalemlerden "
                       f"(yatırım faaliyeti ya da sermaye piyasası kârı). F/K {_tr(fk, 2)}, düzeltilmiş F/K "
                       + (_tr(duz, 2) if duz is not None and duz > 0 else "anlamsız (esas kâr yok)")
                       + ". Değerleme puanı hisseyi olduğundan ucuz gösterebilir.", "Skor: değerleme (F/K)"))
    ft = ev_satir.get("finans_turu")
    sek = ev_satir.get("sektor")
    if isinstance(ft, str) and ft in oranlar.FINANS_SEKTOR and isinstance(sek, str) and sek not in FINANSAL:
        b.append(Bulgu(kod, "sektor", "orta", "finans_formati_sektor",
                       f"Mali tablosu {ft} formatında ama skor hisseyi \"{sek}\" sektöründe puanlıyor.",
                       "Skor (sektör içi sıralama, finans ölçütleri)"))
    return b


def rapor_birim_kontrolu(kod: str, ev_satir: dict, rapor) -> list[Bulgu]:
    """Şirket raporundaki ROE (yüzde) ile evrendeki ROE (oran) aynı şirket için aynı büyüklükte olmalı."""
    if rapor is None:
        return []
    r_roe = _s((getattr(rapor, "oranlar", None) or {}).get("roe"))
    e_roe = _s(ev_satir.get("roe"))
    if r_roe is None or e_roe is None or abs(e_roe) < 0.005:
        return []
    kat = abs(r_roe / (e_roe * 100))
    if kat > 5 or kat < 0.2:
        return [Bulgu(kod, "birim", "yüksek", "roe_birim",
                      f"Şirket raporunda ROE %{_tr(r_roe, 1)}, tarama verisinde {_yuzde(e_roe)}: aynı şirket için "
                      f"{kat:.0f} kat fark (birim ya da kaynak hatası).", "Şirket raporu: kârlılık")]
    return []


def emsal_kontrolu(kod: str, rapor) -> list[Bulgu]:
    """Sektör kıyasında 'sektör ortalaması' şirketten 10 kat küçük (ya da büyük) şirketlerden oluşuyorsa
    'ucuz / pahalı' yorumu yanıltır (ör. MPARK'ın sektör payı -%43,5 küçük emsaller yüzündendi)."""
    if rapor is None:
        return []
    pdg = _s((getattr(rapor, "oranlar", None) or {}).get("piyasa_degeri"))
    med = _s((getattr(rapor, "medyanlar", None) or {}).get("piyasa_degeri"))
    if not pdg or not med or pdg <= 0 or med <= 0:
        return []
    kat = pdg / med
    if kat < EMSAL_KAT and kat > 1 / EMSAL_KAT:
        return []
    yon = "küçük" if kat >= EMSAL_KAT else "büyük"
    yorumlu = [m.baslik for m in getattr(rapor, "oran_maddeleri", []) or [] if m.durum in ("iyi", "zayif")]
    return [Bulgu(kod, "emsal", "yüksek" if yorumlu else "orta", "emsal_kucuk" if yon == "küçük" else "emsal_buyuk",
                  f"Sektör ortalamasını oluşturan şirketlerin ortanca piyasa değeri {_tr(med)} mn TL, şirketinki "
                  f"{_tr(pdg)} mn TL (emsaller {max(kat, 1 / kat):.0f} kat {yon})."
                  + (f" Bu ortalamaya göre \"ucuz/pahalı\" denen oranlar: {', '.join(yorumlu)}." if yorumlu else ""),
                  "Şirket raporu: sektör kıyası; \"Neden düştü\" sektör payı")]


def veri_yok_kontrolu(kod: str, skor: dict, agirliklar: dict, esikler: dict) -> list[Bulgu]:
    """Eksik grup nötr (3) sayılır. Yalnızca var olan gruplarla skor eşiğin öbür tarafına düşüyorsa karar
    'veri yok' yüzünden değişiyor demektir."""
    if not skor or skor.get("skor") is None:
        return []
    eksik = [g for g in agirliklar if skor.get(f"p_{g}") is None
             or (isinstance(skor.get(f"p_{g}"), float) and math.isnan(skor[f"p_{g}"]))]
    if not eksik:
        return []
    var = {g: a for g, a in agirliklar.items() if g not in eksik}
    if not var:
        return []
    gercek = sum(float(skor[f"p_{g}"]) * a for g, a in var.items()) / sum(var.values())
    s = float(skor["skor"])
    uygun, sinir = esikler.get("uygun_skor", 3.5), esikler.get("sinirda_skor", 3.0)

    def sinif(x):
        return "uygun" if x >= uygun else ("sınırda" if x >= sinir else "uygun değil")

    agirlik = sum(agirliklar[g] for g in eksik) / sum(agirliklar.values())
    adlar = ", ".join(GRUP_ADI.get(g, g) for g in eksik)
    if sinif(gercek) != sinif(s):
        return [Bulgu(kod, "veri_yok", "yüksek", "karar_notr_yuzunden",
                      f"Verisi olmayan kriterler ({adlar}; ağırlığın %{agirlik * 100:.0f}'i) 3 puan sayılıyor. "
                      f"Skor {_tr(s, 2)} (\"{sinif(s)}\"); yalnızca verisi olan kriterlerle {_tr(gercek, 2)} (\"{sinif(gercek)}\"). "
                      "Karar eksik veri yüzünden değişiyor.", "Skor ve karar")]
    return [Bulgu(kod, "veri_yok", "düşük", "notr_puan",
                  f"Verisi olmayan kriterler 3 puan sayılıyor: {adlar} (ağırlığın %{agirlik * 100:.0f}'i). "
                  f"Karar değişmiyor ({_tr(s, 2)} → {_tr(gercek, 2)}).", "Skor")]


def ayrisma_kontrolu(kod: str, skor: dict, adil: dict | None, fiyat: float | None, esikler: dict) -> list[Bulgu]:
    b: list[Bulgu] = []
    s = _s((skor or {}).get("skor"))
    if adil and adil.get("modeller"):
        ayr = _s(adil.get("ayrisma"))
        kullanilan = [m for m in adil["modeller"] if m.get("kullanildi")]
        alt_f, ust_f = _s(adil.get("alt")), _s(adil.get("ust"))
        if alt_f is not None and ust_f is not None and fiyat and (ust_f - alt_f) / fiyat > GENISLIK_MAX:
            # adil_aralik bu durumda aralık vermemeli; verdiyse kural bozulmuş demektir
            b.append(Bulgu(kod, "ayrisma", "yüksek", "adil_aralik_genis",
                           f"Adil aralık {_tr(alt_f, 2)}–{_tr(ust_f, 2)} TL, fiyatın ({_tr(fiyat, 2)}) "
                           f"%{(ust_f - alt_f) / fiyat * 100:.0f}'i genişliğinde: kullanılamaz, \"belirsiz\" denmeliydi.",
                           "Adil değer aralığı"))
        if alt_f is None and kullanilan and adil.get("belirsizlik") == "çok yüksek":
            b.append(Bulgu(kod, "ayrisma", "orta", "adil_belirsiz",
                           "Adil aralık verilmedi (belirsiz). " + str(adil.get("neden") or ""),
                           "Adil değer aralığı"))
        elif ayr is not None and ayr > 0.5 and len(kullanilan) >= 2:
            ozet = ", ".join(f"{m['model']} {_tr(m['fiyatlar'][1], 2)}" for m in kullanilan)
            b.append(Bulgu(kod, "ayrisma", "orta", "adil_model_ayrisma",
                           f"Adil değer modelleri fiyata göre %{ayr * 100:.0f} ayrışıyor ({ozet}; fiyat {_tr(fiyat, 2)}). "
                           "Aralık güvenilmez; modellerden biri bu şirkete uymuyor olabilir.", "Adil değer aralığı"))
        if adil.get("belirsizlik") == "çok yüksek" and not kullanilan:
            b.append(Bulgu(kod, "ayrisma", "düşük", "adil_model_uc",
                           "Tüm adil değer modelleri aşırı uçta (fiyata göre +%100 üstü ya da −%60 altı).",
                           "Adil değer aralığı"))
        orta = _s(adil.get("orta"))
        if s is not None and orta and fiyat:
            fark = orta / fiyat - 1
            if s >= esikler.get("uygun_skor", 3.5) and fark < -0.25:
                b.append(Bulgu(kod, "ayrisma", "orta", "skor_uygun_adil_pahali",
                               f"Skor {_tr(s, 2)} (kriterlere uyuyor) ama adil aralığın ortası fiyatın {_yuzde(-fark)} altında "
                               "(pahalı). İki model zıt söylüyor; hangisinin yanlış veriyle çalıştığına bakılmalı.",
                               "Skor ve adil değer"))
            elif s < esikler.get("sinirda_skor", 3.0) and fark > 0.5:
                b.append(Bulgu(kod, "ayrisma", "düşük", "skor_zayif_adil_ucuz",
                               f"Skor {_tr(s, 2)} (zayıf) ama adil aralık fiyatın {_yuzde(fark)} üstünde (çok ucuz).",
                               "Skor ve adil değer"))
    if (skor or {}).get("kurumla_uyum") == "Ters":
        b.append(Bulgu(kod, "ayrisma", "düşük", "kurum_ters",
                       f"Skor {_tr(s, 2)} ile kurum konsensüsü ({skor.get('konsensus')}) ters yönde.", "Skor ve kurumlar"))
    for g in GRUP_ADI:
        p = _s((skor or {}).get(f"p_{g}"))
        if p is not None and not 1 <= p <= 5:
            b.append(Bulgu(kod, "asiri", "yüksek", "puan_aralik_disi", f"{GRUP_ADI[g]} puanı {p}: 1–5 dışında.", "Skor"))
    return b


# ---------------------------------------------------------------- denetim

def denetle(g: Girdi, agirliklar: dict | None = None, esikler: dict | None = None,
            adil_hesapla: bool = True) -> list[Bulgu]:
    from src import sektor_eslesme

    if agirliklar is None or esikler is None:
        from src import sirket_raporu as sr, temel_skor
        agirliklar = agirliklar or temel_skor.kurallari_oku()["agirliklar"]
        esikler = esikler or sr.ayarlari_oku()["kriter_karari"]
    elle = sektor_eslesme.elle_esleme()
    bulgular: list[Bulgu] = []
    for kod in g.kodlar:
        ev = _satir(g.evren, kod)
        r = g.raporlar.get(kod)
        sektor = elle.get(kod) or ev.get("sektor") or (getattr(r, "sektor", None) if r is not None else None)
        bulgular += sektor_kontrolu(kod, ev, g.sirketler.get(kod) or (getattr(r, "ad", None) if r else None), elle, r)
        bulgular += finansal_kontrolu(kod, sektor, r)
        bulgular += asiri_deger_kontrolu(kod, ev)
        bulgular += yabanci_birim_kontrolu(kod, ev)
        bulgular += oran_kaynak_kontrolu(kod, ev)
        bulgular += rapor_birim_kontrolu(kod, ev, r)
        bulgular += emsal_kontrolu(kod, r)
        skor = (getattr(r, "skor", None) or {}) if r is not None else {}
        bulgular += veri_yok_kontrolu(kod, skor, agirliklar, esikler)
        adil, fiyat = None, _s(skor.get("kapanis"))
        if adil_hesapla and r is not None and fiyat and kod in g.evren.index:
            try:
                from src import adil_aralik
                adil = adil_aralik.hesapla(kod, g.evren, fiyat, net_borc_tl=_s((r.bilanco or {}).get("net_borc")))
            except Exception as e:
                print(f"[uyari] {kod} adil aralık: {type(e).__name__}: {e}", file=sys.stderr)
        bulgular += ayrisma_kontrolu(kod, skor, adil, fiyat, esikler)
    return bulgular


def sistemik(bulgular: list[Bulgu], taranan: int, raporlu: int) -> list[tuple[str, str, int, int]]:
    """Aynı kural taranan hisselerin yarısından fazlasında tetikleniyorsa tek tek hata değil ortak kök nedendir.
    Döndürür: (kural, örnek açıklama, hisse sayısı, payda)."""
    sayac: dict[str, list[Bulgu]] = {}
    for b in bulgular:
        sayac.setdefault(b.kural, []).append(b)
    out = []
    for kural, lst in sayac.items():
        kodlar = {b.kod for b in lst}
        payda = raporlu if kural in RAPOR_KURALLARI else taranan
        if payda and len(kodlar) / payda > SISTEMIK_ORAN and len(kodlar) >= 3:
            out.append((kural, lst[0].aciklama, len(kodlar), payda))
    return sorted(out, key=lambda x: -x[2])


RAPOR_KURALLARI = {"notr_puan", "karar_notr_yuzunden", "fdfavok_finansal", "sanayi_bilanco_olcutu",
                   "bilanco_puani_finansal", "roe_birim", "emsal_kucuk", "emsal_buyuk", "ham_sektor_adi",
                   "adil_model_ayrisma", "adil_model_uc", "adil_belirsiz", "adil_aralik_genis", "skor_uygun_adil_pahali", "skor_zayif_adil_ucuz", "kurum_ters"}


def eksik_grup_ozeti(raporlar: dict, agirliklar: dict) -> list[tuple[str, int, int]]:
    """Her skor grubunun kaç hissede boş kaldığı (sistemik 'veri yok' teşhisi için)."""
    skorlar = [getattr(r, "skor", None) or {} for r in raporlar.values()]
    skorlar = [s for s in skorlar if s]
    out = []
    for g in agirliklar:
        bos = sum(1 for s in skorlar if s.get(f"p_{g}") is None
                  or (isinstance(s.get(f"p_{g}"), float) and math.isnan(s[f"p_{g}"])))
        out.append((g, bos, len(skorlar)))
    return out


def markdown(bulgular: list[Bulgu], g: Girdi, agirliklar: dict, kaynak: str, simdi: datetime | None = None) -> str:
    simdi = simdi or datetime.now(TR)
    taranan, raporlu = len(g.kodlar), sum(1 for k in g.kodlar if k in g.raporlar)
    sat = [f"# Akıl sağlığı denetimi – {simdi:%Y-%m-%d}", "",
           f"Çalışma saati: {simdi:%d.%m.%Y %H:%M} (İstanbul). Kaynak: {kaynak}.",
           f"Taranan: **{taranan} hisse** (BIST 100 + izlenenler); {raporlu} tanesinin şirket raporu ve skoru da denetlendi.",
           "Bu rapor programın kendi hesaplarındaki mantık hatalarını arar; puan ve kararı değiştirmez. "
           "Bilgi amaçlıdır, yatırım tavsiyesi değildir.", ""]
    sayim = pd.Series([b.tur for b in bulgular]).value_counts() if bulgular else pd.Series(dtype=int)
    yuksek = pd.Series([b.tur for b in bulgular if b.ciddiyet == "yüksek"]).value_counts() if bulgular else pd.Series(dtype=int)
    sat += ["## Özet", "", "| Tür | Bulgu | Yüksek ciddiyet | Etkilenen hisse |", "|:--|--:|--:|--:|"]
    for tur, ad in TUR_ADI.items():
        hisse = len({b.kod for b in bulgular if b.tur == tur})
        sat.append(f"| {ad} | {int(sayim.get(tur, 0))} | {int(yuksek.get(tur, 0))} | {hisse} |")
    sat.append("")

    sis = sistemik(bulgular, taranan, raporlu)
    eksik = [(gr, bos, n) for gr, bos, n in eksik_grup_ozeti({k: g.raporlar[k] for k in g.kodlar if k in g.raporlar},
                                                             agirliklar) if n and bos / n > SISTEMIK_ORAN]
    sat += ["## Ortak kök nedenler (birçok hissede aynı hata)", ""]
    if not sis and not eksik:
        sat += ["Yok.", ""]
    for gr, bos, n in eksik:
        sat.append(f"- **{GRUP_ADI.get(gr, gr)} kriteri {n} hissenin {bos}'inde boş** (ağırlık %{agirliklar[gr] * 100:.0f}). "
                   "Boş kriter 3 puan sayıldığı için tüm skorlar 3'e doğru çekiliyor; veri kaynağına bakılmalı.")
    for kural, ornek, adet, payda in sis:
        if kural in ("notr_puan",):
            continue
        sat.append(f"- `{kural}`: {payda} hissenin {adet}'inde. Örnek: {ornek}")
    sat.append("")

    sat += oran_hesabi_bolumu(g.evren, g.kodlar)
    sat += ["## Hisse bazında bulgular", "",
            "Ciddiyet: **yüksek** = karar ya da gösterilen yorum yanlış olabilir; **orta** = hesap yanlış emsal/veriyle "
            "yapılıyor; **düşük** = dikkat.", ""]
    onemli = [b for b in bulgular if not (b.kural == "notr_puan")]
    if not onemli:
        sat += ["Bulgu yok.", ""]
    else:
        sat += ["| Hisse | Ciddiyet | Tür | Bulgu | Nerede |", "|:--|:--|:--|:--|:--|"]
        for b in sorted(onemli, key=lambda x: (CIDDIYET_SIRA[x.ciddiyet], x.tur, x.kod)):
            sat.append(f"| {b.kod} | {b.ciddiyet} | {TUR_ADI[b.tur]} | {b.aciklama.replace('|', '/')} | {b.nerede} |")
        sat.append("")
    notr = [b for b in bulgular if b.kural == "notr_puan"]
    if notr:
        sat += [f"Ayrıca {len(notr)} hissede eksik kriterler 3 puan sayılıyor ama karar değişmiyor "
                f"({', '.join(sorted(b.kod for b in notr))}).", ""]
    eksik_rapor = [k for k in g.kodlar if k not in g.raporlar]
    if eksik_rapor:
        sat += [f"Şirket raporu üretilemediği için yalnızca tarama verisiyle denetlenenler ({len(eksik_rapor)}): "
                + ", ".join(eksik_rapor) + ".", ""]
    return "\n".join(sat)


def oran_hesabi_bolumu(ev: pd.DataFrame | None, kodlar: list[str]) -> list[str]:
    """Oranları kendimiz hesaplıyor muyuz, kaynaklarla ne kadar tutuyor (taranan hisseler)."""
    sat = ["## Oran hesabı (mali tablodan, src/oranlar.py)", ""]
    if ev is None or "oran_kaynak" not in ev:
        return sat + ["**Uygulanmadı:** data/oranlar.csv yok ya da eski; skor ve ekranlar İş Yatırım'ın hazır oranlarını "
                      "kullanıyor, kaynaklar arası kontrol yapılmadı. \"Oranlar\" iş akışının son çalışmasına bakın.", ""]
    e = ev.reindex([k for k in kodlar if k in ev.index])
    hes = int((e["oran_kaynak"] == "hesap").sum())
    durum = e.get("kaynak_durumu", pd.Series(dtype=object)).value_counts()
    sat.append(f"Taranan {len(e)} hissenin {hes}'inde oranlar bizim hesabımız. Kaynak durumu: "
               + (", ".join(f"{k} {v}" for k, v in durum.items()) or "–") + ".")
    if "oran_tarihi" in ev and ev["oran_tarihi"].notna().any():
        sat.append(f"Hesap tarihi: {ev['oran_tarihi'].dropna().max()}.")
    return sat + [""]


# ---------------------------------------------------------------- veri toplama

def paketten(ham: bytes) -> tuple[pd.DataFrame | None, dict, dict, list[str]]:
    from src import hazir_veri as hv

    k = hv.paket_oku(ham)
    ev = (k.get("ortak_evren") or (None,))[0]
    sirketler = dict((k.get("ortak_sirketler") or ([],))[0] or [])
    raporlar = {a[len("rapor_"):]: v[0] for a, v in k.items() if a.startswith("rapor_")}
    b100 = list((k.get("ortak_endeks_XU100") or ([],))[0] or [])
    return ev, raporlar, sirketler, b100


def capraz_bolumu(ham: bytes) -> str:
    """Paketteki çapraz veri kontrolünün (capraz_kontrol.py) özeti; kayıt yoksa boş."""
    from src import capraz_kontrol as ck, hazir_veri as hv

    k = hv.paket_oku(ham).get("dogrulama")
    if not k or not isinstance(k[0], dict) or not k[0]:
        return ""
    return "\n\n" + ck.markdown(k[0], k[1]).replace("# Çapraz veri kontrolü", "## Çapraz veri kontrolü", 1)


def canli_tamamla(g: Girdi, es_zamanli: int = 8, sure_dk: float = 55.0) -> None:
    """Hazır pakette olmayan hisselerin raporunu canlı üretir (Actions). Süre sınırı aşılırsa kalanlar
    beklenmez: denetim hazır olanlarla yazılır, kalanlar raporda "yalnızca tarama verisiyle" listelenir."""
    import time
    from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
    from src import sirket_raporu as sr

    eksik = [k for k in g.kodlar if k not in g.raporlar]
    if not eksik:
        return
    oranlar = sr.piyasa_oranlari()
    liste = sr.sektorler()
    bitis = time.time() + sure_dk * 60

    def uret(kod):
        if time.time() > bitis:
            return kod, None
        try:
            return kod, sr.olustur(kod, oranlar=oranlar, sektor_listesi=liste, evren_df=g.evren)
        except Exception as e:
            print(f"[uyari] {kod} raporu: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    h = ThreadPoolExecutor(max_workers=es_zamanli)
    isler = [h.submit(uret, k) for k in eksik]
    try:
        for i, f in enumerate(as_completed(isler, timeout=max(bitis - time.time(), 1)), 1):
            kod, r = f.result()
            if r is not None:
                g.raporlar[kod] = r
            if i % 10 == 0:
                print(f"[denetim] {i}/{len(eksik)} rapor", flush=True)
    except TimeoutError:
        print(f"[uyari] süre doldu; {sum(not f.done() for f in isler)} rapor beklenmeden denetim yazılıyor",
              file=sys.stderr)
    finally:
        for f in isler:
            f.cancel()
        h.shutdown(wait=False, cancel_futures=True)


def main(argv: list[str] | None = None) -> int:
    from src import evren as evren_mod, hazir_veri as hv, sirket_raporu as sr, temel_skor

    ap = argparse.ArgumentParser()
    ap.add_argument("--paket", help="hazir.pkl.gz yolu (verilmezse canlı veri)")
    ap.add_argument("--canli", action="store_true", help="paketle birlikte eksik raporları canlı üret")
    ap.add_argument("--cikti", default=None)
    a = ap.parse_args(argv)

    ev, raporlar, sirketler, b100 = None, {}, {}, []
    kaynak = []
    if a.paket and Path(a.paket).exists():
        ev, raporlar, sirketler, b100 = paketten(Path(a.paket).read_bytes())
        kaynak.append(f"hazır veri paketi ({len(raporlar)} şirket raporu)")
    canli = a.canli or not a.paket
    if ev is None:  # paket yoksa tarama verisi canlı alınır (tek istek, ucuz); şirket raporları yalnız --canli ile
        ev = evren_mod.evren_verisi(tanilama=False)
        kaynak.append("canlı tarama verisi")
    if ev is None:
        print("[hata] tarama verisi (evren) yok", file=sys.stderr)
        return 1
    if not b100:
        b100 = ev.index[ev["bist100"]].tolist() if "bist100" in ev else []
    izlenen = []
    try:
        izlenen = hv.hisse_listesi()
    except Exception as e:
        print(f"[uyari] izlenen liste: {e}", file=sys.stderr)
    kodlar = list(dict.fromkeys(sorted(b100) + izlenen + sorted(raporlar)))
    g = Girdi(evren=ev, raporlar=raporlar, sirketler=sirketler, kodlar=kodlar)
    if canli:
        once = len(g.raporlar)
        canli_tamamla(g)
        kaynak.append(f"canlı ({len(g.raporlar) - once} rapor)")
    agirliklar = temel_skor.kurallari_oku()["agirliklar"]
    esikler = sr.ayarlari_oku()["kriter_karari"]
    bulgular = denetle(g, agirliklar, esikler)
    simdi = datetime.now(TR)
    metin = markdown(bulgular, g, agirliklar, " + ".join(kaynak) or "canlı", simdi)
    if a.paket and Path(a.paket).exists():
        metin += capraz_bolumu(Path(a.paket).read_bytes())
    yol = Path(a.cikti) if a.cikti else KOK / "raporlar" / f"denetim_{simdi:%Y-%m-%d}.md"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin + "\n", encoding="utf-8")
    yuksek = sum(b.ciddiyet == "yüksek" for b in bulgular)
    print(f"[denetim] {len(kodlar)} hisse, {len(bulgular)} bulgu ({yuksek} yüksek) -> {yol}", flush=True)
    if canli:  # süre dolunca yarıda bırakılan canlı istekleri bekleme
        import os
        sys.stderr.flush()
        os._exit(0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
