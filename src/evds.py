"""TCMB EVDS'ten faiz serileri (13.12.2026).

Anahtar GitHub secret'ı EVDS_API_KEY'den (ortam değişkeni) okunur (13.12.2026 eklendi). Anahtar yoksa ya da EVDS yanıt vermezse
hiçbir şey çökmez: `faiz_serileri()` None döner, `politika_faizi()` borsapy'ye (bp.TCMB) düşer.

Seriler (haftalık, % yıllık):
- politika: TP.APIFON4  TCMB ağırlıklı ortalama fonlama maliyeti (günlük; politika faizinin fiilî karşılığı)
- mevduat:  TP.TRY.MT06 TL mevduat faizi, akım, toplam
- ticari:   TP.KTF17    TL ticari kredi faizi, akım
- kredi_mevduat_farki = ticari - mevduat (bankaların kabaca faiz marjı vekili)
Gösterge tahvil faizi EVDS'te tek seri olarak yok (yalnız tek tek tahviller); bu yüzden alınmaz.

Ek seriler (13.12.2026, kullanıcının "şimdi çek" onayı) -> data/evds_ek.csv, haftalık (Cuma):
- yabanci_hisse_net:  TP.MKNETHAR.M7  yurt dışı yerleşiklerin haftalık net hisse alımı (milyon $)
- yabanci_hisse_stok: TP.MKNETHAR.M1  yurt dışı yerleşiklerin hisse stoku (milyon $)
  (2020-09 öncesi arşiv serileri TP.PYUK3 / TP.PYUK1 ile eklenir)
- enf_bekl_12a: 12 ay sonrası yıllık TÜFE beklentisi (%), Piyasa Katılımcıları Anketi uygun ortalama;
  2013 öncesi arşiv (TP.BEKA.S01.E.U, ayda iki kez), sonrası TP.PKAUO.S01.E.U (aylık).
  Aylık değer ay ortasında yayımlanır; ileriye bakışı önlemek için ay sonuna tarihlenir.
- beklenen_reel_faiz = politika - enf_bekl_12a (faiz dosyası varsa)
Bu seriler yalnız veri; kurala girmeleri ayrı ön kayıtlı test ister.

Kullanım: önce varlık dağılımı testi ve bankalar. Her hisseye faiz cümlesi eklenmez.
Komut: python -m src.evds  -> data/faiz_evds.csv (anahtar yoksa uyarı, çıkış 0)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "faiz_evds.csv"
SERILER = {"politika": "TP.APIFON4", "mevduat": "TP.TRY.MT06", "ticari": "TP.KTF17"}
POLITIKA_YEDEK = "TP.PY.P02.1H"   # 1 hafta vadeli repo (politika faizi); SERILER["politika"] fonlama maliyetidir
EK_DOSYA = KOK / "data" / "evds_ek.csv"
AKIS = {"yabanci_hisse_net": "TP.MKNETHAR.M7", "yabanci_hisse_stok": "TP.MKNETHAR.M1"}   # 2020-09'dan
AKIS_ARSIV = {"yabanci_hisse_net": "TP.PYUK3", "yabanci_hisse_stok": "TP.PYUK1"}           # öncesi (arşiv)
BEKLENTI_YENI = {"enf_bekl_12a": "TP.PKAUO.S01.E.U"}
BEKLENTI_ARSIV = {"enf_bekl_12a": "TP.BEKA.S01.E.U"}
BEKLENTI_DOSYA = KOK / "data" / "evds_beklenti.csv"   # Özet beklenti takvimi (16.12.2026), aylık PKA
BEKLENTI_TAKVIM = {
    "tufe_yil_sonu": "TP.PKAUO.S01.D.U", "tufe_12a": "TP.PKAUO.S01.E.U", "tufe_gyil_sonu": "TP.PKAUO.S01.I.U",
    "tufe_24a": "TP.PKAUO.S01.F.U",
    "faiz_ilk": "TP.PKAUO.S04.C.U", "faiz_ikinci": "TP.PKAUO.S04.F.U", "faiz_ucuncu": "TP.PKAUO.S04.G.U",
    "faiz_yil_sonu": "TP.PKAUO.S04.H.U", "faiz_12a": "TP.PKAUO.S04.D.U", "faiz_gyil_sonu": "TP.PKAUO.S04.I.U",
    "faiz_24a": "TP.PKAUO.S04.E.U",
}
MAKRO_DOSYA = KOK / "data" / "evds_makro.csv"
# Yalnız veri kaydı (aylık, ay sonu tarihli): kural ya da puan değildir. Ad: (seri kodu, aylığa toplama)
MAKRO = {
    "tufe": ("TP.TUKFIY2025.GENEL", "avg"),           # TÜFE (2025=100); öncesi 2003=100 serisiyle zincirlenir
    "usdtry": ("TP.DK.USD.A.YTL", "last"),            # TCMB döviz alış, ay sonu
    "eurtry": ("TP.DK.EUR.A.YTL", "last"),
    "odemeler_hisse_akis": ("TP.ODEAYRSUNUM6.Q120", "sum"),  # ödemeler dengesi, portföy yükümlülükleri: hisse senedi (milyon $)
    "kredi_yurtici": ("TP.HPBITABLO6.1", "last"),     # bankacılık kredileri (bin TL); 2024-06 öncesi arşivle zincirlenir
    "kredi_tuketici": ("TP.HPBITABLO6.2", "last"),
    "kredi_ticari": ("TP.HPBITABLO6.19", "last"),
    "kko": ("TP.KKO.MA", "avg"),                      # imalat kapasite kullanım oranı (MA)
    "reel_guven": ("TP.GY1.N2.MA", "avg"),            # reel kesim güven endeksi (MA)
    "rezerv_brut": ("TP.AB.TOPLAM", "last"),          # TCMB brüt rezerv (milyon $)
}
MAKRO_ARSIV = {"tufe": "TP.FG.J0", "kredi_yurtici": "TP.KREDI.L001"}   # eski seriler (seviye oranıyla eklenir)
KKO_DOSYA = KOK / "data" / "evds_kko.csv"
# Sektör kapasite kullanım oranı (13.12.2026, bie_kko2, NACE 2 kırılımı, aylık, 2007'den). Yalnız rapor bilgisi.
KKO_KODLARI = ("TOP", "FOBE", *[str(n) for n in range(10, 34)])
KKO_SEKTOR = {f"kko_{k.lower()}": f"TP.KKO2.IS.{k}" for k in KKO_KODLARI}
ONCU_DOSYA = KOK / "data" / "evds_oncu.csv"
ELEKTRIK_DOSYA = KOK / "data" / "evds_elektrik_gunluk.csv"   # Özet'teki ekonomi nabzı (son 4 hafta, 14.12.2026)
# Sektör öncü göstergeleri (13.12.2026). Yalnız rapor bilgisi, puana girmez. ODMD otomobil ve TÜRKBESD beyaz eşya
# satışları yalnız basın bülteninde (PDF) olduğu için yerine TÜİK sanayi üretim endeksi (mevsim ve takvim etkisinden
# arındırılmış, NACE kırılımı) kullanılır; elektrik tüketimi TEİAŞ günlük verisinin aylık ortalaması.
ONCU = {
    "elektrik_tuketim": "TP.ELEKTUKETIM.TKT1",   # günlük, aylık ortalama
    "sue_toplam": "TP.TSANAYMT2021.BCD",         # sanayi geneli
    "sue_otomotiv": "TP.TSANAYMT2021.C291",      # motorlu kara taşıtı imalatı
    "sue_yan_sanayi": "TP.TSANAYMT2021.C293",    # taşıt parça ve aksesuar imalatı
    "sue_ev_aletleri": "TP.TSANAYMT2021.C275",   # ev aletleri (beyaz eşya) imalatı
}
ADRESLER = ("https://evds3.tcmb.gov.tr/igmevdsms-dis/", "https://evds2.tcmb.gov.tr/service/evds/")
BASLANGIC = "01-01-2002"


def anahtar() -> str | None:
    k = os.environ.get("EVDS_API_KEY", "").strip()
    return k or None


def _indir(adres: str, k: str) -> dict:
    istek = urllib.request.Request(adres, headers={"key": k, "User-Agent": "veri-paneli"})
    with urllib.request.urlopen(istek, timeout=60) as y:
        return json.loads(y.read().decode("utf-8"))


def ayristir(veri: dict, kodlar: dict[str, str]) -> pd.DataFrame:
    """EVDS JSON'u ({'items': [{'Tarih': '05-01-2024', 'TP_APIFON4': '42.5', ...}]}) -> tarih indeksli tablo."""
    satirlar = veri.get("items") or []
    df = pd.DataFrame(satirlar)
    if df.empty or "Tarih" not in df:
        return pd.DataFrame(columns=list(kodlar))
    tarih = pd.to_datetime(df["Tarih"], format="%d-%m-%Y", errors="coerce")
    if tarih.isna().any():   # aylık seride tarih 2024-1 gibi gelir
        tarih = tarih.fillna(pd.to_datetime(df["Tarih"], format="%Y-%m", errors="coerce"))
    if tarih.isna().all():
        tarih = pd.to_datetime(df["Tarih"], errors="coerce")
    sonuc = pd.DataFrame(index=tarih)
    for ad, kod in kodlar.items():
        sut = kod.replace(".", "_")
        sonuc[ad] = pd.to_numeric(df[sut], errors="coerce").values if sut in df else float("nan")
    sonuc = sonuc[sonuc.index.notna()].sort_index()
    return sonuc[~sonuc.index.duplicated(keep="last")]


