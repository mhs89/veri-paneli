"""Hisse raporunda oran kıyası şirketin asıl işine göre alt grupla yapılır (12.12.2026, ASTOR örneği)."""
import pandas as pd

from src import sirket_raporu as sr

ALT = {"ASTOR": "Elektrik ekipmanı (trafo, şalt, pano, kablo)", "EUPWR": "Elektrik ekipmanı (trafo, şalt, pano, kablo)",
       "GEREL": "Elektrik ekipmanı (trafo, şalt, pano, kablo)", "THYAO": "Havayolu"}
BIST = pd.DataFrame({"symbol": ["ASTOR", "OTKAR", "TTRAK"], "name": ["Astor Enerji", "Otokar", "Türk Traktör"]})
ORAN = pd.DataFrame({"fk": [10.0, 12.0, 8.0, 9.0, 7.0]}, index=["ASTOR", "EUPWR", "GEREL", "OTKAR", "TTRAK"])


def test_alt_gruptaki_hisse_alt_grupla_kiyaslanir():
    uyeler, grup = sr.alt_sektor_emsalleri("ASTOR", BIST, ORAN, ALT)
    assert grup.startswith("Elektrik ekipmanı")
    assert list(uyeler["symbol"]) == ["ASTOR", "EUPWR", "GEREL"]
    assert uyeler.set_index("symbol").at["ASTOR", "name"] == "Astor Enerji"


def test_alt_grupta_olmayan_ya_da_az_emsalli_hisse_bist_sektorunde_kalir():
    assert sr.alt_sektor_emsalleri("OTKAR", BIST, ORAN, ALT)[1] is None
    uyeler, grup = sr.alt_sektor_emsalleri("THYAO", BIST, ORAN, ALT)  # emsalinin oranı yok
    assert grup is None and uyeler is BIST


def test_gercek_dosyada_astor_elektrik_ekipmaninda():
    from src import adil_aralik as aa

    alt = aa.alt_sektor_haritasi()
    assert alt["ASTOR"] == alt["EUPWR"]
    assert sr.kisa_alt_sektor(alt["ASTOR"]) == "Elektrik ekipmanı"
    assert alt["TABGD"] == alt["BIGCH"] == "Restoran zincirleri"   # BIST'te Turizm


def test_ozet_cumle_resmi_sektoru_de_gosterir():
    r = sr.Rapor(kod="ASTOR", sektor="Metal eşya, makine", alt_sektor="Elektrik ekipmanı (trafo, şalt, pano, kablo)")
    c = sr.ozet_cumle(r)
    assert "Elektrik ekipmanı" in c and "BIST sınıfı: Metal eşya, makine" in c


def test_eski_surum_rapor_nesnesi_hata_vermez():
    """Önbellekteki eski sınıf nesnesi (alt_sektor alanı yok) güncellenince sayfa çökmeden çizilir (KTLEV, 12.12.2026)."""
    from dataclasses import dataclass, field

    @dataclass
    class EskiRapor:
        kod: str
        ad: str | None = None
        sektor: str | None = None
        oran_maddeleri: list = field(default_factory=list)
        bilanco_maddeleri: list = field(default_factory=list)
        skor: dict = field(default_factory=dict)

    eski = EskiRapor(kod="KTLEV", sektor="Finansal kiralama/faktoring")
    assert not hasattr(eski, "alt_sektor")
    r = sr.rapor_guncelle(eski)
    assert isinstance(r, sr.Rapor) and r.alt_sektor is None and r.kod == "KTLEV"
    assert "Finansal kiralama/faktoring sektöründe" in sr.ozet_cumle(r)
    assert sr.ozet_cumle(eski).startswith("KTLEV")
    yeni = sr.Rapor(kod="ASTOR")
    assert sr.rapor_guncelle(yeni) is yeni
