"""Temel bilgi ekranları (yalnızca bilgi; tarama skorunu veya kararı ETKİLEMEZ).

- ozet(info, bilanco_q, gelir_q): F/K, PD/DD, FD/FAVÖK, piyasa değeri, defter değeri, ödenmiş sermaye,
  fiili dolaşım oranı, hisse başı kâr.
- gelir_serileri(gelir_q): çeyreklik satış, brüt kâr, esas faaliyet kârı, FAVÖK, net kâr + yıllıklandırılmış
  (son 4 çeyrek toplamı).
- akis(gelir_q): son 4 çeyrekte hasılattan net kâra adımlar (şelale grafiği için).
- karne(bilanco_q, gelir_q, nakit_q): kârlılık, büyüme, nakit akışı, borçluluk/likidite, verimlilik,
  varlık kalitesi için 1–5 puan ve açıklama.
- sektor_sirasi(kod, evren_df): ROE, F/K, PD/DD, net marj için sektör içi sıra.

Mali tablolar borsapy / İş Yatırım biçimindedir: satırlar kalem adı, sütunlar dönem (en yeni ilk sütunda).
Çeyreklik gelir ve nakit akışı kalemleri kaynakta yıl başından birikimlidir (Q3 = 9 aylık); burada
`ceyreklestir` ile her çeyreğin kendi tutarına çevrilir. Bilanço kalemleri o tarihteki bakiyedir.
"""
from __future__ import annotations

import pandas as pd

from src import tms29
from src.sirket_raporu import _bol, _sayi, ceyreklestir, donem_coz, kalem

# Sonrakiler: banka, finans şirketi (katılım/tasarruf finansman, leasing, faktoring), sigorta
SATIS = ("Satış Gelirleri", "Hasılat", "FAALİYET GELİRLERİ/GİDERLERİ TOPLAMI", "ESAS FAALİYET GELİRLERİ",
         "Kazanılmış Primler")
SATIS_MALIYETI = ("Satışların Maliyeti (-)", "Satışların Maliyeti")
BRUT = ("Ticari Faaliyetlerden Brüt Kar (Zarar)", "Brüt Kar (Zarar)", "BRÜT KAR (ZARAR)", "Brüt Kar")
ESAS_FAALIYET = ("FAALİYET KARI (ZARARI)", "Esas Faaliyet Karı (Zararı)", "Esas Faaliyet Karı",
                 "NET FAALİYET KARI/ZARARI", "NET FAALİYET K/Z", "Genel Teknik Bölüm Dengesi")
NET_FAALIYET = ("Net Faaliyet Kar/Zararı",)
AMORTISMAN = ("Amortisman Giderleri",)
NET_KAR = ("Ana Ortaklık Payları", "DÖNEM KARI (ZARARI)", "Net Dönem Karı",
           "SÜRDÜRÜLEN FAALİYETLER DÖNEM KARI/ZARARI", "Grubun Karı/Zararı", "Dönem Net Kar")
OZKAYNAK = ("Özkaynaklar", "Özsermaye Toplamı")
FAALIYET_GIDERLERI = ("Pazarlama, Satış ve Dağıtım Giderleri (-)", "Genel Yönetim Giderleri (-)",
                      "Araştırma ve Geliştirme Giderleri (-)")
ISLETME_NAKIT = ("İşletme Faaliyetlerinden Kaynaklanan Net Nakit", "İşletme Faaliyetlerinden Nakit Akışları",
                 "İşletme Faaliyetlerinden", "Esas Faaliyetlerden Kaynaklanan Net Nakit")


def _seri(df: pd.DataFrame | None, adaylar: tuple[str, ...], akim: bool = True) -> list[float | None]:
    """Kalemin dönem dönem değerleri (en yeni ilk). akim=True: gelir/nakit kalemi, çeyreğe çevrilir."""
    if df is None or df.empty:
        return []
    ham = [kalem(df, *adaylar, sutun=i) for i in range(len(df.columns))]
    return ceyreklestir(ham, df.columns, bool(df.attrs.get("nominal"))) if akim else ham


def _birikimli(df: pd.DataFrame | None, adaylar: tuple[str, ...]) -> dict:
    """Kaynaktaki birikimli değerler {'2024Q3': 9 aylık}. Sütunlar çeyrek değilse boş."""
    if df is None or df.empty:
        return {}
    seri = {}
    for i, c in enumerate(df.columns):
        d = donem_coz(c)
        if d is None:
            return {}
        seri[tms29.anahtar(*d)] = kalem(df, *adaylar, sutun=i)
    if df.attrs.get("nominal"):
        seri["_nominal"] = True
    return seri