def cek(kodlar: dict[str, str], bas: str = BASLANGIC, bit: str | None = None, indir=None,
        ek: str = "") -> pd.DataFrame | None:
    """Serileri çeker. Anahtar yoksa ya da iki adres de başarısızsa None (nedeni stderr'e)."""
    k = anahtar()
    if k is None and indir is None:
        print("[bilgi] EVDS_API_KEY yok; EVDS adımı atlandı", file=sys.stderr)
        return None
    bit = bit or pd.Timestamp.today().strftime("%d-%m-%Y")
    yol = f"series={'-'.join(kodlar.values())}&startDate={bas}&endDate={bit}&type=json{ek}"
    indir = indir or _indir
    for taban in ADRESLER:
        try:
            df = ayristir(indir(taban + yol, k), kodlar)
            if len(df) and df.notna().any().any():
                return df
        except Exception as e:
            print(f"[uyari] EVDS {taban.split('/')[2]}: {type(e).__name__}: {e}", file=sys.stderr)
    return None


def haftalik(df: pd.DataFrame) -> pd.DataFrame:
    """Cuma kapanışlı haftalık tablo; seyrek seri ileri doldurulur, fark eklenir."""
    h = df.resample("W-FRI").last().ffill()
    if {"ticari", "mevduat"} <= set(h.columns):
        h["kredi_mevduat_farki"] = h["ticari"] - h["mevduat"]
    return h


