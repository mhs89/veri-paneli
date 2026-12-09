"""Çapraz veri kontrolü: uygulamanın gösterdiği fiyat ve oranları bağımsız kaynaklarla karşılaştırır.

Hazır veri paketi üretilirken (GitHub Actions, hafta içi 06:30 ve 18:45) çalışır; sonuç pakete
"dogrulama" kaydı olarak girer. Uygulama yalnızca bu kaydı okur: ekranda ek ağ çağrısı, ek bekleme yok.

Kaynaklar:
  - Fiyat: TradingView (borsapy, uygulamanın kullandığı) ve Yahoo Finance (bağımsız), toplu indirme
  - Uygulamanın fiyatı: hisse raporundaki kapanış (r.metrik["kapanis"]) ve o fiyatın tarihi
  - Oranlar: İş Yatırım (evren tablosu) ve Yahoo Finance (F/K, PD/DD, piyasa değeri)

Durumlar (en ağırdan hafife):
  şüpheli    -> aynı günün fiyatı kaynaklar arasında eşikten fazla farklı; sayılara güvenmeyin
  eski       -> uygulamadaki fiyat diğer kaynaklardan daha eski günün fiyatı ya da hisse günlerdir işlem görmüyor
  dikkat     -> oranlar (F/K, PD/DD, piyasa değeri) kaynaklar arasında belirgin farklı; yöntem farkı olabilir
  tek kaynak -> karşılaştıracak ikinci kaynak yok
  tutarlı    -> sorun bulunmadı

Not: Borsa MCP ile borsapy aynı geliştiricinin ve aynı kaynakların ürünüdür; bağımsız ikinci kaynak sayılmaz.
Bu yüzden ikinci göz olarak Yahoo kullanılır.

Elle çalıştırma (rapor yazar):
    python -m src.capraz_kontrol THYAO TUPRS
"""
from __future__ import annotations

import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent

ESIK = {"fiyat": 0.02, "fk": 0.25, "pddd": 0.25, "piyasa_degeri": 0.15}
ISLEM_YOK_GUN = 5  # en yeni kaynak bile bu kadar iş gününden eskiyse hisse işlem görmüyor olabilir
DURUM_SIRASI = ["şüpheli", "eski", "dikkat", "tek kaynak", "tutarlı"]
SIMGE = {"şüpheli": "🔴", "eski": "🟠", "dikkat": "🟡", "tek kaynak": "⚪", "tutarlı": "🟢"}
# Yahoo bu şirketlerde döviz raporlama nedeniyle F/K ve PD/DD'yi yanlış birimle verir (bkz. dogrulama.py)
YAHOO_ORAN_GUVENSIZ = {"THYAO", "PGSUS", "ENKAI", "TAVHL", "CLEBI"}


# ---------------------------------------------------------------- saf yardımcılar (testli)

