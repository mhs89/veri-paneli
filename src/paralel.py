"""Büyük geçmiş testlerini GitHub Actions'ta paralel parçalara böler (12.12.2026).

Kullanım (test modülünün sonunda):

    from src import paralel
    if __name__ == "__main__":
        raise SystemExit(paralel.calistir(adaylar, tek_aday_hesapla, sonuclari_birlestir))

- `adaylar`: denenecek öğeler listesi (aday kural, dönem, varlık karışımı...). Sırası her parçada aynı olmalı.
- `tek_aday_hesapla(oge) -> dict`: tek öğenin sonucu (JSON'a yazılabilir olmalı).
- `sonuclari_birlestir(sonuclar: list[dict]) -> int`: tüm sonuçları alır, ~10 satırlık özeti yazar, çıkış kodu döner.

Komut satırı:
    python -m src.<modul>                          -> tek makinede hepsi (yerelde)
    python -m src.<modul> --parca 3 --parca-sayisi 10   -> yalnız 3. parça; parcalar/3.json yazar
    python -m src.<modul> --birlestir --parca-sayisi 10 -> parcalar/*.json okur, eksik parça varsa durur

İş akışı: `.github/workflows/paralel.yml` (workflow_call). Eksik ya da hatalı parça varsa birleştirme hata verir;
yarım sonuçla özet yazılmaz (hatalı veriyle çalışılmaz kuralı).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

KOK = Path(__file__).resolve().parent.parent
PARCA_KLASOR = KOK / "parcalar"


def bana_dusen(ogeler: list, parca: int, sayi: int) -> list[tuple[int, Any]]:
    """(sıra, öğe) çiftleri: parça i, i, i+sayi, i+2*sayi... sıradakileri alır (uzun ve kısa işler dengeli dağılır)."""
    if sayi < 1 or not 0 <= parca < sayi:
        raise ValueError(f"geçersiz parça {parca}/{sayi}")
    return [(i, ogeler[i]) for i in range(parca, len(ogeler), sayi)]


def parca_yaz(parca: int, sayi: int, sonuclar: list[tuple[int, Any]], toplam: int, klasor: Path = PARCA_KLASOR) -> Path:
    klasor.mkdir(parents=True, exist_ok=True)
    yol = klasor / f"{parca}.json"
    yol.write_text(json.dumps({"parca": parca, "sayi": sayi, "toplam": toplam,
                               "sonuclar": [{"sira": i, "sonuc": s} for i, s in sonuclar]},
                              ensure_ascii=False, default=str), encoding="utf-8")
    return yol


def parcalari_oku(sayi: int, klasor: Path = PARCA_KLASOR) -> list:
    """Tüm parçaları özgün sırayla birleştirir. Eksik parça, sayı uyuşmazlığı ya da eksik öğe varsa hata."""
    hepsi, toplam = {}, None
    for i in range(sayi):
        yol = klasor / f"{i}.json"
        if not yol.exists():
            raise RuntimeError(f"parça {i} eksik ({yol.name}); yarım sonuçla özet yazılmaz")
        veri = json.loads(yol.read_text(encoding="utf-8"))
        if veri.get("sayi") != sayi:
            raise RuntimeError(f"parça {i} başka bir bölmeden ({veri.get('sayi')} parça)")
        if toplam is not None and veri.get("toplam") != toplam:
            raise RuntimeError("parçalar farklı aday listeleriyle çalışmış")
        toplam = veri.get("toplam")
        for s in veri["sonuclar"]:
            hepsi[s["sira"]] = s["sonuc"]
    if toplam is None or len(hepsi) != toplam:
        raise RuntimeError(f"{len(hepsi)} / {toplam} öğenin sonucu var; yarım sonuçla özet yazılmaz")
    return [hepsi[i] for i in range(toplam)]


def calistir(ogeler: list, isle: Callable[[Any], Any], birlestir: Callable[[list], int],
             argv: list[str] | None = None, klasor: Path = PARCA_KLASOR) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parca", type=int)
    ap.add_argument("--parca-sayisi", type=int, default=1)
    ap.add_argument("--birlestir", action="store_true")
    a = ap.parse_args(argv)
    if a.birlestir:
        return birlestir(parcalari_oku(a.parca_sayisi, klasor))
    if a.parca is not None:
        sonuclar = [(i, isle(o)) for i, o in bana_dusen(ogeler, a.parca, a.parca_sayisi)]
        parca_yaz(a.parca, a.parca_sayisi, sonuclar, len(ogeler), klasor)
        print(f"Parça {a.parca + 1}/{a.parca_sayisi}: {len(sonuclar)} öğe tamam.")
        return 0
    return birlestir([isle(o) for o in ogeler])
