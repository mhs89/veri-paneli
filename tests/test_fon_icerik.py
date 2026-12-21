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


def test_bilinmeyen_kod_ve_tahvil_alinmaz():
    _, h = fi.pdf_hisseleri(METIN, {"AKBNK"})
    assert [x["kod"] for x in h] == ["AKBNK"]