def _son12(df: pd.DataFrame | None, adaylar: tuple[str, ...], bas: int = 0) -> float | None:
    """Son 12 ay (bas. sütundaki çeyrek itibarıyla). TMS 29 döneminde bileşenler aynı dönem sonu TL'sine
    çevrilir (tms29.ttm); dört tek çeyreği toplamak farklı tarihlerin TL'sini toplardı. Hesaplanamazsa
    eski yönteme (dört tek çeyreğin toplamı) düşer."""
    if df is not None and not df.empty and len(df.columns) > bas:
        d = donem_coz(df.columns[bas])
        seri = _birikimli(df, adaylar)
        if d is not None and seri:
            v = tms29.ttm(seri, *d)
            if v is not None:
                return float(v)
    return _ttm(_seri(df, adaylar), bas)


def _ttm(degerler: list[float | None], bas: int = 0) -> float | None:
    parca = degerler[bas:bas + 4]
    if len(parca) < 4 or any(v is None for v in parca):
        return None
    return float(sum(parca))


# ---------------------------------------------------------------- gelir tablosu

def gelir_serileri(gelir_q: pd.DataFrame | None) -> pd.DataFrame:
    """Satır: dönem (eskiden yeniye). Sütunlar: satis, brut_kar, esas_faaliyet, favok, net_kar ve *_yillik."""
    if gelir_q is None or gelir_q.empty:
        return pd.DataFrame()
    satis = _seri(gelir_q, SATIS)
    brut = _seri(gelir_q, BRUT)
    esas = _seri(gelir_q, ESAS_FAALIYET)
    net_f = _seri(gelir_q, NET_FAALIYET)
    amort = _seri(gelir_q, AMORTISMAN)
    net = _seri(gelir_q, NET_KAR)
    favok = []
    for i in range(len(gelir_q.columns)):
        taban = net_f[i] if net_f and net_f[i] is not None else (esas[i] if esas else None)
        a = amort[i] if amort else None
        favok.append(None if taban is None else taban + abs(a or 0.0))
    df = pd.DataFrame({"satis": satis, "brut_kar": brut, "esas_faaliyet": esas, "favok": favok, "net_kar": net},
                      index=[str(c) for c in gelir_q.columns]).iloc[::-1]
    adaylar = {"satis": (SATIS,), "brut_kar": (BRUT,), "esas_faaliyet": (ESAS_FAALIYET,), "net_kar": (NET_KAR,)}
    for c in list(df.columns):
        df[f"{c}_yillik"] = df[c].rolling(4, min_periods=4).sum()
        if c in adaylar:  # TMS 29: son 12 ay birikimli rakamlardan, aynı TL birimiyle (tms29.ttm)
            seri = _birikimli(gelir_q, *adaylar[c])
            for donem in df.index:
                d = donem_coz(donem)
                v = tms29.ttm(seri, *d) if d and seri else None
                if v is not None and not pd.isna(df.at[donem, f"{c}_yillik"]):
                    df.at[donem, f"{c}_yillik"] = v
    return df.dropna(how="all", subset=["satis", "net_kar"])


def akis(gelir_q: pd.DataFrame | None) -> list[dict]:
    """Son 4 çeyrek toplamı: hasılat → brüt kâr → faaliyet kârı → net kâr adımları.

    Her adım: {ad, deger, tur: "toplam" | "artis" | "azalis"}. Hesaplanamazsa boş liste.
    """
    hasilat = _son12(gelir_q, SATIS)
    brut = _son12(gelir_q, BRUT)
    net = _son12(gelir_q, NET_KAR)
    if hasilat is None or brut is None or net is None:
        return []
    faaliyet = _son12(gelir_q, NET_FAALIYET) or _son12(gelir_q, ESAS_FAALIYET)
    adimlar = [{"ad": "Hasılat", "deger": hasilat, "tur": "toplam"},
               {"ad": "Satış maliyeti", "deger": brut - hasilat, "tur": "azalis" if brut <= hasilat else "artis"},
               {"ad": "Brüt kâr", "deger": brut, "tur": "toplam"}]
    if faaliyet is not None:
        adimlar += [{"ad": "Faaliyet giderleri", "deger": faaliyet - brut,
                     "tur": "azalis" if faaliyet <= brut else "artis"},
                    {"ad": "Faaliyet kârı", "deger": faaliyet, "tur": "toplam"}]
    onceki = faaliyet if faaliyet is not None else brut
    adimlar += [{"ad": "Diğer + vergi", "deger": net - onceki, "tur": "azalis" if net <= onceki else "artis"},
                {"ad": "Net kâr", "deger": net, "tur": "toplam"}]
    return adimlar


