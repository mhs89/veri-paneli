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
import os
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
RUN = os.environ.get("GITHUB_RUN_ID", "0")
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


ESKI_BICIM = ((2015, 4), (2016, 1))      # Haziran 2016 öncesi KAP: tablolar ayrı bildirimlerde, XBRL adları yok
_SAYI = re.compile(r"^\(?-?\d{1,3}(\.\d{3})*(,\d+)?\)?$|^-?\d+$")


def _satir(metin: str, ad: str, bas: int = 0) -> tuple[float, float] | None:
    """Düz metinde 'ad [dipnot] cari önceki' satırı -> (cari, önceki). Hücrelerden biri boşsa None."""
    from src import kap_bilanco as kb

    i = metin.find(ad, bas)
    if i < 0:
        return None
    s = []
    for x in metin[i + len(ad):i + len(ad) + 200].split():
        if not _SAYI.match(x):
            if s or not re.match(r"^[\d,./()-]+$", x):      # dipnot '18,19' ya da '21/23' sayı değildir, atlanır
                break
            continue
        s.append(x)
    if len(s) < 2 or (len(s) == 2 and "." not in s[0] and "." in s[1] and abs(kb.sayi(s[0]) or 0) < 100):
        return None
    return kb.sayi(s[-2]), kb.sayi(s[-1])


def eski_sayfa(metin: str) -> dict:
    """Eski biçim bildirim (düz metin) -> varsa bilanço ya da kâr rakamları, nitelik, dönem sonu."""
    m = re.search(r"Dönem (\d\d)\.(\d\d)\.(\d{4}) - (\d\d)\.(\d\d)\.(\d{4})", metin)
    n = re.search(r"Niteliği\s*(Konsolide Olmayan|Konsolide)", metin)
    b = re.search(r"Raporlama Birimi\s*(Bin TL|1\.?000 TL|Milyon TL|TL)", metin)
    k = {"TL": 1.0, "Milyon TL": 1e6}.get(b.group(1), 1000.0) if b else None
    out = {"nitelik": n.group(1) if n else None, "bitis": f"{m[6]}-{m[5]}-{m[4]}" if m else None, "carpan": k}
    if k is None:
        return out
    top, ana, ser = (_satir(metin, x) for x in ("Ö Z K A Y N A K L A R", "ANA ORTAKLIĞA AİT ÖZKAYNAKLAR", "Ödenmiş Sermaye"))
    if top and ser:
        ana = ana or top
        out["bil"] = {"ozkaynak": ana[0] * k, "ozkaynak_toplam": top[0] * k, "sermaye": ser[0] * k}
        out["bil0"] = {"ozkaynak": ana[1] * k, "ozkaynak_toplam": top[1] * k, "sermaye": ser[1] * k}
    i = metin.find("Dönem Karı/Zararının Dağılımı")
    if i > 0:
        j = metin.rfind(" DÖNEM KARI/ZARARI ", 0, i)
        net = _satir(metin[:metin.find("Pay Başına", i)], "Ana Ortaklık Payları", i) or (_satir(metin, " DÖNEM KARI/ZARARI", j) if j > 0 else None)
        if net:
            out["kum"], out["kum0"] = {"net": net[0] * k}, {"net": net[1] * k}
    return out


def eski_rapor(l: dict, q: tuple[int, int], oku) -> dict | None:
    """2015 yıl sonu ve 2016 ilk çeyrek: aynı gün ayrı bildirimlerdeki bilanço ve kâr tablosu (konsolide önce)."""
    grup: dict = {}
    for g, no in raporlar_q(l, q)[:12]:
        x = eski_sayfa(oku(no))
        t = grup.setdefault(x["nitelik"], {"no": no, "gun": g})
        for a in ("bil", "bil0", "kum", "kum0", "bitis"):
            if x.get(a) and a not in t:
                t[a] = x[a]
        t = grup.get("Konsolide") or {}
        if t.get("bil") and t.get("kum"):
            break
    for n in ("Konsolide", "Konsolide Olmayan", None):
        t = grup.get(n) or {}
        if t.get("bil") and t.get("kum"):
            b = t.get("bitis") or (f"{q[0]}-12-31" if q[1] == 4 else f"{q[0]}-03-31")
            return {**t, "nitelik": n, "bicim": "genel", "eski": True, "bitis": b, "ay": 12 if q[1] == 4 else 3,
                    "bil0_tarih": f"{int(b[:4]) - 1}-12-31"}
    return None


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


def kap_isleri() -> list[tuple[str, tuple[int, int]]]:
    """Karar günlerinde kullanılan bütün (kod, dönem) ve son 12 ay için bir önceki yıl sonu."""
    hk, ort = haftalik(*bulten())
    l, s = liste_oku(), set()
    for t, e in evren(hk, ort).items():
        for k in e:
            q = aciklanan(yayin(l, k), t)
            if q:
                s |= {(k, q)} if q[1] == 4 else {(k, q), (k, (q[0] - 1, 4))}
    return sorted(s | canli_isleri(hk, ort, l))


YENI_BICIM_KARAR = pd.Timestamp("2017-06-01")    # KAP'ta satış, FAVÖK, borç 2016 ikinci çeyrekten beri okunabilir biçimde


