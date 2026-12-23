"""Geniş sepet testinin verisi: o günkü piyasa değeri, ilk yayımlanan kâr ve özkaynak, gerçek yayın günü (23.12.2026).

Eski testlerdeki hatalar ve buradaki çözüm:
- Piyasa değeri bugünkü değerden fiyat oranıyla geriye taşınıyordu (bedelli artırımda yanlış, borsadan çıkanda yok).
  Burada: Borsa İstanbul bülteninin düzeltilmemiş kapanışı x o günkü ödenmiş sermaye (İş Yatırım çeyrek bilançosu;
  çeyrek içindeki artırımın günü hak kullanım tarihinden).
- Evren kopyasında ad değiştiren hisse iki kez vardı (KOZAL ve TRALT) ve eski ad "borsadan çıktı, -%30" sayılıyordu.
  Burada evren bültenden, o günkü adla; ad değişikliği yeni koda bağlanır (AD_DEGISTI).
- Ara dönem özkaynağı "sonradan yeniden yazılmış" sayılıp küçültülüyordu. Burada src/oranlar.kayit_birimi (KAP ile sınandı).
- 2022 yıl sonu - 2023 üçüncü çeyrek: kaynakta yalnız sonradan enflasyona göre yeniden yazılmış hali var. O günkü
  rakam KAP'taki ilk rapordan.
- Açıklanma günü: sabit gecikme yerine KAP'taki gerçek yayın günü.

    python -m src.genis_veri isy --parca 0 --sayi 3 | liste --parca 0 --sayi 3 | fiyat | kap --parca 0 --sayi 4
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import evren_gecmisi as eg
from src import oranlar as orn
from src import tms29

KOK = Path(__file__).resolve().parent.parent
DEPO = KOK / "data" / "genis"
ILK_KARAR = pd.Timestamp("2016-03-25")
AYLAR = (1, 4, 7, 10)
LIKIT = 100
CEYREK_BAS, CEYREK_SON = (2015, 1), (2026, 3)
KAP_CEYREK = ((2022, 4), (2023, 1), (2023, 2), (2023, 3))   # kaynakta ilk hali kalmayan dönemler

# Eski kod -> yeni kod (aynı şirket, bülten kodu değişti). kontrol: iki serinin haftalık getirileri örtüşmeli.
AD_DEGISTI = {"DGKLB": "DGNMO", "EFORC": "EFOR", "GUSGR": "TURSG", "IPEKE": "TRENJ", "KOZAA": "TRMET", "KOZAL": "TRALT",
              "ITTFH": "LRSHO", "KARYE": "A1YEN", "KERVT": "BESLR", "MIPAZ": "LYDHO", "PEHOL": "TEHOL", "RHEAG": "ICUGS",
              "TIRE": "MNDTR", "YKGYO": "KGYO", "MRDIN": "OYAKC", "FINBN": "QNBFB", "QNBFB": "QNBTR"}
# Birleşme ya da pay alım teklifiyle çıkanlar: değer kaybı yok, son fiyattan nakde geçer.
BIRLESTI = {"ANACM", "SODA", "TRKCM", "ADNAC", "ASLAN", "KIPA", "NTTUR", "AKFEN", "BOYP"}


# ----------------------------------------------------------------- evren (bülten)
def bulten() -> tuple[pd.DataFrame, pd.DataFrame]:
    """(günlük ham kapanış, günlük işlem tutarı); sütun: bülten kodu."""
    a = eg.arsiv_oku()
    return (a.pivot_table(index="tarih", columns="kod", values="kapanis", aggfunc="last"),
            a.pivot_table(index="tarih", columns="kod", values="tutar", aggfunc="sum"))


def haftalik(k: pd.DataFrame, v: pd.DataFrame, bit: str = "2026-12-18"):
    hk = k.resample("W-FRI").last().loc[:bit]
    ort = v.resample("W-FRI").sum(min_count=1).loc[:bit].rolling(26, min_periods=13).mean()
    return hk, ort


def kararlar(idx) -> list[pd.Timestamp]:
    return at.dengeleme_tarihleri(idx, ILK_KARAR, idx[-1], aylar=AYLAR)


def evren(hk: pd.DataFrame, ort: pd.DataFrame, n: int = LIKIT) -> dict[pd.Timestamp, list[str]]:
    return {t: at.likit_evren(ort, hk, t, n) for t in kararlar(hk.index)}


def ceyrekler() -> list[tuple[int, int]]:
    out, q = [], CEYREK_BAS
    while q <= CEYREK_SON:
        out.append(q)
        q = (q[0], q[1] + 1) if q[1] < 4 else (q[0] + 1, 1)
    return out


def kodlar(ev: dict) -> list[str]:
    """Kararlarda geçen kodlar ve ad değiştirmişlerse yeni adları."""
    s = {k for v in ev.values() for k in v}
    for k in list(s):
        while k in AD_DEGISTI:
            k = AD_DEGISTI[k]
            s.add(k)
    return sorted(s)


# ----------------------------------------------------------------- İş Yatırım tabloları
def satirlar(df: pd.DataFrame, grup: str) -> dict:
    """Tablodan net kâr (ana ortaklık), özkaynak (ana ortaklık), ödenmiş sermaye, azınlık payı."""
    tur = orn.tablo_turu(df, grup)
    k = orn.kalemleri_ayikla(df, tur)
    adlar = [orn._norm(i) for i in df.index]

    def bul(desen):
        for i, a in enumerate(adlar):
            if re.search(desen, a):
                d = pd.to_numeric(df.iloc[i], errors="coerce").dropna()
                if len(d):
                    return {str(q): float(x) for q, x in d.items()}
        return {}
    oz = k.get("ozkaynak_ana") or k.get("ozkaynak") or {}
    az = bul(r"^1[46]\.5 az.nlik pay") if tur == "banka" else {}
    if az:
        oz = {q: v - az.get(q, 0.0) for q, v in oz.items()}
    return {"tur": tur, "net": k.get("ana_net") or k.get("donem_kari") or {}, "oz": oz,
            "sermaye": bul(r"^(\d+\.1 |a- )?ödenmiş sermaye$"),
            "prim": bul(r"^hisse senedi ihraç primleri"), "yedek": bul(r"^kardan ayrilan kisitlanmiş yedekler")}


def isy_al(kod: str, qs: list[tuple[int, int]]) -> dict:
    from borsapy._providers.isyatirim import get_isyatirim_provider

    p, out = get_isyatirim_provider(), {}
    for grup in ("XI_29", "UFRS_K", "UFRS", "XI_29K"):
        bosluk, tablo = 0, {}
        for i in range(len(qs), 0, -4):
            parca = qs[max(0, i - 4):i][::-1]
            if len(parca) < 4:
                parca = qs[:4][::-1]
            df = None
            for d in range(4):
                try:
                    df = p._fetch_financial_table(symbol=kod, table_name="GELIR_TABLOSU", financial_group=grup,
                                                  periods=[(y, c * 3) for y, c in parca])
                    break
                except Exception as e:
                    if "timed out" not in str(e) and "Connection" not in str(e) and d >= 1:
                        break
                    time.sleep(3 * (d + 1))
            if df is None or df.empty:
                bosluk += 1
                if bosluk >= 12 and not tablo:
                    break
                continue
            s = satirlar(df, grup)
            for a, v in s.items():
                if isinstance(v, dict):
                    tablo.setdefault(a, {}).update({q: x for q, x in v.items() if q not in tablo.get(a, {})})
                else:
                    tablo[a] = v
        if tablo.get("oz"):
            out[grup] = tablo
            if grup in ("XI_29", "UFRS", "XI_29K"):
                break
    return out


def is_isy(parca: int, sayi: int) -> None:
    hk, ort = haftalik(*bulten())
    # 250: bugünkü sepetin kıyas zinciri sektör içi sıralamayı en likit 250 hissede yapıyor (model_testi.GENIS)
    hep, qs = kodlar(evren(hk, ort, 250))[parca::sayi], ceyrekler()

    def bir(k):
        yol = DEPO / "isy" / f"{k}.json"
        if yol.exists():
            return k, True
        try:
            d = isy_al(k, qs)
        except Exception as e:
            print(f"[uyari] {k}: {type(e).__name__} {e}", file=sys.stderr)
            return k, False
        yol.write_text(json.dumps(d), encoding="utf-8")
        return k, bool(d)
    (DEPO / "isy").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as h:
        s = dict(h.map(bir, hep))
    print(f"isy {parca}/{sayi}: {len(hep)} kod, boş: {[k for k, v in s.items() if not v]}")


# ----------------------------------------------------------------- KAP yayın günleri
def is_liste(parca: int, sayi: int) -> None:
    from src import kap_denetimi as kd

    yillar = list(range(2016, 2027))[parca::sayi]
    DEPO.mkdir(parents=True, exist_ok=True)
    for y in yillar:
        if (DEPO / f"liste_{y}.json").exists():
            continue
        l: dict = {}
        for a in range(1, 13):           # ay ay: KAP bağlantıyı keserse o ay uzun beklemeyle yinelenir
            b, s = date(y, a, 1), min(date(y + a // 12, a % 12 + 1, 1) - timedelta(days=1), date(2026, 12, 18))
            if b <= s:
                l = kd.dene(lambda: kd.liste_guncelle(l, b, s), kez=4, bekle=60)
        (DEPO / f"liste_{y}.json").write_text(json.dumps(l), encoding="utf-8")
        print(f"liste {y}: {len(l)} kod, {sum(len(v) for v in l.values())} bildirim")


def liste_oku() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for y in sorted(DEPO.glob("liste_*.json")):
        for k, v in json.loads(y.read_text(encoding="utf-8")).items():
            out.setdefault(k, {}).update(v)
    return out


# ----------------------------------------------------------------- fiyat serileri
def is_fiyat() -> None:
    """Kopyada olmayan kodların düzeltilmiş fiyatı ve temettüsü, BIST 30 getiri endeksi, KTV, sermaye olayları."""
    import pickle

    if (DEPO / "fiyat.pkl").exists():
        print("fiyat: önbellekte var")
        return
    import borsapy as bp

    from src import geri_test, veri, fonlar, katilim_fonu
    from src import sinyal_testi as st
    from src import toplam_getiri as tg

    hk, ort = haftalik(*bulten())
    hep = kodlar(evren(hk, ort))
    bas = "2015-06-01"

    def bir(kod):
        try:
            tk = bp.Ticker(kod)
            ham = veri._standartlastir(st.uzun_tarihce(tk, bas, kod))
            if len(ham) < 20:
                return kod, None, None, None
            duz = veri.kurumsal_islem_duzelt(ham, kod)
            tvk = None
            try:
                tem = veri._standartlastir(st.uzun_tarihce(tg._Temettulu(tk), bas, kod))
                tvk = tg.tv_katkisi(ham["Close"], tem["Close"], duz["Close"])
            except Exception as e:
                print(f"[bilgi] {kod} temettü: {type(e).__name__}", file=sys.stderr)
            return kod, geri_test._haftalik(ham)["Close"], geri_test._haftalik(duz)["Close"], tvk
        except Exception as e:
            print(f"[uyari] {kod} fiyat: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None, None, None

    with ThreadPoolExecutor(6) as h:
        f = list(h.map(bir, hep))
    seri = {}
    for ad, fn in (("XU030", lambda: bp.Index("XU030").history(start=bas)["Close"]),
                   ("XU100", lambda: bp.Index("XU100").history(start=bas)["Close"]),
                   ("XU030TR", lambda: fonlar.endeks_serisi("XU030", bas)), ("XU100TR", lambda: fonlar.endeks_serisi("XU100", bas)),
                   ("KTV", lambda: katilim_fonu.seri("KTV", "2010-01-01")[1]), ("ZPX30", lambda: bp.Ticker("ZPX30").history(start=bas)["Close"])):
        try:
            seri[ad] = fn()
            print(ad, len(seri[ad]), seri[ad].index[0])
        except Exception as e:
            print(ad, type(e).__name__, str(e)[:100])
    DEPO.mkdir(parents=True, exist_ok=True)
    with open(DEPO / "fiyat.pkl", "wb") as d:
        pickle.dump({"ham": {k: a for k, a, _, _ in f if a is not None}, "duz": {k: b for k, _, b, _ in f if b is not None},
                     "temettu": {k: t for k, _, _, t in f if t is not None}, "seri": seri}, d)
    print(f"fiyat: {len(hep)} kod, gelmeyen: {[k for k, a, _, _ in f if a is None]}; temettü {sum(t is not None for *_, t in f)}")


def is_olay() -> None:
    """Sermaye artırımı günleri (İş Yatırım; hak kullanım günü ve sonraki sermaye). Boş yanıt hata sayılıp yinelenir."""
    import borsapy as bp

    hk, ort = haftalik(*bulten())
    hep, out, bos = kodlar(evren(hk, ort, 250)), {}, []

    def bir(k):
        for d in range(3):
            try:
                x = bp.Ticker(k).splits
                if x is not None and len(x):
                    return k, {str(pd.Timestamp(t).date()): float(c) for t, c in x["Capital"].items()}
            except Exception as e:
                print(f"[uyari] {k}: {type(e).__name__}", file=sys.stderr)
            time.sleep(1 + 2 * d)
        return k, {}
    with ThreadPoolExecutor(3) as h:
        out = dict(h.map(bir, hep))
    DEPO.mkdir(parents=True, exist_ok=True)
    (DEPO / "olay.json").write_text(json.dumps(out), encoding="utf-8")
    print(f"olay: {len(out)} kod, olayı olan {sum(bool(v) for v in out.values())}")


# ----------------------------------------------------------------- yayın günü ve KAP raporları
def aciklanan(l: dict, t: pd.Timestamp) -> tuple[int, int] | None:
    """t günü yayımlanmış en yeni çeyrek (aynı gün yayımlanan sayılmaz)."""
    q = [(int(y), int(c)) for y, c, g in l.values() if y and c and str(c).isdigit() and pd.Timestamp(g) < t]
    return max(q) if q else None


def yayin(l: dict, k: str) -> dict:
    """Kodun bildirimleri; KAP eski bildirimleri yeni kodla gösterebiliyor, ikisi birleştirilir."""
    y = k
    while y in AD_DEGISTI:
        y = AD_DEGISTI[y]
    return {**(l.get(y) or {}), **(l.get(k) or {})}


def raporlar_q(l: dict, q: tuple[int, int]) -> list[tuple[str, str]]:
    return sorted((g, no) for no, (y, c, g) in l.items() if y and c and str(c).isdigit() and (int(y), int(c)) == q)


def ilk_rapor(l: dict, q: tuple[int, int], indir) -> dict | None:
    """q döneminin KAP'taki ilk yayımlanan raporu; konsolide varsa o (ilk yayından en çok 10 gün sonraki)."""
    r = raporlar_q(l, q)
    if not r:
        return None
    ilk, yedek = pd.Timestamp(r[0][0]), None
    for g, no in r[:6]:
        if (pd.Timestamp(g) - ilk).days > 10:
            break
        o = indir(no)
        if o is None:
            continue
        o["no"], o["gun"] = no, g
        if o["nitelik"] == "Konsolide":
            return o
        yedek = yedek or o
    return yedek