# ---------------------------------------------------------------- özet kart

def _tam_kalem(df: pd.DataFrame | None, ad: str) -> float | None:
    """Yalnız tam eşleşme (başlayan eşleşme 'Özkaynak Yöntemine Göre...' gibi satırları yakalardı)."""
    from src.sirket_raporu import normalize

    if df is None or df.empty:
        return None
    n = normalize(ad)
    for i, satir in enumerate(df.index):
        if normalize(str(satir)) == n:
            return _sayi(df.iloc[i, 0])
    return None


def ozet(info: dict | None, bilanco_q: pd.DataFrame | None, gelir_q: pd.DataFrame | None) -> dict:
    info = dict(info or {})
    sermaye = kalem(bilanco_q, "Ödenmiş Sermaye")
    ana_ozkaynak = (kalem(bilanco_q, "Ana Ortaklığa Ait Özkaynaklar") or kalem(bilanco_q, *OZKAYNAK)
                    or _tam_kalem(bilanco_q, "Özkaynak"))   # katılım bankası (ALBRK) toplam satırı
    net_ttm = _son12(gelir_q, NET_KAR)
    dolasim = _sayi(info.get("floatShares"))
    if dolasim is not None and dolasim > 1:  # yüzde olarak gelmiş
        dolasim /= 100
    return {
        "fk": _sayi(info.get("trailingPE")),
        "pddd": _sayi(info.get("priceToBook")),
        "fd_favok": _sayi(info.get("enterpriseToEbitda")),
        "piyasa_degeri": _sayi(info.get("marketCap")),
        "odenmis_sermaye": sermaye,
        # BIST'te pay başı nominal 1 TL: pay sayısı ≈ ödenmiş sermaye
        "defter_degeri_hisse": _bol(ana_ozkaynak, sermaye),
        "fiili_dolasim": dolasim,
        "hbk": _bol(net_ttm, sermaye),
        "net_borc": _sayi(info.get("netDebt")),
        "yabanci_payi": _sayi(info.get("foreignRatio")),
        "yil_yuksek": _sayi(info.get("fiftyTwoWeekHigh")),
        "yil_dusuk": _sayi(info.get("fiftyTwoWeekLow")),
    }


def _hucre(satir, ad: str) -> float | None:
    return _sayi(_deger_al(satir, ad)) if satir is not None else None


def kendi_hesabimizla(o: dict, satir) -> dict:
    """Temel kartı değerlerini bizim hesabımızla (src/oranlar.py, evren satırı) değiştirir.

    satir: evren satırı (dict ya da Series). oran_kaynak == 'hesap' ise F/K, PD/DD, FD/FAVÖK bizim TTM hesabımız;
    defter değeri = özkaynak / ödenmiş sermaye, hisse başı kâr = son 12 ay net kâr / ödenmiş sermaye (pay başı
    nominal 1 TL). İş Yatırım (_isy) ve Yahoo (_yahoo) değerleri yalnız kontrol için 'kontrol' altında kalır.
    Hesap yoksa kart değerleri olduğu gibi döner (kaynak 'İş Yatırım')."""
    o = dict(o)
    o["kaynak"] = "İş Yatırım"
    if satir is None or str(_deger_al(satir, "oran_kaynak")) != "hesap":
        return o
    o["kaynak"] = "kendi hesabımız"
    o["son_ceyrek"] = _deger_al(satir, "son_ceyrek")
    for k in ("fk", "pddd", "fd_favok"):
        o[k] = _hucre(satir, k)
    if o.get("piyasa_degeri") is None and _hucre(satir, "piyasa_degeri_mn_tl") is not None:
        o["piyasa_degeri"] = _hucre(satir, "piyasa_degeri_mn_tl") * 1e6   # kartın kaynağı yanıt vermezse evren
    sermaye = o.get("odenmis_sermaye")
    net, oz = _hucre(satir, "net_soy"), _hucre(satir, "ozkaynak")
    if sermaye:
        if oz is not None:
            o["defter_degeri_hisse"] = _bol(oz, sermaye)
        if net is not None:
            o["hbk"] = _bol(net, sermaye)
        elif o.get("hbk") is None and o.get("fk") and o["fk"] > 0 and o.get("piyasa_degeri"):
            o["hbk"] = _bol(_bol(o["piyasa_degeri"], o["fk"]), sermaye)   # F/K'dan geri hesap
    if net is None and o.get("fk") is not None:
        o["fk_kaynagi"] = "İş Yatırım"   # son 12 ay kârımız kurulamadı (eksik çeyrek)
    o["kontrol"] = {k: {"isy": _hucre(satir, f"{k}_isy"), "yahoo": _hucre(satir, f"{k}_yahoo")}
                    for k in ("fk", "pddd")}
    return o


