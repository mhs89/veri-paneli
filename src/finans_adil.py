"""Finans şirketleri için adil değer (yalnız bilgi; puanı, takip listesini ve sepeti ETKİLEMEZ).

Mustafa 14.12.2026: KTLEV'de (tasarruf finansman) adil değer boş kalıyordu. Neden (tanı `src/finans_adil_tani.py`):
  - FD/FAVÖK finans şirketlerinde anlamsız (zaten kapalı); F/K ve PD/DD–ROE modelleri iş modeli grubunun likit
    üyelerine bakar. "Finansal kiralama/faktoring" grubunda günlük 1 mn $ üstü işlem gören emsal yok denecek kadar az,
    bu yüzden PD/DD–ROE çalışmıyor, F/K şirketin kendi geçmişine düşüyor.
  - Tek seferlik kâr (KTLEV 2026 2. çeyrek, menkul kıymet satış kârı) son 12 ay kârını ve özkaynak kârlılığını
    şişiriyor; F/K çok düşük görünüyor, model fiyata göre +%100 üstü sonuç verip "aşırı uç" sayılıyor.

Yöntem (bankacılık analistlerinin "hak edilen PD/DD" yaklaşımı, emsal çarpanlarıyla):
  1. Emsal havuzu: tüm likit finans şirketleri (banka, sigorta, finansal kiralama/faktoring, aracı kurum), kendisi
     hariç, en az 5 şirket. Alt grup küçük olduğu için havuz birleşik.
  2. Tekrarlayan kâr: son 4 çeyrekte, önceki çeyreklerin ortancasının 2,5 katını aşan ve fazlası yıllık kârın
     %25'inden büyük olan çeyrek "tek seferlik" sayılır; fazlası çıkarılır. Oran = tekrarlayan / son 12 ay.
  3. PD/DD–ROE: havuzun bugünkü "PD/DD ÷ ROE" oranlarının %25–%50–%75'i × şirketin TEKRARLAYAN ROE'si.
  4. F/K (tekrarlayan kârla): havuzun bugünkü F/K'larının %25–%50–%75'i; şirketin F/K'sı tekrarlayan kârla
     yeniden hesaplanır (F/K ÷ oran).
  5. Toplama ve "aşırı uç / ayrışma" kuralları adil_aralik.hesapla ile aynı; yalnız aralık genişliği fiyata değil
     orta noktaya oranlanır (tanı 14.12.2026: ALBRK, TSKB gibi ucuz bankalarda iki model aynı fiyatı verdiği halde
     fiyatın yarısı kadar düşük fiyat yüzünden aralık "fazla geniş" sayılıp siliniyordu).
  Banka grubu gibi kendi içinde en az 5 likit şirket olan grup kendi emsallerini kullanır.
Eşikler 14.12.2026'da sonuçlara bakmadan sabitlendi (config/on_kayit.yaml, finans_adil).

Değişiklik (ön kayıt finans_adil_gerekceli, 14.12.2026, Mustafa "Ktlevime az mı değer biçtin"):
  - Kendi grubunda >= 5 likit emsali olmayan banka dışı finans şirketi (KTLEV) artık bankalarla kıyaslanmaz.
    Emsal havuzu yalnız banka dışı finans; F/K bandı oradan (>= 5 değilse F/K yok).
  - PD/DD: emsal bandı yerine şirketin kendi tekrarlayan ROE'siyle gerekçeli PD/DD = (ROE − g) / (k − g),
    k = 10 yıllık tahvil + 5 puan, g = 12 ay enflasyon beklentisi; bant k ± 2 puan (`varsayimlar`).
  - Tarama çarpanları tarama fiyatından bugünkü fiyata ölçeklenir (eski fiyatla aralık aşağı kayıyordu).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import fiyat_olcek

FINANS_GRUPLARI = ("Banka", "Sigorta", "Finansal kiralama/faktoring", "Aracı kurum")
HAVUZ_MIN = 5
LIKIT_MIN_MN_USD = 1.0
ROE_MIN = 0.03
FK_UST = 40.0
PDDD_UST = 10.0
TEK_KAT = 2.5            # çeyrek kârı, önceki çeyreklerin ortancasının bu katını aşarsa ...
TEK_PAY = 0.25           # ... ve fazlası yıllık kârın bu payından büyükse tek seferlik sayılır
TEK_MIN_GECMIS = 3       # kıyas için en az bu kadar önceki çeyrek
BANKA = "Banka"
RISK_PRIMI = 0.05        # k = 10 yıllık tahvil + 5 puan
K_BANT = 0.02            # bant: k + 2 / k / k − 2 puan
MIN_FARK = 0.04          # k − g en az 4 puan
GEREKCELI = True         # tanı için eski yönteme dönmek üzere kapatılabilir
# finans_adil_reel (15.12.2026): TMS 29 (enflasyon muhasebesi) uygulayan finans grubu. Aracı kurumlar SPK'ya bağlı,
# TMS 29 uygular; bankalar, kiralama/faktoring/tasarruf finansman (BDDK) ve sigorta (SEDDK) uygulamaz (nominal).
REEL_GRUPLAR = ("Aracı kurum",)
REEL = True              # tanı için kapatılabilir
# finans_adil_k_olagan (15.12.2026): k bugünkü kısa vadeli faizle değil, enflasyon beklentisi + reel getiri + risk
# primiyle (uzun vadeli, g ile tutarlı). Kapatılırsa eski davranış (10Y tahvil ya da politika faizi + 5 puan).
K_OLAGAN = True
REEL_FAIZ = 0.05         # olağan reel faiz
OLAGAN_YAKIN = True      # tek seferlik kıyası son 4 çeyreğin diğer üçüyle (tanı için kapatılabilir)
ROE_GUNCEL = True        # tek seferlik varken tekrarlayan ROE = tekrarlayan kâr / bugünkü özkaynak


def _sayi(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) or np.isinf(v) else v


def finans_mi(grup: str | None) -> bool:
    return grup in FINANS_GRUPLARI


def tek_seferlik(net_kar: pd.Series | list | None, son: int = 4) -> dict | None:
    """Çeyreklik net kâr (eskiden yeniye). Dönüş: {'oran', 'yillik', 'tekrarlayan', 'ceyrekler': [(dönem, kâr, kıyas)]}
    ya da yeterli veri yoksa None. Tek seferlik çeyrek yoksa oran 1."""
    if net_kar is None:
        return None
    s = pd.Series(net_kar).dropna() if not isinstance(net_kar, pd.Series) else net_kar.dropna()
    if len(s) < son:
        return None
    son4 = s.iloc[-son:]
    yillik = float(son4.sum())
    if yillik <= 0:
        return None
    fazla, isaretli = 0.0, []
    for i, (donem, deger) in enumerate(son4.items()):
        yakin = son4.drop(son4.index[i])
        if OLAGAN_YAKIN and len(yakin[yakin > 0]) >= TEK_MIN_GECMIS:
            # finans_adil_k_olagan ek (15.12.2026): olağan çeyrek = son 4 çeyreğin diğer üçü. Eski 8 çeyrek
            # ortancası hızlı büyüyen şirkette (KTLEV: 0,5 -> 3,4 mlr) olağanı 1,4 mlr gösterip fazla kâr siliyordu.
            diger = yakin[yakin > 0]
        else:
            diger = pd.concat([s.iloc[:len(s) - son], yakin]).tail(8)
            diger = diger[diger > 0]
        if len(diger) < TEK_MIN_GECMIS:
            continue
        kiyas = float(diger.median())
        if deger > TEK_KAT * kiyas and (deger - kiyas) > TEK_PAY * yillik:
            fazla += float(deger) - kiyas
            isaretli.append((str(donem), float(deger), kiyas))
    tekrar = yillik - fazla
    return {"oran": max(min(tekrar / yillik, 1.0), 0.0), "yillik": yillik, "tekrarlayan": tekrar,
            "ceyrekler": isaretli}


def _likit_finans(evren: pd.DataFrame, kod: str) -> list[str]:
    hacim = pd.to_numeric(evren.get("hacim_3a_mn_usd"), errors="coerce") if "hacim_3a_mn_usd" in evren else None
    uyeler = [k for k in evren.index[evren["sektor"].isin(FINANS_GRUPLARI)] if k != kod]
    if hacim is not None:
        uyeler = [k for k in uyeler if pd.notna(hacim.get(k)) and hacim.get(k) >= LIKIT_MIN_MN_USD]
    return uyeler


def kendi_grubu_yeter(evren: pd.DataFrame, kod: str) -> bool:
    """Kendi grubunda >= 5 likit emsal var mı (ör. bankalar). Varsa emsal bandı yöntemi aynen kalır."""
    if "sektor" not in evren:
        return False
    grup = evren["sektor"].get(kod) if kod in evren.index else None
    return sum(evren["sektor"].get(k) == grup for k in _likit_finans(evren, kod)) >= HAVUZ_MIN


def havuz(evren: pd.DataFrame, kod: str) -> list[str]:
    """Kendisi hariç likit emsaller: kendi grubunda en az 5 likit şirket varsa o grup (ör. bankalar). Yoksa banka
    dışı finans şirketi için yalnız likit banka dışı finans (finans_adil_gerekceli; eski kural: tüm likit finans)."""
    if "sektor" not in evren:
        return []
    uyeler = _likit_finans(evren, kod)
    grup = evren["sektor"].get(kod) if kod in evren.index else None
    kendi = [k for k in uyeler if evren["sektor"].get(k) == grup]
    if len(kendi) >= HAVUZ_MIN:
        return kendi
    if GEREKCELI and grup != BANKA:
        return [k for k in uyeler if evren["sektor"].get(k) != BANKA]
    return uyeler


def havuz_adi(evren: pd.DataFrame, kod: str, uyeler: list[str]) -> str:
    grup = evren["sektor"].get(kod) if kod in evren.index else None
    if uyeler and all(evren["sektor"].get(k) == grup for k in uyeler):
        return f"{grup} şirketleri"
    if uyeler and all(evren["sektor"].get(k) != BANKA for k in uyeler):
        return "banka dışı finans şirketleri"
    return "finans şirketleri"


def tarama_fiyati(r) -> float | None:
    """Tarama çarpanlarının hesaplandığı fiyat: İş Yatırım hedef fiyatı / (1 + potansiyel). Yoksa None."""
    h, p = _sayi(r.get("hedef_isy")), _sayi(r.get("potansiyel_isy"))
    if h and h > 0 and p is not None and p > -1:
        return h / (1 + p)
    return None


def gerekceli_pddd(roe: float, k: float, g: float) -> float | None:
    """(ROE − g) / (k − g); k − g en az MIN_FARK. ROE <= g ise None."""
    g = min(g, k - MIN_FARK)
    if roe <= g:
        return None
    return min((roe - g) / (k - g), PDDD_UST)


def reel_k(k: float, enf: float) -> float:
    """Nominal özkaynak maliyetinden reel: (1 + k) / (1 + enflasyon) − 1."""
    return (1 + k) / (1 + enf) - 1


def reel_pddd(roe_reel: float, k_reel: float) -> float | None:
    """Reel büyüme 0 iken gerekçeli PD/DD = reel ROE / reel k; reel k en az MIN_FARK. ROE < ROE_MIN ise None."""
    if roe_reel < ROE_MIN:
        return None
    return min(roe_reel / max(k_reel, MIN_FARK), PDDD_UST)


def varsayimlar(tahvil: float | None = None, politika: float | None = None, enf_bekl: float | None = None,
                tufe: float | None = None, olagan: bool | None = None) -> dict | None:
    """Özkaynak maliyeti k ve uzun vadeli büyüme g (oran, ör. 0.30). Girdiler yüzde ya da oran olabilir.
    Dönüş {'k', 'g', 'k_metin', 'g_metin'} ya da gerekli veri yoksa None."""
    def oran(v):
        v = _sayi(v)
        return None if v is None or v <= 0 else (v / 100 if v > 1.5 else v)
    tahvil, politika, enf_bekl, tufe = oran(tahvil), oran(politika), oran(enf_bekl), oran(tufe)
    g0 = enf_bekl or tufe
    if (K_OLAGAN if olagan is None else olagan) and g0:
        k = (1 + g0) * (1 + REEL_FAIZ) - 1 + RISK_PRIMI
        k_metin = (f"enflasyon beklentisi %{g0 * 100:.1f}".replace(".", ",") + f" + %{REEL_FAIZ * 100:.0f} reel faiz + "
                   f"{RISK_PRIMI * 100:.0f} puan risk primi (bugünkü yüksek faiz yerine olağan faiz)")
    elif tahvil:
        k, k_metin = tahvil + RISK_PRIMI, f"10 yıllık tahvil %{tahvil * 100:.1f} + {RISK_PRIMI * 100:.0f} puan risk primi"
    elif politika:
        k, k_metin = politika + RISK_PRIMI, f"politika faizi %{politika * 100:.1f} + {RISK_PRIMI * 100:.0f} puan risk primi"
    else:
        return None
    if enf_bekl:
        g, g_metin = enf_bekl, "12 ay enflasyon beklentisi (TCMB anketi)"
    elif tufe:
        g, g_metin = tufe, "son yıllık enflasyon"
    else:
        return None
    if k - g < MIN_FARK:
        g, g_metin = k - MIN_FARK, g_metin + f", özkaynak maliyetinin en az {MIN_FARK * 100:.0f} puan altına çekildi"
    return {"k": k, "g": g, "k_metin": k_metin, "g_metin": g_metin}


def varsayimlari_getir() -> dict | None:
    """Canlı: borsapy tahvil tablosu ve politika faizi, EVDS dosyasındaki 12 ay enflasyon beklentisi (ağ çağrısı)."""
    import sys
    tahvil = politika = enf = tufe = None
    try:
        import borsapy as bp
        for _, r in bp.bonds().iterrows():
            if str(r.get("maturity", "")).upper() == "10Y":
                tahvil = pd.to_numeric(r.get("yield"), errors="coerce")
    except Exception as e:
        print(f"[uyari] tahvil: {e}", file=sys.stderr)
    if not _sayi(tahvil):
        try:  # doviz.com gösterge 10Y (src/tahvil.py); K_OLAGAN açıkken yalnız bilgi
            from src import tahvil as th
            tahvil = (th.oku().get("10Y") or (None,))[0]
        except Exception as e:
            print(f"[uyari] tahvil doviz.com: {e}", file=sys.stderr)
    if not _sayi(tahvil):
        try:
            # EVDS ağırlıklı ortalama fonlama maliyeti (dosya; yoksa borsapy geçmiş serisi). bp.TCMB().policy_rate
            # tanıda %7 gibi yanlış bir değer döndürdü (14.12.2026), kullanılmaz.
            from src import evds
            p = evds.politika_faizi()
            politika = float(p.dropna().iloc[-1]) if p is not None and len(p.dropna()) else None
        except Exception as e:
            print(f"[uyari] politika: {e}", file=sys.stderr)
    try:
        from src import evds
        if evds.EK_DOSYA.exists():
            d = pd.read_csv(evds.EK_DOSYA, index_col=0)
            if "enf_bekl_12a" in d:
                enf = d["enf_bekl_12a"].dropna().iloc[-1]
    except Exception as e:
        print(f"[uyari] enflasyon beklentisi: {e}", file=sys.stderr)
    if not _sayi(enf):
        try:
            import borsapy as bp
            t = bp.Inflation().tufe(start=(pd.Timestamp.today() - pd.Timedelta(days=400)).date().isoformat())
            tufe = pd.to_numeric(t.sort_index()["YearlyInflation"], errors="coerce").dropna().iloc[-1]
        except Exception as e:
            print(f"[uyari] tüfe: {e}", file=sys.stderr)
    v = varsayimlar(tahvil, politika, enf, tufe)
    if v:
        v["ham"] = {"tahvil": _sayi(tahvil), "politika": _sayi(politika), "enf_bekl": _sayi(enf), "tufe": _sayi(tufe)}
    return v


def modeller(kod: str, evren: pd.DataFrame, fiyat: float, oran: float = 1.0,
             varsayim: dict | None = None, tekrar: dict | None = None) -> tuple[list[dict], list[str]]:
    """adil_aralik biçiminde modeller ve havuz üyeleri. oran: tekrarlayan / son 12 ay kâr (tek seferlik yoksa 1).
    varsayim: `varsayimlar` çıktısı (k, g); kendi grubu yetmeyen banka dışı finans şirketinde gerekçeli PD/DD için."""
    r = evren.loc[kod]
    uyeler = havuz(evren, kod)
    ad = havuz_adi(evren, kod, uyeler)
    sonuc = []
    oran = oran if oran and oran > 0 else None
    pddd, roe, fk = _sayi(r.get("pddd")), _sayi(r.get("roe")), _sayi(r.get("fk"))
    # Çarpanlar kendi hesap fiyatıyla; bugünkü fiyata ölçekle (eder_denetimi 15.12.2026: bizim hesapladığımız oranda
    # sabah koşusunun piyasa değeri, yoksa tarama ekranı fiyatı; src/fiyat_olcek.py)
    olcek = fiyat_olcek.olcekler(r, fiyat)[0] if GEREKCELI else 1.0
    pddd = pddd * olcek if pddd else pddd
    fk = fk * olcek if fk else fk
    roe_t = roe * oran if roe is not None and oran else None
    pdg = _sayi(r.get("piyasa_degeri_mn_tl"))
    if ROE_GUNCEL and tekrar and tekrar.get("ceyrekler") and pdg and pdg > 0 and pddd and pddd > 0:
        # finans_adil_k_olagan ek: tek seferlik kâr özkaynağı da büyüttü; ROE × oran ortalama (eski, küçük) özkaynağa
        # göre kalıyordu (KTLEV %149 × 0,37 = %55, bugünkü özkaynağa göre ≈ %42). PD/DD ile aynı piyasa değeri.
        ozk = pdg * 1e6 / (pddd / olcek if olcek else pddd)
        roe_t = float(tekrar["tekrarlayan"]) / ozk if ozk > 0 else roe_t
    gerekceli = GEREKCELI and evren["sektor"].get(kod) != BANKA and not kendi_grubu_yeter(evren, kod)
    if gerekceli:
        reel = REEL and evren["sektor"].get(kod) in REEL_GRUPLAR
        if reel and pddd and pddd > 0 and roe_t and roe_t >= ROE_MIN and varsayim:
            # finans_adil_reel: TMS 29 uygulayan şirkette ROE enflasyondan arındırılmıştır; reel k ile, reel büyüme 0
            k, g = varsayim["k"], varsayim["g"]
            kr = [reel_k(kk, g) for kk in (k + K_BANT, k, k - K_BANT)]
            bant = [reel_pddd(roe_t, x) for x in kr]
            if all(bant):
                sonuc.append({"model": "Gerekçeli PD/DD (reel)", "simdi": pddd, "bant": tuple(bant), "hedef": bant[1],
                              "fiyatlar": [fiyat * h / pddd for h in bant], "roe": roe_t, "roe_ham": roe,
                              "varsayim": varsayim,
                              "kaynak": (f"şirketin kendi özkaynak kârlılığı (enflasyon muhasebeli, reel) %{roe_t * 100:.0f}; "
                                         f"PD/DD = ROE / reel özkaynak maliyeti, reel k %{kr[1] * 100:.1f} = "
                                         f"(1 + k %{k * 100:.1f}) / (1 + enflasyon %{g * 100:.1f}) − 1 ({varsayim['k_metin']}; "
                                         f"{varsayim['g_metin']}), reel büyüme 0; bant k ± {K_BANT * 100:.0f} puan"),
                              "sektor_simdi": None})
        elif pddd and pddd > 0 and roe_t and varsayim:
            k, g = varsayim["k"], varsayim["g"]
            bant = [gerekceli_pddd(roe_t, kk, g) for kk in (k + K_BANT, k, k - K_BANT)]
            if all(bant):
                sonuc.append({"model": "Gerekçeli PD/DD", "simdi": pddd, "bant": tuple(bant), "hedef": bant[1],
                              "fiyatlar": [fiyat * h / pddd for h in bant], "roe": roe_t, "roe_ham": roe,
                              "varsayim": varsayim,
                              "kaynak": (f"şirketin kendi özkaynak kârlılığı; (ROE − g) / (k − g), özkaynak maliyeti k "
                                         f"%{k * 100:.1f} ({varsayim['k_metin']}), büyüme g %{min(g, k - MIN_FARK) * 100:.1f} "
                                         f"({varsayim['g_metin']}); bant k ± {K_BANT * 100:.0f} puan"),
                              "sektor_simdi": None})
    elif pddd and pddd > 0 and roe_t and roe_t >= ROE_MIN:
        oranlar = []
        for u in uyeler:
            pu, ru = _sayi(evren.loc[u].get("pddd")), _sayi(evren.loc[u].get("roe"))
            if pu and 0 < pu <= PDDD_UST and ru and ru >= ROE_MIN:
                oranlar.append(pu / ru)
        if len(oranlar) >= HAVUZ_MIN:
            a, o, u_ = (float(np.percentile(oranlar, q)) * roe_t for q in (25, 50, 75))
            sonuc.append({"model": "PD/DD–ROE", "simdi": pddd, "bant": (a, o, u_), "hedef": o,
                          "fiyatlar": [fiyat * h / pddd for h in (a, o, u_)], "roe": roe_t, "roe_ham": roe,
                          "kaynak": f"{ad}: {len(oranlar)} şirketin bugünkü PD/DD'si ve özkaynak kârlılığı",
                          "sektor_simdi": None})
    fk_t = fk / oran if fk and fk > 0 and oran else None
    if fk_t and fk_t <= FK_UST * 3:
        es = [_sayi(evren.loc[u].get("fk")) for u in uyeler]
        es = [v for v in es if v and 0 < v <= FK_UST]
        if len(es) >= HAVUZ_MIN:
            a, o, u_ = (float(np.percentile(es, q)) for q in (25, 50, 75))
            sonuc.append({"model": "F/K (tekrarlayan kâr)", "simdi": fk_t, "bant": (a, o, u_), "hedef": o,
                          "fiyatlar": [fiyat * h / fk_t for h in (a, o, u_)],
                          "kaynak": f"{ad}: {len(es)} şirketin bugünkü F/K'sı", "sektor_simdi": None})
    return sonuc, uyeler


def tek_seferlik_metni(t: dict | None) -> str | None:
    if not t or not t.get("ceyrekler"):
        return None
    parcalar = [f"{d} ({_mlr(k)}, olağan çeyrek {_mlr(o)})" for d, k, o in t["ceyrekler"]]
    return (f"Olağan dışı yüksek çeyrek kârı: {', '.join(parcalar)}. Bu fazlalık tek seferlik sayıldı; adil değer "
            f"tekrarlayan kârla hesaplandı (son 12 ay {_mlr(t['yillik'])}, tekrarlayan {_mlr(t['tekrarlayan'])}).")


def _mlr(v: float) -> str:
    return f"{v / 1e9:,.1f} mlr TL".replace(",", "X").replace(".", ",").replace("X", ".")
