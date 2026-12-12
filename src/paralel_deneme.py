"""Paralel test altyapısının (src/paralel.py, .github/workflows/paralel.yml) kendini sınaması: küçük, anlamsız hesap."""
from __future__ import annotations

from pathlib import Path

from src import paralel

ADAYLAR = list(range(30))


def isle(x: int) -> dict:
    return {"x": x, "kare": x * x}


def birlestir(sonuclar: list[dict]) -> int:
    dogru = all(s["kare"] == s["x"] ** 2 for s in sonuclar) and [s["x"] for s in sonuclar] == ADAYLAR
    yol = Path(paralel.KOK) / "raporlar" / "paralel_deneme_ozet.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(f"Paralel deneme: {len(sonuclar)} öğe birleşti, sıra ve sonuçlar {'doğru' if dogru else 'YANLIŞ'}.\n",
                   encoding="utf-8")
    print(yol.read_text(encoding="utf-8"))
    return 0 if dogru else 1


if __name__ == "__main__":
    raise SystemExit(paralel.calistir(ADAYLAR, isle, birlestir))
