"""Varlık dağılımı ve piyasaya giriş zamanlaması testi: hisse, altın, dolar, katılım fonu.

Soru: "Piyasaya girmek için uygun bir dönemde miyiz?" ve "Düşüşte para nerede beklemeli?"

Giriş sinyalleri (her hafta sonu, yalnızca o gün bilinenle; uygulama ertesi hafta):
  1. Trend: BIST 100 40 haftalık ortalamasının üstünde
  2. Faiz yönü: TCMB politika faizi son 13 haftada düşmüş ya da sabit (artırım döneminde değil)
  3. Enflasyon eğilimi: yıllık TÜFE 3 ay öncesinden düşük (bir ay gecikmeyle, açıklandığı için)
  4. Kur sakin: dolar/TL son 13 haftada %8'den az artmış
  5. Seçim yok: önümüzdeki 30 gün içinde seçim yok
Giriş puanı = sağlanan sinyal oranı. Karar: >= %75 "giriş uygun", %40-75 "kademeli gir", altı "bekle".
Teyitler (puana girmez; "giriş uygun" demeden önce aranır, sağlanmazsa karar "kademeli gir"e iner):
  - Hacim: BIST 100 işlem hacminin 10 haftalık ortalaması 40 haftalığın üstünde (yükseliş hacimle destekleniyor)
  - Fon akışı: hisse senedi fonlarından son 4 haftada net çıkış yok (src/fon_akisi.py)
Bir teyit ancak 2020-2025'te sonucu bozmuyorsa ve 6 aylık dönemlerin çoğunda yardım ediyorsa canlıda kullanılır;
karar data/giris_teyit.json dosyasına yazılır.
CDS geçmişi ücretsiz kaynakta yok; kur ve faiz sinyalleri risk algısının yerini tutar.

Dağılım stratejileri (test öncesinde tanımlandı, hepsi raporlanır):
  Hep hisse, hep fon, sabit karma, trend, trend + altın, giriş puanı.
2020-2025 referans, 2026 ayrı kontrol; ayrıca her 6 aylık dönem için ayrı tablo.

    python -m src.dagilim_testi   -> raporlar/dagilim_testi_<tarih>.md
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEYIT_DOSYASI = KOK / "data" / "giris_teyit.json"
TEYITLER = {"hacim_teyit": "Hacim teyidi", "fon_teyit": "Fon akışı teyidi"}
REFERANS = (pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
VARLIKLAR = ("hisse", "altin", "dolar", "fon")

KARAR = [(0.75, "giriş uygun"), (0.40, "kademeli gir"), (-1, "bekle")]
DAGILIM_KARARA_GORE = {
    "giriş uygun": {"hisse": 1.0},
    "kademeli gir": {"hisse": 0.5, "altin": 0.25, "fon": 0.25},
    "bekle": {"fon": 0.5, "altin": 0.3, "dolar": 0.2},
}


# ----------------------------------------------------------------- sinyaller
def sinyaller(hisse: pd.Series, faiz: pd.Series | None, tufe_yillik: pd.Series | None,
              dolar: pd.Series | None, secimler: list[pd.Timestamp],
              hacim: pd.Series | None = None, fon_akis: pd.Series | None = None) -> pd.DataFrame:
    """Haftalık (Cuma) sinyal tablosu; her satır o hafta sonunda bilinenlerle hesaplanır. NaN = veri yok."""
    idx = hisse.index
    tekil = lambda x: x[~x.index.duplicated(keep="last")].sort_index() if x is not None else None
    faiz, tufe_yillik, dolar = tekil(faiz), tekil(tufe_yillik), tekil(dolar)
    s = pd.DataFrame(index=idx)
    ort = hisse.rolling(40, min_periods=40).mean()
    s["trend"] = (hisse > ort).where(ort.notna())
    if faiz is not None and len(faiz):
        f = faiz.reindex(idx, method="ffill")
        s["faiz"] = (f <= f.shift(13)).where(f.shift(13).notna())
    if tufe_yillik is not None and len(tufe_yillik):
        # TÜFE ayın verisi sonraki ayın başında açıklanır: bir ay ileri kaydır
        t = tufe_yillik.copy()
        t.index = t.index + pd.offsets.MonthBegin(1) + pd.Timedelta(days=3)
        tt = t.reindex(idx, method="ffill")
        s["enflasyon"] = (tt < tt.shift(13)).where(tt.shift(13).notna())
    if dolar is not None and len(dolar):
        d = dolar.reindex(idx, method="ffill")
        s["kur"] = (d / d.shift(13) - 1 < 0.08).where(d.shift(13).notna())
    s["secim"] = [not any(0 <= (e - t).days <= 30 for e in secimler) for t in idx]
    if hacim is not None and len(hacim.dropna()):
        h = tekil(hacim).reindex(idx).where(lambda x: x > 0)
        k, u = h.rolling(10, min_periods=8).mean(), h.rolling(40, min_periods=30).mean()
        s["hacim_teyit"] = (k > u).where(k.notna() & u.notna())
    if fon_akis is not None and len(fon_akis.dropna()):
        f = tekil(fon_akis).reindex(idx)
        t4 = f.rolling(4, min_periods=3).sum()
        s["fon_teyit"] = (t4 >= 0).where(t4.notna())
    return s


def giris_puani(s: pd.DataFrame) -> pd.Series:
    sut = [c for c in ("trend", "faiz", "enflasyon", "kur", "secim") if c in s]
    v = s[sut].astype(float)
    return v.mean(axis=1, skipna=True).where(v.notna().sum(axis=1) >= 3)


def karar_teyitli(puan: float | None, satir: pd.Series, teyitler: list[str]) -> str:
    """'Giriş uygun' ancak istenen teyitler sağlanıyorsa; sağlanmayan (False) teyit varsa 'kademeli gir'.
    Teyit verisi yoksa (NaN) engel sayılmaz."""
    k = karar(puan)
    if k == "giriş uygun" and any(t in satir and satir[t] is not None and not pd.isna(satir[t]) and not bool(satir[t])
                                  for t in teyitler):
        return "kademeli gir"
    return k


def karar(puan: float | None) -> str:
    if puan is None or pd.isna(puan):
        return "bilinmiyor"
    for esik, ad in KARAR:
        if puan >= esik:
            return ad
    return "bekle"


# ----------------------------------------------------------------- stratejiler
def agirliklar(s: pd.DataFrame, altin: pd.Series) -> dict[str, pd.DataFrame]:
    """Her strateji için haftalık hedef ağırlıklar (o hafta sonunda karar, ertesi hafta uygulanır)."""
    idx = s.index
    sabit = lambda **w: pd.DataFrame({v: w.get(v, 0.0) for v in VARLIKLAR}, index=idx)
    trend = s["trend"].fillna(True).astype(bool)
    a = altin.reindex(idx, method="ffill")
    altin_guclu = (a > a.rolling(40, min_periods=40).mean()).fillna(False)
    sonuc = {
        "Hep hisse (BIST 100)": sabit(hisse=1.0),
        "Hep katılım fonu": sabit(fon=1.0),
        "Sabit karma (%50 hisse, %25 altın, %25 fon)": sabit(hisse=0.5, altin=0.25, fon=0.25),
    }
    t = sabit()
    t["hisse"] = trend.astype(float)
    t["fon"] = 1 - t["hisse"]
    sonuc["Trend: yükselişte hisse, düşüşte fon"] = t
    ta = sabit()
    ta["hisse"] = trend.astype(float)
    ta["altin"] = (~trend & altin_guclu) * 0.5
    ta["fon"] = 1 - ta["hisse"] - ta["altin"]
    sonuc["Trend + altın: düşüşte altın güçlüyse yarısı altın"] = ta
    puan = giris_puani(s)
    for ad, teyit in [("Giriş puanı: uygun / kademeli / bekle", []),
                      *[(f"Giriş puanı + {TEYITLER[t].lower()}", [t]) for t in TEYITLER if t in s],
                      *([("Giriş puanı + iki teyit", list(TEYITLER))] if all(t in s for t in TEYITLER) else [])]:
        gp = sabit()
        for i, p in zip(idx, puan):
            k = karar_teyitli(p, s.loc[i], teyit)
            for v, w in DAGILIM_KARARA_GORE.get(k, {"hisse": 1.0}).items():
                gp.at[i, v] = w
        sonuc[ad] = gp
    return sonuc


def teyit_karari(ozet_ref: pd.DataFrame, donem: pd.DataFrame) -> dict:
    """Her teyit canlıda kullanılsın mı? Ölçüt (test öncesinde belirlendi): 2020-2025'te teyitli strateji
    yıllık getiriden en fazla 1 puan kaybetmeli, en büyük düşüşü kötüleştirmemeli ve sonucun farklı olduğu
    6 aylık dönemlerin en az yarısında daha iyi olmalı."""
    taban = "Giriş puanı: uygun / kademeli / bekle"
    o = ozet_ref.set_index("Strateji") if len(ozet_ref) else pd.DataFrame()
    sonuc = {}
    for t, ad in TEYITLER.items():
        st = f"Giriş puanı + {ad.lower()}"
        if st not in o.index or taban not in o.index:
            sonuc[t] = {"kullan": False, "neden": "veri yok"}
            continue
        dg = o.at[st, "Yıllık getiri"] - o.at[taban, "Yıllık getiri"]
        dd = o.at[st, "En büyük düşüş"] - o.at[taban, "En büyük düşüş"]
        fark = (donem[st] - donem[taban]).dropna() if st in donem and taban in donem else pd.Series(dtype=float)
        fark = fark[fark.abs() > 1e-6]
        iyi, kotu = int((fark > 0).sum()), int((fark < 0).sum())
        kullan = bool(dg >= -0.01 and dd >= -0.005 and (iyi >= kotu) and (iyi + kotu) > 0)
        sonuc[t] = {"kullan": kullan,
                    "neden": (f"yıllık getiri farkı {dg*100:+.1f} puan, en büyük düşüş farkı {dd*100:+.1f} puan, "
                              f"farklı sonuç veren {iyi + kotu} dönemin {iyi}'inde daha iyi")}
    return sonuc


def simule(agirlik: pd.DataFrame, getiriler: pd.DataFrame) -> pd.Series:
    """Haftalık yeniden dengeleme; bu haftanın ağırlığı geçen hafta sonundaki karardır."""
    w = agirlik.shift(1).reindex(getiriler.index).fillna(0.0)
    w.iloc[0] = agirlik.iloc[0]
    r = (w[list(VARLIKLAR)] * getiriler[list(VARLIKLAR)].fillna(0.0)).sum(axis=1)
    return (1 + r).cumprod()


def ozet(deger: pd.Series, tufe: pd.Series | None) -> dict:
    d = deger.dropna()
    if len(d) < 3:
        return {}
    yil = (d.index[-1] - d.index[0]).days / 365.25
    toplam = d.iloc[-1] / d.iloc[0] - 1
    t = None
    if tufe is not None and len(tufe.dropna()):
        tt = tufe.reindex(d.index, method="ffill").dropna()
        t = tt.iloc[-1] / tt.iloc[0] - 1 if len(tt) > 1 else None
    return {"Yıllık getiri": (1 + toplam) ** (1 / yil) - 1 if yil > 0 else None, "Toplam getiri": toplam,
            "En büyük düşüş": float((d / d.cummax() - 1).min()),
            "Reel toplam": (1 + toplam) / (1 + t) - 1 if t is not None else None}


def donemler(degerler: dict[str, pd.Series], tufe: pd.Series | None, bas: pd.Timestamp, bit: pd.Timestamp) -> pd.DataFrame:
    """Her 6 aylık dönem (Ocak-Haziran, Temmuz-Aralık) için getiri."""
    satirlar = []
    t = pd.Timestamp(bas.year, 1 if bas.month <= 6 else 7, 1)
    while t < bit:
        t2 = t + pd.DateOffset(months=6)
        r = {"Dönem": f"{t:%m.%Y}-{(t2 - pd.Timedelta(days=1)):%m.%Y}"}
        for ad, s in [*degerler.items(), *([("TÜFE", tufe)] if tufe is not None else [])]:
            s = s.dropna()
            a, b = s[s.index < t], s[s.index < t2]
            r[ad] = float(b.iloc[-1] / a.iloc[-1] - 1) if len(a) and len(b) and s.index[-1] >= t2 - pd.Timedelta(days=10) else None
        satirlar.append(r)
        t = t2
    return pd.DataFrame(satirlar)


def sinyal_testi(s: pd.DataFrame, hisse: pd.Series, hafta: int = 26) -> pd.DataFrame:
    """Her sinyal için: sinyal olumluyken ve olumsuzken BIST 100'ün sonraki 6 aylık ortalama getirisi."""
    ileri = hisse.shift(-hafta) / hisse - 1
    satirlar = []
    for ad, aciklama in [("trend", "BIST 100 40 haftalık ortalama üstünde"), ("faiz", "Faiz düşüyor/sabit"),
                         ("enflasyon", "Enflasyon düşüyor"), ("kur", "Kur sakin"), ("secim", "Yakında seçim yok"),
                         ("hacim_teyit", "Teyit: hacim artıyor"), ("fon_teyit", "Teyit: fonlardan çıkış yok")]:
        if ad not in s:
            continue
        k = pd.DataFrame({"s": s[ad], "g": ileri}).dropna()
        if k.empty:
            continue
        olumlu, olumsuz = k[k["s"].astype(bool)]["g"], k[~k["s"].astype(bool)]["g"]
        satirlar.append({"Sinyal": aciklama, "Olumlu hafta": len(olumlu), "Olumsuz hafta": len(olumsuz),
                         "6 ay sonra (olumlu)": olumlu.mean() if len(olumlu) else None,
                         "6 ay sonra (olumsuz)": olumsuz.mean() if len(olumsuz) else None})
    p = pd.DataFrame({"p": giris_puani(s), "g": ileri}).dropna()
    for ad in ("giriş uygun", "kademeli gir", "bekle"):
        g = p[p["p"].map(karar) == ad]["g"]
        satirlar.append({"Sinyal": f"Giriş puanı: {ad}", "Olumlu hafta": len(g), "Olumsuz hafta": None,
                         "6 ay sonra (olumlu)": g.mean() if len(g) else None, "6 ay sonra (olumsuz)": None})
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- rapor
def _y(v):
    return "–" if v is None or (isinstance(v, float) and pd.isna(v)) else f"%{v*100:+.0f}"


