"""src/fon_icerik.py: KAP portföy dağılım raporu PDF metninden hisse listesi (ağsız)."""
from src import fon_icerik as fi

METIN = """Haziran-2026
ICF- ICBC PORT. HİSSE YOĞUN FON
III-FON PORTFÖY DEĞERİ TABLOSU
HİSSE SENETLERİ
Hisse Türk
AEFES ANADOLU
EFES
BİRACILIK
VE MALT
SANAYİİ
A.Ş.
10.150,00 16,540000 18/02/26 21,040000 213.556,00 1,17 1,05TL 80_100_5 1,06TRAAEFES91A9
AKBNK AKBANK
T.A.Ş.
11.000,00 72,773797 07/05/26 77,000000 847.000,00 4,65 4,18TL 80_100_5 4,19TRAAKBNK91N6
COCA-
COLA İÇECEK
A.Ş.
Haziran-2026
CCOLA COCA-
COLA
İÇECEK
A.Ş.
4.048,00 57,675521 08/01/26 83,050000 336.186,40 1,85 1,66TL 80_100_5 1,67TRECOLA00011
DEVLET TAHVİLİ
TRT150927T11 X
1.000,00 99,0 01/01/26 100,0 1.000,00 0,01 0,01TL 80_100_5 0,50TRT150927T11
"""


def test_pdf_hisseleri():
    ay, h = fi.pdf_hisseleri(METIN, {"AEFES", "AKBNK", "CCOLA"})
    assert ay == "2026-06"
    assert [x["kod"] for x in h] == ["AKBNK", "CCOLA", "AEFES"]
    assert h[0]["oran"] == 0.0419


YEF = """Kasım-2026
:A) HİSSE SENETLERİ
Anadolu Efes 600,000.54 8,982,008.08 0.57TRAAEFES91A9AEFES
04/12/2026 14:04:01 Sayfa 1 / 6
Akbank 1,700,000.94 101,065,056.06 6.44TRAAKBNK91N6AKBNK
Astor Enerji 225,000.00 34,875,000.00 2.22TREASTR00013ASTOR
"""
TIE = """ASTOR ASTOR
ENERJİ
A.Ş.
247.575,00 191,681366 30/11/26 155,000000 38.374.125,00 2,48 2,38TL 80100511 2,39
TREASTR00013
AKBNK AKBANK
T.A.Ş.
1.559.998,05 66,466164 27/11/26 59,450000 92.741.884,31 6,00 5,76TL 80100511 5,78TRAAKBNK91N6
"""


def test_farkli_bicimler():
    kodlar = {"AEFES", "AKBNK", "ASTOR"}
    ay, h = fi.pdf_hisseleri(YEF, kodlar)
    assert ay == "2026-11" and {x["kod"]: x["oran"] for x in h} == {"AKBNK": 0.0644, "ASTOR": 0.0222, "AEFES": 0.0057}
    _, h = fi.pdf_hisseleri(TIE, kodlar)
    assert {x["kod"]: x["oran"] for x in h} == {"AKBNK": 0.0578, "ASTOR": 0.0239}


def test_gecerlilik():
    assert not fi.gecerli_mi([{"kod": "A", "oran": 0.07}])
    assert fi.gecerli_mi([{"kod": "A", "oran": 0.5}, {"kod": "B", "oran": 0.45}])


def test_bilinmeyen_kod_ve_tahvil_alinmaz():
    _, h = fi.pdf_hisseleri(METIN, {"AKBNK"})
    assert [x["kod"] for x in h] == ["AKBNK"]


def test_yonetim_ucreti_aylik_kesintiden():
    # KTV Kasım 2026 raporu: ayda %0,1184 -> yılda yaklaşık %1,44 (TEFAS'taki ücret %1,50)
    m = "Satımlarda Ödenen Komisyonlar\n2.227.550,70 0,0056 %\nFon Yönetim Ücreti 46.922.276,51 0,1184 %\nKayda Alma Ücreti 635.485,08 0,0016 %"
    assert fi.yonetim_ucreti(m, 2026, 11) == 1.44
    z = "c) Takasa Borçlar 0,00 0,000000\nd) Yönetim Ücreti      18.402.048,35        0,042836\n"
    assert fi.yonetim_ucreti(z, 2026, 11) == 0.52          # ZPX30
    assert fi.yonetim_ucreti("boş", 2026, 11) is None and fi.yonetim_ucreti(m, None, 11) is None


def test_kod_e_bicimi_satir_sonu_toplam_yuzde():
    m = """III-FON PORTFÖY DEĞERİ TABLOSU
AGESA.E AGESA HAYAT VE EMEKLİLİK A.Ş. TRECUHE00019 0,00% 0 42.960,00 231,24 22.05.2026 0,00% 0 0 200,3 8.604.888,00 0,29% 0,28%
AGESA.E AGESA HAYAT VE EMEKLİLİK A.Ş. TRECUHE00019 0,00% 0 24.145,00 231,38 25.05.2026 0,00% 0 0 200,3 4.836.243,50 0,16% 0,16%
AKBNK.E AKBANK TRAAKBNK91N6 0,00% 0 1,00 1,00 25.05.2026 0,00% 0 0 1 1,00 9,00% 8,50%"""
    assert fi.pdf_hisseleri(m, {"AGESA", "AKBNK"})[1] == [{"kod": "AKBNK", "oran": 0.085}, {"kod": "AGESA", "oran": 0.0044}]
