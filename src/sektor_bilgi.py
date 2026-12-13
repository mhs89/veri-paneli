"""Hisse raporunda yalnız bilgi satırları (13.12.2026, Mustafa "Üçünü de yap"): puana, takip listesine, sepete girmez.

- Sektör kapasite kullanımı: TCMB EVDS bie_kko2 (NACE 2, aylık, 2007'den) -> data/evds_kko.csv (`src/evds.py`).
  Hisse asıl işine (config/alt_sektor.yaml) ya da BIST sektörüne göre bir NACE koduna eşlenir; imalat dışı
  sektörlerde satır yok.
- Yabancı hisse akışı: TCMB haftalık yurt dışı yerleşiklerin net hisse alımı (BIST geneli, milyon $) -> data/evds_ek.csv.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
KKO_DOSYA = KOK / "data" / "evds_kko.csv"
EK_DOSYA = KOK / "data" / "evds_ek.csv"

NACE_AD = {"10": "gıda ürünleri", "11": "içecek", "13": "tekstil", "17": "kağıt", "19": "rafine petrol",
           "20": "kimya", "21": "ilaç", "23": "metalik olmayan mineral (çimento, cam)", "24": "ana metal",
           "27": "elektrikli teçhizat", "28": "makine ve ekipman", "29": "motorlu kara taşıtı",
           "30": "diğer ulaşım araçları"}
# Asıl işe göre alt grup -> NACE (önce bu bakılır)
ALT_NACE = {"Otomotiv üreticileri": "29", "Otomotiv yan sanayi": "29", "Elektrik ekipmanı (trafo, şalt, pano, kablo)": "27",
            "Gemi inşa ve bakım": "30", "Güneş paneli üretimi": "27", "İlaç ve ilaç dağıtımı": "21",
            "Beyaz eşya ve elektronik": "27", "Petrokimya ve elyaf": "20", "Gübre": "20", "Demir çelik": "24",
            "Çimento": "23", "İçecek": "11", "Cam": "23"}
# BIST sektörü -> NACE (alt grubu olmayanlar)
SEKTOR_NACE = {"Gıda, içecek": "10", "Tekstil": "13", "Kağıt, basım": "17", "Kimya, petrol, plastik": "20",
               "Taş, toprak (çimento)": "23", "Metal ana": "24", "Metal eşya, makine": "28"}
KOD_NACE = {"TUPRS": "19"}   # BIST'te kimyada, işi rafineri
# Alt grubu imalat dışı olanlar BIST sektörüne düşmesin (ör. gıda perakendesi BIST'te ticarette zaten)
ALT_IMALAT_DISI = {"Havayolu", "Havalimanı ve yer hizmetleri", "Lojistik ve denizcilik", "Gıda perakendesi",
                   "Savunma", "Doğal gaz dağıtımı", "Telekom", "Elektrik üretimi", "Restoran zincirleri"}

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _sayi(v: float, basamak: int = 1) -> str:
    return f"{v:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _oku(yol: Path) -> pd.DataFrame | None:
    try:
        df = pd.read_csv(yol, index_col=0, parse_dates=True)
    except Exception:
        return None
    return df.apply(pd.to_numeric, errors="coerce").sort_index() if len(df) else None


def nace_kodu(kod: str, bist_sektor: str | None, alt_grup: str | None) -> str | None:
    kod = str(kod).upper()
    if kod in KOD_NACE:
        return KOD_NACE[kod]
    if alt_grup:
        if alt_grup in ALT_NACE:
            return ALT_NACE[alt_grup]
        if alt_grup in ALT_IMALAT_DISI:
            return None
    return SEKTOR_NACE.get(bist_sektor or "")


def kko_satiri(kod: str, bist_sektor: str | None, alt_grup: str | None, dosya: Path = KKO_DOSYA) -> str | None:
    nace = nace_kodu(kod, bist_sektor, alt_grup)
    if nace is None:
        return None
    df = _oku(dosya)
    sut = f"kko_{nace}"
    if df is None or sut not in df:
        return None
    s = df[sut].dropna()
    if s.empty:
        return None
    son_t, son = s.index[-1], round(float(s.iloc[-1]), 1)
    if son_t < df.dropna(how="all").index[-1] - pd.DateOffset(months=6):   # seri yayımdan kalkmış (ör. NACE 19, 2018)
        return None
    metin = f"Sektör kapasite kullanımı ({NACE_AD[nace]}, TCMB, {AYLAR[son_t.month - 1]} {son_t.year}): %{_sayi(son)}"
    once = s[s.index <= son_t - pd.DateOffset(months=12)]
    if len(once) and (son_t - once.index[-1]).days < 400:
        eski = round(float(once.iloc[-1]), 1)
        fark = son - eski
        metin += f", 12 ay önce %{_sayi(eski)} ({'+' if fark >= 0 else '-'}{_sayi(abs(fark))} puan)"
    uzun = s[s.index > son_t - pd.DateOffset(years=10)]
    if len(uzun) >= 60:
        metin += f"; 10 yıllık ortalama %{_sayi(uzun.mean())}"
    if "kko_top" in df and df["kko_top"].notna().any():
        metin += f"; imalat geneli %{_sayi(df['kko_top'].dropna().iloc[-1])}"
    return metin + "."


def yabanci_akis_satiri(dosya: Path = EK_DOSYA) -> str | None:
    df = _oku(dosya)
    if df is None or "yabanci_hisse_net" not in df:
        return None
    s = df["yabanci_hisse_net"].dropna()
    if len(s) < 4:
        return None

    def tutar(v: float) -> str:
        return f"{'net alım' if v >= 0 else 'net satım'} {_sayi(abs(v), 0)} milyon $"

    son = s.index[-1]
    metin = (f"Yabancı yatırımcı hisse akışı (BIST geneli, TCMB haftalık, {son.day} {AYLAR[son.month - 1]} "
             f"{son.year} haftasına kadar): son 4 hafta {tutar(s.iloc[-4:].sum())}")
    if len(s) >= 13:
        metin += f", son 13 hafta {tutar(s.iloc[-13:].sum())}"
    return metin + "."


def bilgi_satirlari(kod: str, bist_sektor: str | None, alt_grup: str | None) -> list[str]:
    return [m for m in (kko_satiri(kod, bist_sektor, alt_grup), yabanci_akis_satiri()) if m]
