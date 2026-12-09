"""Bu hafta ne bekleniyor: piyasa beklentileri ve açıklanan verilerde sapma (yalnızca bilgi).

Kaynaklar (ücretsiz, anahtar gerektirmez):
- Fed: 30 günlük Fed fonları vadelileri (Yahoo Finance, ZQ<ay><yıl>.CBT) + NY Fed efektif faiz (EFFR) ve hedef
  aralık. Olasılık, CME FedWatch yöntemiyle: toplantı ayının ortalama faizinden toplantı sonrası faiz çıkarılır.
- TCMB Piyasa Katılımcıları Anketi: TCMB sayfasındaki aylık rapor (PDF) "Toplu Sonuçlar" tablosu.
- Veri takvimi: doviz.com (gerçekleşen ve önceki; tarih başlıkları doğru okunur) + ForexFactory haftalık takvim
  (ABD verilerinde beklenti). TR TÜFE ve PPK beklentisi ankete göre.
- Beklentiler her çalıştırmada data/beklentiler/kayit.csv dosyasına yazılır; veri açıklandığında gerçekleşen ile
  beklenen arasındaki sapma bu kayıttan hesaplanır.

Kurallara ve puana girmez.
"""
from __future__ import annotations

import io
import math
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "beklentiler"
H = {"User-Agent": "Mozilla/5.0 (borsa-takip)"}
AYLAR = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6, "Temmuz": 7, "Ağustos": 8,
         "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}
AY_KODU = "FGHJKMNQUVXZ"

# Fed açıklanan toplantı takvimi (federalreserve.gov, karar günü). 2027 tarihleri Fed'e göre geçici.
FOMC = ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28",
        "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15",
        "2027-10-27", "2027-11-17"]

# Takip edilen veriler: (ülke, doviz.com olay adı, ForexFactory başlığı veya None, okunur ad)
IZLENEN = [
    ("ABD", "Enflasyon Oranı (Yıllık)", "CPI y/y", "ABD TÜFE (yıllık)"),
    ("ABD", "Enflasyon Oranı (Aylık)", "CPI m/m", "ABD TÜFE (aylık)"),
    ("ABD", "Çekirdek Enflasyon Oranı (Aylık)", "Core CPI m/m", "ABD çekirdek TÜFE (aylık)"),
    ("ABD", "Çekirdek Enflasyon Oranı (Yıllık)", "Core CPI y/y", "ABD çekirdek TÜFE (yıllık)"),
    ("ABD", "Tarım Dışı İstihdam", "Non-Farm Employment Change", "ABD tarım dışı istihdam (bin)"),
    ("ABD", "İşsizlik Oranı", "Unemployment Rate", "ABD işsizlik oranı"),
    ("ABD", "Fed Maksimum Gösterge Faiz Oranı", "Federal Funds Rate", "Fed faiz kararı (üst sınır)"),
    ("ABD", "Çekirdek PCE Deflatör (Aylık)", "Core PCE Price Index m/m", "ABD çekirdek PCE (aylık)"),
    ("Türkiye", "Enflasyon Oranı (Aylık)", None, "TR TÜFE (aylık)"),
    ("Türkiye", "Enflasyon Oranı (Yıllık)", None, "TR TÜFE (yıllık)"),
    ("Türkiye", "TCMB Faiz Kararı", None, "TCMB politika faizi"),
    ("Türkiye", "İşsizlik Oranı", None, "TR işsizlik oranı"),
]


# ---------------------------------------------------------------- yardımcılar
def sayi(metin) -> float | None:
    """'%1,11' → 1.11, '4.25%' → 4.25, '50K' → 50, '-6,7' → -6.7, '1,295' (binlik) → 1.295 (ondalık kabul)."""
    if metin is None or (isinstance(metin, float) and pd.isna(metin)):
        return None
    s = str(metin).strip().replace("%", "").replace("K", "").replace("B", "").replace("M", "").strip()
    if not s or s in ("-", "–"):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _dolu(x) -> bool:
    return x is not None and not (isinstance(x, float) and pd.isna(x)) and str(x).strip() not in ("", "nan", "None")


