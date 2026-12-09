"""Geçmişte işlem gören tüm hisseler: borsadan çıkanlar dahil (hayatta kalma yanılgısını azaltmak için).

Kaynak: Borsa İstanbul Pay Piyasası günlük bülteni (2015 sonundan beri, her işlem günü bir zip):
    https://www.borsaistanbul.com/data/thb/YYYY/MM/thbYYYYMMDD1.zip  (içinde ; ayrılmış CSV)
Adres biçimi bombadilli/Borsa-Istanbul projesinden alındı; kod bağımsız yazıldı. Bültende o gün işlem gören
her pay vardır; sonradan borsadan çıkanlar da çıkana kadar görünür.

Ne sağlar:
- arsiv_guncelle(): bültenleri indirip data/bulten/YYYY-MM.csv.gz olarak saklar (tarih, kod, kapanış, tutar).
- islem_gorenler(t): t tarihinde (son 30 günde) işlem gören paylar = o günün gerçek evreni.
- cikanlar(): son işlem günü bültenin son gününden 30+ gün önce olan paylar (borsadan çıkan / işlemi durdurulan).
- cikan_fiyatlari(): bu payların günlük fiyatı. Bülten fiyatı bedelsiz/bölünme için düzeltilmemiştir; BIST'te
  günlük fiyat sınırı olduğundan bir günde %25'ten fazla düşüş sermaye işlemi sayılır ve önceki fiyatlar bu
  oranla düzeltilir (yaklaşık).
- yaklasik_endeks(t): tarihsel BIST 100 üyeliği bilinmediği için yaklaşık: her çeyrek başında, önceki 3 ayın
  ortalama işlem tutarına göre ilk 100 pay. Gerçek üyelik için endeks_anlik_kaydet() bugünden itibaren
  günlük bileşen dosyasını saklar (data/endeks_uyelik/).
- Ayrılış getirisi: borsadan çıkan bir pay elde tutulurken veri biterse son fiyattan AYRILIS_GETIRISI
  (varsayılan −%30; birleşmeyle çıkışta abartılı, iflasta iyimser) uygulanır. Raporlar 0 ve −%100 ile
  duyarlılığı da göstermelidir.

    python -m src.evren_gecmisi            -> arşivi günceller, raporlar/evren_gecmisi_<tarih>.md
"""
from __future__ import annotations

import gzip
import io
import json
import re
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "bulten"
UYELIK = KOK / "data" / "endeks_uyelik"
BULTEN_URL = "https://www.borsaistanbul.com/data/thb/{y}/{m:02d}/thb{y}{m:02d}{d:02d}1.zip"
BASLANGIC = date(2015, 12, 1)
CIKIS_BOSLUGU = 30          # gün: son işlemden bu kadar sonra hâlâ yoksa "çıktı" sayılır
AYRILIS_GETIRISI = -0.30
SERMAYE_ISLEMI_ESIGI = 0.75  # kapanış / önceki kapanış bunun altındaysa bedelsiz/bölünme sayılır

# Sütun adı adayları (büyük harf, Türkçe karakterler sadeleştirilmiş, boşluk/alt çizgi farkı yok sayılır)
SUTUNLAR = {
    "tarih": ["ISLEM TARIHI", "TRADE DATE", "TARIH"],
    "kod": ["ISLEM KODU", "INSTRUMENT SERIES CODE", "MENKUL KODU", "BILESEN KODU", "KOD", "SEMBOL"],
    "kapanis": ["KAPANIS FIYATI", "CLOSING PRICE", "KAPANIS", "SON FIYAT"],
    "tutar": ["TOPLAM ISLEM HACMI", "TOTAL TRADED VALUE", "ISLEM HACMI", "ISLEM TUTARI", "HACIM TL"],
}


def _sade(s: str) -> str:
    s = str(s).upper().translate(str.maketrans("İIĞÜŞÖÇ", "IIGUSOC")).replace("_", " ")
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", s)).strip()


def _sutun_bul(sutunlar, adaylar) -> str | None:
    sade = {_sade(c): c for c in sutunlar}
    for a in adaylar:
        if a in sade:
            return sade[a]
    for a in adaylar:                       # kısmi eşleşme (ör. "KAPANIS FIYATI TL")
        for s, c in sade.items():
            if s.startswith(a):
                return c
    return None


