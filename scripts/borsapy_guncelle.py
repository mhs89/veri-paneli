"""Yerel borsapy kopyasını PyPI'daki sürümlerle karşılaştırır. Hiçbir dosyayı değiştirmez.

Kullanım:
    python scripts/borsapy_guncelle.py            # son sürüm ve bağımlılıkları
    python scripts/borsapy_guncelle.py 0.11.0     # o sürümü geçici klasöre indirip farkı listeler
"""
from __future__ import annotations

import filecmp
import json
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

YEREL = Path(__file__).resolve().parent.parent / "vendor" / "borsapy"


def pypi_bilgi(surum: str | None = None) -> dict:
    url = f"https://pypi.org/pypi/borsapy/{surum + '/' if surum else ''}json"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def main(argv: list[str]) -> int:
    bilgi = pypi_bilgi(argv[1] if len(argv) > 1 else None)
    surum = bilgi["info"]["version"]
    print(f"PyPI sürümü: {surum} (yerel kopya: 0.6.0)")
    print("Bağımlılıklar:", ", ".join(bilgi["info"].get("requires_dist") or []))
    if len(argv) < 2:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--no-binary", ":all:",
                        "-d", tmp, f"borsapy=={surum}"], check=True)
        arsiv = next(Path(tmp).glob("borsapy-*.tar.gz"))
        with tarfile.open(arsiv) as t:
            t.extractall(tmp, filter="data")
        yeni = Path(tmp) / f"borsapy-{surum}" / "borsapy"
        fark = filecmp.dircmp(YEREL / "borsapy", yeni)
        def yaz(d, onek=""):
            for f in d.left_only: print(f"  sadece yerelde: {onek}{f}")
            for f in d.right_only: print(f"  yeni sürümde eklenmiş: {onek}{f}")
            for f in d.diff_files: print(f"  değişmiş: {onek}{f}")
            for ad, alt in d.subdirs.items(): yaz(alt, f"{onek}{ad}/")
        yaz(fark)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