def _get(url: str, **kw):
    import requests

    r = requests.get(url, headers=H, timeout=kw.pop("timeout", 30), **kw)
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- Fed
def sonraki_fomc(bugun: date) -> date | None:
    for t in FOMC:
        d = date.fromisoformat(t)
        if d >= bugun:
            return d
    return None


def fed_olasiliklari(r_once: float, ay_fiyat: float, toplanti: date, sonraki_ay_fiyat: float | None = None,
                     adim: float = 0.25) -> dict:
    """CME FedWatch yöntemi. r_once: toplantı öncesi efektif faiz (EFFR). ay_fiyat: toplantı ayının vadeli fiyatı
    (100 - ortalama faiz). Toplantı ayın son haftasındaysa bir sonraki ayın fiyatı kullanılır.
    Dönen: {"sonrasi": ima edilen faiz, "degisim": puan, "olasiliklar": {bp değişim: olasılık}}."""
    import calendar

    n = calendar.monthrange(toplanti.year, toplanti.month)[1]
    d = toplanti.day                      # karar günü dahil eski faiz; ertesi günden itibaren yeni faiz
    ort = 100 - ay_fiyat
    if n - d < 7 and sonraki_ay_fiyat is not None:
        sonra = 100 - sonraki_ay_fiyat
    else:
        sonra = (ort * n - r_once * d) / (n - d)
    deg = sonra - r_once
    k = deg / adim
    alt = math.floor(k + 1e-9)
    p_ust = k - alt
    ol = {}
    for adimlar, p in ((alt, 1 - p_ust), (alt + 1, p_ust)):
        if p > 0.005:
            ol[int(round(adimlar * adim * 100))] = round(p, 3)
    return {"sonrasi": sonra, "degisim": deg, "olasiliklar": ol}


def _zq_fiyat(yil: int, ay: int) -> float | None:
    import yfinance as yf

    sembol = f"ZQ{AY_KODU[ay - 1]}{yil % 100:02d}.CBT"
    d = yf.Ticker(sembol).history(period="5d")
    return float(d["Close"].dropna().iloc[-1]) if d is not None and len(d.dropna()) else None


def _effr() -> dict:
    j = _get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json", timeout=20).json()
    r = j["refRates"][0]
    return {"effr": float(r["percentRate"]), "alt": float(r["targetRateFrom"]), "ust": float(r["targetRateTo"]),
            "tarih": r["effectiveDate"]}


def fed(bugun: date) -> dict | None:
    t = sonraki_fomc(bugun)
    if t is None:
        return None
    e = _effr()
    ay = _zq_fiyat(t.year, t.month)
    sy, sa = (t.year + 1, 1) if t.month == 12 else (t.year, t.month + 1)
    sonraki = _zq_fiyat(sy, sa)
    if ay is None:
        return None
    o = fed_olasiliklari(e["effr"], ay, t, sonraki)
    return {"toplanti": t.isoformat(), **e, **o}


def fed_metni(f: dict | None) -> str:
    if not f:
        return "Fed vadeli fiyatları alınamadı."
    t = date.fromisoformat(f["toplanti"])
    parcalar = []
    for bp_, p in sorted(f["olasiliklar"].items(), key=lambda x: -x[1]):
        ad = "sabit" if bp_ == 0 else (f"{bp_} baz puan artırım" if bp_ > 0 else f"{-bp_} baz puan indirim")
        parcalar.append(f"%{p*100:.0f} {ad}")
    return (f"**Fed ({t:%d.%m.%Y}):** vadeli piyasa fiyatlaması {', '.join(parcalar)}. Şu anki hedef aralık "
            f"%{f['alt']:.2f}–{f['ust']:.2f} (efektif %{f['effr']:.2f}); toplantı sonrası ima edilen efektif faiz "
            f"%{f['sonrasi']:.2f}. Kaynak: 30 günlük Fed fonları vadelileri ve NY Fed, FedWatch yöntemiyle hesap.")


# ---------------------------------------------------------------- TCMB Piyasa Katılımcıları Anketi
PKA_SAYFA = ("https://www.tcmb.gov.tr/wps/wcm/connect/tr/tcmb+tr/main+menu/istatistikler/egilim+anketleri/"
             "piyasa+katilimcilari+anketi")
