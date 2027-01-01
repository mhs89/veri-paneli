"""Canlı takip kaydı: her haftanın tarama listesi dondurulur, 6 ve 12 ay sonra gerçekte ne olduğu raporlanır.

Geri test geçmişe bakar; bu kayıt ise sistemin bugün verdiği listeyi değiştirilemez şekilde saklar.
Böylece "geri testte iyi görünüyor" ile "gerçekte işe yaradı" birbirinden ayrı görülür.

    data/takip/liste_<tarih>.csv   -> o haftanın listesi (kod, bölüm, skor, kapanış)
    raporlar/canli_takip.md        -> her liste için bugüne kadarki, 6 ve 12 aylık sonuç
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "takip"
RAPOR = KOK / "raporlar" / "canli_takip.md"
UFUKLAR = {"6 ay": 182, "12 ay": 365}
CANLI = KOK / ".cache" / "canli_liste.json"   # "Şimdi yenile" ile kurulan canlı liste (getiri ölçümüne girmez)


def dondur(df: pd.DataFrame, tarih: date | None = None, klasor: Path = KLASOR) -> Path | None:
    """Haftanın listesini kaydeder. Aynı ISO haftası için liste zaten varsa dokunmaz (değiştirilemez)."""
    tarih = tarih or date.today()
    if df is None or df.empty:
        return None
    klasor.mkdir(parents=True, exist_ok=True)
    yil, hafta, _ = tarih.isocalendar()
    for y in klasor.glob("liste_*.csv"):
        t = date.fromisoformat(y.stem[6:])
        if t.isocalendar()[:2] == (yil, hafta):
            return None
    sut = [c for c in ("kod", "bolum", "skor", "kapanis", "etiket") if c in df]
    yol = klasor / f"liste_{tarih.isoformat()}.csv"
    df[sut].to_csv(yol, index=False)
    return yol


BICAK = "Düşen bıçak"


def ana_ad(etiket) -> str | None:
    """'Düşen bıçak, Değer tuzağı' gibi etiket metninden ana adı (ilk parça) döndürür."""
    if not isinstance(etiket, str) or not etiket.strip():
        return None
    return etiket.split(",")[0].strip()


def bicak_ayir(df: pd.DataFrame, etiket_bul=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Takip listesinden düşen bıçakları ayırır (12.12.2026; testi geçen tek kural, DURUM.md).
    Ana ad listede 'etiket' sütunundan, yoksa etiket_bul(kod) ile bulunur. Dönüş: (kalan, çıkarılan)."""
    if df is None or df.empty:
        return df, df
    adlar = []
    for _, r in df.iterrows():
        ad = ana_ad(r.get("etiket"))
        if ad is None and etiket_bul is not None:
            try:
                ad = etiket_bul(str(r["kod"]).upper())
            except Exception:
                ad = None
        adlar.append(ad)
    maske = pd.Series([a == BICAK for a in adlar], index=df.index)
    return df[~maske], df[maske]


def listeler(klasor: Path = KLASOR) -> dict[date, pd.DataFrame]:
    return {date.fromisoformat(y.stem[6:]): pd.read_csv(y) for y in sorted(klasor.glob("liste_*.csv"))}


def _fiyat(seri: pd.Series, gun: date) -> float | None:
    """O gün ya da öncesindeki son kapanış."""
    s = seri[seri.index <= pd.Timestamp(gun)]
    return float(s.iloc[-1]) if len(s) else None


def degerlendir(liste: pd.DataFrame, bas: date, fiyatlar: dict[str, pd.Series], endeks: pd.Series | None,
                enflasyon, bugun: date) -> dict:
    """Bir liste için bugüne kadar ve 6/12 ay ufkunda ortalama getiri, BIST 100 ve TÜFE ile kıyas.
    enflasyon: fonksiyon (bas, bit) -> dönem enflasyonu."""
    sonuc = {"tarih": bas, "hisse": len(liste)}
    ufuklar = {"bugüne kadar": bugun, **{ad: bas + timedelta(days=g) for ad, g in UFUKLAR.items()}}
    for ad, bit in ufuklar.items():
        if bit > bugun:
            sonuc[ad] = None
            continue
        getiriler = []
        for _, r in liste.iterrows():
            s = fiyatlar.get(r["kod"])
            p = _fiyat(s, bit) if s is not None else None
            if p and r.get("kapanis"):
                getiriler.append(p / float(r["kapanis"]) - 1)
        g = sum(getiriler) / len(getiriler) if getiriler else None
        e0 = _fiyat(endeks, bas) if endeks is not None else None
        e1 = _fiyat(endeks, bit) if endeks is not None else None
        sonuc[ad] = {"getiri": g, "bist": e1 / e0 - 1 if e0 and e1 else None,
                     "tufe": enflasyon(bas, bit), "veri": len(getiriler)}
    return sonuc


