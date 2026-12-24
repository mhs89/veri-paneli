"""Aylık ileri kayıt: canlı listeleri her ay dondurur, sonraki getirilerini izler (12.12.2026, model doğrulama 5. madde).

Her ay bir kayıt (data/ileri_kayit/kayit_<tarih>.json), giriş fiyatı o haftanın kapanışı:
- Takip listesi (mevcut skor): data/takip'teki en son haftalık liste
- Sepet: src/birlesik_strateji son dengeleme hisseleri
- M2 ilk 10: kâr yönü 0,7849 + momentum 0,2151 (src/agirlik_testi, değiştirilmeden); izlemede, Aralık 2027'de
  mevcut skorla kıyaslanır. İlk kayıt 10.12.2026 (temiz ileri test başlangıcı) için geriye dönük kurulur.
- Evren: o günün en likit 100 hissesi (rastgele kıyas için)

Her kayıt için bugüne kadar, 6 ay ve 12 ay: eşit ağırlıklı fiyat getirisi, BIST 100, TÜFE ve aynı evrenden
rastgele 500 portföye göre yüzdelik. Çıktı: raporlar/ileri_kayit.md ve raporlar/ileri_kayit_ozet.txt.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import dengeleme_kosulu as dk

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "ileri_kayit"
ILK_KAYIT = date(2026, 12, 10)
UFUKLAR = {"6 ay": 26, "12 ay": 52}
RASTGELE = 500
LISTELER = ("Takip listesi (mevcut skor)", "Sepet", "M2 ilk 10", "L2 düşük oynaklık bileşeni",
            "Q istikrarlı kâr + düşen borç", "P kâr sürprizi (elendi)")
# İzlemedeki kurallar (%90-95, model_testi): izlemenin başladığı gün; 12 ay dolunca canlı skorla karşılaştırılır
IZLEME = {"M2 ilk 10": date(2026, 12, 10), "L2 düşük oynaklık bileşeni": date(2026, 12, 12),
          "Q istikrarlı kâr + düşen borç": date(2026, 12, 12)}
IZLEME_AY = 12
# Düşüşte dayananlar (Y, src/dusus_dayanim): seçimi yalnız toparlanma sinyalinde olur, 12 ay sinyalden sayılır
Y_AD = "Y düşüşte dayananlar"
# Elenen ama hisseleri incelemek için gösterilen kural (Mustafa 12.12.2026): canlı sepete girmez, izlemede sayılmaz
BASLANGIC = {**IZLEME, "P kâr sürprizi (elendi)": date(2026, 12, 12)}
P_GECIKME_EK = 30
# Kilitli ön kayıt (config/ileri_kayit_2027.yaml, 15.12.2026): çeyreklik dört dönem, rastgele + sektör eşli rastgele
ON_KAYIT_2027 = KOK / "config" / "ileri_kayit_2027.yaml"
FIYAT_2027 = KOK / "config" / "ileri_kayit_2027_fiyat.yaml"   # fiyatı inmeyen hisse (23.12.2026, kilitli)
DONEM_TOHUM = 2027
PARALEL = 6
BICAK_SKOR = 3.2
MALI_ALT = 0.8   # likit 100'ün en az bu kadarında son çeyrek kârı yoksa ayın kaydı yazılmaz, ertesi gün denenir


def kayitlar(klasor: Path = KLASOR) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(klasor.glob("kayit_*.json"))] if klasor.exists() else []


def ay_kayitli(kayitlar_: list[dict], gun: date) -> bool:
    return any(str(k["tarih"])[:7] == gun.isoformat()[:7] for k in kayitlar_)


def hafta(idx: pd.DatetimeIndex, gun: date) -> pd.Timestamp | None:
    t = idx[idx <= pd.Timestamp(gun)]
    return t[-1] if len(t) else None


def getiri(kapanis: pd.DataFrame, kodlar: list[str], a: pd.Timestamp, b: pd.Timestamp) -> float | None:
    """Eşit ağırlıklı fiyat getirisi; fiyatı olmayan hisse dışarıda."""
    k = [x for x in kodlar if x in kapanis]
    if not k or a not in kapanis.index or b not in kapanis.index:
        return None
    r = (kapanis.loc[b, k] / kapanis.loc[a, k] - 1).dropna()
    return float(r.mean()) if len(r) else None


def yuzdelik(kapanis: pd.DataFrame, evren: list[str], n: int, a, b, deger: float | None,
             rng: np.random.Generator) -> float | None:
    ev = [x for x in evren if x in kapanis and pd.notna(kapanis.at[a, x]) and pd.notna(kapanis.at[b, x])]
    if deger is None or len(ev) < n or n == 0:
        return None
    r = (kapanis.loc[b, ev] / kapanis.loc[a, ev] - 1).to_numpy()
    rs = np.array([r[rng.choice(len(ev), n, replace=False)].mean() for _ in range(RASTGELE)])
    return float((rs < deger).mean())


def degerlendir(kayit: dict, kapanis: pd.DataFrame, endeks: pd.Series, tufe: pd.Series, rng) -> list[dict]:
    son = kapanis.index[-1]
    out = []
    for ad in LISTELER:
        if ad not in kayit.get("listeler", {}):
            continue
        a = pd.Timestamp((kayit.get("liste_hafta") or {}).get(ad, kayit["hafta"]))
        kodlar = kayit.get("listeler", {}).get(ad) or []
        satir = {"kayit": kayit["tarih"], "liste": ad, "hisse": len(kodlar)}
        ufuklar = {"bugüne kadar": son, **{u: a + pd.Timedelta(weeks=w) for u, w in UFUKLAR.items()}}
        for u, b in ufuklar.items():
            if b > son or a not in kapanis.index:
                satir[u] = None
                continue
            b = kapanis.index[kapanis.index <= b][-1]
            g = getiri(kapanis, kodlar, a, b)
            satir[u] = {"getiri": g, "bist": float(endeks.loc[b] / endeks.loc[a] - 1),
                        "tufe": float(tufe.loc[b] / tufe.loc[a] - 1) if pd.notna(tufe.loc[a]) else None,
                        "yuzdelik": yuzdelik(kapanis, kayit.get("evren") or [], len(kodlar), a, b, g, rng)}
        out.append(satir)
    return out


def m2_sec(kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, t: pd.Timestamp, gun: date) -> list[str]:
    """M2 ilk 10, agirlik_testi'nin kural ve fonksiyonlarıyla (t günü bilinen veri)."""
    from src import adil_test as at
    from src import agirlik_testi as ag
    from src import temel_test as tt
    from src.teknik_filtreler import spekulatif

    m2 = next(v for k, v in ag.KARISIMLAR.items() if k.startswith("M2"))
    ev = ag.uygun_evren(at.likit_evren(tutar_ort, kapanis, t, ag.LIKIT), spekulatif(kapanis).fillna(False).loc[t])
    son = tt.aciklanmis_son_ceyrek(gun)
    ceyrekler, (y, c) = [], tt.onceki(*son, 12)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    mali = {}
    for k in ev:
        try:
            mali[k] = tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
    olc = {"kar_yonu": ag.kar_yonu_serisi(mali, [t]).loc[t], "momentum": ag.momentum_6_1(kapanis).loc[t]}
    return ag.sec(ag.puanla(olc, m2, ev), ag.N_HISSE)


