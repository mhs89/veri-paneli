"""Portföy takibi: elinizdeki hisseler için TUT / EKLE / AZALT / ÇIK önerisi.

Pozisyonlar portfoy/pozisyonlar.yaml dosyasından okunur (uygulama da aynı dosyaya yazar):

    pozisyonlar:
      - {kod: THYAO, adet: 100, maliyet: 295.5, tarih: 2026-11-20, not: ""}

Aynı hisseye ikinci alım ayrı satırdır; ağırlıklı ortalama maliyet ve ilk alım tarihi kullanılır.
Alıştan sonra bedelsiz olduysa adet (1 + oran) ile çarpılır, alış fiyatı aynı oranla bölünür (bedelsiz_duzelt).
Bedelli sermaye artırımı düzeltilmez (ek ödeme gerektirir; katıldıysanız yeni alımı ayrı satır girin).

Kurallar (stop yok; vade 6-12 ay; başarı = enflasyonu açık farkla yenmek):
  ÇIK   : tez bozuldu (skor düştü, değer tuzağı, birden çok kırmızı bayrak) veya
          12 ay doldu ve hisse artık güçlü aday değil.
  AZALT : kurum hedefine ulaştı (kademeli satış), 6. ayda enflasyonun gerisinde,
          trend bozuldu ve skor zayıfladı, ya da portföyde aşırı ağırlık.
  EKLE  : skor yüksek, trend yukarı, hedefe hâlâ ciddi mesafe var, aşırı ısınmamış.
  TUT   : diğer durumlar.
"""
from __future__ import annotations

import os
import sys
from collections import OrderedDict
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent
POZISYON_DOSYASI = KOK / "portfoy" / "pozisyonlar.yaml"
# Açık repoda rapor gizli kişisel repoya yazılır: iş akışı PORTFOY_RAPOR ile yolu verir.
RAPOR = Path(os.environ.get("PORTFOY_RAPOR") or KOK / "raporlar" / "portfoy_son.md")

VARSAYILAN_KURAL = {
    "cik_skor": 2.5,             # skor bunun altına düşerse tez bozuldu
    "ekle_skor": 4.0,
    "ekle_min_potansiyel": 0.20,  # hedefe en az %20 mesafe
    "ekle_max_rsi": 70,
    "asiri_isinma_rsi": 75,
    "max_agirlik": 0.15,         # tek hisse payı sınırı (config/kurallar.yaml → portfoy.hisse_basina_max)
    "max_sektor": 0.30,          # tek sektör payı sınırı (portfoy.sektor_basina_max)
    "esit_pay_katsayi": 1.5,     # az hisseli portföyde sınır: en az eşit payın 1,5 katı (3 hisse → %50)
    "inceleme_ay": 6,
    "max_tutma_ay": 12,
    "kirmizi_bayrak_cik": 2,
}


# ---------------------------------------------------------------- okuma
def _tarih(deger) -> date | None:
    if deger is None or deger == "":
        return None
    if isinstance(deger, datetime):
        return deger.date()
    if isinstance(deger, date):
        return deger
    try:
        return date.fromisoformat(str(deger)[:10])
    except ValueError:
        return None


def oku(yol: Path = POZISYON_DOSYASI) -> list[dict]:
    """Pozisyonları okur (doğrulama arayüzle ortak: src/portfoy_kayit.py)."""
    from src import portfoy_kayit

    if yol == POZISYON_DOSYASI:
        return portfoy_kayit.yerel_oku()
    return portfoy_kayit.ayristir(yol.read_text(encoding="utf-8")) if yol.exists() else []


def birlestir(pozisyonlar: list[dict]) -> list[dict]:
    """Aynı hisseye ait alımları tek pozisyonda toplar (ağırlıklı ortalama maliyet)."""
    toplam: "OrderedDict[str, dict]" = OrderedDict()
    for p in pozisyonlar:
        kod = str(p.get("kod", "")).strip().upper()
        adet, maliyet = float(p.get("adet") or 0), float(p.get("maliyet") or 0)
        if not kod or adet <= 0 or maliyet <= 0:
            continue
        t = _tarih(p.get("tarih"))
        k = toplam.setdefault(kod, {"kod": kod, "adet": 0.0, "tutar": 0.0, "tarih": t, "alim_sayisi": 0,
                                    "bedelsiz": []})
        k["bedelsiz"] += list(p.get("bedelsiz") or [])
        k["adet"] += adet
        k["tutar"] += adet * maliyet
        k["alim_sayisi"] += 1
        if t and (k["tarih"] is None or t < k["tarih"]):
            k["tarih"] = t
    for k in toplam.values():
        k["ort_maliyet"] = k["tutar"] / k["adet"]
    return list(toplam.values())