def _tablo(df: pd.DataFrame, yuzde_disi: tuple = ()) -> str:
    t = df.copy()
    for c in t.columns:
        if t[c].dtype.kind == "f" and c not in yuzde_disi:
            t[c] = t[c].map(_y)
    return t.astype(object).where(t.notna(), "–").to_markdown(index=False)


def teyit_ayari(yol: Path = TEYIT_DOSYASI) -> dict:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except Exception:
        return {}


def bugunku_durum(s: pd.DataFrame, teyit: dict | None = None) -> str:
    son = s.dropna(how="all").iloc[-1]
    puan = giris_puani(s).dropna()
    p = puan.iloc[-1] if len(puan) else None
    teyit = teyit if teyit is not None else teyit_ayari()
    kullanilan = [t for t, v in teyit.items() if t in TEYITLER and v.get("kullan")]
    k = karar_teyitli(p, son, kullanilan)
    adlar = {"trend": "BIST 100 40 haftalık ortalamanın üstünde", "faiz": "TCMB faizi düşüyor ya da sabit",
             "enflasyon": "yıllık enflasyon 3 ay öncesinden düşük", "kur": "dolar/TL son 3 ayda sakin",
             "secim": "önümüzdeki 30 günde seçim yok"}
    satir = [f"- {'✅' if bool(son[a]) else '❌'} {ad}" for a, ad in adlar.items() if a in son and pd.notna(son[a])]
    tad = {"hacim_teyit": "teyit: işlem hacmi artıyor (10 haftalık ort. > 40 haftalık)",
           "fon_teyit": "teyit: hisse fonlarından son 4 haftada net çıkış yok"}
    for t, ad in tad.items():
        if t in son and pd.notna(son[t]):
            not_ = "" if t in kullanilan else " (geçmiş testte işe yaramadığı için karara katılmıyor)" if t in teyit else " (henüz test edilmedi, karara katılmıyor)"
            satir.append(f"- {'✅' if bool(son[t]) else '❌'} {ad}{not_}")
    dag = DAGILIM_KARARA_GORE.get(k, {})
    dag_metni = ", ".join(f"%{w*100:.0f} {dict(hisse='hisse', altin='altın', dolar='dolar', fon='katılım fonu')[v]}"
                          for v, w in dag.items())
    return (f"**Bugünkü durum ({min(s.index[-1], pd.Timestamp.today().normalize()):%d.%m.%Y}): {k[:1].upper() + k[1:]}** (giriş puanı %{(p or 0)*100:.0f})\n\n"
            + "\n".join(satir) + (f"\n\nBu karara karşılık gelen dağılım: {dag_metni}." if dag_metni else ""))