def canli_kesit(evren: list[str]) -> pd.DataFrame:
    """Likit evrenin canlı skoru (tarama.puanla), spekülatif ve düşen bıçak işaretleri; index hisse kodu."""
    from src import canli_takip as ct
    from src import kap_denetimi, tarama

    tarama.ES_ZAMANLI.sayi = PARALEL  # 100 hisse sırayla puanlanınca koşu 25 dakikayı aşıyordu
    try:
        df = tarama.puanla(evren)
    finally:
        tarama.ES_ZAMANLI.sayi = 1
    df["kod"] = df["kod"].astype(str).str.upper()
    df["skor"] = pd.to_numeric(df["skor"], errors="coerce")
    spek = tarama.spekulatif_mi(df).astype(bool).values
    k = pd.DataFrame({"skor": df["skor"].values, "spek": spek}, index=df["kod"])
    # Bıçak etiketi yalnız L2 eşiğine yetişebilecek hisseler için (skor >= 3,2): 0,85 × 3,2 + 0,15 × 5 = 3,47 < 3,5
    aday = df[df["skor"] >= BICAK_SKOR][["kod", "skor"]].copy()
    bul, _ = ct.etiket_bulucu()
    with kap_denetimi.kilitli_kural():
        _, cikan = ct.bicak_ayir(aday, bul)
    k["bicak"] = k.index.isin(set(cikan["kod"].astype(str).str.upper()))
    return k


def l2_sec(kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, t: pd.Timestamp, kd: pd.DataFrame) -> list[str]:
    """L2 (ön kayıt model_testi_ek2): 0,85 × canlı skor + 0,15 × düşük oynaklık puanı, canlı sepet zinciri."""
    from src import adil_test as at
    from src import model_testi as mt

    ev = [k for k in at.likit_evren(tutar_ort, kapanis, t, 100) if k in kd.index]
    oyn = kapanis.pct_change(fill_method=None).rolling(52, min_periods=40).std() * np.sqrt(52)
    _, puan = mt.dusuk_oynaklik(t, ev, oyn, kd.loc[ev])
    sk = (1 - mt.L_AGIRLIK) * kd.loc[ev, "skor"] + mt.L_AGIRLIK * puan.reindex(ev).fillna(3.0)
    return list(mt.sepet(kd.loc[ev], sk, mt.ESIK_CANLI, mt.SEPET_CANLI, at.likit_evren(tutar_ort, kapanis, t, 30)))


