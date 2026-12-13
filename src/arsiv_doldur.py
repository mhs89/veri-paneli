"""Mali arşivi (data/mali_arsiv, gizli repo) paralel yeniden doldurur (13.12.2026).

Arşiv sürümü 4: sanayi şirketlerinde finansman satırları (fin_gelir, fin_gider, vo_diger) eklendi; eski arşivler
bir kez baştan istenir. Tek makinede saatler sürer; .github/workflows/arsiv_doldur.yml 10 parçaya böler.
Her parça kendi hisselerinin arşivini sonuç olarak döner, birleştirme dosyaları data/mali_arsiv'e yazar.
Özet: raporlar/arsiv_doldur_ozet.txt
"""
from __future__ import annotations

import json
import sys
from datetime import date

from src import paralel
from src import temel_test as tt

MALI_BAS = (2009, 1)   # model_testi ile aynı


def ceyrekler() -> list[tuple[int, int]]:
    son = tt.aciklanmis_son_ceyrek(date.today())
    q, (y, c) = [], MALI_BAS
    while (y, c) <= son:
        q.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    return q


def adaylar() -> list[str]:
    return sorted(p.stem for p in tt.ARSIV.glob("*.json")) if tt.ARSIV.exists() else []


def isle(kod: str) -> dict:
    try:
        return {"kod": kod, "veri": tt.mali_veri(kod, ceyrekler())}
    except Exception as e:
        print(f"[uyari] {kod}: {type(e).__name__}", file=sys.stderr)
        yol = tt.ARSIV / f"{kod}.json"
        return {"kod": kod, "veri": json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}, "hata": True}


def ozet(sonuclar: list[dict]) -> str:
    sanayi = [s for s in sonuclar if s["veri"].get("_grup", "XI_29") == "XI_29" and s["veri"].get("satis")]
    finli = [s for s in sanayi if s["veri"].get("fin_gider")]
    q_satis = sum(len(s["veri"]["satis"]) for s in sanayi)
    q_fin = sum(len(s["veri"].get("fin_gider", {})) for s in sanayi)
    eski = sum(1 for s in sanayi for k in s["veri"].get("fin_gider", {}) if k < "2015")
    hata = sum(1 for s in sonuclar if s.get("hata"))
    return "\n".join([
        f"Mali arşiv yeniden dolduruldu ({date.today():%d.%m.%Y}), sürüm {tt.ARSIV_SURUM}.",
        f"Hisse: {len(sonuclar)}; sanayi tablolu {len(sanayi)}; finansman gideri satırı gelen {len(finli)}.",
        f"Çeyrek kapsamı: satış {q_satis}, finansman gideri {q_fin} (%{100 * q_fin / q_satis:.0f})." if q_satis else
        "Çeyrek kapsamı: satış verisi yok.",
        f"2015 öncesi finansman gideri çeyreği: {eski}.",
        f"Hata veren hisse: {hata} (eski arşivleri korundu).",
    ]) + "\n"


def birlestir(sonuclar: list[dict]) -> int:
    tt.ARSIV.mkdir(parents=True, exist_ok=True)
    for s in sonuclar:
        if s["veri"]:
            (tt.ARSIV / f"{s['kod']}.json").write_text(json.dumps(s["veri"], ensure_ascii=False), encoding="utf-8")
    metin = ozet(sonuclar)
    yol = paralel.KOK / "raporlar" / "arsiv_doldur_ozet.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0 if sonuclar else 1


if __name__ == "__main__":
    raise SystemExit(paralel.calistir(adaylar(), isle, birlestir))