# ---------------------------------------------------------------- bedelsiz
def bedelsizler(kod: str) -> list[tuple[date, float]]:
    """Hissenin bedelsiz sermaye artırımları: [(tarih, oran)], oran 1.0 = %100 bedelsiz.
    Kaynak İş Yatırım (borsapy Ticker.splits: iç kaynak + temettüden bedelsiz). Hata olursa boş liste."""
    try:
        import borsapy as bp

        df = bp.Ticker(kod).splits
    except Exception as e:  # ağ / kaynak hatası: düzeltme yapılmaz, raporda yazılır
        print(f"[uyarı] {kod} bedelsiz geçmişi alınamadı: {e}", file=sys.stderr)
        return []
    if df is None or getattr(df, "empty", True):
        return []
    sonuc = []
    for t, r in df.iterrows():
        oran = float(r.get("BonusFromCapital", 0) or 0) + float(r.get("BonusFromDividend", 0) or 0)
        td = _tarih(pd.Timestamp(t).date())
        if oran > 0 and td:
            sonuc.append((td, oran / 100))
    return sorted(sonuc)


def bedelsiz_duzelt(pozisyonlar: list[dict], bugun: date | None = None, kaynak=None) -> list[dict]:
    """Alış tarihinden sonra (bölünme günü alıştan sonra, bugün dahil) gerçekleşen her bedelsizde
    adet (1 + oran) ile çarpılır, alış fiyatı aynı oranla bölünür; toplam maliyet değişmez.
    Tarihsiz alımlar düzeltilemez, not düşülür. Her alıma "bedelsiz" (not listesi) eklenir."""
    bugun = bugun or date.today()
    kaynak = kaynak or bedelsizler
    onbellek: dict[str, list] = {}
    cikti = []
    for p in pozisyonlar:
        q = dict(p)
        q["bedelsiz"] = []
        kod = str(q.get("kod", "")).strip().upper()
        adet, maliyet = float(q.get("adet") or 0), float(q.get("maliyet") or 0)
        if not kod or adet <= 0 or maliyet <= 0:
            cikti.append(q)
            continue
        if kod not in onbellek:
            onbellek[kod] = kaynak(kod) or []
        t = _tarih(q.get("tarih"))
        if t is None:
            if onbellek[kod]:
                q["bedelsiz"].append("alış tarihi yok; bedelsiz düzeltmesi yapılamadı")
            cikti.append(q)
            continue
        for td, oran in onbellek[kod]:
            if t < td <= bugun:
                carpan = 1 + oran
                q["bedelsiz"].append(f"%{oran*100:g} bedelsiz ({td:%d.%m.%Y}): adet {adet:g} → {adet*carpan:g}, "
                                     f"alış {maliyet:.2f} → {maliyet/carpan:.2f} TL")
                adet, maliyet = adet * carpan, maliyet / carpan
        q["adet"], q["maliyet"] = adet, maliyet
        cikti.append(q)
    return cikti


# ---------------------------------------------------------------- karar
def reel_getiri(nominal: float, enflasyon_12ay: float | None, gun: int | None,
                donem_enf: float | None = None) -> float | None:
    """Alım tarihinden bugüne enflasyondan arındırılmış getiri. donem_enf verilirse (gerçekleşen TÜFE,
    getiri.donem_enflasyonu) o kullanılır; yoksa yıllık varsayım gün oranında."""
    if donem_enf is None:
        if enflasyon_12ay is None or gun is None:
            return None
        donem_enf = (1 + enflasyon_12ay) ** (max(gun, 0) / 365) - 1
    return (1 + nominal) / (1 + donem_enf) - 1


