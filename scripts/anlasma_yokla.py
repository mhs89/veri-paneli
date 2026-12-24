"""Yalnız test dalı: ihalelerin sonuç satırları ve PLTUR metni."""
import re, sys
sys.path.insert(0, ".")
from src import kap_anlasma as ka
ham = ka._liste_gunluk(31)
from concurrent.futures import ThreadPoolExecutor
a = [x for x in ka.adaylar(ham, set())]
print("KODLU", [x["kod"] for x in a if "," in x["kod"]])
def al(b):
    try: return b, ka.bildirim_metni(ka._getir(b["no"]))
    except Exception as e: return b, ""
al_ = [b for b in a if ka.tur(b["baslik"]) != "Yeni iş ilişkisi" or b["kod"] == "PLTUR"]
with ThreadPoolExecutor(2) as h: L = list(h.map(al, al_))
for b, m in L:
    if b["kod"] == "PLTUR":
        print("PLTUR", m[-2600:]); continue
    def s(ad):
        i = m.find(ad); return re.sub(r"\s+", " ", m[i+len(ad):i+len(ad)+190]) if i >= 0 else "?"
    i = m.find("oda_ExplanationTextBlock|")
    print("IH", b["kod"], b["no"], "| SONUC", s("Tender Result")[:150], "| PAY", s("Share of Company in Tender Value")[:70], "| GRUP", s("Tender as a Group")[:60], "| ACK", m[i+25:i+430])
K = re.compile("konsorsiyum|iş ortaklığı|ortak girişim|adi ortaklık|yatırım yap|fatura|artışla|artır|ulaşm|opsiyon|çerçeve|iptal|fesih|feshe|niyet|mutabakat|ön protokol|revize|ek sözleşme|zeyil", re.I)