def _deger_al(satir, ad: str):
    try:
        v = satir.get(ad)
    except Exception:
        return None
    return None if v is None or (isinstance(v, float) and v != v) else v


def favok_notu(banka: bool, sektor: str | None) -> str:
    """Temel kartında FD/FAVÖK "Geçerli değil" yazıyorsa nedeni."""
    if banka or sektor in ("Banka", "Sigorta", "Aracı kurum", "Finansal kiralama/faktoring", "Yatırım ortaklığı"):
        return " Banka, sigorta ve finans şirketlerinde FAVÖK tanımlı olmadığı için FD/FAVÖK hesaplanmaz."
    if sektor == "Holding":
        return (" Holdingde FAVÖK banka, sanayi ve enerji iştiraklerinin karışımıdır; FD/FAVÖK yorumlanmaz, "
                "değerleme PD/DD ve iştirak değeriyle yapılır.")
    if sektor == "GYO":
        return " GYO'da kâr büyük ölçüde gayrimenkul değer artışıdır; FD/FAVÖK yorumlanmaz, PD/DD esastır."
    return ""


def kontrol_notu(o: dict, esik: float = 0.10) -> str:
    """Kart altındaki kaynak notu: bizim değer ile İş Yatırım / Yahoo arasında %10'dan büyük fark varsa yazar."""
    if o.get("kaynak") != "kendi hesabımız":
        return "F/K ve PD/DD İş Yatırım'ın hazır değeri (kendi hesabımız bu hisse için yok)."
    q = o.get("son_ceyrek")
    parca = [f"F/K, PD/DD, defter değeri ve hisse başı kâr kendi hesabımız"
             + (f" ({q} bilançosu, son 4 çeyrek kâr)" if q else "") + "."]
    for k, ad in (("fk", "F/K"), ("pddd", "PD/DD")):
        biz = o.get(k)
        for kaynak, kad in (("isy", "İş Yatırım"), ("yahoo", "Yahoo")):
            v = (o.get("kontrol") or {}).get(k, {}).get(kaynak)
            if biz and v and biz > 0 and v > 0 and abs(biz - v) / abs(v) > esik:
                parca.append(f"{ad} {kad}'da {v:.2f}".replace(".", ","))
    if o.get("fk_kaynagi"):
        parca[0] = parca[0].replace("F/K, PD/DD", "PD/DD") + (" F/K İş Yatırım'dan: kaynakta bir yıl önceki çeyrek "
                                                             "eksik olduğu için son 12 ay kârını kuramadık.")
    if len(parca) > 1:
        parca[1] = "Kontrol: " + parca[1]
    return " ".join(parca[:1]) + (" " + ", ".join(parca[1:]) + " (dönem ya da kâr tanımı farkı)." if len(parca) > 1 else "")


# ---------------------------------------------------------------- karne

def _kademe(v: float | None, esikler: tuple[float, float, float, float], ters: bool = False) -> int | None:
    """esikler artan sırada; v büyüdükçe puan artar (ters=True ise azalır). 1..5."""
    if v is None:
        return None
    if ters:
        return 5 - sum(v > e for e in esikler)
    return 1 + sum(v >= e for e in esikler)


def _ort(*puanlar: int | None) -> float | None:
    p = [x for x in puanlar if x is not None]
    return round(sum(p) / len(p), 1) if p else None


def _yuzde(v: float | None) -> str:
    return "–" if v is None else f"%{v * 100:.0f}".replace("%-", "-%")


def _kat(v: float | None) -> str:
    return "–" if v is None else f"{v:.2f}".replace(".", ",")


UYGULANMAZ = "Banka ve finans şirketlerinde bu ölçü uygulanmaz."