def karar(d: dict, kural: dict | None = None) -> dict:
    """Tek pozisyon için öneri. d: güncel veriler (kapanis, skor, hedef_potansiyel, hedef_dusuk,
    ema40h_ustunde, goreceli_guc_26h, rsi_haftalik, deger_tuzagi, kirmizi_bayrak_sayisi,
    reel_kar_zarar, tutma_gun, agirlik). Eksik veri o kuralı atlar."""
    k = {**VARSAYILAN_KURAL, **(kural or {})}
    uyarilar: list[str] = []
    cik: list[str] = []
    azalt: list[str] = []

    # Kararlar son 4 taramanın ortalama skoruyla (tek günlük oynaklık yanlış ÇIK/EKLE üretmesin)
    skor = d.get("skor_ort") if d.get("skor_ort") is not None else d.get("skor")
    gun = d.get("tutma_gun")
    piyasa_dusus = d.get("piyasa_rejimi") == "dusus"
    ay = gun / 30.4 if gun is not None else None
    reel = d.get("reel_kar_zarar")
    trend_bozuk = d.get("ema40h_ustunde") is False
    zayif_guc = d.get("goreceli_guc_26h") is not None and d["goreceli_guc_26h"] < 0
    pot = d.get("hedef_potansiyel")
    rsi = d.get("rsi_haftalik")

    # Tersine rüzgar uyarıları
    if trend_bozuk:
        uyarilar.append("tersine rüzgar: fiyat 40 haftalık ortalamanın altına indi (trend bozuldu)")
    if zayif_guc:
        uyarilar.append("son 6 ayda BIST 100'ün gerisinde kalıyor")
    if rsi is not None and rsi >= k["asiri_isinma_rsi"]:
        uyarilar.append(f"aşırı ısınma: haftalık RSI {rsi:.0f}")
    if d.get("makro_uyari"):
        uyarilar.append(d["makro_uyari"])

    # ÇIK: tez bozuldu
    if skor is not None and skor < k["cik_skor"]:
        cik.append(f"temel skor {skor:.1f}'e düştü (alım tezi zayıfladı)")
    if d.get("deger_tuzagi"):
        cik.append("değer tuzağı: ucuz görünüyor ama kalite zayıf")
    if (d.get("kirmizi_bayrak_sayisi") or 0) >= k["kirmizi_bayrak_cik"]:
        cik.append("bilançoda birden çok kırmızı bayrak")
    if ay is not None and ay >= k["max_tutma_ay"]:
        if skor is not None and skor >= k["ekle_skor"] and not trend_bozuk:
            azalt.append(f"{k['max_tutma_ay']} ay doldu; hisse hâlâ güçlü, kârın bir kısmını alıp kalanla devam")
        else:
            cik.append(f"{k['max_tutma_ay']} aylık süre doldu ve hisse artık güçlü aday değil")

    # AZALT
    if pot is not None and pot <= 0:
        azalt.append("ortalama kurum hedefine ulaştı (kademeli satış: 1/3)")
    elif d.get("hedef_dusuk") and d.get("kapanis") and d["kapanis"] >= d["hedef_dusuk"]:
        azalt.append("en düşük kurum hedefine ulaştı (kademeli satış: 1/3)")
    if ay is not None and ay >= k["inceleme_ay"] and reel is not None and reel < 0:
        azalt.append(f"{k['inceleme_ay']}. ay kontrolü: enflasyonun gerisinde (reel %{reel*100:.0f})")
    if trend_bozuk and zayif_guc and (skor is None or skor < 3.5):
        azalt.append("trend bozuldu, endeksin gerisinde ve skor zayıf")
    agirlik_gecerli = d.get("agirlik") is not None and d.get("agirlik_kurali", True)
    sinir = max(k["max_agirlik"], k["esit_pay_katsayi"] / d["pozisyon_sayisi"]) if d.get("pozisyon_sayisi") else k["max_agirlik"]
    if agirlik_gecerli and d["agirlik"] > sinir:
        azalt.append(f"portföydeki payı %{d['agirlik']*100:.0f} (sınır %{sinir*100:.0f})")
    sektor_asiri = d.get("sektor_agirlik") is not None and d["sektor_agirlik"] > k["max_sektor"]
    if sektor_asiri:
        uyarilar.append(f"sektör yoğunluğu: {d.get('sektor_adi') or 'aynı sektör'} portföyün "
                        f"%{d['sektor_agirlik']*100:.0f}'i (sınır %{k['max_sektor']*100:.0f}); bu sektöre ekleme yapmayın")

    if cik:
        oneri, nedenler = "ÇIK", cik
    elif azalt:
        oneri, nedenler = "AZALT", azalt
    elif (skor is not None and skor >= k["ekle_skor"] and not trend_bozuk
          and pot is not None and pot >= k["ekle_min_potansiyel"]
          and (rsi is None or rsi < k["ekle_max_rsi"])
          and (not agirlik_gecerli or d["agirlik"] < sinir) and not sektor_asiri and not piyasa_dusus):
        oneri = "EKLE"
        nedenler = [f"skor {skor:.1f}, trend yukarı, hedefe %{pot*100:.0f} mesafe"]
        if d.get("kar_zarar") is not None and d["kar_zarar"] < 0:
            nedenler.append("maliyetin altında ama tez sağlam: ortalama düşürme fırsatı")
    else:
        oneri = "TUT"
        nedenler = []
        if (piyasa_dusus and skor is not None and skor >= k["ekle_skor"] and not trend_bozuk
                and pot is not None and pot >= k["ekle_min_potansiyel"]):
            nedenler.append("tez güçlü ama piyasa düşüşte (BIST 100 40 haftalık ortalamanın altında): "
                            "kurala göre ekleme yok, tutun")
        if skor is not None:
            nedenler.append(f"skor {skor:.1f}")
        if pot is not None:
            nedenler.append(f"hedefe %{pot*100:.0f} mesafe")
        if not nedenler:
            nedenler.append("çıkış sinyali yok")
        if uyarilar:
            nedenler.append("uyarıları izleyin")
    return {"oneri": oneri, "gerekce": "; ".join(nedenler), "uyarilar": uyarilar}


