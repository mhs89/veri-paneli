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


def _tarih_coz(s: pd.Series) -> pd.Series:
    """Bülten tarih sütunu: önce YYYY-AA-GG (ISO), olmazsa GG.AA.YYYY. dayfirst ISO'yu ters okur."""
    t = s.astype(str).str.strip()
    iso = pd.to_datetime(t, format="%Y-%m-%d", errors="coerce")
    return iso.fillna(pd.to_datetime(t, format="%d.%m.%Y", errors="coerce"))


def _ay_tarihini_onar(df: pd.DataFrame, ay: str) -> pd.DataFrame:
    """Eski kayıtlar: gün ve ay yer değiştirmişse (dosya ayıyla uyuşmuyorsa) düzelt."""
    try:
        yil, ay_no = (int(x) for x in ay.split("-")[:2])
    except ValueError:
        return df
    t = df["tarih"]
    yanlis = t.notna() & ((t.dt.year != yil) | (t.dt.month != ay_no))
    if yanlis.any():
        ters = pd.to_datetime(
            dict(year=t[yanlis].dt.year, month=t[yanlis].dt.day, day=t[yanlis].dt.month), errors="coerce")
        uyar = ters.notna() & (ters.dt.year == yil) & (ters.dt.month == ay_no)
        df.loc[ters[uyar].index, "tarih"] = ters[uyar]
        df = df.drop(index=ters[~uyar].index)
    return df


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
        "tarih": pd.Timestamp(tarih) if tarih is not None else _tarih_coz(df[ad["tarih"]]) if ad["tarih"] else pd.NaT,
        "kod": kod.values,
        "kapanis": _sayi(df[ad["kapanis"]]).values,
        "tutar": _sayi(df[ad["tutar"]]).values if ad["tutar"] else np.nan,
    })
    if tarih is not None:
        sonuc["tarih"] = sonuc["tarih"].fillna(pd.Timestamp(tarih))
    return sonuc.dropna(subset=["kapanis"]).query("kapanis > 0").reset_index(drop=True)


def _varsayilan_getir(zaman_asimi: float = 15.0):
    import requests

    oturum = requests.Session()
    oturum.headers["User-Agent"] = "Mozilla/5.0"

    def getir(u):
        r = oturum.get(u, timeout=zaman_asimi)
        return r.content if r.status_code == 200 and r.content[:2] == b"PK" else None
    return getir


def bulten_indir(t: date, getir=None) -> pd.DataFrame | None:
    """O günün bülteni; tatil/yok ise None. getir(url) -> bytes | None (testte sahte)."""
    url = BULTEN_URL.format(y=t.year, m=t.month, d=t.day)
    veri = (getir or _varsayilan_getir())(url)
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


def yokla(gunler: list[date] | None = None, zaman_asimi: float = 15.0) -> list[dict]:
    """Kaynağa erişimi birkaç günle dener; her biri için HTTP durumu, içerik türü, ilk baytlar."""
    import requests

    gunler = gunler or [date(2016, 1, 4), date(2020, 1, 2), date(2024, 1, 2)] + \
        [d for d in (date.today() - timedelta(days=i) for i in range(1, 8)) if d.weekday() < 5][:3]
    sonuc = []
    for g in gunler:
        url = BULTEN_URL.format(y=g.year, m=g.month, d=g.day)
        try:
            r = requests.get(url, timeout=zaman_asimi, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True)
            sonuc.append({"gun": g.isoformat(), "durum": r.status_code, "tur": r.headers.get("content-type", ""),
                          "boyut": len(r.content), "zip": r.content[:2] == b"PK", "son_adres": r.url[:120]})
        except Exception as e:
            sonuc.append({"gun": g.isoformat(), "durum": type(e).__name__, "tur": "", "boyut": 0, "zip": False,
                          "son_adres": str(e)[:120]})
    return sonuc


def _ay_dosyasi(klasor: Path, y: int, m: int) -> Path:
    return klasor / f"{y}-{m:02d}.csv.gz"


def _ay_yaz(klasor: Path, y: int, m: int, parcalar: list[pd.DataFrame]) -> None:
    yol = _ay_dosyasi(klasor, y, m)
    eski = _ay_tarihini_onar(pd.read_csv(yol, parse_dates=["tarih"]), f"{y:04d}-{m:02d}") if yol.exists() else None
    yeni = pd.concat(([eski] if eski is not None else []) + parcalar, ignore_index=True)
    yeni = yeni.drop_duplicates(["tarih", "kod"], keep="last").sort_values(["tarih", "kod"])
    with gzip.open(yol, "wt", encoding="utf-8") as f:
        yeni.to_csv(f, index=False)