def karne(bilanco_q: pd.DataFrame | None, gelir_q: pd.DataFrame | None, nakit_q: pd.DataFrame | None = None,
          banka: bool = False) -> list[dict]:
    """Altı başlıkta 1–5 puan (5 en iyi). Hesaplanamayan başlığın puanı None."""
    satis = _seri(gelir_q, SATIS)
    net = _seri(gelir_q, NET_KAR)
    satis_ttm, satis_ttm_once = _son12(gelir_q, SATIS), _son12(gelir_q, SATIS, 4)
    net_ttm = _son12(gelir_q, NET_KAR)
    ozk = kalem(bilanco_q, "Ana Ortaklığa Ait Özkaynaklar") or kalem(bilanco_q, *OZKAYNAK)
    ozk_once = (kalem(bilanco_q, "Ana Ortaklığa Ait Özkaynaklar", sutun=4)
                or kalem(bilanco_q, *OZKAYNAK, sutun=4))
    varlik = kalem(bilanco_q, "TOPLAM VARLIKLAR", "Toplam Aktifler", "AKTİF TOPLAMI")

    sonuc = []

    # 1) Kârlılık
    marj = _bol(net_ttm, satis_ttm)
    ort_ozk = (ozk + ozk_once) / 2 if ozk and ozk_once else ozk
    roe = _bol(net_ttm, ort_ozk)
    sonuc.append({"ad": "Kârlılık", "puan": _ort(_kademe(marj, (0, 0.05, 0.10, 0.15)) if not banka else None,
                                                _kademe(roe, (0.05, 0.15, 0.25, 0.40))),
                  "aciklama": (f"Özkaynak kârlılığı {_yuzde(roe)} (son 4 çeyrek)" if banka else
                                f"Net marj {_yuzde(marj)}, özkaynak kârlılığı {_yuzde(roe)} (son 4 çeyrek)")})

    # 2) Büyüme (yıllık; Türkiye'de enflasyon yüksek olduğu için eşikler yüksek)
    buyume = _bol(satis_ttm, satis_ttm_once)
    buyume = buyume - 1 if buyume is not None else None
    if buyume is None and len(satis) >= 5 and satis[0] is not None and satis[4]:
        buyume = satis[0] / satis[4] - 1  # son çeyrek, geçen yılın aynı çeyreğine göre
    ozk_buyume = _bol(ozk, ozk_once)
    ozk_buyume = ozk_buyume - 1 if ozk_buyume is not None else None
    sonuc.append({"ad": "Büyüme", "puan": _ort(_kademe(buyume, (0.10, 0.25, 0.40, 0.60)),
                                              _kademe(ozk_buyume, (0.10, 0.25, 0.40, 0.60))),
                  "aciklama": f"{'Gelir' if banka else 'Satış'} büyümesi {_yuzde(buyume)}, özkaynak büyümesi {_yuzde(ozk_buyume)} (yıllık, nominal)"})

    # 3) Nakit akışı
    isletme = _son12(nakit_q, ISLETME_NAKIT)
    if isletme is None and nakit_q is not None and not nakit_q.empty:
        isletme = kalem(nakit_q, *ISLETME_NAKIT)
    donusum = _bol(isletme, net_ttm) if net_ttm and net_ttm > 0 else None
    if banka or isletme is None:
        nakit_puan = None
    elif donusum is not None:
        nakit_puan = _kademe(donusum, (0.3, 0.7, 1.0, 1.2))
    else:
        nakit_puan = 3 if isletme > 0 else 1
    sonuc.append({"ad": "Nakit akışı", "puan": nakit_puan,
                  "aciklama": ("İşletme nakit akışı / net kâr " + _kat(donusum)) if donusum is not None else
                  ("İşletme nakit akışı " + ("pozitif" if isletme and isletme > 0 else "negatif" if isletme else "–"))})

    # 4) Borçluluk / likidite
    if banka:
        sonuc.append({"ad": "Borçluluk / likidite", "puan": None, "aciklama": UYGULANMAZ})
    else:
        borc = kalem(bilanco_q, "Finansal Borçlar", topla=True)
        nakit = kalem(bilanco_q, "Nakit ve Nakit Benzerleri")
        fy = kalem(bilanco_q, "Finansal Yatırımlar") or 0.0
        net_borc = borc - (nakit or 0) - fy if borc is not None else None
        favok_ttm = None
        gs = gelir_serileri(gelir_q)
        if not gs.empty and gs["favok_yillik"].notna().any():
            favok_ttm = float(gs["favok_yillik"].dropna().iloc[-1])
        nb_favok = _bol(net_borc, favok_ttm) if favok_ttm and favok_ttm > 0 else None
        cari = _bol(kalem(bilanco_q, "Dönen Varlıklar"), kalem(bilanco_q, "Kısa Vadeli Yükümlülükler"))
        if net_borc is not None and net_borc <= 0:
            borc_puan = 5
        else:
            borc_puan = _kademe(nb_favok, (1.0, 2.0, 3.5, 5.0), ters=True)
        sonuc.append({"ad": "Borçluluk / likidite", "puan": _ort(borc_puan, _kademe(cari, (1.0, 1.2, 1.5, 2.0))),
                      "aciklama": ("Net nakit" if net_borc is not None and net_borc <= 0 else f"Net borç/FAVÖK {_kat(nb_favok)}")
                      + f", cari oran {_kat(cari)}"})

    # 5) Verimlilik
    devir = _bol(satis_ttm, varlik)
    sonuc.append({"ad": "Verimlilik", "puan": None if banka else _kademe(devir, (0.3, 0.6, 1.0, 1.5)),
                  "aciklama": UYGULANMAZ if banka else f"Aktif devir hızı {_kat(devir)} (yıllık satış / toplam varlık)"})

    # 6) Varlık kalitesi
    soyut = sum(v for v in (kalem(bilanco_q, "Şerefiye"), kalem(bilanco_q, "Maddi Olmayan Duran Varlıklar")) if v)
    soyut_pay = _bol(soyut, varlik) if varlik else None
    sonuc.append({"ad": "Varlık kalitesi", "puan": None if banka else _kademe(soyut_pay, (0.05, 0.10, 0.20, 0.35), ters=True),
                  "aciklama": UYGULANMAZ if banka else f"Şerefiye + maddi olmayan varlıklar toplam varlığın {_yuzde(soyut_pay)}'i"})
    return sonuc