# ---------------------------------------------------------------- veri + tablo
def _teknik(kod: str, endeks) -> dict:
    from src import metrikler, seviyeler, teknik, veri

    g = metrikler._guvenli(lambda: veri.fiyat_gecmisi(kod, "2y"), etiket=f"{kod} fiyat")
    if g is None or len(g) < 60:
        return {}
    t = metrikler._guvenli(lambda: teknik.ozet(g, endeks), {}, etiket=f"{kod} teknik") or {}
    t["seviyeler"] = metrikler._guvenli(lambda: seviyeler.seviye_analizi(g), etiket=f"{kod} seviyeler")
    return t


def _kap(kod: str) -> dict:
    from src import kap_sinyalleri, metrikler

    return metrikler._guvenli(lambda: kap_sinyalleri.hisse(kod), {}, etiket=f"{kod} KAP sinyalleri") or {}


def _sektor(kod: str) -> dict:
    from src import metrikler, sektor_durumu

    return metrikler._guvenli(lambda: sektor_durumu.ozet(kod), {}, etiket=f"{kod} sektör") or {}


def _birlesik_hedef() -> dict | None:
    from src import birlesik_strateji
    return birlesik_strateji.hedef()


def _birlesik_uygula(r: dict, h: dict | None, bugun: date) -> None:
    """Birleşik strateji (canlı, 8 Ara 2026): hisse listede değilse dengeleme haftasında ÇIK, arada uyarı."""
    r["birlesik_listede"] = None
    if not h or h.get("mod") != "birlesik":
        return
    kodlar = [x["kod"] for x in h.get("hisseler", [])]
    r["birlesik_listede"] = r["kod"] in kodlar
    dengeleme = date.fromisoformat(h["tarih"])
    if r["birlesik_listede"]:
        from src.birlesik_strateji import hisse_orani
        pay = h["dagilim"]["hisse"] * hisse_orani(len(kodlar), h.get("hisse_ustu"))[0]
        r["gerekce"] += f"; birleşik stratejinin listesinde (hedef pay %{pay*100:.0f})"
    elif (bugun - dengeleme).days <= 7:
        r["oneri"] = "ÇIK"
        r["gerekce"] = (f"{dengeleme:%d.%m.%Y} dengelemesi: birleşik stratejinin 10 hisselik listesinde değil; "
                        "para listedeki hisselere ve hedef dağılıma (altın / katılım fonu) aktarılır")
    else:
        r["uyarilar"].append("birleşik stratejinin listesinde değil; bir sonraki dengelemede (Ocak / Temmuz) çıkılır")


