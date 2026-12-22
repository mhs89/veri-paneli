"""Temel skor ve finansal göstergelerin geçmiş testi (2020-2025 referans, 2026 ayrı kontrol).

Soru: "Bilançosu güçlü, ucuz hisseleri o gün bilinen verilerle seçseydik 6 ve 12 ayda enflasyonu yener miydik?"

Her test tarihinde YALNIZCA o gün bilinenler kullanılır:
- Evren: o tarihteki 26 haftalık işlem hacmine göre en likit 100 hisse (bugünkü endeks bileşimi kullanılmaz).
- Bilanço: o tarihte açıklanmış son çeyrek (çeyrek sonu + 75 gün, yıllık + 100 gün). İş Yatırım mali tabloları.
- Fiyat: o günkü kapanış; alım bir sonraki işlem gününün açılışı.

Ölçülen göstergeler (hepsi raporlanır; sonuca bakıp seçilmez):
  Değerleme: F/K, PD/DD, FD/FAVÖK, serbest nakit akışı verimi
  Kârlılık: ROE, ROIC
  Kâr kalitesi: nakit dönüşümü (faaliyet nakit akışı / net kâr), tahakkuk oranı, esas faaliyet payı
               (faaliyet kârı / vergi öncesi kâr; finansal ve parasal kazançla şişen kârı ayırır)
  Bilanço: net borç / FAVÖK, cari oran
  Eğilim: brüt marj ve FAVÖK marjı değişimi (son 12 ay, bir yıl öncesine göre)
  Piotroski F-skor (8 kriter; pay ihracı kriteri bedelsizle karıştığı için yok)
  Fiyat: 6 aylık göreceli güç, oynaklık
Enflasyon muhasebesi (TMS 29, 2023 yıl sonundan itibaren) etkisi: her gösterge 2024 öncesi ve sonrası ayrı ölçülür.

Bileşik skorlar (önceden tanımlı, ikisi de raporlanır):
  A. Mevcut skor: canlı skordaki değerleme, kalite, bilanço, trend, risk grupları ve ağırlıkları
  B. Güçlü finans: değerleme + ROIC + serbest nakit akışı + Piotroski + kâr kalitesi + borç + marj eğilimi

    python -m src.temel_test   -> raporlar/temel_test_<tarih>.md
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ARSIV = KOK / "data" / "mali_arsiv"
ARSIV_SURUM = 3      # 2: 4'lü istek; eski (5'li) arşivde "denendi" sayılıp gelmeyen çeyrekler yeniden istenir
                     # 3: hiç kalemi olmayan arşivler (banka, sigorta, finansman) bir kez yeniden istenir
ISTEK_DONEM = 4      # İş Yatırım mali tablo isteği başına en çok 4 dönem
GECIKME = {1: 75, 2: 75, 3: 75, 4: 100}
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
TMS29_BASLANGIC = (2023, 4)

# Kalem adı (İş Yatırım, sınai şirketler). Eşleşme: baştaki/sondaki boşluk ve büyük/küçük harf yok sayılır.
KALEMLER = {
    "satis": ["Satış Gelirleri"],
    "brut": ["Ticari Faaliyetlerden Brüt Kar (Zarar)", "Brüt Kar (Zarar)", "Brüt Kar"],
    "faaliyet": ["FAALİYET KARI (ZARARI)", "Net Faaliyet Kar/Zararı"],
    "amortisman": ["Amortisman Giderleri"],
    "vergi_oncesi": ["SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ KARI (ZARARI)"],
    "net": ["Dönem Net Kar/Zararı", "SÜRDÜRÜLEN FAALİYETLER DÖNEM KARI/ZARARI", "Net Dönem Karı/Zararı"],
    "cfo": ["İşletme Faaliyetlerinden Kaynaklanan Net Nakit"],
    "capex": ["Sabit Sermaye Yatırımları"],
    "fcf": ["Serbest Nakit Akım"],
    "varlik": ["TOPLAM VARLIKLAR"],
    "donen": ["Dönen Varlıklar"],
    "kvy": ["Kısa Vadeli Yükümlülükler"],
    "nakit": ["Nakit ve Nakit Benzerleri"],
    "fin_borc": ["Finansal Borçlar"],            # kısa + uzun vadeli (aynı ad iki kez geçer, toplanır)
    "ozkaynak": ["Ana Ortaklığa Ait Özkaynaklar", "Özkaynaklar"],
}
# Banka (UFRS), sigorta ve finansman (XI_29K) tablolarında ana kalemler farklı adla ve numaralı gelir
# (src/oranlar.py KALEMLER ile aynı adlar). Tam ad bulunamazsa bu adlarla BAŞLAYAN ilk satır alınır.
FINANS_KALEMLER = {
    "net": ["23.1 grubun karı", "xxiii. net dönem karı", "xxv. net dönem karı", "n- dönem net karı veya zararı",
            "3- dönem net kar veya zararı", "dönem net karı", "net dönem karı (zararı)"],
    "ozkaynak": ["xvi. özkaynaklar", "özsermaye toplamı"],
    "vergi_oncesi": ["xv. sürdürülen faaliyetler vergi öncesi k/z", "x. sürdürülen faaliyetler vergi öncesi k/z"],
}
AKIS = {"satis", "brut", "faaliyet", "amortisman", "vergi_oncesi", "net", "cfo", "capex", "fcf"}  # yıl başından birikimli
TOPLANAN = {"fin_borc"}

# Gösterge: (açıklama, yüksek değer iyi mi)
GOSTERGELER = {
    "fk": ("F/K (düşük iyi)", False),
    "pddd": ("PD/DD (düşük iyi)", False),
    "fd_favok": ("FD/FAVÖK (düşük iyi)", False),
    "fcf_verimi": ("Serbest nakit akışı verimi", True),
    "roe": ("ROE", True),
    "roic": ("ROIC", True),
    "nakit_donusumu": ("Nakit dönüşümü (FNA / net kâr)", True),
    "tahakkuk": ("Tahakkuk oranı (düşük iyi)", False),
    "esas_faaliyet_payi": ("Esas faaliyet payı (faaliyet kârı / vergi öncesi kâr)", True),
    "net_borc_favok": ("Net borç / FAVÖK (düşük iyi)", False),
    "cari_oran": ("Cari oran", True),
    "brut_marj_degisim": ("Brüt marj eğilimi (1 yıllık değişim)", True),
    "favok_marj_degisim": ("FAVÖK marjı eğilimi (1 yıllık değişim)", True),
    "piotroski": ("Piotroski F-skor (0-8)", True),
    "reel_kar_degisim": ("Reel net kâr değişimi (son 12 ay, bir yıl öncesine göre)", True),
    "gg26": ("6 aylık göreceli güç (momentum)", True),
    "oynaklik": ("Oynaklık (düşük iyi)", False),
}


# ----------------------------------------------------------------- yardımcılar
def _norm(m: str) -> str:
    return str(m).replace("İ", "i").replace("I", "ı").lower().replace("i̇", "i").strip()


def ceyrek_sonu(y: int, c: int) -> date:
    return {1: date(y, 3, 31), 2: date(y, 6, 30), 3: date(y, 9, 30), 4: date(y, 12, 31)}[c]


def aciklanmis_son_ceyrek(t: date) -> tuple[int, int]:
    y, c = t.year, 4
    while ceyrek_sonu(y, c) + timedelta(days=GECIKME[c]) > t:
        c -= 1
        if c == 0:
            y, c = y - 1, 4
    return y, c


def onceki(y: int, c: int, n: int = 1) -> tuple[int, int]:
    for _ in range(n):
        y, c = (y, c - 1) if c > 1 else (y - 1, 4)
    return y, c


def anahtar(y: int, c: int) -> str:
    return f"{y}Q{c}"


# ----------------------------------------------------------------- mali tablo
def _gevsek(m: str) -> str:
    return " ".join(str(m).lower().replace("i̇", "i").replace("ı", "i").split())


def kalemleri_ayikla(df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """İş Yatırım tablosundan (satır: kalem adı, sütun: '2024Q3') gereken kalemler."""
    sonuc: dict[str, dict[str, float]] = {}
    if df is None or df.empty:
        return sonuc
    adlar = [_norm(i) for i in df.index]
    for ad, adaylar in KALEMLER.items():
        for aday in adaylar:
            idx = [i for i, a in enumerate(adlar) if a == _norm(aday)]
            if not idx:
                continue
            satirlar = df.iloc[idx if ad in TOPLANAN else idx[:1]].apply(pd.to_numeric, errors="coerce")
            deger = satirlar.sum(min_count=1) if ad in TOPLANAN else satirlar.iloc[0]
            sonuc[ad] = {str(k): float(v) for k, v in deger.dropna().items()}
            break
    gevsek = [_gevsek(i) for i in df.index]   # ı/i farkı yok (Roma rakamları "XXIII." büyük harfle gelir)
    for ad, adaylar in FINANS_KALEMLER.items():
        if ad in sonuc:
            continue
        for aday in adaylar:
            idx = [i for i, a in enumerate(gevsek) if a.startswith(_gevsek(aday))]
            if idx:
                deger = df.iloc[idx[:1]].apply(pd.to_numeric, errors="coerce").iloc[0]
                sonuc[ad] = {str(k): float(v) for k, v in deger.dropna().items()}
                break
    return sonuc


def _iste(getir, kod: str, parca: list[tuple[int, int]], grup: str):
    """parca çeyreklerini ister. İş Yatırım 4'ten az dönemlik isteğe boş tablo döner; yalnız son çeyrek eksikken istek
    tek dönemlik oluyor, 2026Q3 arşive hiç girmiyordu (22.12.2026 provası). İstek önceki çeyreklerle 4'e tamamlanır,
    yalnız istenen çeyrekler alınır: eski rakamların birimi çekim gününe bağlı, arşivdekiler ezilmez."""
    tam = list(parca)
    while len(tam) < ISTEK_DONEM:
        tam.append(onceki(*tam[-1]))
    df = getir(kod, [(y, c * 3) for y, c in tam], grup)
    if df is None or df.empty:
        return df
    istenen = {anahtar(*q) for q in parca}
    return df[[c for c in df.columns if str(c) in istenen]]


def _birlestir(a: dict, b: dict) -> dict:
    for k, v in b.items():
        a.setdefault(k, {}).update(v)
    return a


def mali_veri(kod: str, ceyrekler: list[tuple[int, int]], getir=None, arsiv: Path = ARSIV) -> dict:
    """Kalem -> {'2024Q3': değer}. Arşivde olan çeyrekler tekrar çekilmez. İstekler yeniden eskiye 4'lü
    (İş Yatırım istek başına en çok 4 dönem döndürür)."""
    yol = arsiv / f"{kod}.json"
    veri = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}
    if veri.get("_grup") == "UFRS" and not veri.get("_konsolide_denendi"):
        # Arşivdeki banka/sigorta rakamları solo (UFRS) idi: bir kez konsolide (UFRS_K) ile baştan çekilir,
        # dönemler karışmasın (14.12.2026). Konsolide yoksa yine solo gelir.
        yedek, veri = dict(veri, _konsolide_denendi=True), {"_konsolide_denendi": True}
    else:
        yedek = None
    var = set(veri.get("_ceyrekler", []))
    if veri.get("_surum", 1) < ARSIV_SURUM:
        # Eski sürüm 5'li istiyordu, kaynak 4 dönem döndürünce 5. çeyrek "denendi" diye işaretleniyordu.
        # Yalnızca gerçekten verisi olan çeyrekler "var" sayılır; diğerleri yeniden istenir.
        var = {q for q in var if any(q in v for k, v in veri.items() if not k.startswith("_") and isinstance(v, dict))}
        if not any(isinstance(v, dict) and v for k, v in veri.items() if not k.startswith("_")):
            var = set()   # hiç kalem yok (eski sürüm banka/sigorta adlarını tanımıyordu): hepsini yeniden iste
    eksik = [q for q in ceyrekler if anahtar(*q) not in var]
    if eksik:
        if getir is None:
            from borsapy._providers.isyatirim import get_isyatirim_provider
            p = get_isyatirim_provider()

            def getir(kod, donemler, grup):
                return p._fetch_financial_table(symbol=kod, table_name="GELIR_TABLOSU", financial_group=grup,
                                                periods=donemler)
            gruplar = (p.FINANCIAL_GROUP_INDUSTRIAL, "UFRS_K", p.FINANCIAL_GROUP_BANK, "XI_29K")
        else:
            gruplar = ("XI_29", "UFRS_K", "UFRS", "XI_29K")
        eksik = sorted(eksik, reverse=True)
        alinan = set()
        for grup in gruplar:
            for i in range(0, len(eksik), ISTEK_DONEM):
                parca = eksik[i:i + ISTEK_DONEM]
                try:
                    df = _iste(getir, kod, parca, grup)
                except Exception as e:
                    print(f"[uyari] {kod} mali tablo {parca[0]}..: {type(e).__name__}: {e}", file=sys.stderr)
                    df = None
                k = kalemleri_ayikla(df) if df is not None else {}
                if not k and df is not None and len(parca) > 1:
                    # Toplu istek boş döndüyse dönemleri tek tek dene
                    for q in parca:
                        try:
                            k = _birlestir(k, kalemleri_ayikla(_iste(getir, kod, [q], grup)))
                        except Exception:
                            pass
                _birlestir(veri, k)
                yeni = {q for q in parca if any(anahtar(*q) in v for v in k.values())}
                # Kaynak eski dönemleri sonradan yeniden yazar: rakamın birimi çekim gününe bağlı (src/tms29.py)
                veri.setdefault("_cekim", {}).update({anahtar(*q): date.today().isoformat() for q in yeni})
                alinan |= yeni
            if alinan:
                veri["_grup"] = grup
                break
        if yedek is not None and not alinan:
            # Ağ hatası vb.: hiç veri gelmediyse eski (solo) arşiv korunur, bir dahaki çekimde yine denenmez
            arsiv.mkdir(parents=True, exist_ok=True)
            yol.write_text(json.dumps(yedek, ensure_ascii=False), encoding="utf-8")
            return yedek
        # Hiç veri gelmeyen geçmiş çeyrekler de "denendi" sayılır (tekrar tekrar istenmesin), son 2 çeyrek hariç
        son_iki = set(sorted(ceyrekler)[-2:])
        veri["_surum"] = ARSIV_SURUM
        veri["_ceyrekler"] = sorted(var | {anahtar(*q) for q in alinan}
                                    | {anahtar(*q) for q in eksik if q not in son_iki})
        arsiv.mkdir(parents=True, exist_ok=True)
        yol.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    return veri


# ----------------------------------------------------------------- göstergeler
ESKI_ARSIV_CEKIM = date(2026, 12, 9)   # "_cekim" kaydı olmayan (eski) arşiv rakamlarının alındığı gün


def _seri(v: dict, kalem: str) -> dict:
    """Kalemin dönem değerleri + hangi gün çekildikleri (kayıt birimi için, src/tms29.py)."""
    return {**(v.get(kalem) or {}), "_cekim": v.get("_cekim") or {}}


def _deger(v: dict, kalem: str, y: int, c: int):
    """Bilanço kalemi, o gün bilindiği haliyle (kendi dönem sonu TL'si; kaynak sonradan yeniden yazdıysa geri çevrilir)."""
    from src import tms29

    if (v.get(kalem) or {}).get(anahtar(y, c)) is None:
        return None
    return tms29.kendi_biriminde(_seri(v, kalem), y, c, cekim=ESKI_ARSIV_CEKIM)


def ttm(v: dict, kalem: str, y: int, c: int) -> float | None:
    """Son 12 ay (birikimli veriden): bu yıl birikimli + geçen yıl yıllık − geçen yıl aynı dönem.
    Her bileşen kayıt biriminden (y, c) sonu TL'sine çevrilir (src/tms29.py)."""
    from src import tms29

    return tms29.ttm(_seri(v, kalem), y, c, cekim=ESKI_ARSIV_CEKIM)


def _bol(a, b):
    return a / b if a is not None and b not in (None, 0) and not pd.isna(a) and not pd.isna(b) else None


def reel_kar_degisim(net, net0, simdi: tuple[int, int], once: tuple[int, int]) -> float | None:
    """Son 12 ay net kârın bir yıl önceki son 12 aya göre reel değişimi.

    Bir yıl önceki rakam TÜFE ile bugünün TL'sine çevrilir (TÜFE yüklü değilse nominal kıyas).
    Önceki yıl zarardaysa değişim tanımsızdır (None). Kâr zarara döndüyse -1.
    """
    from src import tms29

    if net is None or net0 is None or pd.isna(net) or pd.isna(net0) or net0 <= 0:
        return None
    if net <= 0:
        return -1.0
    k = tms29.carpan(simdi, once) or 1.0
    return float(net / (net0 * k) - 1)


def gostergeler(v: dict, y: int, c: int, piyasa_degeri: float | None) -> dict:
    """O çeyreğin (açıklanmış) bilançosu ve o günkü piyasa değeriyle göstergeler. Eksik veri None."""
    y0, c0 = onceki(y, c, 4)
    net, net0 = ttm(v, "net", y, c), ttm(v, "net", y0, c0)
    satis, satis0 = ttm(v, "satis", y, c), ttm(v, "satis", y0, c0)
    brut, brut0 = ttm(v, "brut", y, c), ttm(v, "brut", y0, c0)
    faal, faal0 = ttm(v, "faaliyet", y, c), ttm(v, "faaliyet", y0, c0)
    amort, amort0 = ttm(v, "amortisman", y, c), ttm(v, "amortisman", y0, c0)
    favok = faal + abs(amort) if faal is not None and amort is not None else None
    favok0 = faal0 + abs(amort0) if faal0 is not None and amort0 is not None else None
    vo = ttm(v, "vergi_oncesi", y, c)
    cfo = ttm(v, "cfo", y, c)
    fcf = ttm(v, "fcf", y, c)
    if fcf is None and cfo is not None and ttm(v, "capex", y, c) is not None:
        fcf = cfo - abs(ttm(v, "capex", y, c))
    oz, oz0 = _deger(v, "ozkaynak", y, c), _deger(v, "ozkaynak", y0, c0)
    varlik, varlik0 = _deger(v, "varlik", y, c), _deger(v, "varlik", y0, c0)
    borc, borc0 = _deger(v, "fin_borc", y, c), _deger(v, "fin_borc", y0, c0)
    nakit = _deger(v, "nakit", y, c)
    net_borc = borc - nakit if borc is not None and nakit is not None else None
    cari, cari0 = (_bol(_deger(v, "donen", y, c), _deger(v, "kvy", y, c)),
                   _bol(_deger(v, "donen", y0, c0), _deger(v, "kvy", y0, c0)))
    pdg = piyasa_degeri if piyasa_degeri and piyasa_degeri > 0 else None
    oz_ort = (oz + oz0) / 2 if oz and oz0 else oz
    yatirilan = oz + net_borc if oz is not None and net_borc is not None else None

    g = {
        "fk": _bol(pdg, net) if net and net > 0 else None,
        "pddd": _bol(pdg, oz) if oz and oz > 0 else None,
        "fd_favok": _bol(pdg + net_borc, favok) if pdg and net_borc is not None and favok and favok > 0 else None,
        "fcf_verimi": _bol(fcf, pdg),
        "roe": _bol(net, oz_ort) if oz_ort and oz_ort > 0 else None,
        "roic": _bol(faal * 0.75, yatirilan) if faal is not None and yatirilan and yatirilan > 0 else None,
        "nakit_donusumu": _bol(cfo, net) if net and net > 0 else None,
        "tahakkuk": _bol(net - cfo, varlik) if net is not None and cfo is not None else None,
        "esas_faaliyet_payi": (min(max(faal / vo, -2.0), 3.0) if faal is not None and vo and vo > 0 else None),
        "net_borc_favok": _bol(net_borc, favok) if favok and favok > 0 else None,
        "cari_oran": cari,
        "brut_marj_degisim": (_bol(brut, satis) - _bol(brut0, satis0)
                              if None not in (_bol(brut, satis), _bol(brut0, satis0)) else None),
        "favok_marj_degisim": (_bol(favok, satis) - _bol(favok0, satis0)
                               if None not in (_bol(favok, satis), _bol(favok0, satis0)) else None),
        "reel_kar_degisim": reel_kar_degisim(net, net0, (y, c), (y0, c0)),
        "net_kar_ttm": net, "zarar": net is not None and net <= 0,
        "tms29": (y, c) >= TMS29_BASLANGIC,
    }
    # Piotroski (8 kriter): kârlılık 4, borç/likidite 2, verimlilik 2
    roa, roa0 = _bol(net, varlik), _bol(net0, varlik0)
    kriterler = [
        None if roa is None else roa > 0,
        None if cfo is None else cfo > 0,
        None if None in (roa, roa0) else roa > roa0,
        None if None in (cfo, net) else cfo > net,
        None if None in (_bol(borc, varlik), _bol(borc0, varlik0)) else _bol(borc, varlik) < _bol(borc0, varlik0),
        None if None in (cari, cari0) else cari > cari0,
        None if g["brut_marj_degisim"] is None else g["brut_marj_degisim"] > 0,
        None if None in (_bol(satis, varlik), _bol(satis0, varlik0)) else _bol(satis, varlik) > _bol(satis0, varlik0),
    ]
    bilinen = [k for k in kriterler if k is not None]
    g["piotroski"] = float(sum(bilinen)) * 8 / len(bilinen) if len(bilinen) >= 6 else None
    return g


# ----------------------------------------------------------------- fiyat ve evren
def fiyat_ozeti(g: pd.DataFrame, endeks: pd.Series, t: pd.Timestamp) -> dict | None:
    g = g[g.index <= t]
    e = endeks[endeks.index <= t]
    if len(g) < 200 or len(e) < 130:
        return None
    k = g["Close"]
    return {"kapanis": float(k.iloc[-1]),
            "tutar26": float((k * g["Volume"]).tail(126).mean()) if "Volume" in g else np.nan,
            "gg26": float(k.iloc[-1] / k.iloc[-126] - 1) - float(e.iloc[-1] / e.iloc[-126] - 1),
            "getiri26": float(k.iloc[-1] / k.iloc[-126] - 1),
            "ort_ustu": bool(k.iloc[-1] > k.tail(200).mean()),
            "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252))}


def ileri_getiri(g: pd.DataFrame, t: pd.Timestamp, gun: int) -> float | None:
    """t'den sonraki ilk açılışta al, `gun` takvim günü sonraki son kapanışta değerle. Veri yetmezse None."""
    sonra = g[g.index > t]
    if sonra.empty:
        return None
    giris = sonra["Open"].iloc[0] if pd.notna(sonra["Open"].iloc[0]) and sonra["Open"].iloc[0] > 0 else sonra["Close"].iloc[0]
    bit = t + pd.Timedelta(days=gun)
    if g.index[-1] < bit - pd.Timedelta(days=5):
        if g.attrs.get("borsadan_cikti"):
            # Elde tutulurken borsadan çıktı: son fiyattan ayrılış getirisi (src/evren_gecmisi.py)
            from src import evren_gecmisi as eg
            return float(g["Close"].iloc[-1] / giris * (1 + eg.AYRILIS_GETIRISI) - 1)
        return None
    k = g[g.index <= bit]["Close"]
    return float(k.iloc[-1] / giris - 1) if len(k) else None


def seri_getiri(s: pd.Series, t: pd.Timestamp, gun: int) -> float | None:
    s = s.dropna()
    bit = t + pd.Timedelta(days=gun)
    if s.empty or s.index[-1] < bit - pd.Timedelta(days=10):
        return None
    a, b = s[s.index > t], s[s.index <= bit]
    return float(b.iloc[-1] / a.iloc[0] - 1) if len(a) and len(b) else None


def kesit(t: pd.Timestamp, gunluk: dict, endeks: pd.Series, pay: dict, mali: dict, n_likit: int = 100) -> pd.DataFrame:
    """t tarihindeki en likit n hisse için tüm göstergeler."""
    satirlar = []
    for kod, g in gunluk.items():
        f = fiyat_ozeti(g, endeks, t)
        if f:
            satirlar.append({"kod": kod, **f})
    if not satirlar:
        return pd.DataFrame()
    df = pd.DataFrame(satirlar).set_index("kod").sort_values("tutar26", ascending=False).head(n_likit)
    y, c = aciklanmis_son_ceyrek(t.date())
    rows = []
    for kod in df.index:
        pdg = df.at[kod, "kapanis"] * pay.get(kod, np.nan)
        rows.append({"kod": kod, **gostergeler(mali.get(kod) or {}, y, c, None if pd.isna(pdg) else pdg)})
    df = df.join(pd.DataFrame(rows).set_index("kod"))
    df["bilanco"] = anahtar(y, c)
    return df


# ----------------------------------------------------------------- skorlar
def _sira(s: pd.Series, yuksek_iyi: bool) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").rank(pct=True, ascending=yuksek_iyi)


def _grup(df: pd.DataFrame, olcutler: list[tuple[str, bool]], eksik: float = 0.5) -> pd.Series:
    parcalar = [_sira(df[k], yi) for k, yi in olcutler if k in df]
    if not parcalar:
        return pd.Series(eksik, index=df.index)
    return pd.concat(parcalar, axis=1).mean(axis=1).fillna(eksik)


def skor_mevcut(df: pd.DataFrame, agirlik: dict) -> pd.Series:
    """Canlı skorun geçmişte hesaplanabilen kısmı (değerleme, kalite, bilanço, trend, risk), 1-5.
    Canlıdaki veri güvenilirliği kuralı V1 (src/veri_guvenilirligi.py) "uygula" modundaysa burada da uygulanır."""
    from src.veri_guvenilirligi import ESAS_FAALIYET_ESIGI, v1_modu

    if "esas_faaliyet_payi" in df and v1_modu() == "uygula":
        disi = pd.to_numeric(df["esas_faaliyet_payi"], errors="coerce") < ESAS_FAALIYET_ESIGI
        df = df.assign(fk=df["fk"].where(~disi), roe=df["roe"].where(~disi))
    fk = df["fk"].where(df["fk"] > 0)
    deg = _grup(df.assign(fk=fk), [("fk", False), ("pddd", False), ("fd_favok", False)], eksik=0.0)
    kal = _grup(df, [("roe", True), ("nakit_donusumu", True)])
    bil = _grup(df, [("net_borc_favok", False), ("cari_oran", True)])
    trend = (_grup(df, [("gg26", True)]) + df["ort_ustu"].astype(float)) / 2
    risk = _grup(df, [("oynaklik", False)])
    w = {"degerleme": agirlik.get("degerleme", .2), "kalite": agirlik.get("kalite", .2), "bilanco": agirlik.get("bilanco", .15),
         "trend": agirlik.get("trend_goreceli_guc", .15), "risk": agirlik.get("asagi_yon_riski", .1)}
    p = {"degerleme": deg, "kalite": kal, "bilanco": bil, "trend": trend, "risk": risk}
    toplam = sum(p[g] * w[g] for g in w) / sum(w.values())
    skor = 1 + 4 * toplam
    # Tavan: ana gruplardan biri en alt %10'daysa en fazla 3 (canlı kural)
    tavan = (deg <= 0.1) | (kal <= 0.1) | (bil <= 0.1)
    return skor.where(~tavan, skor.clip(upper=3.0))


def skor_guclu_finans(df: pd.DataFrame) -> pd.Series:
    """B: değerleme + nakit üreten, kârlı, borcu makul, marjı iyileşen şirketler. 1-5."""
    fk = df["fk"].where(df["fk"] > 0)
    deg = _grup(df.assign(fk=fk), [("fk", False), ("pddd", False), ("fd_favok", False), ("fcf_verimi", True)], eksik=0.0)
    kal = _grup(df, [("roic", True), ("piotroski", True), ("nakit_donusumu", True), ("esas_faaliyet_payi", True),
                     ("tahakkuk", False)])
    bil = _grup(df, [("net_borc_favok", False), ("cari_oran", True)])
    egilim = _grup(df, [("brut_marj_degisim", True), ("favok_marj_degisim", True)])
    toplam = 0.35 * deg + 0.35 * kal + 0.15 * bil + 0.15 * egilim
    skor = 1 + 4 * toplam
    zayif = (df["zarar"].fillna(False).astype(bool)) | (df["piotroski"].fillna(4) <= 2)
    return skor.where(~zayif, skor.clip(upper=3.0))


def deger_tuzagi(df: pd.DataFrame) -> pd.Series:
    """Ucuz (değerleme en iyi %40) ama kalite zayıf (ROE veya Piotroski en kötü %30)."""
    fk = df["fk"].where(df["fk"] > 0)
    ucuz = _grup(df.assign(fk=fk), [("fk", False), ("pddd", False)], eksik=0.0) >= 0.6
    kalitesiz = (_sira(df["roe"], True) <= 0.3) | (_sira(df["piotroski"], True) <= 0.3)
    return ucuz & kalitesiz.fillna(False)


def dusen_bicak(df: pd.DataFrame) -> pd.Series:
    """Düşen bıçak (ön kayıt 11.12.2026): fiyat 6 ayda endeksin gerisinde VE 200 günlük ortalamanın altında
    VE son 12 ay reel net kâr bir yıl öncesinden düşük. Üçü birden: ucuz göründüğü için seçilip düşmeye devam eden
    hisse (MAVI, 11.12.2026). Veri eksikse bıçak sayılmaz."""
    zayif_fiyat = (pd.to_numeric(df["gg26"], errors="coerce") < 0) & ~df["ort_ustu"].fillna(True).astype(bool)
    kar = pd.to_numeric(df["reel_kar_degisim"], errors="coerce") if "reel_kar_degisim" in df else pd.Series(np.nan, index=df.index)
    return zayif_fiyat & (kar < 0)


def spekulatif(df: pd.DataFrame, skor: pd.Series) -> pd.Series:
    return (df["gg26"] > 1.0) & (skor < 3)


SKORLAR = {"A. Mevcut skor": "skor_a", "B. Güçlü finans": "skor_b", "C. Mevcut skor, düşen bıçak hariç": "skor_c"}
BICAK_HARIC = {"skor_c"}   # bu skorlarda düşen bıçaklar seçilmez


def skorla(df: pd.DataFrame, agirlik: dict) -> pd.DataFrame:
    df = df.copy()
    df["skor_a"] = skor_mevcut(df, agirlik)
    df["skor_b"] = skor_guclu_finans(df)
    df["skor_c"] = df["skor_a"]
    df["deger_tuzagi"] = deger_tuzagi(df)
    df["dusen_bicak"] = dusen_bicak(df)
    return df


def secilenler(df: pd.DataFrame, sutun: str, n: int = 10) -> list[str]:
    uygun = df[~spekulatif(df, df[sutun]) & ~df["deger_tuzagi"]]
    if sutun in BICAK_HARIC and "dusen_bicak" in uygun:
        uygun = uygun[~uygun["dusen_bicak"].astype(bool)]
    return list(uygun[sutun].sort_values(ascending=False).head(n).index)


# ----------------------------------------------------------------- testler
def test_tarihleri(bas: str, bit: str, aylar: tuple[int, ...] = (4, 6, 9, 12), gun: int = 15) -> list[pd.Timestamp]:
    """Bilançoların açıklanmış olduğu tarihler (15 Nisan, Haziran, Eylül, Aralık)."""
    return [pd.Timestamp(y, a, gun) for y in range(pd.Timestamp(bas).year, pd.Timestamp(bit).year + 1)
            for a in aylar if pd.Timestamp(bas) <= pd.Timestamp(y, a, gun) <= pd.Timestamp(bit)]


def gosterge_testi(kesitler: dict[pd.Timestamp, pd.DataFrame], gunluk: dict, enf: pd.Series | None,
                   gun: int = 365) -> pd.DataFrame:
    """Her gösterge için: en iyi %20'lik dilim ile en kötü %20'lik dilimin ileri getirisi."""
    satirlar = []
    for ad, (aciklama, yuksek_iyi) in GOSTERGELER.items():
        kayit = []
        for t, df in kesitler.items():
            s = pd.to_numeric(df.get(ad), errors="coerce").dropna() if ad in df else pd.Series(dtype=float)
            if len(s) < 25:
                continue
            ileri = {k: ileri_getiri(gunluk[k], t, gun) for k in s.index}
            ileri = pd.Series({k: v for k, v in ileri.items() if v is not None})
            s = s.reindex(ileri.index).dropna()
            if len(s) < 25:
                continue
            q = s.rank(pct=True, ascending=yuksek_iyi)
            ust, alt = ileri[q > 0.8], ileri[q <= 0.2]
            e = seri_getiri(enf, t, gun) if enf is not None else None
            kayit.append({"t": t, "ust": ust.mean(), "alt": alt.mean(), "evren": ileri.mean(),
                          "ust_enf": (ust > e).mean() if e is not None else np.nan,
                          "evren_enf": (ileri > e).mean() if e is not None else np.nan,
                          "tms29": bool(df["tms29"].iloc[0]) if "tms29" in df else False})
        if not kayit:
            satirlar.append({"Gösterge": aciklama, "Dönem": 0})
            continue
        k = pd.DataFrame(kayit)
        fark = k["ust"] - k["alt"]
        once, sonra = fark[~k["tms29"]], fark[k["tms29"]]
        satirlar.append({
            "Gösterge": aciklama, "Dönem": len(k),
            "En iyi %20": k["ust"].mean(), "En kötü %20": k["alt"].mean(), "Likit 100 ort.": k["evren"].mean(),
            "Fark": fark.mean(), "Farkın pozitif olduğu dönem": (fark > 0).mean(),
            "Enflasyonu yenen (en iyi %20)": k["ust_enf"].mean(), "Enflasyonu yenen (evren)": k["evren_enf"].mean(),
            "Fark 2024 öncesi": once.mean() if len(once) else np.nan,
            "Fark TMS 29 sonrası": sonra.mean() if len(sonra) else np.nan,
        })
    return pd.DataFrame(satirlar)


def donem_tablosu(kesitler: dict[pd.Timestamp, pd.DataFrame], gunluk: dict, kiyas: dict[str, pd.Series],
                  n: int = 10) -> pd.DataFrame:
    """Her 6 ayda bir: o gün seçilen 10 hisse (A ve B), 6 ve 12 ay sonra getiri; BIST 100, fon, altın, TÜFE."""
    satirlar = []
    for t, df in kesitler.items():
        r = {"Tarih": t.date(), "Bilanço": df["bilanco"].iloc[0]}
        for ad, sutun in SKORLAR.items():
            sec = secilenler(df, sutun, n)
            r[f"{ad} hisseler"] = ", ".join(sec)
            for ufuk, gun in (("6 ay", 182), ("12 ay", 365)):
                g = [ileri_getiri(gunluk[k], t, gun) for k in sec]
                g = [x for x in g if x is not None]
                r[f"{ad} {ufuk}"] = float(np.mean(g)) if len(g) >= max(3, n // 2) else None
        for ufuk, gun in (("6 ay", 182), ("12 ay", 365)):
            tum = [ileri_getiri(gunluk[k], t, gun) for k in df.index]
            tum = [x for x in tum if x is not None]
            r[f"Likit 100 {ufuk}"] = float(np.mean(tum)) if len(tum) > 20 else None
            for ad, s in kiyas.items():
                r[f"{ad} {ufuk}"] = seri_getiri(s, t, gun)
        satirlar.append(r)
    return pd.DataFrame(satirlar)


BICAK_MIN_DONEM = 8       # ön kayıt 11.12.2026: en az 3 bıçağın olduğu en az 8 dönem
BICAK_TUTARLILIK = 0.60   # bıçakların evrenin gerisinde kaldığı dönem payı


def bicak_testi(kesitler: dict[pd.Timestamp, pd.DataFrame], gunluk: dict, gun: int) -> dict:
    """Her tarihte likit evrende düşen bıçakların ileri getirisi ile diğerlerininki (aynı tarih, aynı evren)."""
    kayit = []
    for t, df in kesitler.items():
        if "dusen_bicak" not in df:
            continue
        ileri = pd.Series({k: ileri_getiri(gunluk[k], t, gun) for k in df.index if k in gunluk}, dtype=float).dropna()
        b = df["dusen_bicak"].reindex(ileri.index).fillna(False).astype(bool)
        if b.sum() < 3 or (~b).sum() < 20:
            continue
        kayit.append({"t": t, "bicak": ileri[b].mean(), "diger": ileri[~b].mean(), "adet": int(b.sum())})
    if not kayit:
        return {"donem": 0}
    k = pd.DataFrame(kayit)
    fark = k["bicak"] - k["diger"]
    return {"donem": len(k), "bicak": k["bicak"].mean(), "diger": k["diger"].mean(), "fark": fark.mean(),
            "geride_pay": float((fark < 0).mean()), "ort_adet": float(k["adet"].mean())}


def bicak_karari(b12: dict, b6: dict, donem: pd.DataFrame) -> tuple[bool, list[str]]:
    """Ön kayıtlı karar (config/on_kayit.yaml, 11.12.2026). Döndürür: (geçti mi, gerekçeler)."""
    neden = []
    if b12.get("donem", 0) < BICAK_MIN_DONEM:
        neden.append(f"yeterli dönem yok ({b12.get('donem', 0)} < {BICAK_MIN_DONEM})")
    else:
        if not b12["fark"] < 0:
            neden.append("12 ayda bıçaklar evrenin gerisinde değil")
        if b12["geride_pay"] < BICAK_TUTARLILIK:
            neden.append(f"12 ayda dönemlerin yalnız %{b12['geride_pay']*100:.0f}'inde geride (en az %60 gerekli)")
        if not (b6.get("donem", 0) and b6["fark"] < 0):
            neden.append("6 ayda bıçaklar evrenin gerisinde değil")
    a, c = "A. Mevcut skor", "C. Mevcut skor, düşen bıçak hariç"
    for ufuk in ("6 ay", "12 ay"):
        k = donem[[f"{a} {ufuk}", f"{c} {ufuk}"]].dropna() if f"{c} {ufuk}" in donem else pd.DataFrame()
        if k.empty:
            neden.append(f"{ufuk}: A ve C kıyaslanamadı")
        elif k[f"{c} {ufuk}"].mean() < k[f"{a} {ufuk}"].mean():
            neden.append(f"{ufuk}: filtreli skor (C) mevcut skorun (A) gerisinde")
    return not neden, neden


def bicak_md(b12: dict, b6: dict, donem: pd.DataFrame) -> str:
    gecti, neden = bicak_karari(b12, b6, donem)
    p = ["## Düşen bıçak filtresi (ön kayıt 11.12.2026)", "",
         "Düşen bıçak: fiyat 6 ayda BIST 100'ün gerisinde, 200 günlük ortalamanın altında ve son 12 ay reel net kâr "
         "bir yıl öncesinden düşük. Her 3 ayda bir likit 100 içinde bıçaklar ile diğerlerinin sonraki getirisi kıyaslandı.", "",
         "| Ufuk | Dönem | Ort. bıçak sayısı | Bıçaklar | Diğerleri | Fark | Bıçakların geride kaldığı dönem |",
         "|---|---|---|---|---|---|---|"]
    for ad, b in (("6 ay", b6), ("12 ay", b12)):
        if b.get("donem"):
            p.append(f"| {ad} | {b['donem']} | {b['ort_adet']:.1f} | {_y(b['bicak'])} | {_y(b['diger'])} | "
                     f"{_y(b['fark'])} | {_o(b['geride_pay'])} |")
        else:
            p.append(f"| {ad} | 0 | – | – | – | – | – |")
    p += ["", f"**Karar: {'GEÇTİ' if gecti else 'GEÇMEDİ'}.** " +
          ("Filtre canlı skora eklenebilir (kullanıcı onayıyla)." if gecti else
           "Filtre canlı skoru değiştirmez; yalnız uyarı olarak gösterilebilir. Gerekçe: " + "; ".join(neden) + ".")]
    return "\n".join(p)


# ----------------------------------------------------------------- dürüstlük kontrolleri
def durustluk(kesitler: dict[pd.Timestamp, pd.DataFrame], donem: pd.DataFrame, gunluk: dict,
              test: str = "temel_test", tufe: str = "TÜFE", n: int = 10, kaydet: bool = True) -> str:
    """Rastgele portföy kıyası (aynı tarih, aynı likit evren, aynı hisse sayısı) ve Deflated Sharpe
    (enflasyon üstü 6 aylık getiriler, denenen tüm kurallar hesaba katılarak). src/dogruluk.py."""
    from src import dogruluk as dg

    evren: dict = {}
    for ufuk, gun in (("6 ay", 182), ("12 ay", 365)):
        for t, df in kesitler.items():
            ileri = {k: ileri_getiri(gunluk[k], t, gun) for k in df.index if k in gunluk}
            evren[(t, ufuk)] = pd.Series({k: v for k, v in ileri.items() if v is not None}, dtype=float)
    return dg.durustluk_bolumu(test, donem, list(SKORLAR), evren, tufe=tufe, n=n, kaydet=kaydet)


# ----------------------------------------------------------------- rapor
def _y(v) -> str:
    return "–" if v is None or pd.isna(v) else f"%{v*100:+.0f}"


def _o(v) -> str:
    return "–" if v is None or pd.isna(v) else f"%{v*100:.0f}"


def donem_md(t: pd.DataFrame, ufuk: str, kiyas: list[str]) -> str:
    bas = ["Tarih", *SKORLAR, "Likit 100", *kiyas]
    satirlar = ["| " + " | ".join(bas) + " |", "|" + "---|" * len(bas)]
    for _, r in t.iterrows():
        h = [str(r["Tarih"])] + [_y(r.get(f"{a} {ufuk}")) for a in [*SKORLAR, "Likit 100", *kiyas]]
        satirlar.append("| " + " | ".join(h) + " |")
    return "\n".join(satirlar)


def ozet_satiri(t: pd.DataFrame, ad: str, ufuk: str, tufe: str, bist: str) -> str:
    k = t[[f"{ad} {ufuk}", f"{tufe} {ufuk}", f"{bist} {ufuk}"]].dropna()
    if k.empty:
        return f"- **{ad}, {ufuk}:** sonuçlanmış dönem yok."
    e = (k[f"{ad} {ufuk}"] > k[f"{tufe} {ufuk}"]).sum()
    b = (k[f"{ad} {ufuk}"] > k[f"{bist} {ufuk}"]).sum()
    return (f"- **{ad}, {ufuk}:** {len(k)} dönemin {e}'inde enflasyonu, {b}'inde BIST 100'ü yendi; "
            f"ortalama {_y(k[f'{ad} {ufuk}'].mean())} (TÜFE ort. {_y(k[f'{tufe} {ufuk}'].mean())}, "
            f"BIST 100 ort. {_y(k[f'{bist} {ufuk}'].mean())}).")


def gosterge_md(g: pd.DataFrame) -> str:
    t = g.copy()
    for c in t.columns:
        if c in ("Gösterge", "Dönem"):
            continue
        t[c] = t[c].map(_o if ("yenen" in c or "pozitif" in c) else _y)
    return t.to_markdown(index=False)


def rapor(gosterge_ref: pd.DataFrame, gosterge_6ay: pd.DataFrame, donem: pd.DataFrame, oos: pd.DataFrame,
          kiyas: list[str], kapsama: dict, tufe: str = "TÜFE", bist: str = "BIST 100",
          durustluk_md: str = "", kilit_md: str = "", bicak: str = "") -> str:
    from src import evren_gecmisi, tms29

    p = [f"# Temel skor ve finansal göstergelerin geçmiş testi ({date.today():%d.%m.%Y})", "",
         "Her tarihte yalnızca **o gün açıklanmış bilanço** ve o günkü fiyat kullanıldı; evren o tarihteki en likit "
         "100 hisse. Alım ertesi işlem gününün açılışında. Temettü hariç. Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "",
         f"Bilanço verisi alınabilen hisse-dönem oranı: **%{kapsama.get('oran', 0)*100:.0f}** "
         f"({kapsama.get('hisse', 0)} hisse, {kapsama.get('donem', 0)} test tarihi).", "",
         "## 1. Her 6 ayda bir: o gün sistem ne seçerdi, ne kazandırırdı?", "",
         "A = mevcut skor (canlıdaki değerleme, kalite, bilanço, trend, risk). B = güçlü finans (değerleme + ROIC, "
         "serbest nakit akışı, Piotroski, kâr kalitesi, borç, marj eğilimi). C = A, ayrıca düşen bıçaklar hariç "
         "(aşağıda). Hepsi spekülatif ve değer tuzağı elenerek ilk 10 hisse, eşit ağırlık.", "",
         "### 6 ay sonra", "", donem_md(donem, "6 ay", kiyas), "",
         "### 12 ay sonra", "", donem_md(donem, "12 ay", kiyas), "",
         "### Özet (2020-2025)", ""]
    ref = donem[pd.to_datetime(donem["Tarih"]) <= REFERANS[1]]
    for ad in SKORLAR:
        for ufuk in ("6 ay", "12 ay"):
            p.append(ozet_satiri(ref, ad, ufuk, tufe, bist))
    if durustluk_md:
        p += ["", durustluk_md]
    if bicak:
        p += ["", bicak]
    p += ["", "### Seçilen hisseler", "", "| Tarih | Bilanço | " + " | ".join(SKORLAR) + " |",
          "|---|---|" + "---|" * len(SKORLAR)]
    for _, r in donem.iterrows():
        p.append(f"| {r['Tarih']} | {r['Bilanço']} | " + " | ".join(r[f"{a} hisseler"] or "–" for a in SKORLAR) + " |")
    p += ["", "## 2. Hangi finansal gösterge gerçekten işe yaradı? (2020-2025, 12 ay)", "",
          "Her 3 ayda bir, likit 100 hisse göstergeye göre sıralandı; en iyi %20 ile en kötü %20'nin sonraki "
          "12 aylık getirisi kıyaslandı. **Fark** pozitif ve dönemlerin çoğunda tutarlıysa gösterge işe yarıyor. "
          "Son iki sütun enflasyon muhasebesi (TMS 29) öncesi ve sonrası ayrı.", "",
          gosterge_md(gosterge_ref), "",
          "### Aynı test, 6 ay", "", gosterge_md(gosterge_6ay), ""]
    if oos is not None and len(oos):
        p += ["## 3. Kilitli dönem kontrolü", "", kilit_md, "", "### 6 ay sonra", "",
              donem_md(oos, "6 ay", kiyas), ""]
    elif kilit_md:
        p += ["## 3. Kilitli dönem", "", kilit_md, ""]
    p += ["## Sınırlar", "",
          "- Kurum hedefleri, yabancı akışı ve sektör makro puanı geçmişte bilinmediği için skorda yok.",
          "- Sıralama tüm likit evren içinde (sektör içi değil); bankalarda FAVÖK, marj ve nakit akışı kalemleri yok.",
          "- Piyasa değeri = o günkü düzeltilmiş fiyat × bugünkü pay sayısı (bedelli artırımlarda hafif hata).",
          (f"- Borsadan çıkan {kapsama['cikan']} pay Borsa İstanbul bülten arşivinden evrene eklendi; elde tutulurken "
           f"çıkan pay için son fiyattan %{evren_gecmisi.AYRILIS_GETIRISI*100:.0f} ayrılış getirisi varsayıldı. "
           "Bülten fiyatları bedelsiz/bölünme için yaklaşık düzeltildi."
           if kapsama.get("cikan") else
           "- Borsadan çıkan şirketler veride yok (hayatta kalma yanılgısı; bülten arşivi henüz indirilmedi)."),
          "- 2023 sonrası tablolar enflasyon muhasebeli; 2024 öncesiyle karşılaştırma bu yüzden ayrı verildi.",
          f"- {tms29.durum_notu() or 'TMS 29 dönemi hesaplanmadı.'}",
          "- Göstergeler ve skorlar test öncesinde tanımlandı; sonuçlara bakıp yeniden seçilmedi. Bir göstergeyi "
          "canlı skora eklemek ayrı bir karardır ve 2026 kontrolüyle birlikte değerlendirilmelidir."]
    return "\n".join(p) + "\n"


# ----------------------------------------------------------------- ana akış
def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    import borsapy as bp

    from src import veri
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kurallar = kurallari_oku()
    bugun = pd.Timestamp(date.today())
    kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    gunluk = {}
    for kod in kodlar:
        try:
            g = veri.fiyat_gecmisi(kod, "10y")
            if len(g) > 300:
                gunluk[kod] = g
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    endeks = veri.endeks_gecmisi("XU100", "10y")["Close"]
    from src import evren_gecmisi as eg

    cikan = eg.gunluge_ekle(gunluk, eg.arsiv_oku())   # borsadan çıkanlar (bülten arşivi varsa)
    print(f"[bilgi] borsadan çıkan {len(cikan)} pay evrene eklendi", file=sys.stderr)
    tarihler = test_tarihleri("2020-04-01", (bugun - pd.Timedelta(days=200)).strftime("%Y-%m-%d"))
    alti_ay = [t for t in tarihler if t.month in (6, 12)]

    # Temel veri: herhangi bir test tarihinde en likit 110 içinde olabilecek hisseler
    adaylar: set[str] = set()
    for t in tarihler:
        tutar = {}
        for k, g in gunluk.items():
            gg = g[g.index <= t].tail(126)
            if len(gg) > 60:
                tutar[k] = float((gg["Close"] * gg["Volume"]).mean())
        adaylar |= set(sorted(tutar, key=lambda k: -np.nan_to_num(tutar[k]))[:110])
    son = aciklanmis_son_ceyrek(bugun.date())
    ceyrekler = []
    y, c = 2018, 1
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)

    def pay_sayisi(kod):
        try:
            pd_ = bp.Ticker(kod).info.get("marketCap")
            return kod, (pd_ / float(gunluk[kod]["Close"].iloc[-1])) if pd_ else np.nan
        except Exception:
            return kod, np.nan

    with ThreadPoolExecutor(max_workers=6) as h:
        mali = dict(zip(adaylar, h.map(lambda k: mali_veri(k, ceyrekler), adaylar)))
        pay = dict(h.map(pay_sayisi, adaylar))

    _, _, karsilastirma, _, enflasyon = veri_hazirla({**kurallar["geri_test"], "evren_endeks": "XU030"})
    kiyas = {"BIST 100": endeks}
    for ad, s in karsilastirma.items():
        if ad.startswith("Katılım fonu") or ad == "Gram altın":
            kiyas[ad] = s
    kiyas["TÜFE"] = enflasyon if enflasyon is not None else pd.Series(dtype=float)

    kesitler = {}
    for t in tarihler:
        df = kesit(t, gunluk, endeks, pay, mali)
        if len(df):
            kesitler[t] = skorla(df, kurallar["agirliklar"])
    dolu = [df["fk"].notna().mean() for df in kesitler.values()] if kesitler else [0]
    kapsama = {"oran": float(np.mean(dolu)), "hisse": len(adaylar), "donem": len(kesitler), "cikan": len(cikan)}
    for t, df in kesitler.items():
        print(f"[bilgi] {t.date()} bilanço {df['bilanco'].iloc[0]}: F/K dolu %{df['fk'].notna().mean()*100:.0f}, "
              f"Piotroski dolu %{df['piotroski'].notna().mean()*100:.0f}", file=sys.stderr)

    ref = {t: df for t, df in kesitler.items() if REFERANS[0] <= t <= REFERANS[1]}
    g12 = gosterge_testi(ref, gunluk, kiyas["TÜFE"], 365)
    g6 = gosterge_testi(ref, gunluk, kiyas["TÜFE"], 182)
    donem = donem_tablosu({t: kesitler[t] for t in alti_ay if t in kesitler}, gunluk, kiyas)
    from src import dogruluk as dg

    ref_donem = donem[pd.to_datetime(donem["Tarih"]) <= REFERANS[1]]
    d_md = durustluk({t: kesitler[t] for t in alti_ay if t in kesitler and t <= REFERANS[1]}, ref_donem, gunluk)
    acik = dg.kilit_acik_mi("temel_test")
    if acik:
        dg.kilit_acilisi_kaydet("temel_test")
    oos_t = [t for t in kesitler if t >= dg.kilit_tarihi()] if acik else []
    oos = donem_tablosu({t: kesitler[t] for t in oos_t}, gunluk, kiyas) if oos_t else None
    donem = ref_donem   # kilitli dönem 1. bölümde de gösterilmez
    b_md = bicak_md(bicak_testi(ref, gunluk, 365), bicak_testi(ref, gunluk, 182), ref_donem)
    metin = rapor(g12, g6, donem, oos, [k for k in kiyas], kapsama, durustluk_md=d_md,
                  kilit_md=dg.kilit_md("temel_test", acik), bicak=b_md)
    yol = KOK / "raporlar" / f"temel_test_{date.today().isoformat()}.md"
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