def q_sec(kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, t: pd.Timestamp, gun: date, kd: pd.DataFrame) -> list[str]:
    """Q (ön kayıt model_testi_ek2): son 3 çeyrek kâr yıllık artıyor ve net borç 3 çeyrek düşüyor; canlı skoru en yüksek 5."""
    from src import adil_test as at
    from src import model_testi as mt
    from src import temel_skor as ts
    from src import temel_test as tt
    from src.evren import sektor_haritasi

    harita = sektor_haritasi()
    ev = [k for k in at.likit_evren(tutar_ort, kapanis, t, 100)
          if k in kd.index and not kd.at[k, "spek"] and not ts.finans_grubu_mu(harita.get(k))]
    son = tt.aciklanmis_son_ceyrek(gun)
    ceyrekler, (y, c) = [], tt.onceki(*son, 7)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    from concurrent.futures import ThreadPoolExecutor

    def bir(k):
        try:
            return k if mt.istikrarli_mi(tt.mali_veri(k, ceyrekler), son) else None
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
            return None
    with ThreadPoolExecutor(max_workers=PARALEL) as h:
        gec = [k for k in h.map(bir, ev) if k]
    return list(kd.loc[gec, "skor"].dropna().sort_values(ascending=False, kind="mergesort").index[:mt.Q_HISSE])


def _ceyrekler(son: tuple[int, int], geri: int) -> list[tuple[int, int]]:
    from src import temel_test as tt

    out, (y, c) = [], tt.onceki(*son, geri)
    while (y, c) <= son:
        out.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    return out


def p_sec(kapanis: pd.DataFrame, tutar_ort: pd.DataFrame, t: pd.Timestamp, gun: date, kd: pd.DataFrame) -> list[str]:
    """Kâr sürprizi, 30 gün gecikmeli (ön kayıt model_testi_gecikme; elendi, yalnız inceleme): son bilinen çeyreğin
    net kârı / geçen yılın aynı çeyreği - 1, likit 100'ün en üst %20'si (artış > 0)."""
    import math
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta

    from src import adil_test as at
    from src import model_testi as mt
    from src import temel_test as tt

    ev = [k for k in at.likit_evren(tutar_ort, kapanis, t, 100) if k in kd.index and not kd.at[k, "spek"]]
    q = tt.aciklanmis_son_ceyrek(gun - timedelta(days=P_GECIKME_EK))
    ceyrekler = _ceyrekler(q, 4)

    def bir(k):
        try:
            return k, mt.pead_orani(tt.mali_veri(k, ceyrekler), q)
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
            return k, None
    with ThreadPoolExecutor(max_workers=PARALEL) as h:
        oran = pd.Series(dict(h.map(bir, ev)), dtype=float).dropna()
    ust = oran.sort_values(ascending=False, kind="mergesort").iloc[:math.ceil(len(oran) * mt.PEAD_UST)]
    return [k for k in ust.index if ust[k] > 0]


def izlemeyi_ekle(kayit: dict, gun: date, kapanis, tutar_ort) -> bool:
    """Kayıtta olmayan izleme listelerini (L2, Q) bu haftanın kapanışıyla ekler; izleme o hafta başlar."""
    eksik = [ad for ad in LISTELER[3:] if ad not in kayit.get("listeler", {}) and BASLANGIC[ad] <= gun]
    t = hafta(kapanis.index, gun)
    if not eksik or t is None:
        return False
    from src import adil_test as at

    kd = canli_kesit(at.likit_evren(tutar_ort, kapanis, t, 100))
    sec = {"L2": l2_sec, "Q ": lambda *a: q_sec(*a[:3], gun, a[3]), "P ": lambda *a: p_sec(*a[:3], gun, a[3])}
    for ad in eksik:
        kayit.setdefault("listeler", {})[ad] = sec[ad[:2]](kapanis, tutar_ort, t, kd)
        kayit.setdefault("liste_hafta", {})[ad] = t.date().isoformat()
    # Raporlar sayfası için o günün canlı skorları (listedeki hisseler)
    tum = {k for v in kayit["listeler"].values() for k in v}
    kayit["skorlar"] = {k: round(float(kd.at[k, "skor"]), 2) for k in sorted(tum)
                        if k in kd.index and pd.notna(kd.at[k, "skor"])}
    return True


def aday_hisseleri(kayit: dict) -> list[dict]:
    """Raporlar sayfası: izlemedeki ve elenen aday kuralların son kayıttaki hisseleri (en çok 10), canlı skoruyla."""
    skor = kayit.get("skorlar") or {}
    out = []
    for ad in [a for a in LISTELER[2:] if a in kayit.get("listeler", {})]:
        kodlar = kayit["listeler"][ad]
        out.append({"kural": ad, "durum": "İzlemede" if ad in IZLEME else "Elendi, yalnız inceleme",
                    "tarih": (kayit.get("liste_hafta") or {}).get(ad, kayit["hafta"]),
                    "hisseler": [{"kod": k, "skor": skor.get(k)} for k in
                                 sorted(kodlar, key=lambda k: -(skor.get(k) or 0))[:10]]})
    return out


