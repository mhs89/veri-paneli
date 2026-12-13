"""Tek seferlik: bir kural değişikliğinin canlı puana etkisi.

Şu an ölçülen (13.12.2026): finans sınıflandırması BIST sektör grubuna göre (GYO ve TAVHL artık finans sayılmaz,
bilanço puanı alır). Önceki kullanım: GYO'da F/K bilgi, Metal eşya-makine bölünmesi (#57). Evren taraması eski ve yeni kuralla iki kez yapılır; kaç hissenin skoru değişti,
izleme eşiğini (3,5) kim geçti/kaybetti yazılır. Özet: raporlar/puan_farki_ozet.txt. Çalıştırma: GitHub Actions.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from src import temel_skor

KOK = Path(__file__).resolve().parent.parent
OZET = KOK / "raporlar" / "puan_farki_ozet.txt"


def tara(yeni: bool) -> pd.DataFrame:
    from src import tarama

    temel_skor.FINANS_GRUP_ESAS = yeni
    df, _ = tarama.evren_taramasi(temel_skor.kurallari_oku())
    df = df.drop_duplicates("kod").set_index("kod") if "kod" in df else df[~df.index.duplicated()]
    return df


def ozet(eski: pd.DataFrame, yeni: pd.DataFrame, esik: float) -> list[str]:
    ortak = eski.index.intersection(yeni.index)
    e, y = pd.to_numeric(eski.loc[ortak, "skor"], errors="coerce"), pd.to_numeric(yeni.loc[ortak, "skor"], errors="coerce")
    fark = (y - e).dropna()
    degisen = fark[fark.abs() >= 0.05].sort_values()
    bicak = next((c for c in yeni.columns if "bicak" in str(c).lower()), None)

    def liste(kodlar):
        return ", ".join(f"{k}{' (düşen bıçak)' if bicak and bool(yeni.at[k, bicak]) else ''}" for k in kodlar) or "–"

    giren = [k for k in ortak if e.get(k, 0) < esik <= y.get(k, 0)]
    cikan = [k for k in ortak if y.get(k, 0) < esik <= e.get(k, 0)]
    secim = list(degisen.items()) if len(degisen) <= 10 else list(degisen.items())[:5] + list(degisen.items())[-5:]
    en = ", ".join(f"{k} {v:+.2f}" for k, v in secim) or "–"
    return [
        "Finans sınıflandırması düzeltmesi: canlı puana etkisi (BIST sektör grubu esas; GYO, TAVHL bilanço puanı alır)",
        f"Puanlanan hisse: {len(ortak)}; skoru 0,05'ten fazla değişen: {len(degisen)}",
        f"En çok değişen: {en}",
        f"{esik:g} eşiğinin üstüne çıkan ({len(giren)}): {liste(giren)}",
        f"{esik:g} eşiğinin altına inen ({len(cikan)}): {liste(cikan)}",
        "İzleme listesi = eşik üstü eksi düşen bıçak. Canlıya geçiş Mustafa'nın onayıyla. Yatırım tavsiyesi değildir.",
    ]


def main() -> int:
    from src import tms29
    import yaml

    tms29.yukle()
    esik = yaml.safe_load((KOK / "config" / "arayuz.yaml").read_text(encoding="utf-8")).get(
        "kriter_karari", {}).get("uygun_skor", 3.5)
    eski = tara(False)
    yeni = tara(True)
    satirlar = ozet(eski, yeni, esik)
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print("\n".join(satirlar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
