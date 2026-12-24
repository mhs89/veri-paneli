"""Kilitli ön kayıtlar sessizce değişmesin: dosyanın SHA-256'sı burada ve DURUM.md'de yazılı."""
import hashlib
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KILITLI = {
    "config/ileri_kayit_2027.yaml": "f5de3b5a993d24f709bd1f6d82aefd9f27cf51ceaf2ceb6ace51ed223273d392",
    # Puansız eşit ağırlık kıyası (22.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_esit.yaml": "149df985b8d38404c84935fa1f8d0f7111ef6ba43c359f66939a32fd7a4d6baa",
    # Sıra, enflasyon ayı ve eksik sektörün tamamlanması (22.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_ek.yaml": "95d14fd7ffc6105f9cad47a67ee894d2e9e1099e970a686488f6b8debbdd922d",
    # Kâğıt yarışı: KTV, BIST 30 fonu, sepet (23.12.2026, yarış başlamadan önce)
    "config/kagit_yarisi.yaml": "93925fb2b116829864276e26fd77f9e4a2b304b878a52290725647a714fd8703",
    # Test sepeti: testi geçen kurgunun kâğıt satırı (23.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_test_sepeti.yaml": "bd6aba0ae9deb679c9f722195c91f61f47fd362b810f16c2686f92b1dc1fe1bf",
    # Fiyatı inmeyen hisse: yeniden iste, ertele, adıyla yaz (23.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_fiyat.yaml": "8842f4dd71814e38410c195991bce361228d8ca81f94baa6dce8e0dec5ca9c4d",
    # Enflasyon verisi: yedek sırası, düzeltme şartı, yetmezse erteleme (24.12.2026, ilk kayıttan önce)
    "config/ileri_kayit_2027_tufe.yaml": "cad183ca9c2dc83562c33c868ad7a901ea40d69ad3caaabe72ea8b4c31019786",
}


def test_kilitli_on_kayit_degismedi():
    for yol, beklenen in KILITLI.items():
        assert hashlib.sha256((KOK / yol).read_bytes()).hexdigest() == beklenen, (
            f"{yol} kilitli ön kayıttır, değiştirilemez; yeni tarihli dosya ekleyin")