_SAYI = r"-?\d+,\d+"


def pka_ayristir(metin: str) -> dict:
    """PKA aylık rapor metninden (pypdf) toplu sonuçlar ve önceki anket değerleri."""
    s = {}
    m = re.search(r"(\d{4}) yılı (\w+) ayı Piyasa Katılımcıları Anketi", metin)
    if m and m.group(2) in AYLAR:
        s["anket"] = f"{m.group(1)}-{AYLAR[m.group(2)]:02d}"
    f = lambda x: float(x.replace(",", "."))
    m = re.search(r"Tüketici enflasyonu beklentiniz nedir\? \(%\)\s+((?:" + _SAYI + r"\s*){8})", metin)
    if m:
        v = [f(x) for x in re.findall(_SAYI, m.group(1))]
        s["tufe"] = {"cari_ay": v[0], "bir_ay_sonra": v[1], "iki_ay_sonra": v[2], "yil_sonu": v[3],
                     "12_ay": v[4], "gelecek_yil_sonu": v[5], "24_ay": v[6]}
    m = re.search(r"ABD Dolar kuru beklentiniz nedir\?\s*\(TL\)\s+((?:" + _SAYI + r"\s*){3})", metin)
    if m:
        v = [f(x) for x in re.findall(_SAYI, m.group(1))]
        s["kur"] = {"ay_sonu": v[0], "yil_sonu": v[1], "12_ay": v[2]}
    m = re.search(r"İlk Toplantı.*?24 Ay Sonrası\s+((?:" + _SAYI + r"\s*){7})", metin, re.S)
    if m:
        v = [f(x) for x in re.findall(_SAYI, m.group(1))]
        s["faiz"] = {"ilk_toplanti": v[0], "ikinci_toplanti": v[1], "ucuncu_toplanti": v[2], "yil_sonu": v[3],
                     "12_ay": v[4]}
    tek = re.sub(r"\s+", " ", metin)
    onceki = {}
    for anahtar, desen in (("tufe_yil_sonu", r"cari yıl sonu tüketici enflasyonu \(TÜFE\) beklentisi"),
                           ("tufe_12_ay", r"12 ay sonrası TÜFE beklentisi"),
                           ("tufe_24_ay", r"24 ay sonrası TÜFE beklentisi"),
                           ("kur_yil_sonu", r"cari yıl sonu döviz kuru \(ABD Doları/TL\) beklentisi"),
                           ("kur_12_ay", r"12 ay sonrası döviz kuru beklentisi")):
        m = re.search(desen + r" (?:ise )?bir önceki anket döneminde (?:yüzde )?(" + _SAYI + ")", tek)
        if m:
            onceki[anahtar] = f(m.group(1))
    s["onceki"] = onceki
    return s


def pka() -> dict | None:
    from pypdf import PdfReader

    html = _get(PKA_SAYFA).text
    m = re.search(r'href="([^"]*PKA_Rapor\.pdf[^"]*)"', html)
    if not m:
        return None
    url = m.group(1).replace("&amp;", "&")
    url = url if url.startswith("http") else "https://www.tcmb.gov.tr" + url
    r = PdfReader(io.BytesIO(_get(url).content))
    s = pka_ayristir("\n".join(p.extract_text() or "" for p in r.pages))
    s["kaynak"] = url
    return s if "tufe" in s or "faiz" in s else None