def _fon_kayit_notu() -> str:
    try:
        from src import fon_akisi
        b = fon_akisi.kayit_baslangici()
        return f" ({b:%d.%m.%Y}'den beri)" if b is not None else " (kayıt yeni başladı)"
    except Exception:
        return ""


def teyit_md(t: dict) -> str:
    if not t:
        return "Teyit verisi yok."
    return "\n".join(f"- **{TEYITLER[k]}:** {'KULLANILIYOR' if v['kullan'] else 'kullanılmıyor'} ({v['neden']})"
                     for k, v in t.items())


def rapor(s: pd.DataFrame, ozet_ref: pd.DataFrame, ozet_oos: pd.DataFrame, donem: pd.DataFrame,
          sinyal: pd.DataFrame, fon_adi: str, teyit: dict | None = None) -> str:
    return f"""# Varlık dağılımı ve piyasaya giriş zamanlaması ({date.today():%d.%m.%Y})

Hisse = BIST 100 (temettü hariç), fon = {fon_adi}, altın = gram altın, dolar = dolar/TL. Her hafta sonu yalnızca
o gün bilinenle karar verildi, ertesi hafta uygulandı. Bilgi amaçlıdır, yatırım tavsiyesi değildir.

{bugunku_durum(s, teyit)}

## Teyitler işe yarıyor mu?

"Giriş uygun" demeden önce hacim ve fon akışı teyidi aranırsa sonuç iyileşiyor mu? Ölçüt test öncesinde
belirlendi: yıllık getiriden en fazla 1 puan kaybetmemeli, en büyük düşüşü kötüleştirmemeli ve sonucun farklı
olduğu 6 aylık dönemlerin en az yarısında daha iyi olmalı.

{teyit_md(teyit or {})}

Fon akışı: TEFAS Nisan 2026'dan beri fon büyüklüğü geçmişini vermiyor. Hisse fonlarının büyüklüğü bu yüzden
her iş günü kaydediliyor{_fon_kayit_notu()}; kayıt en az bir yıl olunca teyit aynı ölçütle test edilecek.
Tasfiye edilen fonlar (2026 Tera Portföy krizi) kayıtta olmadığı için çıkış olduğundan az görünebilir.

## 2020-2025 sonuçları

{_tablo(ozet_ref)}

## Her 6 aylık dönem

{_tablo(donem)}

## Sinyaller tek tek: olumluyken ve olumsuzken BIST 100'ün sonraki 6 ayı (2020-2025)

{_tablo(sinyal, yuzde_disi=("Olumlu hafta", "Olumsuz hafta"))}

## 2026 kontrolü (kurallar bu dönemi görmedi)

{_tablo(ozet_oos) if len(ozet_oos) else "Veri yok."}

## Nasıl okunur

- **Giriş uygun:** sinyallerin en az %75'i olumlu; para hisseye.
- **Kademeli gir:** karışık; yarısı hisse, kalanı altın ve katılım fonu.
- **Bekle:** sinyallerin çoğu olumsuz; katılım fonu, altın ve biraz dolar.
- Sinyaller ve eşikler test öncesinde belirlendi. Bir stratejiyi canlı kurala çevirmek ayrı bir karardır;
  2026 kontrolü ve 6 aylık dönemlerin tutarlılığıyla birlikte değerlendirilmelidir.
- CDS geçmişi ücretsiz kaynakta olmadığı için kullanılmadı.
"""