def kap_isleri() -> list[tuple[str, tuple[int, int], str]]:
    """(kod, çeyrek, amaç): onarılacak dönemler + doğrulama örneği (tohum sabit, 240 rapor)."""
    hk, ort = haftalik(*bulten())
    ev, l = evren(hk, ort), liste_oku()
    onar, aday = set(), []
    for t, s in ev.items():
        for k in s:
            q = aciklanan(yayin(l, k), t)
            if q is None:
                continue
            d = json.loads((DEPO / "isy" / f"{k}.json").read_text()) if (DEPO / "isy" / f"{k}.json").exists() else {}
            if q in KAP_CEYREK and "XI_29" in (d or {"XI_29": 1}):
                onar.add((k, q))
                if q != (2022, 4):
                    onar.add((k, (2022, 4)))
            elif q[0] >= 2016:
                aday.append((k, q))
    rng = np.random.default_rng(2026)
    aday = sorted(set(aday))
    orn_ = [aday[i] for i in sorted(rng.choice(len(aday), size=min(240, len(aday)), replace=False))]
    return [(k, q, "onar") for k, q in sorted(onar)] + [(k, q, "ornek") for k, q in orn_]


def is_kap(parca: int, sayi: int) -> None:
    from src import kap_bilanco as kb
    from src import kap_denetimi as kd

    l, isler = liste_oku(), kap_isleri()
    benim = isler[parca::sayi]
    yol = DEPO / f"kap_{parca}.json"
    depo = json.loads(yol.read_text()) if yol.exists() else {}
    hata = 0
    for k, q, _ in benim:
        ad = f"{k}|{q[0]}Q{q[1]}"
        if depo.get(ad):
            continue

        def indir(no):
            time.sleep(2.0)
            return kd._duzelt(kb.indir(no))
        try:
            depo[ad] = kd.dene(lambda: ilk_rapor(yayin(l, k), q, indir), kez=3, bekle=20)
        except Exception as e:
            hata += 1
            print(f"[uyari] {ad}: {type(e).__name__}", file=sys.stderr)
        yol.write_text(json.dumps(depo), encoding="utf-8")
        if hata > 15:
            break
    print(f"kap {parca}/{sayi}: iş {len(benim)} (toplam {len(isler)}, onarım {sum(a == 'onar' for *_, a in isler)}), "
          f"okunan {sum(bool(v) for v in depo.values())}, okunamayan {[a for a, v in depo.items() if not v][:30]}, hata {hata}")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("is_")
    a.add_argument("--parca", type=int, default=0)
    a.add_argument("--sayi", type=int, default=1)
    x = a.parse_args()
    {"isy": lambda: is_isy(x.parca, x.sayi), "liste": lambda: is_liste(x.parca, x.sayi), "fiyat": is_fiyat, "olay": is_olay,
     "kap": lambda: is_kap(x.parca, x.sayi)}[x.is_]()
