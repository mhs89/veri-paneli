"""Eksik başlığın skora etkisi: "nötr 3" (canlı) ile "paydadan çıkar" kıyası (TTKOM analizi, 12.12.2026).

Bir kez evren taraması yapılır; her hissenin başlık puanlarından (p_*) iki yöntemle toplam skor yeniden hesaplanır.
Canlı kural değişmez (config/kurallar.yaml skor.eksik_grup: notr). Kısa özet raporlar/payda_etkisi_ozet.txt'ye yazılır.
Çalıştırma: GitHub Actions (.github/workflows/payda_etkisi.yml).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from src import temel_skor

KOK = Path(__file__).resolve().parent.parent
OZET = KOK / "raporlar" / "payda_etkisi_ozet.txt"


def yeniden_hesapla(df: pd.DataFrame, kurallar: dict) -> pd.DataFrame:
    """Her satır için iki yöntemle skor. Canlı skor yeniden üretilemiyorsa (veri güvenilirliği tavanı) aynı tavan
    iki yönteme de uygulanır."""
    agirlik = kurallar["agirliklar"]
    ayar = kurallar.get("skor", {})
    mk, tavan = ayar.get("min_veri_kapsami", 0.6), ayar.get("tavan", 3.0)
    satirlar = []
    for _, r in df.iterrows():
        if not r.get("on_filtre", True):
            continue
        p = {g: (None if pd.isna(r.get(f"p_{g}")) else float(r.get(f"p_{g}"))) for g in agirlik}
        notr, kapsam = temel_skor.toplam_skor(p, agirlik, mk, tavan, "notr")
        cikar, _ = temel_skor.toplam_skor(p, agirlik, mk, tavan, "paydadan_cikar")
        canli = r.get("skor")
        canli = None if canli is None or pd.isna(canli) else float(canli)
        if canli is not None and notr is not None and notr > canli + 0.01 and canli <= tavan + 1e-9:
            notr, cikar = min(notr, tavan), (min(cikar, tavan) if cikar is not None else None)
        satirlar.append({"kod": r["kod"], "canli": canli, "notr": notr, "cikar": cikar, "kapsam": kapsam,
                         "eksik": sum(v is None for v in p.values())})
    return pd.DataFrame(satirlar)


def ozet(t: pd.DataFrame, esik: float) -> list[str]:
    t = t.dropna(subset=["notr", "cikar"])
    tutarli = (t["canli"].sub(t["notr"]).abs() <= 0.02).mean() if len(t) else float("nan")
    fark = t["cikar"] - t["notr"]
    degisen = t[fark.abs() >= 0.05]
    giren = t[(t["notr"] < esik) & (t["cikar"] >= esik)]["kod"].tolist()
    cikan = t[(t["notr"] >= esik) & (t["cikar"] < esik)]["kod"].tolist()
    return [
        "Eksik başlık: nötr 3 (canlı) ile paydadan çıkarma kıyası",
        f"Puanlanan hisse: {len(t)}; canlı skorun yeniden üretilme oranı: %{tutarli * 100:.0f}",
        f"En az bir başlığı eksik olan: {int((t['eksik'] > 0).sum())}",
        f"Skoru 0,05'ten fazla değişen: {len(degisen)} (ortalama {fark.mean():+.2f}, en çok {fark.max():+.2f} / "
        f"{fark.min():+.2f})",
        f"{esik:g} eşiğinin üstüne çıkan ({len(giren)}): {', '.join(giren) or '–'}",
        f"{esik:g} eşiğinin altına inen ({len(cikan)}): {', '.join(cikan) or '–'}",
        "Düşen bıçak süzgeci ayrıca uygulanır; listedeki değişim bu sayıları aşamaz.",
        "Canlı kural değişmedi (skor.eksik_grup: notr). Yatırım tavsiyesi değildir.",
    ]


def main(argv: list[str] | None = None) -> int:
    from src import tarama, tms29
    import yaml

    tms29.yukle()
    kurallar = temel_skor.kurallari_oku()
    esik = yaml.safe_load((KOK / "config" / "arayuz.yaml").read_text(encoding="utf-8")).get(
        "kriter_karari", {}).get("uygun_skor", 3.5)
    df, _ = tarama.evren_taramasi(kurallar)
    satirlar = ozet(yeniden_hesapla(df, kurallar), esik)
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print("\n".join(satirlar))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