def degerlendir(pozisyonlar: list[dict], evren_df: pd.DataFrame | None = None,
                bugun: date | None = None, kural: dict | None = None) -> pd.DataFrame:
    """Her pozisyon için güncel durum ve öneri. Sütunlar: kod, adet, ort_maliyet, kapanis,
    kar_zarar_yuzde, reel_kar_zarar_yuzde, tutma_gun, agirlik, oneri, gerekce, uyarilar, skor,
    hedef_potansiyel, p_trend_goreceli_guc."""
    from src import getiri, metrikler, skor_gecmisi, tarama, teknik, temel_skor, veri

    bugun = bugun or date.today()
    poz = birlestir(bedelsiz_duzelt(pozisyonlar, bugun))
    if not poz:
        return pd.DataFrame()
    kurallar = temel_skor.kurallari_oku()
    enf = getiri.varsayimlari_guncelle(kurallar["getiri_varsayimlari"]).get("enflasyon_12ay")
    k = {**VARSAYILAN_KURAL, **(kurallar.get("portfoy_takip") or {})}
    k["inceleme_ay"] = kurallar.get("satis", {}).get("zaman_gozden_gecirme_ay", k["inceleme_ay"])
    k["max_tutma_ay"] = kurallar.get("satis", {}).get("max_tutma_ay", k["max_tutma_ay"])
    pk = kurallar.get("portfoy") or {}
    k["max_agirlik"] = pk.get("hisse_basina_max", k["max_agirlik"])
    k["max_sektor"] = pk.get("sektor_basina_max", k["max_sektor"])
    k.update(kural or {})

    kodlar = [p["kod"] for p in poz]
    puan = tarama.puanla(kodlar, evren_df)
    puan = puan.set_index("kod") if not puan.empty else puan
    endeks = metrikler._guvenli(lambda: veri.endeks_gecmisi("XU100", "2y"))
    piyasa = teknik.piyasa_durumu(endeks)
    ilk_alim = min((p["tarih"] for p in poz if p["tarih"]), default=None)
    tufe = getiri.aylik_tufe(f"{ilk_alim:%Y-%m}-01") if ilk_alim else None
    gecmis = metrikler._guvenli(skor_gecmisi.oku, etiket="skor geçmişi")

    bh = metrikler._guvenli(_birlesik_hedef, etiket="birleşik strateji")
    satirlar = []
    for p in poz:
        s = puan.loc[p["kod"]].to_dict() if p["kod"] in getattr(puan, "index", []) else {}
        tek = _teknik(p["kod"], endeks)
        sek = _sektor(p["kod"])
        kap = _kap(p["kod"])
        kapanis = s.get("kapanis") or tek.get("kapanis")
        gun = (bugun - p["tarih"]).days if p["tarih"] else None
        kz = kapanis / p["ort_maliyet"] - 1 if kapanis else None
        satirlar.append({
            "kod": p["kod"], "adet": p["adet"], "ort_maliyet": round(p["ort_maliyet"], 4),
            "kapanis": kapanis, "kar_zarar": kz,
            "reel_kar_zarar": (reel_getiri(kz, enf, gun, getiri.donem_enflasyonu(p["tarih"], bugun, enf, tufe))
                               if kz is not None and p["tarih"] else reel_getiri(kz, enf, gun) if kz is not None else None),
            "tutma_gun": gun, "deger": p["adet"] * kapanis if kapanis else None,
            "bedelsiz": p.get("bedelsiz", []),  # alıştan sonraki bedelsizler: adet ve maliyet buna göre düzeltildi
            "skor": s.get("skor"), "hedef_potansiyel": s.get("hedef_potansiyel"),
            "skor_ort": (skor_gecmisi.ortalama(p["kod"], s.get("skor"), gecmis=gecmis)
                         if gecmis is not None and s.get("skor") is not None else s.get("skor")),
            "piyasa_rejimi": piyasa["rejim"], "piyasa_metni": piyasa["metin"],
            "hedef_ort": s.get("hedef_ort"),
            "deger_tuzagi": bool(s.get("deger_tuzagi")),
            "kirmizi_bayrak_sayisi": len([x for x in str(s.get("kirmizi_bayraklar") or "").split(";") if x.strip()]),
            "p_trend_goreceli_guc": s.get("p_trend_goreceli_guc"),
            "ema40h_ustunde": tek.get("ema40h_ustunde"), "goreceli_guc_26h": tek.get("goreceli_guc_26h"),
            "rsi_haftalik": tek.get("rsi_haftalik"),
            "seviyeler": tek.get("seviyeler"),            # destek/direnç, bölge, olası düşüş (src/seviyeler.py)
            "teknik_bolge": (tek.get("seviyeler") or {}).get("bolge"),
            "sektor_adi": sek.get("sektor"),
            "sektor_uyarilari": sek.get("uyarilar", []),  # [{"tur": olumlu/olumsuz/bilgi, "metin"}]
            "kap": sek.get("kap", []),
            "geri_alim_90g": kap.get("geri_alim_90g"), "geri_alim_son": kap.get("geri_alim_son"),
            "tedbir": bool(kap.get("tedbir")), "tedbir_baslik": kap.get("tedbir_baslik"),
        })
    toplam = sum(r["deger"] for r in satirlar if r["deger"])
    sektor_deger: dict[str, float] = {}
    for r in satirlar:
        if r["sektor_adi"] and r["deger"]:
            sektor_deger[r["sektor_adi"]] = sektor_deger.get(r["sektor_adi"], 0) + r["deger"]
    for r in satirlar:
        r["agirlik"] = r["deger"] / toplam if toplam and r["deger"] else None
        # Tek pozisyonda (ve nakit bilgisi yokken) pay %100 çıkar; yoğunlaşma kuralı anlamsız olur
        r["agirlik_kurali"] = len(satirlar) >= 3
        r["pozisyon_sayisi"] = len(satirlar)
        # Sektör sınırı en az 5 hissede anlamlı (daha azında her sektör zaten %20'yi aşar)
        r["sektor_agirlik"] = (sektor_deger.get(r["sektor_adi"], 0) / toplam
                               if toplam and r["sektor_adi"] and len(satirlar) >= 5 else None)
        if float(r["adet"]).is_integer():
            r["adet"] = int(r["adet"])
        r.update(karar(r, k))
        _birlesik_uygula(r, bh, bugun)
        if r["piyasa_rejimi"] == "dusus":
            r["uyarilar"].insert(0, "piyasa düşüşte: BIST 100 40 haftalık ortalamanın altında, yeni alım/ekleme yok")
        sv = r.get("seviyeler")
        if sv and sv.get("bolge") == "Trend aşağı":
            r["uyarilar"].append(f"teknik: trend aşağı, bir sonraki destek {sv['asagi_hedef']:.2f}")
        r["uyarilar"] += [f"sektör: {u['metin']}" for u in r["sektor_uyarilari"] if u["tur"] == "olumsuz"]
        if r["tedbir"]:
            r["uyarilar"].insert(0, f"Borsa tedbiri (VBTS): {r['tedbir_baslik']}; aşırı spekülasyon riski")
        if r.get("geri_alim_90g"):
            r["gerekce"] += f"; şirket son 90 günde kendi hissesini geri alıyor ({r['geri_alim_90g']} bildirim)"
        r["kar_zarar_yuzde"] = round(r["kar_zarar"] * 100, 1) if r["kar_zarar"] is not None else None
        r["reel_kar_zarar_yuzde"] = round(r["reel_kar_zarar"] * 100, 1) if r["reel_kar_zarar"] is not None else None
    sira = {"ÇIK": 0, "AZALT": 1, "EKLE": 2, "TUT": 3}
    df = pd.DataFrame(satirlar)
    df.attrs["piyasa"] = piyasa
    return df.sort_values("oneri", key=lambda s: s.map(sira)).reset_index(drop=True)


