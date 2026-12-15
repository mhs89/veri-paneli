"""Geçici yoklama: KAP arama API'si (byCriteria) tüm şirketler için tarih aralığıyla ne döndürüyor? Veri yoklaması,
sonuç değil. Çıktı: raporlar/kap_gecmis_yokla.txt (kısa)."""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path("raporlar/kap_gecmis_yokla.txt")
URL = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
BAS = {"Content-Type": "application/json", "Accept": "application/json", "Origin": "https://www.kap.org.tr",
       "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"}


def main() -> None:
    from borsapy._providers.kap import get_kap_provider
    c = get_kap_provider()._client
    sat = []
    for a, b in (("2016-07-18", "2016-07-24"), ("2018-08-13", "2018-08-19"), ("2016-01-01", "2016-03-31")):
        try:
            r = c.post(URL, json={"fromDate": a, "toDate": b, "mkkMemberOidList": []}, timeout=60, headers=BAS)
            d = r.json()
            liste = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
            sat.append(f"{a}–{b}: {r.status_code}, tür {type(d).__name__}, kayıt {len(liste)}")
            if liste:
                ilk = liste[0]
                sat.append("  ilk kayıt: " + json.dumps(ilk, ensure_ascii=False)[:900])
                metin = json.dumps(liste, ensure_ascii=False).lower()
                sat.append(f"  'geri alım' geçen: {metin.count('geri alım')}, 'geri alim': {metin.count('geri alim')}")
                ga = [x for x in liste if "geri al" in json.dumps(x, ensure_ascii=False).lower()][:2]
                for x in ga:
                    sat.append("  geri alım örneği: " + json.dumps(x, ensure_ascii=False)[:600])
        except Exception as e:
            sat.append(f"{a}–{b}: {type(e).__name__}: {str(e)[:150]}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))


if __name__ == "__main__":
    main()
