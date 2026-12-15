"""Kilitli ön kayıtlar sessizce değişmesin: dosyanın SHA-256'sı burada ve DURUM.md'de yazılı."""
import hashlib
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KILITLI = {
    "config/ileri_kayit_2027.yaml": "f5de3b5a993d24f709bd1f6d82aefd9f27cf51ceaf2ceb6ace51ed223273d392",
}


def test_kilitli_on_kayit_degismedi():
    for yol, beklenen in KILITLI.items():
        assert hashlib.sha256((KOK / yol).read_bytes()).hexdigest() == beklenen, (
            f"{yol} kilitli ön kayıttır, değiştirilemez; yeni tarihli dosya ekleyin")