def canli_gunler(hk: pd.DataFrame) -> list[pd.Timestamp]:
    """Bugünkü sepet kuralının karar günleri: ilk karar (Nisan 2016), sonra her Ocak ve Temmuz."""
    k = kararlar(hk.index)
    return [k[0]] + [t for t in k[1:] if t.month in (1, 7)]


def canli_isleri(hk: pd.DataFrame, ort: pd.DataFrame, l: dict) -> set:
    """Bugünkü sepet kuralı testi: sektör içi sıra için en likit 250'nin son raporu, önceki yıl sonu ve geçen yılın aynı dönemi."""
    s = set()
    for t in [t for t in canli_gunler(hk) if t > YENI_BICIM_KARAR] + [hk.index[-1]]:
        for i, k in enumerate(at.likit_evren(ort, hk, t, 250)):
            q = aciklanan(yayin(l, k), t)
            if q:
                s |= {(k, q), (k, (q[0] - 1, 4))}
                g = (q[0] - 1, q[1])
                if g not in ESKI_BICIM or i < LIKIT:
                    s.add((k, g))
    return {(k, q) for k, q in s if q >= (2015, 4)}


def is_sektor() -> None:
    """BIST sektör endeksleri ve BIST 100'ün günlük geçmişi (canlı puanın sektör trendi başlığı)."""
    import pickle

    import borsapy as bp

    from src.evren import SEKTOR_ENDEKSLERI

    out = {}
    for e in ["XU100", *SEKTOR_ENDEKSLERI]:
        for d in range(3):
            try:
                x = bp.Index(e).history(start="2013-06-01")["Close"].dropna()
                x.index = pd.DatetimeIndex(pd.to_datetime(x.index)).tz_localize(None).normalize()
                out[e] = x
                break
            except Exception as h:
                print(e, type(h).__name__, str(h)[:80])
                time.sleep(3)
    (DEPO / "sektor.pkl").write_bytes(pickle.dumps(out))
    print("sektör endeksi: " + ", ".join(f"{e} {len(x)} ({x.index[0].date()})" for e, x in out.items()))


def kap_oku() -> dict[str, dict | None]:
    out: dict = {}
    for y in sorted(DEPO.glob("kap*.json")):
        for a, v in json.loads(y.read_text(encoding="utf-8")).items():
            out[a] = v or out.get(a)
    return out


def is_kap(parca: int, sayi: int) -> None:
    from src import kap_bilanco as kb
    from src import kap_denetimi as kd

    l, isler, var = liste_oku(), kap_isleri(), kap_oku()
    def finans(k):
        y = DEPO / "isy" / f"{k}.json"
        return y.exists() and "XI_29" not in json.loads(y.read_text())
    ad_ = lambda k, q: f"{k}|{q[0]}Q{q[1]}"
    benim = [(k, q) for k, q in isler if ad_(k, q) not in var or (q in ESKI_BICIM and not var[ad_(k, q)] and not finans(k))][parca::sayi]
    yol = DEPO / f"kap2_{RUN}_{parca}.json"
    depo: dict = {}
    hata = ardisik = 0
    basla = time.monotonic()

    def indir(no):
        time.sleep(2.0)
        return kd._duzelt(kb.indir(no))

    def sayfa(no):
        import httpx

        from src import kap_anlasma as ka
        time.sleep(2.0)
        r = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True)
        r.raise_for_status()
        d = r.text
        for a, b in kb._KACIS:
            d = d.replace(a, b)
        return kb._sade(d)
    for i, (k, q) in enumerate(benim):
        ad = f"{k}|{q[0]}Q{q[1]}"
        try:
            depo[ad] = kd.dene(lambda: (eski_rapor(yayin(l, k), q, sayfa) if q in ESKI_BICIM and not finans(k) else
                                        ilk_rapor(yayin(l, k), q, indir)), kez=3, bekle=30)
            ardisik = 0
        except Exception as e:
            hata, ardisik = hata + 1, ardisik + 1
            print(f"[uyari] {ad}: {type(e).__name__}", file=sys.stderr)
        if i % 10 == 9 or i == len(benim) - 1:
            yol.write_text(json.dumps(depo), encoding="utf-8")
        if ardisik >= 4 or time.monotonic() - basla > 100 * 60:
            break
    yol.write_text(json.dumps(depo), encoding="utf-8")
    print(f"kap {parca}/{sayi}: gereken {len(isler)}, eksik {len(benim)}, denenen {len(depo) + hata}, okunan {sum(bool(v) for v in depo.values())}, "
          f"raporu yok/tanınmadı {[a for a, v in depo.items() if not v][:40]}, hata {hata}")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("is_")
    a.add_argument("--parca", type=int, default=0)
    a.add_argument("--sayi", type=int, default=1)
    x = a.parse_args()
    {"isy": lambda: is_isy(x.parca, x.sayi), "liste": lambda: is_liste(x.parca, x.sayi), "fiyat": is_fiyat, "olay": is_olay, "sektor": is_sektor,
     "kap": lambda: is_kap(x.parca, x.sayi)}[x.is_]()