def rapor(sonuclar: list[dict], bugun: date | None = None) -> str:
    bugun = bugun or date.today()
    y = lambda v: "–" if v is None or pd.isna(v) else f"%{v*100:+.0f}"
    satirlar = [f"# Canlı takip kaydı ({bugun:%d.%m.%Y})", "",
                "Her hafta taramanın listesi (BIST 100 ilk 15 ve BIST 100 dışı ilk 10) o günkü kapanışla donduruluyor.",
                "Liste sonradan değiştirilmez; 6 ve 12 ay dolunca gerçek sonuç yazılır. Eşit ağırlıklı ortalama, "
                "temettü hariç. Bilgi amaçlıdır.", ""]
    if not sonuclar:
        return "\n".join(satirlar + ["Henüz dondurulmuş liste yok."]) + "\n"
    satirlar += ["| Liste tarihi | Hisse | Bugüne kadar | BIST 100 | TÜFE | 6 ay | 6 ay BIST | 6 ay TÜFE | "
                 "12 ay | 12 ay BIST | 12 ay TÜFE |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in sorted(sonuclar, key=lambda x: x["tarih"], reverse=True):
        h = []
        for ad in ("bugüne kadar", "6 ay", "12 ay"):
            d = s.get(ad)
            h += [y(d["getiri"]), y(d["bist"]), y(d["tufe"])] if d else ["bekleniyor", "", ""]
        satirlar.append(f"| {s['tarih']:%d.%m.%Y} | {s['hisse']} | " + " | ".join(h) + " |")
    olgun = [s for s in sonuclar if s.get("12 ay") and s["12 ay"]["getiri"] is not None]
    if olgun:
        yendi = sum(1 for s in olgun if s["12 ay"]["tufe"] is not None and s["12 ay"]["getiri"] > s["12 ay"]["tufe"])
        satirlar += ["", f"12 ayı dolan {len(olgun)} listeden {yendi} tanesi enflasyonu yendi."]
    return "\n".join(satirlar) + "\n"


def main() -> int:
    from src import getiri, metrikler, veri

    ls = listeler()
    if not ls:
        RAPOR.write_text(rapor([]), encoding="utf-8")
        return 0
    bugun = date.today()
    kodlar = sorted({k for df in ls.values() for k in df["kod"]})
    fiyatlar = {}
    for k in kodlar:
        g = metrikler._guvenli(lambda k=k: veri.fiyat_gecmisi(k, "2y"), etiket=f"{k} fiyat")
        if g is not None and len(g):   # listedeki kapanış gerçek TL: sonradan gelen büyük temettü biten ufku değiştirmesin
            fiyatlar[k] = veri.gercek_fiyat(g, k)["Close"]
    e = metrikler._guvenli(lambda: veri.endeks_gecmisi("XU100", "2y"), etiket="XU100")
    endeks = e["Close"] if e is not None and len(e) else None
    tufe = getiri.aylik_tufe(f"{min(ls):%Y-%m}-01")
    tahmin = getiri.son_yillik_tufe()
    enf = lambda a, b: getiri.donem_enflasyonu(a, b, tahmin, tufe)
    sonuclar = [degerlendir(df, t, fiyatlar, endeks, enf, bugun) for t, df in ls.items()]
    RAPOR.parent.mkdir(parents=True, exist_ok=True)
    RAPOR.write_text(rapor(sonuclar, bugun), encoding="utf-8")
    print(rapor(sonuclar, bugun))
    return 0


def etiket_bulucu():
    """Kod -> etiket ana adı (yoksa None) ve görülen adlar sözlüğü. Uygulamadaki takip listesiyle aynı etiketler."""
    from src import etiketler, metrikler
    from src import evren as ev

    sira = etiketler.piyasa_degeri_sirasi(metrikler._guvenli(ev.evren_verisi, etiket="evren"))
    adlar: dict[str, str] = {}

    def bul(kod):
        et = etiketler.hisse_etiketleri(kod, sira.get(kod))
        adlar[kod] = et[0]["etiket"] if et else "veri yok"
        return adlar[kod] if et else None
    return bul, adlar


def veri_ayir(df: pd.DataFrame, engel: dict[str, str] | None = None) -> tuple[pd.DataFrame, dict[str, str]]:
    """Dondurulmuş listeden, sonradan rakamı KAP ile tutmaz ya da boş hale gelenleri ayırır (src/kap_denetimi.py):
    (kalan, {çıkan kod: neden}). Veri düzelince hisse kendiliğinden geri gelir."""
    from src import kap_denetimi

    engel = kap_denetimi.engelliler() if engel is None else engel
    kod = df["kod"].astype(str).str.upper()
    return df[~kod.isin(list(engel))], {k: engel[k] for k in kod if k in engel}


def takip_secimi(etiket_bul=None, klasor: Path = KLASOR) -> tuple[date | None, pd.DataFrame, pd.DataFrame]:
    """Takip listesi: son dondurulmuş haftalık liste, canlı skoru eşiği (config/arayuz.yaml uygun_skor) geçenler,
    düşen bıçaklar ayrı. Hisse sepeti de buradan seçilir (12.12.2026). Dönüş: (liste tarihi, kalan, çıkarılan),
    kalan canlı skora göre büyükten küçüğe sıralı."""
    from src import sirket_raporu as sr

    ls = listeler(klasor)
    if not ls:
        bos = pd.DataFrame(columns=["kod", "skor"])
        return None, bos, bos
    t = max(ls)
    df = ls[t].copy()
    df["skor"] = pd.to_numeric(df["skor"], errors="coerce")
    df = df[df["skor"] >= sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]].sort_values("skor", ascending=False)
    df["kod"] = df["kod"].astype(str).str.upper()
    df, engelli = veri_ayir(df)
    if engelli:
        print(f"[uyari] verisi doğrulanamadığı için listede sayılmayan: {len(engelli)} hisse", file=sys.stderr)
    kalan, cikan = bicak_ayir(df, etiket_bul)
    return t, kalan, cikan