def _sayi(s: pd.Series) -> pd.Series:
    """'1.234,56' veya '1234.56' -> float."""
    t = s.astype(str).str.strip()
    virgul = t.str.contains(",", regex=False)
    t = t.where(~virgul, t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    return pd.to_numeric(t, errors="coerce")


# ----------------------------------------------------------------- bülten
def bulten_cozumle(metin: str, tarih: date | None = None) -> pd.DataFrame:
    """Bülten CSV metni -> [tarih, kod, kapanis, tutar]. Yalnızca paylar (kod sonu .E varsa onlar)."""
    df = pd.read_csv(io.StringIO(metin), sep=";", dtype=str)
    if len(df) and not any(ch.isdigit() for ch in "".join(str(v) for v in df.iloc[0].values[:4])):
        df = df.iloc[1:]                    # ikinci başlık satırı (İngilizce) varsa at
    ad = {k: _sutun_bul(df.columns, v) for k, v in SUTUNLAR.items()}
    if not ad["kod"] or not ad["kapanis"]:
        raise ValueError(f"bülten sütunları tanınmadı: {list(df.columns)[:15]}")
    kod = df[ad["kod"]].astype(str).str.strip().str.upper()
    hisse = kod.str.endswith(".E")
    if hisse.any():
        df, kod = df[hisse], kod[hisse].str[:-2]
    sonuc = pd.DataFrame({
        "tarih": pd.to_datetime(df[ad["tarih"]], dayfirst=True, errors="coerce") if ad["tarih"] else pd.Timestamp(tarih),
        "kod": kod.values,
        "kapanis": _sayi(df[ad["kapanis"]]).values,
        "tutar": _sayi(df[ad["tutar"]]).values if ad["tutar"] else np.nan,
    })
    if tarih is not None:
        sonuc["tarih"] = sonuc["tarih"].fillna(pd.Timestamp(tarih))
    return sonuc.dropna(subset=["kapanis"]).query("kapanis > 0").reset_index(drop=True)


def bulten_indir(t: date, getir=None) -> pd.DataFrame | None:
    """O günün bülteni; tatil/yok ise None. getir(url) -> bytes | None (testte sahte)."""
    url = BULTEN_URL.format(y=t.year, m=t.month, d=t.day)
    if getir is None:
        import requests

        def getir(u):
            r = requests.get(u, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            return r.content if r.status_code == 200 and r.content[:2] == b"PK" else None
    veri = getir(url)
    if not veri:
        return None
    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        ad = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
        if ad is None:
            return None
        ham = z.read(ad)
    for kod in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return bulten_cozumle(ham.decode(kod), t)
        except UnicodeDecodeError:
            continue
    return None


def _ay_dosyasi(klasor: Path, y: int, m: int) -> Path:
    return klasor / f"{y}-{m:02d}.csv.gz"


def arsiv_guncelle(bas: date = BASLANGIC, bit: date | None = None, klasor: Path = KLASOR, getir=None,
                   bekle: float = 0.2) -> dict:
    """Eksik günleri indirir. Bir gün denendi ve yoksa (tatil) tekrar denenmez; son 7 gün hariç."""
    import time

    bit = bit or date.today()
    klasor.mkdir(parents=True, exist_ok=True)
    kayit_yol = klasor / "_denenen.json"
    denenen = set(json.loads(kayit_yol.read_text())) if kayit_yol.exists() else set()
    sayac = {"indirilen": 0, "yok": 0, "hata": 0}
    gun = bas
    aylik: dict[tuple[int, int], list[pd.DataFrame]] = {}
    while gun <= bit:
        if gun.weekday() < 5 and gun.isoformat() not in denenen:
            try:
                df = bulten_indir(gun, getir)
            except Exception as e:
                print(f"[uyari] bülten {gun}: {type(e).__name__}: {e}", file=sys.stderr)
                sayac["hata"] += 1
                df = None
            else:
                if df is None:
                    sayac["yok"] += 1
                else:
                    sayac["indirilen"] += 1
                    aylik.setdefault((gun.year, gun.month), []).append(df)
                if gun < bit - timedelta(days=7):
                    denenen.add(gun.isoformat())
            if getir is None and bekle:
                time.sleep(bekle)
        gun += timedelta(days=1)
    for (y, m), parcalar in aylik.items():
        yol = _ay_dosyasi(klasor, y, m)
        eski = pd.read_csv(yol, parse_dates=["tarih"]) if yol.exists() else None
        yeni = pd.concat(([eski] if eski is not None else []) + parcalar, ignore_index=True)
        yeni = yeni.drop_duplicates(["tarih", "kod"], keep="last").sort_values(["tarih", "kod"])
        with gzip.open(yol, "wt", encoding="utf-8") as f:
            yeni.to_csv(f, index=False)
    kayit_yol.write_text(json.dumps(sorted(denenen)))
    return sayac


def arsiv_oku(klasor: Path = KLASOR, bas=None, bit=None) -> pd.DataFrame:
    parcalar = [pd.read_csv(y, parse_dates=["tarih"]) for y in sorted(klasor.glob("*.csv.gz"))]
    if not parcalar:
        return pd.DataFrame(columns=["tarih", "kod", "kapanis", "tutar"])
    df = pd.concat(parcalar, ignore_index=True)
    if bas is not None:
        df = df[df["tarih"] >= pd.Timestamp(bas)]
    if bit is not None:
        df = df[df["tarih"] <= pd.Timestamp(bit)]
    return df


# ----------------------------------------------------------------- evren
def islem_gorenler(arsiv: pd.DataFrame, t, gun: int = 30) -> set[str]:
    t = pd.Timestamp(t)
    a = arsiv[(arsiv["tarih"] <= t) & (arsiv["tarih"] > t - pd.Timedelta(days=gun))]
    return set(a["kod"])


def cikanlar(arsiv: pd.DataFrame, bosluk: int = CIKIS_BOSLUGU) -> pd.DataFrame:
    """kod, son_islem, son_kapanis, ilk_islem: son işlemi arşivin son gününden `bosluk` gün önce olanlar."""
    if arsiv.empty:
        return pd.DataFrame(columns=["kod", "ilk_islem", "son_islem", "son_kapanis"])
    son_gun = arsiv["tarih"].max()
    s = arsiv.sort_values("tarih").groupby("kod").agg(ilk_islem=("tarih", "first"), son_islem=("tarih", "last"),
                                                       son_kapanis=("kapanis", "last"))
    s = s[s["son_islem"] < son_gun - pd.Timedelta(days=bosluk)]
    return s.reset_index().sort_values("son_islem")


def sermaye_islemi_duzelt(kapanis: pd.Series, esik: float = SERMAYE_ISLEMI_ESIGI) -> tuple[pd.Series, int]:
    """Günlük fiyat sınırı yüzünden bir günde %25+ düşüş sermaye işlemidir (bedelsiz, bölünme, bedelli):
    önceki fiyatlar o oranla çarpılarak geriye doğru düzeltilir. (düzeltilmiş seri, düzeltme sayısı)"""
    k = kapanis.dropna().sort_index()
    oran = k / k.shift(1)
    olay = oran[oran < esik]
    carpan = pd.Series(1.0, index=k.index)
    for t, r in olay.items():
        carpan[carpan.index < t] *= r
    return k * carpan, len(olay)


def cikan_fiyatlari(arsiv: pd.DataFrame, kodlar=None, en_az_gun: int = 60) -> dict[str, pd.DataFrame]:
    """Borsadan çıkan payların günlük fiyatı (Open=Close, sermaye işlemleri düzeltilmiş, Volume=tutar/fiyat).
    DataFrame.attrs['borsadan_cikti'] = True ve 'son_islem' tarihi taşır."""
    c = cikanlar(arsiv)
    if kodlar is not None:
        c = c[c["kod"].isin(set(kodlar))]
    sonuc = {}
    for kod in c["kod"]:
        a = arsiv[arsiv["kod"] == kod].drop_duplicates("tarih").set_index("tarih").sort_index()
        if len(a) < en_az_gun:
            continue
        kap, n = sermaye_islemi_duzelt(a["kapanis"])
        df = pd.DataFrame({"Open": kap, "High": kap, "Low": kap, "Close": kap,
                           "Volume": (a["tutar"] / a["kapanis"]).reindex(kap.index)})
        df.attrs.update(borsadan_cikti=True, son_islem=a.index[-1], sermaye_islemi=n)
        sonuc[kod] = df
    return sonuc


def gunluge_ekle(gunluk: dict, arsiv: pd.DataFrame) -> list[str]:
    """Geri testin fiyat sözlüğüne, içinde olmayan borsadan çıkan payları ekler. Eklenen kodlar."""
    ek = {k: v for k, v in cikan_fiyatlari(arsiv).items() if k not in gunluk}
    gunluk.update(ek)
    return sorted(ek)


def yaklasik_endeks(arsiv: pd.DataFrame, t, n: int = 100, pencere_gun: int = 92) -> list[str]:
    """t'den önceki son çeyrek başında (Oca/Nis/Tem/Eki 1), önceki `pencere_gun` günün ortalama işlem
    tutarına göre ilk n pay (o gün de işlem görüyor olmalı). Gerçek BIST 100 değil; yaklaşık ve o gün bilinen."""
    t = pd.Timestamp(t)
    gozden = pd.Timestamp(t.year, ((t.month - 1) // 3) * 3 + 1, 1)
    a = arsiv[(arsiv["tarih"] < gozden) & (arsiv["tarih"] >= gozden - pd.Timedelta(days=pencere_gun))]
    if a.empty:
        return []
    ort = a.groupby("kod")["tutar"].mean()
    aktif = islem_gorenler(arsiv, t, 30)
    return list(ort[ort.index.isin(aktif)].sort_values(ascending=False).head(n).index)


# ----------------------------------------------------------------- gerçek endeks üyeliği (bugünden itibaren)
def endeks_anlik_kaydet(klasor: Path = UYELIK, bugun: date | None = None,
                        endeksler=("XU100", "XU050", "XU030", "XKTUM")) -> Path | None:
    """Borsa İstanbul'un güncel bileşen dosyasından endeks üyelerini tarihli kaydeder (değişince)."""
    from borsapy._providers.bist_index import get_bist_index_provider

    p = get_bist_index_provider()
    satir = {e: sorted(c["symbol"] for c in p.get_components(e)) for e in endeksler}
    if not any(satir.values()):
        return None
    klasor.mkdir(parents=True, exist_ok=True)
    onceki = sorted(klasor.glob("*.json"))
    if onceki and json.loads(onceki[-1].read_text(encoding="utf-8")) == satir:
        return onceki[-1]
    yol = klasor / f"{(bugun or date.today()).isoformat()}.json"
    yol.write_text(json.dumps(satir, ensure_ascii=False), encoding="utf-8")
    return yol


def endeks_uyeleri(t, endeks: str = "XU100", klasor: Path = UYELIK, en_eski_gun: int = 100) -> set[str] | None:
    """t tarihinde geçerli (son kayıtlı) gerçek üyelik; t'den önce en_eski_gun içinde kayıt yoksa None."""
    t = pd.Timestamp(t)
    adaylar = [y for y in sorted(klasor.glob("*.json")) if pd.Timestamp(y.stem) <= t]
    if not adaylar or t - pd.Timestamp(adaylar[-1].stem) > pd.Timedelta(days=en_eski_gun):
        return None
    return set(json.loads(adaylar[-1].read_text(encoding="utf-8")).get(endeks, []))


# ----------------------------------------------------------------- rapor
def rapor(arsiv: pd.DataFrame, sayac: dict, ornek_sutunlar: str = "") -> str:
    c = cikanlar(arsiv)
    yillik = arsiv.groupby(arsiv["tarih"].dt.year)["kod"].nunique() if len(arsiv) else pd.Series(dtype=int)
    cik_yil = c.groupby(c["son_islem"].dt.year)["kod"].count() if len(c) else pd.Series(dtype=int)
    t = pd.DataFrame({"İşlem gören pay": yillik, "O yıl son işlemi olan (çıkan)": cik_yil}).fillna(0).astype(int)
    p = [f"# Geçmiş evren arşivi ({date.today():%d.%m.%Y})", "",
         f"Bülten günü: {arsiv['tarih'].nunique() if len(arsiv) else 0}, "
         f"{arsiv['tarih'].min():%d.%m.%Y} – {arsiv['tarih'].max():%d.%m.%Y}." if len(arsiv) else "Arşiv boş.", "",
         f"Bu çalıştırma: {sayac}", ""]
    if ornek_sutunlar:
        p += [f"Bülten sütunları (biçim kontrolü): {ornek_sutunlar}", ""]
    p += ["## Yıllara göre", "", t.to_markdown() if len(t) else "–", "",
          f"## Borsadan çıkan / işlemi duran paylar: {len(c)}", "",
          "Son işlemi arşivin son gününden 30+ gün önce olanlar. Geçici işlem durdurmalar da burada görünebilir.", ""]
    if len(c):
        p.append(c.assign(son_islem=c["son_islem"].dt.date, ilk_islem=c["ilk_islem"].dt.date)
                 .tail(60).to_markdown(index=False))
    return "\n".join(p) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    bas = date.fromisoformat(argv[argv.index("--bas") + 1]) if "--bas" in argv else BASLANGIC
    sayac = arsiv_guncelle(bas)
    try:
        endeks_anlik_kaydet()
    except Exception as e:
        print(f"[uyari] endeks üyeliği: {type(e).__name__}: {e}", file=sys.stderr)
    ornek = ""
    try:
        son = next(d for d in (date.today() - timedelta(days=i) for i in range(1, 10)) if d.weekday() < 5)
        import requests
        r = requests.get(BULTEN_URL.format(y=son.year, m=son.month, d=son.day), timeout=30,
                         headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200 and r.content[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                ham = z.read(z.namelist()[0]).decode("utf-8-sig", errors="replace")
            ornek = ham.splitlines()[0][:400]
    except Exception:
        pass
    metin = rapor(arsiv_oku(), sayac, ornek)
    yol = KOK / "raporlar" / f"evren_gecmisi_{date.today().isoformat()}.md"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