def izleme_ozeti(satirlar: list[dict], ks: list[dict], kapanis: pd.DataFrame, bugun: date) -> list[dict]:
    """Raporlar sayfası için: her izleme kuralının başlangıçtan beri getirisi, aynı dönemde canlı skor ve BIST 100."""
    out = []
    for ad, bas in IZLEME.items():
        ilk = next((s for s in satirlar if s["liste"] == ad), None)
        k = next((k for k in ks if ad in k.get("listeler", {})), None)
        if ilk is None or k is None:
            out.append({"kural": ad, "baslangic": bas.isoformat(), "kalan_ay": IZLEME_AY, "getiri": None})
            continue
        a = pd.Timestamp((k.get("liste_hafta") or {}).get(ad, k["hafta"]))
        b = ilk.get("bugüne kadar") or {}
        canli = getiri(kapanis, k["listeler"].get(LISTELER[0]) or [], a, kapanis.index[-1]) if a in kapanis.index else None
        gecen = (bugun.year - bas.year) * 12 + bugun.month - bas.month - (bugun.day < bas.day)
        out.append({"kural": ad, "baslangic": bas.isoformat(), "kalan_ay": max(IZLEME_AY - gecen, 0),
                    "getiri": b.get("getiri"), "bist": b.get("bist"), "canli_skor": canli})
    return out


def y_satiri(kapanis: pd.DataFrame, endeks: pd.Series, bugun: date, klasor: Path = KLASOR) -> dict:
    """İzlemedeki Y kuralı: izleme başladıktan sonraki son toparlanma sinyalinin seçimi (yoksa sinyal bekleniyor)."""
    from src import dusus_dayanim as dd

    ks = dd.kayitlar(klasor)
    if not ks:
        return {"kural": Y_AD, "baslangic": dd.IZLEME_BAS.isoformat(), "kalan_ay": None, "getiri": None,
                "not": "Toparlanma sinyali bekleniyor"}
    k = ks[-1]
    a = hafta(kapanis.index, date.fromisoformat(k.get("izleme_bas") or k["sinyal"]))
    t0 = hafta(kapanis.index, date.fromisoformat(k["sinyal"]))
    son = kapanis.index[-1]
    bit = min(son, t0 + pd.Timedelta(weeks=dd.TUT_HAFTA)) if a is not None and t0 is not None else None
    sg = date.fromisoformat(k["sinyal"])
    gecen = (bugun.year - sg.year) * 12 + bugun.month - sg.month - (bugun.day < sg.day)
    return {"kural": Y_AD, "baslangic": k.get("izleme_bas") or k["sinyal"], "kalan_ay": max(IZLEME_AY - gecen, 0),
            "getiri": getiri(kapanis, k["hisseler"], a, bit) if bit is not None else None,
            "canli_skor": getiri(kapanis, takip_son(sg), a, bit) if bit is not None else None,
            "bist": float(endeks.loc[bit] / endeks.loc[a] - 1) if bit is not None and a in endeks.index else None}


def y_hisseleri(klasor: Path = KLASOR) -> list[dict]:
    from src import dusus_dayanim as dd

    ks = dd.kayitlar(klasor)
    if not ks:
        return []
    return [{"kural": Y_AD, "durum": "İzlemede", "tarih": ks[-1]["sinyal"],
             "hisseler": [{"kod": k, "skor": None} for k in ks[-1]["hisseler"]]}]


def dagilim_satiri(endeks: pd.Series, bugun: date) -> dict:
    from src import dagilim_izleme

    return dagilim_izleme.ozet(endeks, bugun)


def takip_son(gun: date) -> list[str]:
    from src import canli_takip as ct

    ls = {t: df for t, df in ct.listeler().items() if t <= gun}
    return [] if not ls else [str(k).upper() for k in ls[max(ls)]["kod"]]


def sepet_son(gun: date) -> list[str]:
    from src import birlesik_strateji as bs

    ks = [k for k in bs.kayitlar() if str(k.get("tarih")) <= gun.isoformat()]
    return [h["kod"] for h in ks[-1].get("hisseler", [])] if ks else []


def kayit_kur(gun: date, kapanis, tutar_ort) -> dict | None:
    from src import adil_test as at

    t = hafta(kapanis.index, gun)
    if t is None:
        return None
    return {"tarih": gun.isoformat(), "hafta": t.date().isoformat(),
            "listeler": {LISTELER[0]: takip_son(gun), LISTELER[1]: sepet_son(gun), LISTELER[2]: m2_sec(kapanis, tutar_ort, t, gun)},
            "evren": at.likit_evren(tutar_ort, kapanis, t, 100)}


def _on_kayit(yol: Path = ON_KAYIT_2027) -> dict:
    import yaml

    return yaml.safe_load(yol.read_text(encoding="utf-8"))


def mali_kapsama(evren: list[str], gun: date) -> int:
    """Evrende son açıklanan çeyreğin net kârı okunabilen hisse sayısı. M2, Q ve P bu veriden seçer: kaynak yanıt
    vermezken seçilen liste kalıcı kayda girmesin (22.12.2026 provası)."""
    from src import temel_test as tt

    son = tt.aciklanmis_son_ceyrek(gun)
    ceyrekler = _ceyrekler(son, 12)      # m2_sec ile aynı istek

    def var(k):
        try:
            return (tt.mali_veri(k, ceyrekler).get("net") or {}).get(tt.anahtar(*son)) is not None
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
            return False
    return sum(var(k) for k in evren)