def faiz_serileri(dosya: Path = DOSYA) -> pd.DataFrame | None:
    """Kaydedilmiş haftalık faiz tablosu; dosya yoksa None."""
    if not dosya.exists():
        return None
    df = pd.read_csv(dosya, index_col=0, parse_dates=True)
    return df if len(df) else None


def politika_faizi(dosya: Path = DOSYA) -> pd.Series | None:
    """Politika faizi serisi: önce EVDS dosyası, yoksa borsapy (bp.TCMB). İkisi de yoksa None."""
    f = faiz_serileri(dosya)
    if f is not None and "politika" in f and f["politika"].notna().any():
        return f["politika"].dropna()
    try:
        import borsapy as bp
        t = bp.TCMB().history("policy", period="max")
        sut = [c for c in t.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(t.columns)
        s = pd.to_numeric(t[sut[0]], errors="coerce").dropna()
        s.index = pd.to_datetime(s.index).tz_localize(None)
        return s.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
        return None


def politika_faizi_yedek(indir=None) -> float | None:
    """borsapy (TCMB sayfası) yanıt vermezse güncel politika faizi (1 hafta vadeli repo), ondalık. Dengeleme yedeği."""
    bas = (pd.Timestamp.today() - pd.Timedelta(days=60)).strftime("%d-%m-%Y")
    df = cek({"faiz": POLITIKA_YEDEK}, bas=bas, indir=indir)
    s = df["faiz"].dropna() if df is not None else pd.Series(dtype=float)
    return float(s.iloc[-1]) / 100 if len(s) else None


def tufe_yillik_yedek(indir=None) -> tuple[pd.Timestamp, float] | None:
    """borsapy yanıt vermezse son yıllık TÜFE (ay sonu, ondalık): EVDS aylık endeksinin 12 aylık değişimi."""
    bas = (pd.Timestamp.today() - pd.DateOffset(months=30)).strftime("01-%m-%Y")
    ek = "&frequency=5&aggregationTypes=avg"
    parca = [cek({"tufe": k}, bas=bas, indir=indir, ek=ek) for k in (MAKRO_ARSIV["tufe"], MAKRO["tufe"][0])]
    if parca[1] is None:
        return None
    yeni = _ay_sonu(parca[1]["tufe"])
    s = zincirle(_ay_sonu(parca[0]["tufe"]), yeni) if parca[0] is not None else yeni
    y = s.pct_change(12, fill_method=None).dropna()
    return (y.index[-1], float(y.iloc[-1])) if len(y) else None


def ek_seriler(faiz: pd.DataFrame | None = None, indir=None) -> pd.DataFrame | None:
    """Yabancı hisse akışı + enflasyon beklentisi, haftalık. Hiçbiri gelmezse None."""
    parcalar = []
    akis = cek(AKIS, bas="01-01-2005", indir=indir)
    # arşiv seri uzun aralıkta kırpılıyor (2008 sonrası gelmedi): 3 yıllık dilimlerle iste
    dilimler = [cek(AKIS_ARSIV, bas=f"01-01-{y}", bit=f"31-12-{min(y + 2, 2021)}", indir=indir) for y in range(2005, 2022, 3)]
    dilimler = [d for d in dilimler if d is not None and len(d)]
    eski = None
    if dilimler:
        eski = pd.concat(dilimler).sort_index()
        eski = eski[~eski.index.duplicated(keep="last")]
    if eski is not None:
        eski = eski[eski.index < akis.index.min()] if akis is not None and len(akis) else eski
        akis = eski if akis is None else pd.concat([eski, akis])
    if akis is not None:
        a = akis.resample("W-FRI")
        parcalar.append(pd.DataFrame({"yabanci_hisse_net": a["yabanci_hisse_net"].sum(min_count=1),
                                      "yabanci_hisse_stok": a["yabanci_hisse_stok"].last()}))
    yeni = cek(BEKLENTI_YENI, bas="01-01-2013", indir=indir)
    arsiv = cek(BEKLENTI_ARSIV, bas="01-01-2001", bit="31-12-2013", indir=indir)
    bek = []
    if arsiv is not None:
        bek.append(arsiv["enf_bekl_12a"].dropna())
    if yeni is not None:
        y = yeni["enf_bekl_12a"].dropna()
        y.index = y.index.to_period("M").to_timestamp(how="end").normalize()   # ay ortası yayın -> ay sonu
        bek.append(y)
    if bek:
        b = pd.concat(bek).sort_index()
        b = b[~b.index.duplicated(keep="last")]
        if len(bek) == 2 and len(bek[1]):
            b = pd.concat([bek[0][bek[0].index < bek[1].index.min()], bek[1]])
        parcalar.append(b.resample("W-FRI").last().ffill().to_frame("enf_bekl_12a"))
    if not parcalar:
        return None
    h = parcalar[0]
    for parca in parcalar[1:]:   # dış birleşim (concat axis=1 farklı tarih birimlerinde satır kaybedebiliyor)
        h = h.join(parca, how="outer")
    h = h.sort_index()
    if "enf_bekl_12a" in h:
        h["enf_bekl_12a"] = h["enf_bekl_12a"].ffill()
    if faiz is not None and "politika" in faiz and "enf_bekl_12a" in h:
        h["beklenen_reel_faiz"] = faiz["politika"].reindex(h.index).ffill() - h["enf_bekl_12a"]
    return h


def _ay_sonu(s: pd.Series) -> pd.Series:
    s = s.dropna()
    s.index = s.index.to_period("M").to_timestamp(how="end").normalize()
    return s.groupby(level=0).last()


def zincirle(eski: pd.Series, yeni: pd.Series) -> pd.Series:
    """Eski seriyi yeninin ölçeğine getirip önüne ekler: ortak son ayda oran, ortak ay yoksa eski son / yeni ilk."""
    eski, yeni = eski.dropna(), yeni.dropna()
    if eski.empty or yeni.empty:
        return yeni if eski.empty else eski
    ortak = eski.index.intersection(yeni.index)
    oran = yeni[ortak[-1]] / eski[ortak[-1]] if len(ortak) else yeni.iloc[0] / eski.iloc[-1]
    return pd.concat([eski[eski.index < yeni.index[0]] * oran, yeni])


def makro_seriler(indir=None) -> pd.DataFrame | None:
    """MAKRO serilerini aylık (ay sonu) tabloya koyar; çekilemeyen seri atlanır. Yıllık TÜFE ve kredi büyümesi eklenir.
    Not: tarih verinin ait olduğu ay; açıklanma gecikmesi (2-6 hafta) testlerde ayrıca kaydırılmalı."""
    parcalar = []
    for ad, (kod, top) in MAKRO.items():
        df = cek({ad: kod}, bas="01-01-2003", indir=indir, ek=f"&frequency=5&aggregationTypes={top}")
        if df is None or ad not in df:
            print(f"[uyari] EVDS makro: {ad} ({kod}) alınamadı", file=sys.stderr)
            continue
        s = _ay_sonu(df[ad])
        if ad in MAKRO_ARSIV:
            e = cek({ad: MAKRO_ARSIV[ad]}, bas="01-01-2003", indir=indir, ek=f"&frequency=5&aggregationTypes={top}")
            if e is not None and ad in e:
                s = zincirle(_ay_sonu(e[ad]), s).rename(ad)
        parcalar.append(s)
    if not parcalar:
        return None
    m = parcalar[0].to_frame()
    for s in parcalar[1:]:
        m = m.join(s, how="outer")
    if "tufe" in m:
        m["tufe_yillik"] = m["tufe"].pct_change(12, fill_method=None) * 100
    if "kredi_yurtici" in m:
        m["kredi_buyume_yillik"] = m["kredi_yurtici"].pct_change(12, fill_method=None) * 100
    return m


def kko_seriler(indir=None) -> pd.DataFrame | None:
    """Sektör kapasite kullanımı, aylık (ay sonu). Seri sayısı uzun olduğu için iki parçada istenir."""
    parcalar = []
    ogeler = list(KKO_SEKTOR.items())
    for i in range(0, len(ogeler), 13):
        parca = dict(ogeler[i:i + 13])
        # çok seride toplama yöntemi her seri için ayrı verilir (avg-avg-...)
        df = cek(parca, bas="01-01-2007", indir=indir, ek="&frequency=5&aggregationTypes=" + "-".join(["avg"] * len(parca)))
        if df is not None:
            parcalar.append(pd.concat({c: _ay_sonu(df[c]) for c in df}, axis=1))
    if not parcalar:
        return None
    m = parcalar[0]
    for p in parcalar[1:]:
        m = m.join(p, how="outer")
    return m.dropna(how="all").sort_index()


def oncu_seriler(indir=None, bugun: pd.Timestamp | None = None) -> pd.DataFrame | None:
    """Sektör öncü göstergeleri, aylık (ay sonu). Bitmemiş ay (günlük elektrikte) atılır; çekilemeyen seri atlanır."""
    df = cek(ONCU, bas="01-01-2010", indir=indir,
             ek="&frequency=5&aggregationTypes=" + "-".join(["avg"] * len(ONCU)))
    if df is None:
        return None
    m = pd.concat({c: _ay_sonu(df[c]) for c in df if df[c].notna().any()}, axis=1)
    if m.empty:
        return None
    bugun = (bugun or pd.Timestamp.today()).normalize()
    return m[m.index <= bugun].dropna(how="all").sort_index()


def beklenti_takvim_seriler(indir=None) -> pd.DataFrame | None:
    """TCMB Piyasa Katılımcıları Anketi: TÜFE ve politika faizi beklentileri (aylık, son 3 yıl)."""
    bas = (pd.Timestamp.today() - pd.DateOffset(years=3)).strftime("01-%m-%Y")
    df = cek(BEKLENTI_TAKVIM, bas=bas, indir=indir)
    if df is None:
        return None
    df = df.dropna(how="all")
    return df if len(df) else None


def elektrik_gunluk(indir=None, gun: int = 800) -> pd.DataFrame | None:
    """Günlük elektrik tüketimi (TEİAŞ, EVDS), son ~2 yıl: son 4 hafta / geçen yıl kıyası için."""
    bas = (pd.Timestamp.today() - pd.Timedelta(days=gun)).strftime("%d-%m-%Y")
    df = cek({"elektrik_tuketim": ONCU["elektrik_tuketim"]}, bas=bas, indir=indir)
    return None if df is None else df.dropna(how="all").sort_index()


def elektrik_nabzi(df: pd.DataFrame | None, gun: int = 28) -> dict | None:
    """Son `gun` günün toplamı, geçen yılın aynı günlerine (364 gün önce: aynı haftanın günleri) göre.
    Dönüş {degisim, bas, son} ya da veri yetmezse None. Yalnız bilgi; skora ve dağılıma girmez."""
    if df is None or "elektrik_tuketim" not in df:
        return None
    s = pd.to_numeric(df["elektrik_tuketim"], errors="coerce").dropna()
    if s.empty:
        return None
    son = s.index.max()
    bas = son - pd.Timedelta(days=gun - 1)
    simdi = s[(s.index >= bas) & (s.index <= son)]
    once = s[(s.index >= bas - pd.Timedelta(days=364)) & (s.index <= son - pd.Timedelta(days=364))]
    if len(simdi) < gun - 3 or len(once) < gun - 3:
        return None
    return {"degisim": simdi.mean() / once.mean() - 1, "bas": bas, "son": son}


def _ozet_yaz(satir: str) -> None:
    """Actions adım özetine kısa durum satırı (yalnız sayı ve tarih; kayıt gizli modda da görünsün)."""
    yol = os.environ.get("GITHUB_STEP_SUMMARY")
    if yol:
        with open(yol, "a", encoding="utf-8") as f:
            f.write(satir + "\n")


def main() -> int:
    df = cek(SERILER)
    if df is None:
        _ozet_yaz("EVDS: faiz serileri alınamadı (anahtar yok ya da EVDS yanıt vermedi)")
        return 0
    h = haftalik(df)
    ek = ek_seriler(h)
    if ek is not None:
        EK_DOSYA.parent.mkdir(parents=True, exist_ok=True)
        ek.to_csv(EK_DOSYA, float_format="%.4f")
        for sut in ek.columns:
            s = ek[sut].dropna()
            if len(s):
                print(f"EVDS ek: {sut} {len(s)} hafta, {s.index.min():%Y-%m} - {s.index.max():%Y-%m}, son {s.iloc[-1]:.2f}")
    mk = makro_seriler()
    if mk is not None:
        mk.to_csv(MAKRO_DOSYA, float_format="%.4f")
        for sut in mk.columns:
            s = mk[sut].dropna()
            if len(s):
                print(f"EVDS makro: {sut} {len(s)} ay, {s.index.min():%Y-%m} - {s.index.max():%Y-%m}, son {s.iloc[-1]:.2f}")
    kko = kko_seriler()
    if kko is not None:
        kko.to_csv(KKO_DOSYA, float_format="%.2f")
        print(f"EVDS kapasite: {kko.notna().any().sum()} seri, {kko.index.min():%Y-%m} - {kko.index.max():%Y-%m}")
    oncu = oncu_seriler()
    if oncu is not None:
        oncu.to_csv(ONCU_DOSYA, float_format="%.2f")
        for sut in oncu.columns:
            s = oncu[sut].dropna()
            if len(s):
                print(f"EVDS öncü: {sut} {len(s)} ay, {s.index.min():%Y-%m} - {s.index.max():%Y-%m}")
    bk = beklenti_takvim_seriler()
    if bk is not None:
        bk.to_csv(BEKLENTI_DOSYA, float_format="%.2f")
        print(f"EVDS beklenti takvimi: {len(bk)} anket, son {bk.index.max():%Y-%m}")
    _ozet_yaz("EVDS beklenti takvimi: " + (f"son anket {bk.index.max():%Y-%m}" if bk is not None else "YOK"))
    eg = elektrik_gunluk()
    if eg is not None:
        eg.to_csv(ELEKTRIK_DOSYA, float_format="%.1f")
        print(f"EVDS elektrik günlük: {len(eg)} gün, son {eg.index.max():%Y-%m-%d}")
    _ozet_yaz("EVDS öncü: " + (", ".join(f"{c} {oncu[c].dropna().index.max():%Y-%m}" for c in oncu
                                         if oncu[c].notna().any()) if oncu is not None else "YOK"))
    _ozet_yaz(f"EVDS: faiz {len(h)} hafta; ek {'var' if ek is not None else 'YOK'}; makro {'var' if mk is not None else 'YOK'}; "
              + (f"kapasite {kko.notna().any().sum()} seri, {kko.index.min():%Y-%m} - {kko.index.max():%Y-%m}"
                 if kko is not None else "kapasite YOK"))
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    h.to_csv(DOSYA, float_format="%.4f")
    son = h.dropna(how="all").iloc[-1]
    print(f"EVDS faiz: {len(h)} hafta, {h.index.min():%Y-%m} - {h.index.max():%Y-%m}; son: "
          + ", ".join(f"{k} %{v:.2f}" for k, v in son.items() if pd.notna(v)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