# ----------------------------------------------------------------- ana akış
def _haftalik(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = pd.to_datetime(s.index).tz_localize(None)
    return s.resample("W-FRI").last().ffill()


def veri_topla(bas: str = "2018-01-01", fon_kayit: bool = False, vergi_sonrasi: bool = True):
    """fon_kayit=True ise hisse fonlarının bugünkü büyüklüğü de kayda eklenir (günlük makro kontrolü)."""
    import borsapy as bp

    from src import katilim_fonu, siyasi_takvim, veri
    from src.temel_skor import kurallari_oku

    xu = veri.endeks_gecmisi("XU100", "10y")
    hisse = _haftalik(xu["Close"])
    seriler = {"hisse": hisse}
    hacim = None
    if "Volume" in xu:
        v = pd.to_numeric(xu["Volume"], errors="coerce")   # yalnızca kendi geçmişiyle kıyaslanır (ölçek önemsiz)
        v.index = pd.to_datetime(v.index).tz_localize(None)
        hacim = v.resample("W-FRI").sum(min_count=1)
    fon_akis = None
    try:
        from src import fon_akisi
        fon_akis = fon_akisi.haftalik(kayit=fon_kayit)
    except Exception as e:
        print(f"[uyari] fon akışı: {e}", file=sys.stderr)
    for ad, kod in (("altin", "gram-altin"), ("dolar", "USD")):
        try:
            from src.piyasa import fx_gecmis
            seriler[ad] = _haftalik(fx_gecmis(kod, baslangic=str(bas)[:10]))
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    ayar = kurallari_oku()["geri_test"].get("nakit_fon_kodu") or "otomatik"
    kod, fon = katilim_fonu.seri(ayar, bas)
    fon_adi = f"katılım para piyasası fonu {kod} ({fon.index[0]:%m.%Y}'den beri)" if fon is not None else "veri yok (getiri 0)"
    if fon is not None and vergi_sonrasi:
        from src import vergi
        fon = vergi.net_seri(fon)
        fon_adi += f", vergi sonrası (%{vergi.fon_orani()*100:.1f} stopaj)"
    seriler["fon"] = _haftalik(fon) if fon is not None else pd.Series(1.0, index=hisse.index)
    faiz = None
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] TCMB faizi: {e}", file=sys.stderr)
    tufe_yillik, tufe_endeks = None, None
    try:
        t = bp.Inflation().tufe(start=bas)
        t.index = pd.to_datetime(t.index).tz_localize(None)
        t = t.sort_index()
        tufe_yillik = pd.to_numeric(t["YearlyInflation"], errors="coerce") / 100
        tufe_endeks = (1 + pd.to_numeric(t["MonthlyInflation"], errors="coerce") / 100).cumprod()
    except Exception as e:
        print(f"[uyari] TÜFE: {e}", file=sys.stderr)
    secimler = [o["tarih"] for o in siyasi_takvim.olaylar() if o["tur"] == "secim"]
    return seriler, faiz, tufe_yillik, tufe_endeks, secimler, fon_adi, hacim, fon_akis