def dengeleme_bilgisi(bugun: date) -> dict:
    """Kayıttaki sepetin hangi dengelemeden ve hangi ayın TÜFE'siyle geldiği (22.12.2026)."""
    from src import birlesik_strateji as bs

    s = bs.hedef() or {}
    return {"tarih": s.get("tarih"), "tufe_ay": s.get("tufe_ay"), "bekliyor": dk.dengeleme_gerekli(bugun, s or None)}


def sektor_tamamla(kayit: dict, bugun: date) -> bool:
    """Kayıttaki hisselerden sektörü yazılmamış olanları ekler (kayıttan sonra en çok dk.EK_GUN gün); yazılmış sektör
    değişmez. 4 Ocak kaydı yarıda kalırsa 6 Ocak yedeği tamamlar (config/ileri_kayit_2027_ek.yaml)."""
    if not dk.tamamlanabilir(kayit, bugun):
        return False
    eski = kayit.get("sektor") or {}
    kodlar = set(kayit.get("evren") or []) | {k for v in (kayit.get("listeler") or {}).values() for k in v}
    if kodlar <= set(eski):
        return False
    yeni = {k: s for k, s in sektor_yaz(kayit).items() if k not in eski}
    if not yeni:
        return False
    kayit["sektor"] = dict(sorted({**eski, **yeni}.items()))
    return True


def sektor_yaz(kayit: dict) -> dict[str, str]:
    """Kayıt günü sektör haritası (evren + listelerdeki hisseler); sektör eşli rastgele için dondurulur."""
    from src import evren

    try:
        h = evren.sektor_haritasi()
    except Exception as e:
        print(f"[uyari] sektör haritası: {type(e).__name__}", file=sys.stderr)
        return {}
    kodlar = set(kayit.get("evren") or []) | {k for v in (kayit.get("listeler") or {}).values() for k in v}
    return {k: h[k] for k in sorted(kodlar) if h.get(k)}


def donem_kayitlari(ks: list[dict], aylar: list[str]) -> list[dict | None]:
    """Her ay (YYYY-AA) için o ayın ilk kaydı; yoksa None."""
    out = []
    for ay in aylar:
        aday = sorted((k for k in ks if str(k["tarih"])[:7] == ay), key=lambda k: k["tarih"])
        out.append(aday[0] if aday else None)
    return out


def _gecerli(kapanis: pd.DataFrame, kodlar, a, b) -> list[str]:
    return [k for k in kodlar if k in kapanis and pd.notna(kapanis.at[a, k]) and pd.notna(kapanis.at[b, k])]


def _rastgele(rng, havuz: list[str], kodlar: list[str], sektor: dict | None) -> list[str]:
    if sektor is None:
        return list(rng.choice(havuz, len(kodlar), replace=False)) if kodlar else []
    secilen: list[str] = []
    for k in kodlar:
        s = sektor.get(k)
        aday = [x for x in havuz if x not in secilen and s and sektor.get(x) == s] or \
               [x for x in havuz if x not in secilen]
        secilen.append(aday[int(rng.integers(len(aday)))])
    return secilen


def karar_donemleri(ks: list[dict], kapanis: pd.DataFrame, ok: dict) -> tuple[list[tuple], bool]:
    """Kilitli ön kaydın çeyreklik dönemleri: [(giriş kaydı, başlangıç haftası, bitiş haftası)], pencere tamam mı."""
    pen = ok["karar_penceresi"]
    aylar = [*pen["ceyrek_aylari"], pen["bitis_ayi"]]
    # Kaydı olmayan ay atlanır: önceki dönemin listesi bir sonraki kayda kadar tutulur
    noktalar = [k for k in donem_kayitlari(ks, aylar) if k is not None and pd.Timestamp(k["hafta"]) in kapanis.index]
    son = kapanis.index[-1]
    donemler = []
    for i, g in enumerate(noktalar):
        if str(g["tarih"])[:7] == aylar[-1]:
            break
        a = pd.Timestamp(g["hafta"])
        b = pd.Timestamp(noktalar[i + 1]["hafta"]) if i + 1 < len(noktalar) else son
        if b > a:
            donemler.append((g, a, b))
        if i + 1 >= len(noktalar) or b == son:
            break
    sonuncu = donem_kayitlari(ks, aylar[-1:])[0]
    tamam = bool(donemler) and sonuncu is not None and donemler[-1][2] == pd.Timestamp(sonuncu["hafta"]) and \
        str(donemler[0][0]["tarih"])[:7] == aylar[0]
    return donemler, tamam