def pka_metni(p: dict | None) -> str:
    if not p:
        return "TCMB Piyasa Katılımcıları Anketi okunamadı."
    o = p.get("onceki", {})
    ok = lambda k: f" (önceki %{o[k]:.2f})" if k in o else ""
    okk = lambda k: f" (önceki {o[k]:.2f})" if k in o else ""
    ay = ""
    if p.get("anket"):
        y, a = p["anket"].split("-")
        ay = f" ({[k for k, v in AYLAR.items() if v == int(a)][0]} {y})"
    sat = [f"**TCMB Piyasa Katılımcıları Anketi{ay}:**", ""]
    if "faiz" in p:
        fz = p["faiz"]
        sat.append(f"- Politika faizi: ilk PPK %{fz['ilk_toplanti']:.2f}, yıl sonu %{fz['yil_sonu']:.2f}, "
                   f"12 ay sonra %{fz['12_ay']:.2f}")
    if "tufe" in p:
        t = p["tufe"]
        sat.append(f"- TÜFE: bu ay aylık %{t['cari_ay']:.2f}, yıl sonu %{t['yil_sonu']:.2f}{ok('tufe_yil_sonu')}, "
                   f"12 ay sonra %{t['12_ay']:.2f}{ok('tufe_12_ay')}, 24 ay sonra %{t['24_ay']:.2f}{ok('tufe_24_ay')}")
    if "kur" in p:
        k = p["kur"]
        sat.append(f"- Dolar/TL: yıl sonu {k['yil_sonu']:.2f}{okk('kur_yil_sonu')}, 12 ay sonra {k['12_ay']:.2f}"
                   f"{okk('kur_12_ay')}")
    return "\n".join(sat)


