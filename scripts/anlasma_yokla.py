import sys
sys.path.insert(0, ".")
from src import kap_anlasma as ka
for no in ("1706558", "1703038"):
    m = ka.bildirim_metni(ka._getir(no)); print("TCKRC", no, ka.aciklama(m), "|| FORM", m[:1500])