def donem_degerlendir(ks: list[dict], kapanis: pd.DataFrame, endeks: pd.Series, tufe: pd.Series,
                      on_kayit: dict | None = None, rng=None) -> list[dict]:
    """Ön kayıt 2027: her liste için çeyreklik zincir getirisi, rastgele ve sektör eşli rastgele yüzdelik, kademe.
    Pencere bitmediyse son dönem bugüne kadar sayılır ve kademe 'ara sonuç' olur."""
    ok = on_kayit or _on_kayit()
    donemler, tamam = karar_donemleri(ks, kapanis, ok)
    rng = rng or np.random.default_rng(DONEM_TOHUM)
    kararli = [x["ad"] for x in ok["kurallar"]["izlemede"]]
    adlar = [*ok["kurallar"]["kiyas"], *[a for a in kararli if a in LISTELER]]
    esik = ok["esikler"]

    def zincir(fn) -> float:
        t = 1.0
        for g, a, b in donemler:
            t *= 1 + fn(g, a, b)
        return t - 1

    def liste_getiri(ad):
        def fn(g, a, b):
            k = _gecerli(kapanis, (g.get("listeler") or {}).get(ad) or [], a, b)
            return float((kapanis.loc[b, k] / kapanis.loc[a, k] - 1).mean()) if k else 0.0
        return fn

    canli = zincir(liste_getiri(LISTELER[0])) if donemler else None
    out = []
    for ad in adlar:
        if not donemler:
            out.append({"kural": ad, "donem": 0, "getiri": None, "kademe": "Ocak 2027 kaydı bekleniyor"})
            continue
        g_ = zincir(liste_getiri(ad))
        rs, ss, sektor_var, toplam = np.ones(RASTGELE), np.ones(RASTGELE), True, 0
        for g, a, b in donemler:
            kod = _gecerli(kapanis, (g.get("listeler") or {}).get(ad) or [], a, b)
            havuz = _gecerli(kapanis, g.get("evren") or [], a, b)
            if not kod:
                continue
            toplam += len(kod)
            if len(havuz) < len(kod):
                rs[:] = np.nan
                break
            r = (kapanis.loc[b, havuz] / kapanis.loc[a, havuz] - 1)
            sek = g.get("sektor") or None
            sektor_var = sektor_var and bool(sek)
            for i in range(RASTGELE):
                rs[i] *= 1 + r[_rastgele(rng, havuz, kod, None)].mean()
                if sek:
                    ss[i] *= 1 + r[_rastgele(rng, havuz, kod, sek)].mean()
        ry = float((rs - 1 < g_).mean()) if toplam and not np.isnan(rs).any() else None
        sy = float((ss - 1 < g_).mean()) if sektor_var and ry is not None else None
        alt = min(ry, sy) if ry is not None and sy is not None else None
        a0, b0 = donemler[0][1], donemler[-1][2]
        tf = float(tufe.loc[b0] / tufe.loc[a0] - 1) if pd.notna(tufe.get(a0)) and pd.notna(tufe.get(b0)) else None
        if ad not in kararli:
            kademe = "Kıyas (canlı)"
        elif not tamam:
            kademe = "Ara sonuç, karar değil"
        elif alt is None:
            kademe = "Ölçülemedi"
        elif alt < esik["izleme"]:
            kademe = "Elenir"
        elif alt >= esik["aday"] and canli is not None and g_ > canli and tf is not None and g_ > tf:
            kademe = "Canlıya aday"
        elif alt >= esik["aday"] and canli is not None and g_ > canli and tf is None:
            kademe = "Enflasyon verisi bekleniyor"     # config/ileri_kayit_2027_tufe.yaml: eksik veri karar vermez
        else:
            kademe = "İzlemede (bir yıl daha)"
        out.append({"kural": ad, "donem": len(donemler), "getiri": g_, "rastgele_yuzdelik": ry,
                    "sektor_yuzdelik": sy, "karar_yuzdeligi": alt, "canli_skor": canli, "tufe": tf,
                    "bist": float(endeks.loc[b0] / endeks.loc[a0] - 1), "kademe": kademe})
    return out


def _y(v):
    return "–" if v is None else f"%{v*100:+.1f}"


def rapor(satirlar: list[dict]) -> tuple[str, list[str]]:
    bas = "| Kayıt | Liste | Hisse | Bugüne kadar | BIST 100 | Rastgele yüzdelik | 6 ay | 12 ay |\n|---|---|---|---|---|---|---|---|"
    tab = []
    for s in satirlar:
        b = s.get("bugüne kadar") or {}
        tab.append(f"| {s['kayit']} | {s['liste']} | {s['hisse']} | {_y(b.get('getiri'))} | {_y(b.get('bist'))} | "
                   f"{'–' if b.get('yuzdelik') is None else f'%{b['yuzdelik']*100:.0f}'} | "
                   f"{_y((s.get('6 ay') or {}).get('getiri'))} | {_y((s.get('12 ay') or {}).get('getiri'))} |")
    ozet = [f"Aylık ileri kayıt ({date.today().isoformat()}): {len({s['kayit'] for s in satirlar})} kayıt."]
    ilk = [s for s in satirlar if s["kayit"] == ILK_KAYIT.isoformat()]
    for s in ilk:
        b = s.get("bugüne kadar") or {}
        ozet.append(f"10.12.2026'dan beri {s['liste']}: {_y(b.get('getiri'))} (BIST 100 {_y(b.get('bist'))}, "
                    f"rastgele yüzdelik {'–' if b.get('yuzdelik') is None else f'%{b['yuzdelik']*100:.0f}'})")
    ozet.append("M2 izlemede: Aralık 2027'de 12 aylık sonucu mevcut skorla (takip listesi) karşılaştırılır.")
    ozet.append("Veri: borsapy haftalık kapanış (fiyat getirisi, temettü hariç); borsadan çıkan hisse dışarıda.")
    ozet.append("Yatırım tavsiyesi değildir.")
    metin = "# Aylık ileri kayıt\n\n" + "\n".join(f"- {o}" for o in ozet) + "\n\n" + bas + "\n" + "\n".join(tab) + "\n"
    return metin, ozet