def _sayi(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _gun(v) -> date | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    try:
        t = pd.Timestamp(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(t) else t.date()


def sapma(a, b) -> float | None:
    a, b = _sayi(a), _sayi(b)
    if not a or not b:
        return None
    return abs(a / b - 1)


def is_gunu_farki(eski: date, yeni: date) -> int:
    """İki tarih arasındaki hafta içi gün sayısı (resmi tatiller sayılır; eşik bu yüzden cömert)."""
    if eski >= yeni:
        return 0
    return int(pd.bdate_range(eski, yeni).size) - 1


def _tr_tarih(g: date | None) -> str:
    return g.strftime("%d.%m.%Y") if g else "–"


def degerlendir(s: dict, bugun: date | None = None) -> dict:
    """Bir hissenin kaynak değerlerinden durum ve açıklamaları çıkarır.

    s anahtarları (hepsi isteğe bağlı): kod, fiyat_uyg, tarih_uyg, fiyat_tv, tarih_tv, fiyat_yahoo,
    tarih_yahoo, fk_isy, fk_yahoo, pddd_isy, pddd_yahoo, pd_isy (TL), pd_yahoo (TL).
    """
    bugun = bugun or date.today()
    sorun: dict[str, list[str]] = {d: [] for d in DURUM_SIRASI}
    kod = str(s.get("kod") or "")

    fiyatlar = {ad: (_sayi(s.get(f"fiyat_{k}")), _gun(s.get(f"tarih_{k}")))
                for k, ad in (("uyg", "Uygulama"), ("tv", "TradingView"), ("yahoo", "Yahoo"))}
    var = {ad: (f, g) for ad, (f, g) in fiyatlar.items() if f}
    tarihler = [g for _, g in var.values() if g]
    en_yeni = max(tarihler) if tarihler else None

    # 1) Tazelik: uygulamanın fiyatı diğer kaynaklardan daha eski günün mü?
    f_uyg, g_uyg = fiyatlar["Uygulama"]
    if f_uyg and g_uyg and en_yeni and g_uyg < en_yeni:
        sorun["eski"].append(f"Uygulamadaki fiyat {_tr_tarih(g_uyg)} kapanışı; kaynaklarda {_tr_tarih(en_yeni)} fiyatı var.")
    if en_yeni and is_gunu_farki(en_yeni, bugun) > ISLEM_YOK_GUN:
        sorun["eski"].append(f"Son fiyat {_tr_tarih(en_yeni)} tarihli: hisse işlem görmüyor ya da veri gelmiyor olabilir.")

    # 2) Aynı günün fiyatları birbirini tutuyor mu?
    adlar = list(var)
    for i, a in enumerate(adlar):
        for b in adlar[i + 1:]:
            (fa, ga), (fb, gb) = var[a], var[b]
            if ga and gb and ga != gb:
                continue  # farklı günlerin fiyatı: tazelik kontrolü ilgilenir
            d = sapma(fa, fb)
            if d is not None and d > ESIK["fiyat"]:
                sorun["şüpheli"].append(f"Fiyat {a} {fa:,.2f} / {b} {fb:,.2f} (fark %{d * 100:.1f}).")

    # 3) Oranlar (yöntem farkı olabilir: yalnızca dikkat)
    yahoo_oran = kod not in YAHOO_ORAN_GUVENSIZ
    for alan, ad in (("fk", "F/K"), ("pddd", "PD/DD"), ("pd", "Piyasa değeri")):
        if alan != "pd" and not yahoo_oran:
            continue
        a, b = _sayi(s.get(f"{alan}_isy")), _sayi(s.get(f"{alan}_yahoo"))
        if alan != "pd" and (a is not None and a <= 0 or b is not None and b <= 0):
            continue  # zarar eden şirkette F/K karşılaştırılmaz
        d = sapma(a, b)
        esik = ESIK["piyasa_degeri" if alan == "pd" else alan]
        if d is not None and d > esik:
            if alan == "pd":
                metin = f"{ad} İş Yatırım {a / 1e9:,.1f} mr / Yahoo {b / 1e9:,.1f} mr TL (fark %{d * 100:.0f})."
            else:
                metin = f"{ad} İş Yatırım {a:,.2f} / Yahoo {b:,.2f} (fark %{d * 100:.0f})."
            sorun["dikkat"].append(metin)

    if len(var) < 2:
        sorun["tek kaynak"].append("Karşılaştıracak ikinci fiyat kaynağı alınamadı.")

    durum = next((d for d in DURUM_SIRASI[:-1] if sorun[d]), "tutarlı")
    aciklama = [m for d in DURUM_SIRASI[:-1] for m in sorun[d]]
    return {"kod": kod, "durum": durum, "aciklama": aciklama, "fiyat_tarihi": g_uyg or en_yeni}


def rozet(kayit: dict | None) -> tuple[str, str] | None:
    """Ekranda gösterilecek (simge + başlık, açıklama). Tutarlıysa ya da kayıt yoksa None."""
    if not kayit or kayit.get("durum") in (None, "tutarlı"):
        return None
    durum = kayit["durum"]
    baslik = {"şüpheli": "Veri şüpheli: kaynaklar farklı fiyat veriyor",
              "eski": "Fiyat eski olabilir",
              "dikkat": "Oranlar kaynaklar arasında farklı",
              "tek kaynak": "Veri tek kaynaktan doğrulanamadı"}[durum]
    return f"{SIMGE[durum]} {baslik}", " ".join(kayit.get("aciklama") or [])


def ozet(tablo: dict[str, dict]) -> dict[str, int]:
    sayac = {d: 0 for d in DURUM_SIRASI}
    for k in tablo.values():
        sayac[k.get("durum", "tutarlı")] = sayac.get(k.get("durum", "tutarlı"), 0) + 1
    return sayac


def markdown(tablo: dict[str, dict], zaman: datetime | None = None) -> str:
    zaman = zaman or datetime.now()
    say = ozet(tablo)
    satirlar = [f"# Çapraz veri kontrolü – {zaman:%d.%m.%Y %H:%M}", "",
                f"{len(tablo)} hisse kontrol edildi: " + ", ".join(f"{SIMGE[d]} {d} {n}" for d, n in say.items() if n) + ".",
                "", "Fiyat: uygulama (TradingView) ve Yahoo, aynı gün için %2'den fazla farklıysa **şüpheli**. "
                "Oranlar (İş Yatırım / Yahoo) yöntem farkı taşıyabildiği için yalnızca **dikkat** sayılır.", "",
                "| Hisse | Durum | Fiyat tarihi | Açıklama |", "|---|---|---|---|"]
    for kod, k in sorted(tablo.items(), key=lambda x: (DURUM_SIRASI.index(x[1]["durum"]), x[0])):
        if k["durum"] == "tutarlı":
            continue
        satirlar.append(f"| {kod} | {SIMGE[k['durum']]} {k['durum']} | {_tr_tarih(k.get('fiyat_tarihi'))} | "
                        f"{' '.join(k['aciklama'])} |")
    if all(k["durum"] == "tutarlı" for k in tablo.values()):
        satirlar.append("| – | 🟢 hepsi tutarlı | | |")
    return "\n".join(satirlar) + "\n"


# ---------------------------------------------------------------- veri toplama (ağ)

def _uyari(ne: str, e: Exception) -> None:
    print(f"[uyari] çapraz kontrol {ne}: {type(e).__name__}: {e}", file=sys.stderr)


def _son_kapanislar(df: pd.DataFrame | None, kodlar: list[str], ek: str = "") -> dict[str, tuple[float, date]]:
    """Toplu indirme tablosundan {kod: (son kapanış, tarihi)}. Sütunlar (Fiyat, Sembol) ya da (Sembol, Fiyat)."""
    sonuc: dict[str, tuple[float, date]] = {}
    if df is None or not len(df):
        return sonuc
    for kod in kodlar:
        sembol = f"{kod}{ek}"
        seri = None
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if ("Close", sembol) in df.columns:
                    seri = df[("Close", sembol)]
                elif (sembol, "Close") in df.columns:
                    seri = df[(sembol, "Close")]
            elif len(kodlar) == 1 and "Close" in df.columns:
                seri = df["Close"]
        except Exception:
            seri = None
        if seri is None:
            continue
        seri = pd.to_numeric(seri, errors="coerce").dropna()
        if len(seri):
            sonuc[kod] = (float(seri.iloc[-1]), pd.Timestamp(seri.index[-1]).date())
    return sonuc


def tv_fiyatlari(kodlar: list[str]) -> dict[str, tuple[float, date]]:
    try:
        import borsapy as bp

        df = bp.download(kodlar, period="1mo", interval="1d", group_by="column", progress=False)
        return _son_kapanislar(df, kodlar)
    except Exception as e:
        _uyari("TradingView", e)
        return {}


def yahoo_fiyatlari(kodlar: list[str]) -> dict[str, tuple[float, date]]:
    try:
        import yfinance as yf

        df = yf.download([f"{k}.IS" for k in kodlar], period="1mo", interval="1d", group_by="column",
                         progress=False, auto_adjust=False, threads=True)
        return _son_kapanislar(df, kodlar, ".IS")
    except Exception as e:
        _uyari("Yahoo fiyat", e)
        return {}


def yahoo_oranlari(kodlar: list[str], es_zamanli: int = 8) -> dict[str, dict]:
    import yfinance as yf

    def bir(kod):
        try:
            i = yf.Ticker(f"{kod}.IS").info or {}
        except Exception:
            return kod, {}
        return kod, {"fk": i.get("trailingPE"), "pddd": i.get("priceToBook"), "pd": i.get("marketCap")}

    with ThreadPoolExecutor(max_workers=es_zamanli) as h:
        return dict(h.map(bir, kodlar))


def uygulama_fiyati(kod: str, rapor) -> tuple[float | None, date | None]:
    """Raporun gösterdiği kapanış ve o fiyatın tarihi (fiyat geçmişi aynı gün önbellekte, ağ çağrısı yok)."""
    fiyat = _sayi(getattr(rapor, "metrik", {}).get("kapanis")) if rapor is not None else None
    tarih = None
    try:
        from src import veri

        g = veri.fiyat_gecmisi(kod, "2y")
        k = g["Close"].dropna()
        if len(k):
            tarih = pd.Timestamp(k.index[-1]).date()
            fiyat = fiyat or float(k.iloc[-1])
    except Exception:
        pass
    return fiyat, tarih


def uret(kodlar: list[str], evren_df: pd.DataFrame | None = None, raporlar: dict | None = None,
         bugun: date | None = None) -> dict[str, dict]:
    """{kod: {durum, aciklama, fiyat_tarihi, kaynak değerleri...}} — hazır veri paketine girer."""
    kodlar = list(dict.fromkeys(k for k in kodlar if k))
    raporlar = raporlar or {}
    with ThreadPoolExecutor(max_workers=3) as h:
        tv_i, yh_i, or_i = (h.submit(tv_fiyatlari, kodlar), h.submit(yahoo_fiyatlari, kodlar),
                            h.submit(yahoo_oranlari, kodlar))
        tv, yh, yo = tv_i.result(), yh_i.result(), or_i.result()
    tablo = {}
    for kod in kodlar:
        s: dict = {"kod": kod}
        if kod in raporlar:
            s["fiyat_uyg"], s["tarih_uyg"] = uygulama_fiyati(kod, raporlar[kod])
        if kod in tv:
            s["fiyat_tv"], s["tarih_tv"] = tv[kod]
        if kod in yh:
            s["fiyat_yahoo"], s["tarih_yahoo"] = yh[kod]
        y = yo.get(kod) or {}
        s["fk_yahoo"], s["pddd_yahoo"], s["pd_yahoo"] = y.get("fk"), y.get("pddd"), y.get("pd")
        if evren_df is not None and kod in evren_df.index:
            e = evren_df.loc[kod]
            s["fk_isy"], s["pddd_isy"] = e.get("fk"), e.get("pddd")
            pd_mn = _sayi(e.get("piyasa_degeri_mn_tl"))
            s["pd_isy"] = pd_mn * 1e6 if pd_mn else None
        sonuc = degerlendir(s, bugun)
        tablo[kod] = {**{k: v for k, v in s.items() if k != "kod"}, **sonuc}
    return tablo


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        kodlar = [a.upper() for a in argv]
    else:
        from src import evren

        kodlar = sorted(evren.endeks_uyeleri("XU100"))
    try:
        from src import evren

        ev = evren.evren_verisi(tanilama=False)
    except Exception as e:
        _uyari("evren", e)
        ev = None
    tablo = uret(kodlar, ev)
    metin = markdown(tablo)
    (KOK / "raporlar" / f"capraz_kontrol_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
