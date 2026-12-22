"""Kilitli ön kayıtlar sessizce değişmesin: dosyanın SHA-256'sı burada ve DURUM.md'de yazılı."""
import hashlib
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KILITLI = {
    "config/ileri_kayit_2027.yaml": "f5de3b5a993d24f709bd1f6d82aefd9f27cf51ceaf2ceb6ace51ed223273d392",
    # Puansız eşit ağırlık kıyası (22.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_esit.yaml": "149df985b8d38404c84935fa1f8d0f7111ef6ba43c359f66939a32fd7a4d6baa",
    # Sıra, enflasyon ayı ve eksik sektörün tamamlanması (22.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_ek.yaml": "74441e32eb54bec60e0caebf05256ad17fb68f47725d4ddbc115ca43790b5dbc",
}


def test_kilitli_on_kayit_degismedi():
    for yol, beklenen in KILITLI.items():
        assert hashlib.sha256((KOK / yol).read_bytes()).hexdigest() == beklenen, (
            f"{yol} kilitli ön kayıttır, değiştirilemez; yeni tarihli dosya ekleyin")