def veri_al():
    """Haftalık kapanış, BIST 100, TÜFE, temettü katkısı ve 26 haftalık ortalama işlem tutarı. Yeniden istenmesine rağmen fiyatı
    inmeyen hisseler kapanis.attrs["inmeyen"]'de; TÜFE'nin kaynağı kapanis.attrs["tufe"]'de."""
    import borsapy as bp

    from src import fiyat_tamamla, resmi_veri, temel_skor
    from src import toplam_getiri as tg

    evren_tum = [c["symbol"] for c in bp.Index(temel_skor.kurallari_oku()["geri_test"].get("evren_endeks", "XUTUM")).components]
    with resmi_veri.yerine_gec() as tufe_bilgi:     # TCMB, EVDS, son kayıt (config/ileri_kayit_2027_tufe.yaml)
        fiyatlar, endeks, enflasyon, katki, _ = tg.uzun_veri_toplam(evren_tum, "2024-01-01")
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    inmeyen = fiyat_tamamla.tamamla(fiyatlar, katki, evren_tum, "2024-01-01", _on_kayit(FIYAT_2027)["yeniden_iste"])
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(endeks.index)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=endeks.index, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    kapanis.attrs["inmeyen"] = inmeyen
    kapanis.attrs["tufe"] = tufe_bilgi
    return kapanis, endeks, enflasyon, katki, tutar_ort


def inmeyen_fiyat(kapanis: pd.DataFrame, ks: list[dict]) -> tuple[list[str], list[str]]:
    """(fiyatı inmeyen hisseler, bunlardan çok işlem görenler). İkincisi doluysa en likit 100 eksik olabilir: kayıt ertelenir."""
    hepsi = list(kapanis.attrs.get("inmeyen") or [])
    if not hepsi:
        return [], []
    from src import evren

    try:
        hacim = evren.evren_verisi(tanilama=False)["hacim_3a_mn_usd"].dropna()
    except Exception as e:
        print(f"[uyari] işlem hacmi okunamadı: {type(e).__name__}", file=sys.stderr)
        return hepsi, hepsi
    if hacim.empty:
        return hepsi, hepsi
    ust = set(hacim.nlargest(_on_kayit(FIYAT_2027)["cok_islem_goren"]).index) | set(ks[-1].get("evren") or [] if ks else [])
    return hepsi, [k for k in hepsi if k in ust]


