"""TCMB EVDS'ten faiz serileri (13.12.2026).

Anahtar GitHub secret'ı EVDS_API_KEY'den (ortam değişkeni) okunur (13.12.2026 eklendi). Anahtar yoksa ya da EVDS yanıt vermezse
hiçbir şey çökmez: `faiz_serileri()` None döner, `politika_faizi()` borsapy'ye (bp.TCMB) düşer.

Seriler (haftalık, % yıllık):
- politika: TP.APIFON4  TCMB ağırlıklı ortalama fonlama maliyeti (günlük; politika faizinin fiilî karşılığı)
- mevduat:  TP.TRY.MT06 TL mevduat faizi, akım, toplam
- ticari:   TP.KTF17    TL ticari kredi faizi, akım
- kredi_mevduat_farki = ticari - mevduat (bankaların kabaca faiz marjı vekili)
Gösterge tahvil faizi EVDS'te tek seri olarak yok (yalnız tek tek tahviller); bu yüzden alınmaz.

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
    if tarih.isna().all():   # haftalık/aylık seride tarih 2024-1 gibi gelebilir
        tarih = pd.to_datetime(df["Tarih"], errors="coerce")
    sonuc = pd.DataFrame(index=tarih)
    for ad, kod in kodlar.items():
        sut = kod.replace(".", "_")
        sonuc[ad] = pd.to_numeric(df[sut], errors="coerce").values if sut in df else float("nan")
    sonuc = sonuc[sonuc.index.notna()].sort_index()
    return sonuc[~sonuc.index.duplicated(keep="last")]


def cek(kodlar: dict[str, str], bas: str = BASLANGIC, bit: str | None = None, indir=None) -> pd.DataFrame | None:
    """Serileri çeker. Anahtar yoksa ya da iki adres de başarısızsa None (nedeni stderr'e)."""
    k = anahtar()
    if k is None and indir is None:
        print("[bilgi] EVDS_API_KEY yok; EVDS adımı atlandı", file=sys.stderr)
        return None
    bit = bit or pd.Timestamp.today().strftime("%d-%m-%Y")
    yol = f"series={'-'.join(kodlar.values())}&startDate={bas}&endDate={bit}&type=json"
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


def main() -> int:
    df = cek(SERILER)
    if df is None:
        return 0
    h = haftalik(df)
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    h.to_csv(DOSYA, float_format="%.4f")
    son = h.dropna(how="all").iloc[-1]
    print(f"EVDS faiz: {len(h)} hafta, {h.index.min():%Y-%m} - {h.index.max():%Y-%m}; son: "
          + ", ".join(f"{k} %{v:.2f}" for k, v in son.items() if pd.notna(v)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
