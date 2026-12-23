"""Veri tanısı 4: 2016 ortasından önceki KAP rapor biçimi. (birleştirilmez)"""
import re
import httpx
from src import genis_veri as gv, kap_anlasma as ka, kap_bilanco as kb

l = gv.liste_oku()
for k, q in (("SISE", (2016, 1)), ("EREGL", (2015, 4)), ("GARAN", (2016, 1)), ("BIMAS", (2016, 1))):
    r = gv.raporlar_q(gv.yayin(l, k), q)
    print("==", k, q, r[:8])
    for g, no in r[:6]:
        t = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True).text
        d = t
        for a, b in kb._KACIS:
            d = d.replace(a, b)
        x = kb.ayristir(t)
        m = kb._sade(d)
        i = [m.find(s) for s in ("Dönem Karı", "Ödenmiş Sermaye", "TOPLAM ÖZKAYNAK", "Ana Ortaklığa Ait", "Sunum Para")]
        print(no, len(t), "tablo", {a: (len(b["satirlar"]), len(b["sutunlar"])) for a, b in x["tablolar"].items()}, x["nitelik"], x["carpan"], x["para"], x["bicim"], "yerler", i,
              "tr", d.count("<tr"), "taxonomy", d.count("taxonomy-field"), "pdf", len(re.findall(r"file/download|\.pdf", d)))
        if k in ("SISE", "EREGL"):
            j = max([z for z in i if z > 0] or [0])
            print("   ", m[max(0, j - 150):j + 350] if j else m[2000:2500])
