"""Fonlar: dağılımın her payı için aday fonlar ve kalıcı ölçütlere göre sıralama (yalnız bilgi).

Ayarlar ve ağırlıklar `config/fonlar.yaml` (sonuçtan önce yazıldı). Dağılım kuralı, puan, takip listesi ve
sepet değişmez. Ham geçmiş getiri sıralamaya girmez; puan = takip farkı (fon − kıyas), yönetim ücreti, büyüklük.

Kaynaklar (ücretsiz): TEFAS (borsapy: ücret listesi `fonYonetimBazliBilgiGetir`, fon bilgisi, fiyat geçmişi),
BIST (borsapy: BYF fiyat/hacim, XU030), gram altın (borsapy FX), TÜFE (borsapy Inflation).
BYF'lerin yönetim ücreti TEFAS listesinde yok: "doğrulanamadı" yazılır, takip farkı gideri zaten içerir.

Actions'ta haftalık (`fonlar.yml`) -> raporlar/fonlar.json + raporlar/fonlar_ozet.txt.
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent
AYAR = KOK / "config" / "fonlar.yaml"
CIKTI = KOK / "raporlar"


def ayar_oku(yol: Path = AYAR) -> dict:
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def buyuk(s: str) -> str:
    """Türkçe büyük harf (i -> İ, ı -> I)."""
    return (s or "").replace("i", "İ").replace("ı", "I").upper()


def kovaya_uyar(ad: str, kova: dict) -> bool:
    a = buyuk(ad)
    if any(buyuk(h) in a for h in kova.get("ad_haric", [])):
        return False
    gruplar = kova.get("ad_gruplar") or []
    return bool(gruplar) and all(any(buyuk(k) in a for k in g) for g in gruplar)


def adaylar(ucretler: list[dict], kova: dict) -> list[dict]:
    return [u for u in ucretler if kovaya_uyar(u.get("name", ""), kova)]


# ------------------------------------------------------------------ ölçümler (saf fonksiyonlar, test edilir)

def _temiz(s: pd.Series | None) -> pd.Series:
    if s is None:
        return pd.Series(dtype=float)
    s = pd.to_numeric(s, errors="coerce")
    s.index = pd.to_datetime(s.index)
    if getattr(s.index, "tz", None) is not None:
        s.index = s.index.tz_localize(None)
    s = s[s > 0].dropna().sort_index()          # TEFAS bazı günlerde 0 fiyat döndürüyor
    return s[~s.index.duplicated(keep="last")]


def pencere(s: pd.Series, yil: float) -> pd.Series:
    if s.empty:
        return s
    bas = s.index[-1] - pd.Timedelta(days=round(365.25 * yil))
    return s[s.index >= bas]


def yillik(s: pd.Series) -> float | None:
    """İlk ve son gözlem arasında yıllık bileşik getiri."""
    if len(s) < 2:
        return None
    gun = (s.index[-1] - s.index[0]).days
    if gun < 30:
        return None
    return float((s.iloc[-1] / s.iloc[0]) ** (365.25 / gun) - 1)


def takip(fon: pd.Series, kiyas: pd.Series, yil: float = 3) -> dict:
    """Fonun kendi günleri üzerinde kıyasla karşılaştırma: yıllık fark ve takip hatası (yıllık oynaklık)."""
    f = pencere(_temiz(fon), yil)
    k = _temiz(kiyas)
    if f.empty or k.empty:
        return {}
    k = k.reindex(k.index.union(f.index)).ffill().reindex(f.index)
    ortak = pd.concat([f, k], axis=1, keys=["f", "k"]).dropna()
    if len(ortak) < 2:
        return {}
    yf, yk = yillik(ortak["f"]), yillik(ortak["k"])
    if yf is None or yk is None:
        return {}
    gunluk = ortak.pct_change(fill_method=None).dropna()
    hata = float((gunluk["f"] - gunluk["k"]).std() * math.sqrt(252)) if len(gunluk) > 20 else None
    return {"fark": yf - yk, "fon_yillik": yf, "kiyas_yillik": yk, "takip_hatasi": hata,
            "bas": ortak.index[0].date().isoformat(), "gun": int(len(ortak)),
            "yil": round((ortak.index[-1] - ortak.index[0]).days / 365.25, 2)}


def reel_net(fon: pd.Series, tufe_endeks: pd.Series, stopaj: float, yil: float = 3) -> float | None:
    """Stopaj satışta kazançtan kesilir: net = 1 + toplam × (1 − stopaj). Fisher ile TÜFE'den arındırılmış,
    yıllıklandırılmış. TÜFE endeksi aylık seviye (ay sonu)."""
    f = pencere(_temiz(fon), yil)
    t = _temiz(tufe_endeks)
    if len(f) < 2 or len(t) < 2:
        return None
    gun = (f.index[-1] - f.index[0]).days
    if gun < 300:
        return None
    toplam = f.iloc[-1] / f.iloc[0] - 1
    net = 1 + toplam * (1 - stopaj) if toplam > 0 else 1 + toplam
    t0 = t[t.index <= f.index[0]]
    t1 = t[t.index <= f.index[-1]]
    if t0.empty or t1.empty:
        return None
    enf = t1.iloc[-1] / t0.iloc[-1]
    return float((net / enf) ** (365.25 / gun) - 1)


def sicrama(fon: pd.Series, kiyas: pd.Series | None, yil: float = 3) -> float | None:
    """En büyük günlük sapma. Kıyas varsa |fon − kıyas| (TEFAS fiyatı bir gün gecikebildiği için 0 ve 1 gün
    kaymanın küçüğü), yoksa fonun kendi günlük getirisinin mutlak değeri."""
    f = pencere(_temiz(fon), yil)
    if len(f) < 3:
        return None
    rf = f.pct_change(fill_method=None)
    if kiyas is None:
        return float(rf.abs().max())
    k = _temiz(kiyas)
    if k.empty:
        return None
    rk = k.reindex(k.index.union(f.index)).ffill().reindex(f.index).pct_change(fill_method=None)
    sapma = pd.concat([(rf - rk).abs(), (rf - rk.shift(1)).abs()], axis=1).min(axis=1).dropna()
    return float(sapma.max()) if not sapma.empty else None


def varlik_paylari(dagilim: pd.DataFrame | None) -> dict[str, float]:
    """Son tarihli TEFAS varlık dağılımı -> {kod: pay 0..1}. Kod borsapy etiketinden geri çevrilir."""
    if dagilim is None or dagilim.empty or "weight" not in dagilim:
        return {}
    try:
        from borsapy._providers.tefas import ASSET_TYPE_LABELS
        geri = {v: k for k, v in ASSET_TYPE_LABELS.items()}
    except Exception:
        geri = {}
    d = dagilim
    if "Date" in d:
        d = d[pd.to_datetime(d["Date"]) == pd.to_datetime(d["Date"]).max()]
    pay: dict[str, float] = {}
    for _, r in d.iterrows():
        kod = r.get("code") if "code" in d else None
        kod = kod or geri.get(r.get("asset_type"))
        if kod:
            pay[kod] = pay.get(kod, 0.0) + float(r["weight"]) / 100
    return pay


def gerekce(f: dict, kova: dict) -> str:
    """Uzman olmayana tek cümle: fon neden öne çıktı / neden elendi."""
    if not f.get("uygun"):
        return f"Önerilmez: {f.get('neden')}."
    parca = []
    if f.get("ucret") is not None:
        parca.append(f"yıllık ücreti %{f['ucret']:.2f}".replace(".", ","))
    if f.get("buyukluk"):
        parca.append(f"büyüklüğü {f['buyukluk'] / 1e9:.1f} milyar TL".replace(".", ","))
    if f.get("takip_fark") is not None:
        parca.append(f"kıyasına göre yılda %{f['takip_fark'] * 100:+.1f}".replace(".", ","))
    if f.get("ozel_ks_pay") is not None and f["ozel_ks_pay"] > 0.6:
        parca.append("parasının çoğu özel şirket kira sertifikasında (devletinkinden biraz daha riskli)")
    return ("Öne çıkan: " if f.get("oneri") else "") + ", ".join(parca) + "."


def yuzdelik(degerler: list[float | None], yuksek_iyi: bool) -> list[float]:
    """Kova içi yüzdelik sıra 0..1 (1 en iyi). Eksik değer 0,5."""
    dolu = [v for v in degerler if v is not None]
    if len(dolu) <= 1:
        return [0.5 if v is None or len(dolu) == 0 else 1.0 for v in degerler]
    s = pd.Series(dolu).rank(pct=False, ascending=yuksek_iyi)
    sira = {}
    for v, r in zip(dolu, s):
        sira.setdefault(v, r)
    n = len(dolu)
    return [0.5 if v is None else float((sira[v] - 1) / (n - 1)) for v in degerler]


def puanla(satirlar: list[dict], agirlik: dict) -> None:
    """Satırlara 'puan' (0..100) yazar. takip ve büyüklük yüksek iyi, ücret düşük iyi."""
    if not satirlar:
        return
    olcut = {
        "takip": ([s.get("takip_fark") for s in satirlar], True),
        "ucret": ([s.get("ucret") for s in satirlar], False),
        "buyukluk": ([math.log(s["buyukluk"]) if s.get("buyukluk") else None for s in satirlar], True),
    }
    toplam = sum(agirlik.values()) or 1.0
    puan = [0.0] * len(satirlar)
    for ad, w in agirlik.items():
        degerler, yuksek = olcut[ad]
        for i, p in enumerate(yuzdelik(degerler, yuksek)):
            puan[i] += w * p
    for s, p in zip(satirlar, puan):
        s["puan"] = round(100 * p / toplam, 1)


def onerilebilir(s: dict, ayar: dict, kova: dict | None = None, ucret_ortanca: float | None = None,
                 fark_ortanca: float | None = None) -> tuple[bool, str]:
    kova = kova or {}
    sinir = ayar.get("fark_siniri")
    if sinir is not None and not s.get("farkli_endeks"):
        if s.get("akran_fark") is not None and abs(s["akran_fark"]) > sinir:
            return False, "benzer fonlardan çok farklı gidiyor"
        if s.get("takip_fark") is not None and fark_ortanca is not None and abs(s["takip_fark"] - fark_ortanca) > sinir:
            return False, "kıyasından diğer fonlardan çok farklı sapıyor"
    if s.get("ucret") is not None and ucret_ortanca is not None \
            and s["ucret"] > ucret_ortanca + ayar.get("ucret_fazla_puan", 1.0):
        return False, "ücret diğerlerinden çok yüksek"
    if s.get("ana_pay") is not None and s["ana_pay"] < kova.get("ana_en_az", 0):
        return False, "parasının çoğu adının söylediği varlıkta değil"
    if s.get("faizli_pay") is not None and s["faizli_pay"] > kova.get("faizli_en_cok", 1):
        return False, "faizli araç payı yüksek"
    if s.get("sicrama") is not None and s["sicrama"] > kova.get("sicrama_esik", 1):
        return False, "fiyatında açıklanmayan ani sıçrama var"
    if not s.get("byf") and (kova.get("ana_varlik") or kova.get("faizli")) \
            and s.get("ana_pay") is None and s.get("faizli_pay") is None:
        return False, "varlık dağılımı alınamadı"
    if s.get("gun", 0) < ayar["en_az_gun"]:
        return False, "geçmiş 1 yıldan kısa"
    if s.get("byf"):
        if (s.get("islem_tl") or 0) < ayar["byf_alt_islem_tl"]:
            return False, "borsada işlem az"
    elif (s.get("buyukluk") or 0) < ayar["alt_sinir_tl"]:
        return False, "fon küçük"
    if s.get("farkli_endeks"):
        return False, "farklı endeks (eşit ağırlık)"
    return True, ""


def kova_sirala(satirlar: list[dict], kova: dict, ayar: dict) -> list[dict]:
    """Önerilebilirler puana göre önde; farklı endeksli ve yetersizler sonda, puansız değil ama ayrı işaretli."""
    ucretler = [s["ucret"] for s in satirlar if s.get("ucret") is not None]
    ort = float(pd.Series(ucretler).median()) if ucretler else None
    farklar = [s["takip_fark"] for s in satirlar if s.get("takip_fark") is not None and not s.get("farkli_endeks")]
    f_ort = float(pd.Series(farklar).median()) if farklar else None
    for s in satirlar:
        s["uygun"], s["neden"] = onerilebilir(s, ayar, kova, ort, f_ort)
    uygun = [s for s in satirlar if s["uygun"]]
    puanla(uygun, kova["agirlik"])
    for s in satirlar:
        s.setdefault("puan", None)
    uygun.sort(key=lambda s: -s["puan"])
    for i, s in enumerate(uygun):
        s["oneri"] = i == 0
    diger = sorted([s for s in satirlar if not s["uygun"]], key=lambda s: -(s.get("buyukluk") or 0))
    for s in uygun + diger:
        s["gerekce"] = gerekce(s, kova)
    return uygun + diger


# ------------------------------------------------------------------ veri (Actions'ta)

def _dene(is_, ad: str, kez: int = 3, bekle: float = 5.0):
    """TEFAS ara sıra boş ya da hata döndürüyor: artan beklemeyle yeniden dene."""
    import time
    son = None
    for i in range(kez):
        try:
            sonuc = is_()
            bos = sonuc is None or (isinstance(sonuc, (dict, list)) and not sonuc) or \
                bool(getattr(sonuc, "empty", False))
            if not bos:
                return sonuc
        except Exception as e:
            son = e
        time.sleep(bekle * (i + 1))
    if son is not None:
        print(f"[uyari] {ad}: {type(son).__name__}: {son}", file=sys.stderr)
    return None


def _bp():
    import borsapy as bp
    return bp


def ucret_listesi() -> list[dict]:
    from borsapy._providers.tefas import get_tefas_provider
    return get_tefas_provider().get_management_fees("YAT")


def fon_gecmis(kod: str, bas: str) -> pd.Series | None:
    df = _dene(lambda: _bp().Fund(kod).history(start=bas), f"fon {kod}")
    return _temiz(df["Price"]) if df is not None and "Price" in df else None


def byf_gecmis(kod: str, bas: str) -> pd.DataFrame | None:
    try:
        df = _bp().Ticker(kod).history(start=bas)
        return df if df is not None and not df.empty else None
    except Exception as e:
        print(f"[uyari] BYF {kod}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def kiyas_serisi(k: dict, bas: str) -> pd.Series | None:
    try:
        if k["tur"] == "endeks":
            return _temiz(_bp().Index(k["kod"]).history(start=bas)["Close"])
        if k["tur"] == "doviz":
            return _temiz(_bp().FX(k["kod"]).history(start=bas)["Close"])
    except Exception as e:
        print(f"[uyari] kıyas {k.get('kod')}: {type(e).__name__}: {e}", file=sys.stderr)
    return None


def tufe_endeksi() -> pd.Series | None:
    """Aylık TÜFE değişiminden zincirlenmiş seviye."""
    try:
        t = _bp().Inflation().tufe(start="2018-01-01").sort_index()
        t.index = pd.to_datetime(t.index).tz_localize(None)
        aylik = pd.to_numeric(t["MonthlyInflation"], errors="coerce") / 100
        return (1 + aylik.fillna(0)).cumprod()
    except Exception as e:
        print(f"[uyari] TÜFE: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _fon_bilgi(kod: str) -> dict:
    return _dene(lambda: _bp().Fund(kod).info, f"fon bilgisi {kod}") or {}


def fon_dagilim(kod: str) -> pd.DataFrame | None:
    return _dene(lambda: _bp().Fund(kod).allocation, f"dağılım {kod}")


def icerik_ekle(satirlar: list[dict], sonuc: dict) -> None:
    """Hisse fonlarına KAP aylık portföy raporundaki hisse listesi (yalnız bilgi). Okunamazsa nedeni yazılır;
    endeks fonu olduğu için endeksin hisse listesi ayrıca saklanır."""
    from src import fon_icerik as fi
    try:
        bilinen = fi.bist_kodlari()
        endeks = [c["symbol"] for c in _bp().Index("XU030").components]
    except Exception as e:
        print(f"[uyari] hisse listesi: {type(e).__name__}: {e}", file=sys.stderr)
        return
    sonuc["endeks_hisseleri"] = {"XU030": sorted(endeks), "tarih": date.today().isoformat()}
    if not sonuc.get("_kap_liste"):
        sonuc["_kap_liste"] = fi.rapor_listesi()
    icerik = fi.fon_icerigi([s["kod"] for s in satirlar], bilinen, sonuc["_kap_liste"])
    for s in satirlar:
        s["icerik"] = icerik.get(s["kod"])


def hesapla(ayar: dict | None = None) -> dict:
    ayar = ayar or ayar_oku()
    yil = ayar.get("yil", 3)
    bas = (pd.Timestamp(date.today()) - pd.Timedelta(days=round(365.25 * yil) + 10)).date().isoformat()
    ucretler = _dene(ucret_listesi, "ücret listesi") or []
    tufe = tufe_endeksi()
    sonuc = {"tarih": date.today().isoformat(), "yil": yil, "kovalar": {}, "eksik": []}
    for anahtar, kova in ayar["kovalar"].items():
        kiyas = kiyas_serisi(kova["kiyas"], bas) if kova["kiyas"]["tur"] != "akran" else None
        satirlar, seriler = [], {}
        for u in adaylar(ucretler, kova):
            kod = u["fund_code"]
            s = fon_gecmis(kod, bas)
            if s is None or len(s) < 20:
                sonuc["eksik"].append(kod)
                continue
            b = _fon_bilgi(kod)
            pay = varlik_paylari(fon_dagilim(kod))
            seriler[kod] = s
            satirlar.append({"kod": kod, "ad": u.get("name") or b.get("name"), "byf": False,
                             "ucret": u.get("applied_fee"), "azami_gider": u.get("max_expense_ratio"),
                             "buyukluk": b.get("fund_size") or None, "yatirimci": b.get("investor_count"),
                             "kurucu": b.get("founder"),
                             "ana_pay": sum(pay.get(k, 0) for k in kova["ana_varlik"])
                             if pay and kova.get("ana_varlik") else None,
                             "faizli_pay": sum(pay.get(k, 0) for k in kova["faizli"])
                             if pay and kova.get("faizli") else None,
                             "ozel_ks_pay": pay.get("osks") if pay else None})
        for kod in kova.get("byf", []):
            df = byf_gecmis(kod, bas)
            if df is None or "Close" not in df:
                sonuc["eksik"].append(kod)
                continue
            s = _temiz(df["Close"])
            seriler[kod] = s
            islem = None
            if "Volume" in df:
                son = df.tail(20)
                islem = float((pd.to_numeric(son["Close"]) * pd.to_numeric(son["Volume"])).mean())
            satirlar.append({"kod": kod, "ad": f"{kod} (borsa yatırım fonu)", "byf": True, "ucret": None,
                             "azami_gider": None, "buyukluk": None, "yatirimci": None, "islem_tl": islem})
        # akran: kovadaki TEFAS fonlarının günlük getiri ortancası (kıyas ya da sıçrama ölçüsü)
        akran = None
        tefas = {s["kod"]: seriler[s["kod"]] for s in satirlar if not s["byf"]}
        if tefas:
            gunluk = pd.DataFrame({k: v.pct_change(fill_method=None) for k, v in tefas.items()})
            akran = (1 + gunluk.median(axis=1).fillna(0)).cumprod()
        if kova["kiyas"]["tur"] == "akran":
            kiyas = akran
        for sat in satirlar:
            s = seriler[sat["kod"]]
            sat["gun"] = int(len(s))
            sat["farkli_endeks"] = any(buyuk(k) in buyuk(sat["ad"] or "") or k == sat["kod"]
                                       for k in kova.get("farkli_endeks", []))
            t = takip(s, kiyas, yil) if kiyas is not None else {}
            sat["takip_fark"] = t.get("fark")
            sat["takip_hatasi"] = t.get("takip_hatasi")
            sat["fon_yillik"] = t.get("fon_yillik")
            sat["olcum_yil"] = t.get("yil")
            sat["reel_net"] = reel_net(s, tufe, kova["stopaj"], yil) if tufe is not None else None
            sat["sicrama"] = sicrama(s, akran if kova.get("sicrama_kiyas") == "akran" else kiyas, yil)
            if kova["kiyas"]["tur"] == "akran":     # akran farkı yalnız bilgi, puana girmez
                sat["akran_fark"], sat["takip_fark"] = sat["takip_fark"], None
        k_yil = yillik(pencere(_temiz(kiyas), yil)) if kiyas is not None and kova["kiyas"]["tur"] != "akran" else None
        aday_sayi = len(adaylar(ucretler, kova)) + len(kova.get("byf", []))
        eksik_kova = aday_sayi - len(satirlar)
        if aday_sayi == 0 or eksik_kova / aday_sayi > ayar.get("veri_eksik_en_cok", 0.2):
            sonuc.setdefault("veri_hatasi", []).append(f"{anahtar}: {eksik_kova}/{aday_sayi} fonun verisi yok")
        if kova.get("hisse_icerigi"):
            icerik_ekle(satirlar, sonuc)
        sonuc["kovalar"][anahtar] = {
            "ad": kova["ad"], "pay_notu": kova.get("pay_notu"), "aciklama": kova.get("aciklama"), "kiyas": kova["kiyas"]["ad"],
            "kiyas_yillik": k_yil, "stopaj": kova["stopaj"], "agirlik": kova["agirlik"],
            "fonlar": kova_sirala(satirlar, kova, ayar)}
    sonuc.pop("_kap_liste", None)
    return sonuc


def _y(v, isaret=True) -> str:
    return "–" if v is None else (f"%{v * 100:+.1f}" if isaret else f"%{v * 100:.2f}")


def ozet_satirlari(v: dict) -> list[str]:
    sat = [f"Fonlar {v['tarih']} (son {v['yil']} yıl; kaynak TEFAS/BIST/borsapy). Yatırım tavsiyesi değildir."]
    for kova in v["kovalar"].values():
        fonlar = kova["fonlar"]
        uygun = [f for f in fonlar if f.get("uygun")]
        sat.append(f"{kova['ad']}: {len(fonlar)} aday, {len(uygun)} önerilebilir; kıyas {kova['kiyas']} "
                   f"{_y(kova.get('kiyas_yillik'))}/yıl, stopaj %{kova['stopaj'] * 100:.1f}.")
        for f in uygun[:2]:
            ucret = "ücret ?" if f.get("ucret") is None else f"ücret %{f['ucret']:.2f}"
            buy = "" if not f.get("buyukluk") else f", {f['buyukluk'] / 1e9:.1f} mr TL"
            fark = f", fark {_y(f.get('takip_fark'))}" if f.get("takip_fark") is not None else ""
            sat.append(f"  {f['kod']} puan {f['puan']}: {ucret}{buy}{fark}, reel net {_y(f.get('reel_net'))}")
        nedenler = pd.Series([f["neden"] for f in fonlar if not f.get("uygun")]).value_counts()
        if len(nedenler):
            sat.append("  elenen: " + "; ".join(f"{n} {k}" for k, n in nedenler.items()))
        ic = [f for f in fonlar if f.get("icerik")]
        if ic:
            okunan = [f for f in ic if f["icerik"].get("hisseler")]
            sat.append(f"  hisse içeriği (KAP aylık rapor): {len(okunan)}/{len(ic)} fon okundu; " + "; ".join(
                f"{f['kod']} {f['icerik'].get('ay')} {len(f['icerik']['hisseler'])} hisse "
                f"%{sum(h['oran'] for h in f['icerik']['hisseler']) * 100:.0f}" if f["icerik"].get("hisseler")
                else f"{f['kod']} {f['icerik'].get('hata')}" for f in ic))
        for f in [f for f in fonlar if f.get("farkli_endeks")][:1]:
            sat.append(f"  (farklı endeks) {f['kod']}: XU030'a göre {_y(f.get('takip_fark'))}/yıl")
    if v.get("eksik"):
        sat.append(f"Verisi alınamayan: {', '.join(v['eksik'][:12])}")
    return sat


def tani_satirlari(v: dict) -> list[str]:
    """Kova başına her fonun eleme ölçütleri (tek satır). Herkese açık fon verisi; kayda basılabilir."""
    def y(x):
        return "-" if x is None else f"{x * 100:.1f}"
    sat = []
    for ad, kova in v["kovalar"].items():
        for f in kova["fonlar"]:
            sat.append(f"{ad} {f['kod']} {'OK' if f.get('uygun') else f.get('neden')} u={f.get('ucret')} "
                       f"b={round((f.get('buyukluk') or 0) / 1e6)} ana={y(f.get('ana_pay'))} faiz={y(f.get('faizli_pay'))} "
                       f"osks={y(f.get('ozel_ks_pay'))} sic={y(f.get('sicrama'))} fark={y(f.get('takip_fark'))} "
                       f"akran={y(f.get('akran_fark'))} g={f.get('gun')}")
    return sat


def main() -> None:
    v = hesapla()
    if v.get("veri_hatasi"):
        print("VERİ HATASI, sonuç kaydedilmiyor: " + "; ".join(v["veri_hatasi"]))
    CIKTI.mkdir(exist_ok=True)
    (CIKTI / "fonlar.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    ozet = "\n".join(ozet_satirlari(v))
    (CIKTI / "fonlar_ozet.txt").write_text(ozet + "\n", encoding="utf-8")
    print(ozet)
    (CIKTI / "fonlar_tani.txt").write_text("\n".join(tani_satirlari(v)) + "\n", encoding="utf-8")
    if v.get("veri_hatasi"):
        sys.exit(2)


if __name__ == "__main__":
    main()