def bicak_kontrol() -> int:
    """Son dondurulmuş listede skor eşiğini geçenlerden hangilerinin düşen bıçak olarak çıkacağını yazar
    (raporlar/bicak_kontrol_<tarih>.txt). Uygulamadaki takip listesiyle aynı kural."""
    bul, adlar = etiket_bulucu()
    t, kalan, cikan = takip_secimi(bul)
    if t is None:
        print("liste yok")
        return 0
    metin = (f"Liste {t}: eşiği geçen {len(kalan) + len(cikan)}, kalan {len(kalan)}, çıkarılan {len(cikan)}\n"
             f"Çıkarılan (düşen bıçak): {', '.join(cikan['kod'])}\n"
             f"Kalan: {', '.join(f'{k} ({adlar.get(k, "?")})' for k in kalan['kod'])}\n")
    yol = KOK / "raporlar" / f"bicak_kontrol_{date.today().isoformat()}.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


# ---------------------------------------------------------------- canlı liste (12.12.2026, "İkisini birlikte tut")
# Haftalık liste dondurulur ve getiri onunla ölçülür; canlı liste istenince bugünkü skorlarla aynı kurallarla kurulur,
# yalnız ekranda gösterilir. Dondurulmuş listeye, sepete ve getiri kaydına dokunmaz.

def canli_secim(df: pd.DataFrame, etiket_bul=None, esik: float | None = None,
                ayar: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tüm BIST taramasının sonucundan canlı liste: haftalık taramayla aynı seçim (tedbirsiz, spekülatif olmayan;
    BIST 100 ilk 15 + dışı ilk 10), skor eşiği ve düşen bıçak ayrımı. Dönüş: (kalan, çıkarılan), skora göre sıralı."""
    from src import sirket_raporu as sr
    from src import tarama, temel_skor

    ayar = ayar if ayar is not None else temel_skor.kurallari_oku().get("tarama", {})
    esik = esik if esik is not None else sr.ayarlari_oku()["kriter_karari"]["uygun_skor"]
    df = df.copy()
    if "tedbir" not in df:
        df = tarama.kap_ekle(df)
    if "spekulatif" not in df:
        df["spekulatif"] = tarama.spekulatif_mi(df)
    en_iyi, disi = tarama.haftalik_secim(df, ayar)   # rakamı KAP ile tutmayanlar burada düşer
    secim = pd.concat([en_iyi, disi])
    secim["skor"] = pd.to_numeric(secim["skor"], errors="coerce")
    secim = secim[secim["skor"] >= esik].sort_values("skor", ascending=False)
    secim["kod"] = secim["kod"].astype(str).str.upper()
    # Ana ad etiket_bul ile (takip listesindeki gibi); taramanın bilgi etiketleri ana adı taşımaz
    secim = secim[[c for c in ("kod", "bolum", "skor", "kapanis") if c in secim]]
    return bicak_ayir(secim, etiket_bul)


def canli_kaydet(kalan: pd.DataFrame, cikan: pd.DataFrame, zaman: datetime, yol: Path | None = None) -> dict:
    def satir(df):
        return [{"kod": str(r["kod"]), "skor": float(r["skor"]), "bolum": r.get("bolum")} for _, r in df.iterrows()]
    veri = {"zaman": zaman.isoformat(), "kalan": satir(kalan), "cikan": satir(cikan)}
    yol = yol or CANLI
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    return veri


def canli_oku(yol: Path | None = None) -> dict | None:
    try:
        veri = json.loads((yol or CANLI).read_text(encoding="utf-8"))
        datetime.fromisoformat(veri["zaman"])
        return veri
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(bicak_kontrol() if "--bicak" in sys.argv else main())