def rapor(df: pd.DataFrame, bugun: date | None = None) -> str:
    bugun = bugun or date.today()
    satirlar = [f"# Portföy durumu ({bugun:%d.%m.%Y})", ""]
    if not df.empty and "piyasa_metni" in df:
        satirlar += [str(df["piyasa_metni"].iloc[0]), ""]
    if df.empty:
        satirlar.append("portfoy/pozisyonlar.yaml dosyasında pozisyon yok.")
        return "\n".join(satirlar) + "\n"
    satirlar += ["| Hisse | Öneri | Maliyet | Son | K/Z % | Reel K/Z % | Gün | Skor | Gerekçe |",
                 "|---|---|---|---|---|---|---|---|---|"]
    f = lambda v, b="{:.2f}": "-" if v is None or (isinstance(v, float) and pd.isna(v)) else b.format(v)
    for _, r in df.iterrows():
        satirlar.append(f"| {r['kod']} | **{r['oneri']}** | {f(r['ort_maliyet'])} | {f(r['kapanis'])} | "
                        f"{f(r['kar_zarar_yuzde'], '{:+.1f}')} | {f(r['reel_kar_zarar_yuzde'], '{:+.1f}')} | "
                        f"{f(r['tutma_gun'], '{:.0f}')} | {f(r['skor'], '{:.1f}')} | {r['gerekce']} |")
    from src import seviyeler as _sv
    sev = [(r["kod"], r.get("seviyeler")) for _, r in df.iterrows() if isinstance(r.get("seviyeler"), dict)]
    if sev:
        satirlar += ["", "## Teknik seviyeler"]
        for kod, s in sev:
            satirlar += ["", f"### {kod}", "", _sv.metin(s)]
    bd = [(r["kod"], b) for _, r in df.iterrows() for b in (r.get("bedelsiz") or [])]
    if bd:
        satirlar += ["", "## Bedelsiz düzeltmeleri", "",
                     "Alıştan sonra bedelsiz olan hisselerde adet ve alış fiyatı düzeltildi; K/Z buna göre.", ""]
        satirlar += [f"- **{k}**: {b}" for k, b in bd]
    try:
        from src import birlesik_strateji
        h = birlesik_strateji.hedef()
    except Exception:
        h = None
    if h:
        d = h["dagilim"]
        satirlar += ["", f"## Birleşik strateji (son dengeleme {date.fromisoformat(h['tarih']):%d.%m.%Y})", "",
                     f"Hedef dağılım: %{d['hisse']*100:.0f} hisse, %{d['altin']*100:.0f} gram altın, "
                     f"%{d['fon']*100:.0f} katılım fonu."]
        if h.get("mod") == "birlesik":
            eldeki = set(df["kod"])
            liste = [x["kod"] for x in h.get("hisseler", [])]
            alinacak = [k for k in liste if k not in eldeki]
            satirlar += [f"Liste: {', '.join(liste)}."]
            if alinacak:
                satirlar += [f"Portföyde olmayan liste hisseleri (dengelemede alınır): {', '.join(alinacak)}."]
        else:
            satirlar += ["Çıkış kuralı devrede: hisse payı BIST 100 endeksiyle (endeks fonu) tutulur."]
        satirlar += ["Ayrıntı: raporlar/birlesik_son.md"]
    uy = [(r["kod"], u) for _, r in df.iterrows() for u in r["uyarilar"]]
    if uy:
        satirlar += ["", "## Uyarılar (tersine rüzgar)", ""] + [f"- **{k}**: {u}" for k, u in uy]
    satirlar += ["", "Notlar: Stop yok; vade 6-12 ay. Reel K/Z, alımdan bugüne gerçekleşen TÜFE ile (açıklanmamış aylar "
                 "tahminle) enflasyondan arındırılmış getiridir. ÇIK/EKLE kararları son 4 taramanın ortalama skoruyla verilir. "
                 "ÇIK = alım tezi bozuldu veya süre doldu; AZALT = hedefe ulaştı / 6. ayda enflasyonun gerisinde / "
                 "aşırı ağırlık; EKLE = tez güçlü ve fiyat hâlâ hedefin epey altında. Yatırım tavsiyesi değildir."]
    return "\n".join(satirlar) + "\n"


def main() -> None:
    pozisyonlar = oku()
    if not pozisyonlar:
        print("Pozisyon yok; portföy raporu atlandı.", file=sys.stderr)
        return
    df = degerlendir(pozisyonlar)
    RAPOR.parent.mkdir(parents=True, exist_ok=True)
    RAPOR.write_text(rapor(df), encoding="utf-8")
    print(rapor(df))


if __name__ == "__main__":
    main()