def arsiv_guncelle(bas: date = BASLANGIC, bit: date | None = None, klasor: Path = KLASOR, getir=None,
                   isci: int = 4, sure_dk: float = 100, ardisik_hata_siniri: int = 40) -> dict:
    """Eksik günleri ay ay indirir ve her ayı hemen kaydeder (iş yarıda kesilse de ilerleme kalır).
    Bir gün denendi ve yoksa (tatil) tekrar denenmez; son 7 gün hariç. Süre bütçesi dolunca veya üst üste
    çok hata olunca durur; sonraki çalıştırma kaldığı yerden devam eder."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    bit = bit or date.today()
    getir = getir or _varsayilan_getir()
    klasor.mkdir(parents=True, exist_ok=True)
    kayit_yol = klasor / "_denenen.json"
    denenen = set(json.loads(kayit_yol.read_text())) if kayit_yol.exists() else set()
    sayac = {"indirilen": 0, "yok": 0, "hata": 0, "durdu": ""}
    basla, ardisik = time.monotonic(), 0
    ay = date(bas.year, bas.month, 1)
    while ay <= bit:
        sonraki = date(ay.year + (ay.month == 12), ay.month % 12 + 1, 1)
        gunler = [ay + timedelta(days=i) for i in range((sonraki - ay).days)]
        gunler = [g for g in gunler if bas <= g <= bit and g.weekday() < 5 and g.isoformat() not in denenen]

        def bir_gun(g):
            try:
                return g, bulten_indir(g, getir), None
            except Exception as e:
                return g, None, e
        parcalar = []
        with ThreadPoolExecutor(max_workers=max(1, isci)) as h:
            for g, df, hata in h.map(bir_gun, gunler):
                if hata is not None:
                    sayac["hata"] += 1
                    ardisik += 1
                    print(f"[uyari] bülten {g}: {type(hata).__name__}: {hata}", file=sys.stderr)
                    continue
                ardisik = 0
                if df is None:
                    sayac["yok"] += 1
                else:
                    sayac["indirilen"] += 1
                    parcalar.append(df)
                if g < bit - timedelta(days=7):
                    denenen.add(g.isoformat())
        if parcalar:
            _ay_yaz(klasor, ay.year, ay.month, parcalar)
        kayit_yol.write_text(json.dumps(sorted(denenen)))
        if ardisik >= ardisik_hata_siniri:
            sayac["durdu"] = f"üst üste {ardisik} hata ({ay:%Y-%m})"
            break
        if time.monotonic() - basla > sure_dk * 60:
            sayac["durdu"] = f"süre bütçesi doldu ({ay:%Y-%m}); sonraki çalıştırma devam eder"
            break
        ay = sonraki
    return sayac


def arsiv_oku(klasor: Path = KLASOR, bas=None, bit=None) -> pd.DataFrame:
    parcalar = [_ay_tarihini_onar(pd.read_csv(y, parse_dates=["tarih"]), y.name.split(".")[0])
                for y in sorted(klasor.glob("*.csv.gz"))]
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
def rapor(arsiv: pd.DataFrame, sayac: dict, ornek_sutunlar: str = "", yoklama: list[dict] | None = None) -> str:
    c = cikanlar(arsiv)
    yillik = arsiv.groupby(arsiv["tarih"].dt.year)["kod"].nunique() if len(arsiv) else pd.Series(dtype=int)
    cik_yil = c.groupby(c["son_islem"].dt.year)["kod"].count() if len(c) else pd.Series(dtype=int)
    t = pd.DataFrame({"İşlem gören pay": yillik, "O yıl son işlemi olan (çıkan)": cik_yil}).fillna(0).astype(int)
    p = [f"# Geçmiş evren arşivi ({date.today():%d.%m.%Y})", "",
         (f"Bülten günü: {arsiv['tarih'].nunique()}, {arsiv['tarih'].min():%d.%m.%Y} – {arsiv['tarih'].max():%d.%m.%Y}."
          if len(arsiv) else "Arşiv boş."), "", f"Bu çalıştırma: {sayac}", ""]
    if yoklama:
        p += ["## Kaynağa erişim denemesi", "", pd.DataFrame(yoklama).to_markdown(index=False), ""]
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
    sure = float(argv[argv.index("--sure") + 1]) if "--sure" in argv else 100
    yoklama = yokla()
    erisim = any(y["zip"] for y in yoklama)
    if erisim:
        sayac = arsiv_guncelle(bas, sure_dk=sure)
    else:
        sayac = {"durdu": "kaynağa erişilemedi (aşağıdaki deneme tablosu); indirme denenmedi"}
    try:
        endeks_anlik_kaydet()
    except Exception as e:
        print(f"[uyari] endeks üyeliği: {type(e).__name__}: {e}", file=sys.stderr)
    ornek = ""
    if erisim:
        try:
            g = next(date.fromisoformat(y["gun"]) for y in yoklama if y["zip"])
            import requests
            r = requests.get(BULTEN_URL.format(y=g.year, m=g.month, d=g.day), timeout=15,
                             headers={"User-Agent": "Mozilla/5.0"})
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                ornek = z.read(z.namelist()[0]).decode("utf-8-sig", errors="replace").splitlines()[0][:400]
        except Exception:
            pass
    metin = rapor(arsiv_oku(), sayac, ornek, yoklama)
    yol = KOK / "raporlar" / f"evren_gecmisi_{date.today().isoformat()}.md"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