def main() -> int:
    from src import birlesik_strateji, resmi_veri, tms29

    bugun = date.today()
    # Kârlar enflasyona göre düzeltilmeden seçim yapılmaz (config/ileri_kayit_2027_tufe.yaml, 24.12.2026)
    if not resmi_veri.duzeltme_hazir() or not tms29.yukle():
        print("[hata] ayın kaydı yazılmadı: enflasyon verisi yetersiz, şirket kârları düzeltilemiyor; yarın yeniden denenecek")
        return 1
    kapanis, endeks, enflasyon, katki, tutar_ort = veri_al()
    tufe = enflasyon.reindex(endeks.index, method="ffill")

    KLASOR.mkdir(parents=True, exist_ok=True)
    ks = kayitlar()
    mali_eksik = fiyat_eksik = False
    tufe_bilgi = kapanis.attrs.get("tufe")
    inmeyen, onemli = inmeyen_fiyat(kapanis, ks)
    ertele = bool(onemli) and bugun.day < dk.KAYIT_SON_GUN      # config/ileri_kayit_2027_fiyat.yaml
    for gun in ([ILK_KAYIT] if not ks else []) + [bugun]:
        if ay_kayitli(ks, gun):
            continue
        if gun == bugun and dk.kayit_beklesin(bugun, birlesik_strateji.hedef()):
            print("[bilgi] ayın kaydı yazılmadı: önce bu yarıyılın dengelemesi", file=sys.stderr)
            continue
        if ertele:
            print(f"[hata] ayın kaydı yazılmadı: çok işlem gören {len(onemli)} hissenin fiyatı inmedi, yarın yeniden denenecek")
            fiyat_eksik = True
            continue
        k = kayit_kur(gun, kapanis, tutar_ort)
        if k and gun == bugun and bugun.day < dk.KAYIT_SON_GUN:
            n = mali_kapsama(k["evren"], bugun)
            if n < MALI_ALT * len(k["evren"]):
                print(f"[hata] ayın kaydı yazılmadı: son çeyrek kârı {len(k['evren'])} hissenin yalnız {n} tanesinde var")
                mali_eksik = True
                continue
        if k:
            if gun == bugun:
                k["dengeleme"] = dengeleme_bilgisi(bugun)
            k["fiyati_inmeyen"] = inmeyen
            k["tufe_verisi"] = tufe_bilgi     # yalnız iz: o günkü kaynak; enflasyon her koşuda yeniden okunur
            (KLASOR / f"kayit_{gun.isoformat()}.json").write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
            ks.append(k)
    yaz = bool(ks) and not ertele and izlemeyi_ekle(ks[-1], bugun, kapanis, tutar_ort)
    if yaz and inmeyen:
        ks[-1]["fiyati_inmeyen"] = sorted({*(ks[-1].get("fiyati_inmeyen") or []), *inmeyen})
    yaz = (bool(ks) and sektor_tamamla(ks[-1], bugun)) or yaz
    try:  # puansız kıyasın havuzu (22.12.2026); alınamazsa ayın kaydı yine yazılır, yedek koşu tamamlar
        from src import esit_agirlik
        yaz = (bool(ks) and esit_agirlik.havuz_ekle(ks[-1], bugun)) or yaz
    except Exception as e:
        print(f"[uyari] puansız kıyas havuzu: {type(e).__name__}: {e}", file=sys.stderr)
    try:  # testteki sepet, yalnız kâğıtta (23.12.2026); hata öbür listeleri etkilemez, yedek koşu tamamlar
        from src import kagit_test_sepeti as kts
        yaz = (bool(ks) and kts.ekle(ks[-1], ks[:-1], bugun, kapanis, endeks, tutar_ort)) or yaz
    except Exception as e:
        print(f"[uyari] test sepeti: {type(e).__name__}: {e}", file=sys.stderr)
    if yaz:
        (KLASOR / f"kayit_{ks[-1]['tarih']}.json").write_text(json.dumps(ks[-1], ensure_ascii=False, indent=1), encoding="utf-8")
    rng = np.random.default_rng(2026)
    satirlar = [s for k in ks for s in degerlendir(k, kapanis, endeks, tufe, rng)]
    metin, ozet = rapor(satirlar)
    if tufe_bilgi:
        ozet.insert(-2, f"Enflasyon: {tufe_bilgi['kaynak']}, son ay {dk.ay_yaz(tufe_bilgi['son_ay'])}.")
    if inmeyen:
        ozet.insert(-2, f"Fiyatı inmeyen {len(inmeyen)} hisse var ({len(onemli)} tanesi çok işlem gören); ölçümde dışarıda kaldılar.")
    donem = donem_degerlendir(ks, kapanis, endeks, tufe)
    for d in donem:
        if d.get("getiri") is not None:
            ozet.insert(-2, f"Ön kayıt 2027 {d['kural']}: {_y(d['getiri'])} ({d['donem']} dönem), karar yüzdeliği "
                            f"{'–' if d.get('karar_yuzdeligi') is None else f'%{d['karar_yuzdeligi']*100:.0f}'}, {d['kademe']}")
    esit = None
    try:
        from src import esit_agirlik
        esit = esit_agirlik.degerlendir(ks, kapanis)
        ozet.insert(-2, "Kıyas: " + esit_agirlik.satir(esit))
    except Exception as e:
        print(f"[uyari] puansız kıyas ölçülemedi: {type(e).__name__}: {e}", file=sys.stderr)
    test_sepeti, test_hisseleri = [], []
    try:
        from src import kagit_test_sepeti as kts
        test_sepeti, test_hisseleri = [kts.degerlendir(ks, kapanis, endeks, bugun)], kts.hisseleri(ks)
        ozet.insert(-2, kts.ozet_satiri(test_sepeti[0]))
    except Exception as e:
        print(f"[uyari] test sepeti ölçülemedi: {type(e).__name__}: {e}", file=sys.stderr)
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / "ileri_kayit.md").write_text(metin, encoding="utf-8")
    (KOK / "raporlar" / "izleme.json").write_text(
        json.dumps({"tarih": bugun.isoformat(), "kurallar": izleme_ozeti(satirlar, ks, kapanis, bugun) + [y_satiri(kapanis, endeks, bugun),
                                                                                  dagilim_satiri(endeks, bugun)] + test_sepeti,
                    "hisseler": (aday_hisseleri(ks[-1]) if ks else []) + y_hisseleri() + test_hisseleri,
                    "on_kayit_2027": donem, "esit_agirlik": esit},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    (KOK / "raporlar" / "ileri_kayit_ozet.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    try:  # ek ölçüm (18.12.2026): yalnız okur; hata kaydı ve kararı etkilemez
        from src import ileri_olcum
        print("\n".join(ileri_olcum.yaz(ks, kapanis, katki, endeks, tufe, KOK, LISTELER, bugun)))
    except Exception as e:
        print(f"[uyari] ek ölçüm yazılamadı: {type(e).__name__}: {e}")
    eksik = dk.kayit_eksikleri(ks[-1]) if ks and dk.tamamlanabilir(ks[-1], bugun) else []
    if eksik:   # yazılan kayıt eksik: iş kırmızı olsun ki yedek koşudan önce görülsün
        print(f"[hata] ayın kaydı eksik: {', '.join(eksik)}")
    return 1 if eksik or mali_eksik or fiyat_eksik else 0


if __name__ == "__main__":
    raise SystemExit(main())