# ---------------------------------------------------------------- veri takvimi
def doviz_ayristir(html: str, ulke: str) -> list[dict]:
    """doviz.com takvim HTML'i: her tarih başlığı kendinden sonraki satırlara uygulanır (borsapy yalnızca ilk
    başlığı okuyordu, olaylar yanlış güne yazılıyordu). Sekmeler aynı olayları tekrarlar; tekilleştirilir."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    gun, cikti, gorulen = None, [], set()
    for el in soup.find_all(["div", "tr"]):
        if el.name == "div" and "text-bold" in (el.get("class") or []) and "text-center" in (el.get("class") or []):
            p = el.get_text(strip=True).split()
            if len(p) == 3 and p[1] in AYLAR:
                gun = date(int(p[2]), AYLAR[p[1]], int(p[0]))
            continue
        if el.name != "tr" or gun is None:
            continue
        td = el.find_all("td")
        if len(td) < 7:
            continue
        onem = td[2].find("span")
        onem = next((c for c in (onem.get("class") or []) if c in ("low", "mid", "high")), "low") if onem else "low"
        satir = {"tarih": gun, "saat": td[0].get_text(strip=True), "ulke": ulke, "olay": td[3].get_text(strip=True),
                 "onem": onem, "gerceklesen": td[4].get_text(strip=True) or None,
                 "beklenti": td[5].get_text(strip=True) or None, "onceki": td[6].get_text(strip=True) or None}
        anahtar = (satir["tarih"], satir["saat"], satir["olay"])
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            cikti.append(satir)
    return cikti


def doviz_takvim(ulkeler=("US", "TR"), onem: str = "high") -> pd.DataFrame:
    from borsapy._providers.dovizcom_calendar import DovizcomCalendarProvider as P

    import requests

    p = P()
    satirlar = []
    for u in ulkeler:
        r = requests.get(P.BASE_URL, params={"country": u, "importance": "3" if onem == "high" else "3,2"},
                         headers=p._get_auth_headers(), timeout=30)
        r.raise_for_status()
        satirlar += doviz_ayristir(r.json().get("calendarHTML", ""), P.COUNTRY_MAP.get(u, u))
    return pd.DataFrame(satirlar)


def ff_takvim() -> pd.DataFrame:
    """ForexFactory bu hafta: ABD yüksek önemli olaylar, beklenti ve önceki (saat İstanbul)."""
    d = _get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=20).json()
    sat = []
    for x in d:
        if x.get("country") != "USD" or x.get("impact") != "High":
            continue
        t = pd.Timestamp(x["date"]).tz_convert("Europe/Istanbul")
        sat.append({"tarih": t.date(), "saat": t.strftime("%H:%M"), "baslik": x.get("title"),
                    "beklenti": x.get("forecast") or None, "onceki": x.get("previous") or None})
    return pd.DataFrame(sat)


# ---------------------------------------------------------------- beklenti kaydı ve sapma
KAYIT_SUTUN = ["tarih", "ulke", "olay", "ad", "beklenti", "kaynak", "kayit_gunu"]


def beklenti_satirlari(ff: pd.DataFrame, pk: dict | None, dv: pd.DataFrame, bugun: date) -> list[dict]:
    """İzlenen veriler için beklenti kayıtları. ABD: ForexFactory başlığı eşleşirse; TR TÜFE (aylık): anketin
    cari ay beklentisi, açıklanma tarihi takvimden; TCMB kararı: anketin ilk toplantı beklentisi."""
    sat = []
    for ulke, olay, ff_ad, ad in IZLENEN:
        if ff_ad and ff is not None and len(ff):
            for _, r in ff[ff["baslik"] == ff_ad].iterrows():
                if _dolu(r["beklenti"]):
                    sat.append({"tarih": r["tarih"], "ulke": ulke, "olay": olay, "ad": ad, "beklenti": r["beklenti"],
                                "kaynak": "ForexFactory", "kayit_gunu": bugun})
    if pk and dv is not None and len(dv):
        tr = dv[dv["ulke"] == "Türkiye"]
        gelecek = tr[pd.to_datetime(tr["tarih"]) >= pd.Timestamp(bugun)]
        for olay, ad, deger in (("Enflasyon Oranı (Aylık)", "TR TÜFE (aylık)", (pk.get("tufe") or {}).get("cari_ay")),
                                ("TCMB Faiz Kararı", "TCMB politika faizi", (pk.get("faiz") or {}).get("ilk_toplanti"))):
            if deger is None:
                continue
            for _, r in gelecek[gelecek["olay"] == olay].iterrows():
                if not _anket_uygun(pk.get("anket"), r["tarih"], olay):
                    continue
                sat.append({"tarih": r["tarih"], "ulke": "Türkiye", "olay": olay, "ad": ad,
                            "beklenti": f"{deger:.2f}", "kaynak": f"TCMB anketi {pk.get('anket', '')}",
                            "kayit_gunu": bugun})
    return sat


def _anket_uygun(anket: str | None, olay_tarihi: date, olay: str) -> bool:
    """Anketin "cari ay" TÜFE beklentisi, o ayın verisi (ertesi ay başında açıklanır) içindir; "ilk toplantı"
    beklentisi anketten sonraki ilk PPK içindir (anketten en geç 45 gün sonra)."""
    if not anket:
        return False
    y, a = map(int, anket.split("-"))
    if olay == "Enflasyon Oranı (Aylık)":
        sy, sa = (y + 1, 1) if a == 12 else (y, a + 1)
        return (olay_tarihi.year, olay_tarihi.month) == (sy, sa)
    return 0 <= (olay_tarihi - date(y, a, 1)).days <= 45


def kayit_guncelle(yeni: list[dict], yol: Path | None = None) -> pd.DataFrame:
    yol = yol or KLASOR / "kayit.csv"
    eski = pd.read_csv(yol, dtype=str) if yol.exists() else pd.DataFrame(columns=KAYIT_SUTUN)
    df = pd.concat([eski, pd.DataFrame(yeni, columns=KAYIT_SUTUN).astype(str)], ignore_index=True)
    # Aynı olay için en son kaydedilen beklenti geçerli
    df = df.drop_duplicates(subset=["tarih", "ulke", "olay"], keep="last").sort_values(["tarih", "ulke", "olay"])
    yol.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(yol, index=False)
    return df


def sapmalar(dv: pd.DataFrame, kayit: pd.DataFrame, bas: date, bit: date) -> pd.DataFrame:
    """Açıklanan izlenen veriler: gerçekleşen, beklenen, sapma. Beklenti kayıtta yoksa takvimdeki beklenti."""
    if dv is None or not len(dv):
        return pd.DataFrame()
    izlenen = {(u, o): ad for u, o, _, ad in IZLENEN}
    sat = []
    for _, r in dv.iterrows():
        t = r["tarih"]
        if not (bas <= t <= bit) or not _dolu(r.get("gerceklesen")):
            continue
        olay = re.sub(r"\s*\((Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\)$", "",
                      r["olay"])
        ad = izlenen.get((r["ulke"], olay))
        if not ad:
            continue
        k = kayit[(kayit["tarih"] == str(t)) & (kayit["ulke"] == r["ulke"]) & (kayit["olay"] == olay)] \
            if kayit is not None and len(kayit) else pd.DataFrame()
        bek = k["beklenti"].iloc[-1] if len(k) else (r.get("beklenti") if _dolu(r.get("beklenti")) else None)
        kay = k["kaynak"].iloc[-1] if len(k) else ("doviz.com" if bek else "")
        g, b = sayi(r["gerceklesen"]), sayi(bek)
        sat.append({"Tarih": f"{t:%d.%m}", "Veri": ad, "Gerçekleşen": r["gerceklesen"], "Beklenti": bek or "–",
                    "Sapma": f"{g - b:+.2f}" if g is not None and b is not None else "–",
                    "Önceki": r.get("onceki") if _dolu(r.get("onceki")) else "–", "Beklenti kaynağı": kay or "–"})
    return pd.DataFrame(sat)


def gelecek_tablosu(dv: pd.DataFrame, ff: pd.DataFrame, kayit: pd.DataFrame, bas: date, bit: date) -> pd.DataFrame:
    if dv is None or not len(dv):
        return pd.DataFrame()
    sat = []
    for _, r in dv.sort_values(["tarih", "saat"]).iterrows():
        if not (bas <= r["tarih"] <= bit) or _dolu(r.get("gerceklesen")):
            continue
        olay = re.sub(r"\s*\((Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\)$", "",
                      r["olay"])
        k = kayit[(kayit["tarih"] == str(r["tarih"])) & (kayit["ulke"] == r["ulke"]) & (kayit["olay"] == olay)] \
            if kayit is not None and len(kayit) else pd.DataFrame()
        bek = k["beklenti"].iloc[-1] if len(k) else (r.get("beklenti") if _dolu(r.get("beklenti")) else "–")
        sat.append({"Tarih": f"{r['tarih']:%d.%m} {r['saat']}", "Ülke": "ABD" if r["ulke"] == "ABD" else "TR",
                    "Olay": r["olay"], "Beklenti": bek, "Önceki": r.get("onceki") if _dolu(r.get("onceki")) else "–"})
    df = pd.DataFrame(sat)
    return df.drop_duplicates(subset=["Tarih", "Olay"]) if len(df) else df


# ---------------------------------------------------------------- bölüm
def _guvenli(ad, f, *a):
    try:
        return f(*a)
    except Exception as e:
        print(f"[uyari] beklentiler/{ad}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def bolum(bugun: date | None = None, kaydet: bool = True) -> str:
    bugun = bugun or date.today()
    f = _guvenli("fed", fed, bugun)
    pk = _guvenli("pka", pka)
    dv = _guvenli("takvim", doviz_takvim)
    ff = _guvenli("forexfactory", ff_takvim)
    yeni = beklenti_satirlari(ff, pk, dv, bugun) if (ff is not None or pk) else []
    kayit = (_guvenli("kayit", kayit_guncelle, yeni) if kaydet
             else pd.DataFrame(yeni, columns=KAYIT_SUTUN).astype(str))
    sap = sapmalar(dv, kayit, bugun - timedelta(days=10), bugun) if dv is not None else pd.DataFrame()
    gel = gelecek_tablosu(dv, ff, kayit, bugun, bugun + timedelta(days=7)) if dv is not None else pd.DataFrame()
    parcalar = ["## Bu hafta ne bekleniyor", "", fed_metni(f), "", pka_metni(pk), "",
                "### Önümüzdeki 7 gün: önemli veriler ve beklentiler", ""]
    parcalar.append(gel.to_markdown(index=False, disable_numparse=True) if len(gel) else "Takvim alınamadı ya da önemli veri yok.")
    parcalar += ["", "### Son açıklanan veriler: gerçekleşen ve beklenen", ""]
    parcalar.append(sap.to_markdown(index=False, disable_numparse=True) if len(sap) else "Son 10 günde izlenen veri açıklanmadı ya da "
                    "takvim alınamadı.")
    parcalar += ["", "Sapma = gerçekleşen − beklenti (puan). ABD beklentileri ForexFactory, TR TÜFE ve PPK beklentisi "
                 "TCMB Piyasa Katılımcıları Anketi; beklenti açıklanmadan önce kaydedilir (data/beklentiler/kayit.csv). "
                 "Yalnızca bilgi; kurallara ve puana girmez."]
    return "\n".join(parcalar)


if __name__ == "__main__":
    print(bolum(kaydet=False))