KARNE_EN_AZ = 3  # genel puan için en az bu kadar başlık hesaplanmış olmalı


def hesaplanan_baslik(maddeler: list[dict]) -> int:
    return sum(1 for m in maddeler if m["puan"] is not None)


def genel_karne_puani(maddeler: list[dict]) -> float | None:
    """Başlıkların ortalaması. Eksik veriyle yanıltıcı (ör. 2 başlıktan 5/5) olmasın diye
    KARNE_EN_AZ başlıktan azı hesaplanabildiyse None."""
    if hesaplanan_baslik(maddeler) < KARNE_EN_AZ:
        return None
    return _ort(*[m["puan"] for m in maddeler])


# ---------------------------------------------------------------- sektör içi sıra

SIRA_OLCULERI = [("roe", "Özkaynak kârlılığı", False), ("net_marj", "Net marj", False),
                 ("fk", "F/K (düşük iyi)", True), ("pddd", "PD/DD (düşük iyi)", True)]


def sektor_sirasi(kod: str, evren_df: pd.DataFrame | None) -> dict:
    """Evren verisinden sektör içi sıra: {"sektor": ad, "olcular": [{ad, sira, toplam, deger}]}."""
    if evren_df is None or evren_df.empty or kod not in evren_df.index or "sektor_grubu" not in evren_df:
        return {"sektor": None, "olcular": []}
    sektor = evren_df.at[kod, "sektor_grubu"]
    if not isinstance(sektor, str):
        return {"sektor": None, "olcular": []}
    grup = evren_df[evren_df["sektor_grubu"] == sektor]
    olcular = []
    for sutun, ad, dusuk_iyi in SIRA_OLCULERI:
        if sutun not in grup:
            continue
        s = pd.to_numeric(grup[sutun], errors="coerce").dropna()
        if dusuk_iyi:
            s = s[s > 0]
        elif sutun == "roe" and "pddd" in grup:      # özkaynağı eksi şirketin kârlılık oranı anlamsız (NETAS, 28.12.2026)
            s = s[~(pd.to_numeric(grup["pddd"], errors="coerce").loc[s.index] <= 0)]
        if kod not in s.index or len(s) < 5:   # 5'ten az şirkette sıra yanıltıcı (TTKOM analizi, 12.12.2026)
            continue
        sira = int(s.rank(ascending=dusuk_iyi, method="min")[kod])
        olcular.append({"ad": ad, "sira": sira, "toplam": int(len(s)), "deger": float(s[kod])})
    return {"sektor": sektor, "olcular": olcular}
