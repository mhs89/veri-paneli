"""Geçici yoklama: KAP bildirim geçmişi ne kadar geriye ve tarih aralığıyla alınabiliyor? (geri alım testi verisi)

Sonuç değil, veri yoklaması. Çıktı: raporlar/kap_gecmis_yokla.txt (kısa)."""
from __future__ import annotations

import json
import re
from pathlib import Path

OUT = Path("raporlar/kap_gecmis_yokla.txt")
PAT = re.compile(r'publishDate\\":\\"([^\\"]+)\\"')


def tarih_ozeti(metin: str) -> str:
    t = PAT.findall(metin)
    if not t:
        t = re.findall(r'"publishDate"\s*:\s*"([^"]+)"', metin)
    if not t:
        return f"tarih yok, uzunluk {len(metin)}, baş: {metin[:120]!r}"
    yil = sorted({x[6:10] if x[2] == "." else x[:4] for x in t})
    return f"{len(t)} bildirim, yıllar {yil[0]}–{yil[-1]} ({len(yil)} yıl), ilk {t[0]}, son {t[-1]}"


def main() -> None:
    import httpx
    from borsapy._providers.kap import get_kap_provider
    kp = get_kap_provider()
    c = kp._client
    sat = []
    for kod in ("THYAO", "ASELS"):
        oid = kp.get_member_oid(kod)
        sat.append(f"{kod} oid {'var' if oid else 'yok'}")
        base = f"{kp.DISCLOSURE_URL}?member={oid}"
        denemeler = {
            "varsayılan": base,
            "fromDate/toDate ISO": base + "&fromDate=2016-01-01&toDate=2016-12-31",
                                    "fromDate nokta": base + "&fromDate=01.01.2016&toDate=31.12.2016",
        }
        for ad, url in denemeler.items():
            try:
                r = c.get(url, timeout=30)
                sat.append(f"  GET {ad}: {r.status_code}, {tarih_ozeti(r.text)}")
            except Exception as e:
                sat.append(f"  GET {ad}: {type(e).__name__}")
        url = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
        temel = {"mkkMemberOidList": [oid], "inactiveMkkMemberOidList": [], "disclosureClass": "",
                 "subjectList": [], "isLate": "", "mainSector": "", "sector": "", "subSector": "",
                 "marketOidList": [], "index": "", "bdkReview": "", "bdkMemberOidList": [], "year": "",
                 "term": "", "ruleType": "", "period": "", "fromSrc": False, "srcCategory": "", "discIndex": []}
        govdeler = {
            "yakın ISO": {**temel, "fromDate": "2026-12-01", "toDate": "2026-12-14", "memberType": "IGS"},
            "2016 ISO": {**temel, "fromDate": "2016-01-01", "toDate": "2016-03-31", "memberType": "IGS"},
            "2016 nokta": {**temel, "fromDate": "01.01.2016", "toDate": "31.03.2016", "memberType": "IGS"},
            "2016 memberType yok": {**temel, "fromDate": "2016-01-01", "toDate": "2016-03-31"},
            "yalın": {"fromDate": "2016-01-01", "toDate": "2016-03-31", "mkkMemberOidList": [oid]},
        }
        for ad, g in govdeler.items():
            try:
                r = c.post(url, json=g, timeout=40, headers={"Content-Type": "application/json", "Accept": "application/json",
                                                             "Origin": "https://www.kap.org.tr",
                                                             "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"})
                sat.append(f"  POST byCriteria {ad}: {r.status_code}, {tarih_ozeti(r.text)}")
            except Exception as e:
                sat.append(f"  POST byCriteria {ad}: {type(e).__name__}")
        try:
            r = c.get(f"https://www.kap.org.tr/tr/bildirim-sorgu?member={oid}", timeout=30)
            yollar = sorted(set(re.findall(r'/tr/api/[A-Za-z0-9_/\-]+', r.text)))[:15]
            sat.append(f"  sorgu sayfası {r.status_code}; api yolları: {yollar}")
        except Exception as e:
            sat.append(f"  sorgu sayfası: {type(e).__name__}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))


if __name__ == "__main__":
    main()