def main() -> int:
    seriler, faiz, tufe_yillik, tufe_endeks, secimler, fon_adi, hacim, fon_akis = veri_topla("2019-01-01")
    fiyat = pd.DataFrame(seriler).ffill()
    fiyat = fiyat[fiyat.index >= "2018-01-01"]
    s = sinyaller(fiyat["hisse"], faiz, tufe_yillik, fiyat.get("dolar"), secimler, hacim, fon_akis)
    print(f"[bilgi] hacim teyidi dolu %{s['hacim_teyit'].notna().mean()*100 if 'hacim_teyit' in s else 0:.0f}, "
          f"fon teyidi dolu %{s['fon_teyit'].notna().mean()*100 if 'fon_teyit' in s else 0:.0f}", file=sys.stderr)
    getiriler = fiyat.where(fiyat > 0).pct_change(fill_method=None).replace([float("inf"), float("-inf")], float("nan"))
    for v in VARLIKLAR:
        if v not in getiriler:
            getiriler[v] = 0.0
    w = agirliklar(s, fiyat.get("altin", fiyat["hisse"]))
    tufe_h = tufe_endeks.resample("W-FRI").last().ffill() if tufe_endeks is not None else None

    def bolum(bas, bit):
        g = getiriler[(getiriler.index >= bas) & (getiriler.index <= bit)]
        return {ad: simule(a, g) for ad, a in w.items()}
    ref = bolum(*REFERANS)
    oos = bolum(REFERANS[1] + pd.Timedelta(days=1), fiyat.index[-1])
    ozet_ref = pd.DataFrame([{"Strateji": ad, **ozet(d, tufe_h)} for ad, d in ref.items()])
    ozet_oos = pd.DataFrame([{"Strateji": ad, **ozet(d, tufe_h)} for ad, d in oos.items() if len(d) > 3])
    tum = bolum(REFERANS[0], fiyat.index[-1])
    donem = donemler(tum, tufe_h, REFERANS[0], fiyat.index[-1])
    sinyal = sinyal_testi(s[(s.index >= REFERANS[0]) & (s.index <= REFERANS[1])], fiyat["hisse"])
    bitis = lambda d: pd.Timestamp(int(d.split("-")[1][3:]), int(d.split("-")[1][:2]), 1)
    ref_donem = donem[[bitis(d) <= REFERANS[1] for d in donem["Dönem"]]] if len(donem) else donem
    teyit = teyit_karari(ozet_ref, ref_donem)
    TEYIT_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    TEYIT_DOSYASI.write_text(json.dumps({**teyit, "_tarih": date.today().isoformat()}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    metin = rapor(s, ozet_ref, ozet_oos, donem, sinyal, fon_adi, teyit)
    (KOK / "raporlar" / f"dagilim_testi_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
