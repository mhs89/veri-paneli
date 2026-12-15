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
            "from/to nokta": base + "&from=01.01.2016&to=31.12.2016",
            "srcbar from/to": base + "&srcbar=Y&from=01.01.2016&to=31.12.2016",
            "fromDate nokta": base + "&fromDate=01.01.2016&toDate=31.12.2016",
            "yil": base + "&year=2016",
        }
        for ad, url in denemeler.items():
            try:
                r = c.get(url, timeout=30)
                sat.append(f"  GET {ad}: {r.status_code}, {tarih_ozeti(r.text)}")
            except Exception as e:
                sat.append(f"  GET {ad}: {type(e).__name__}")
        govde = {"fromDate": "2016-01-01", "toDate": "2016-12-31", "memberType": "IGS",
                 "mkkMemberOidList": [oid], "subjectList": [], "discIndex": [], "bdkMemberOidList": [],
                 "inactiveMkkMemberOidList": [], "year": "", "prd": "", "term": "", "ruleType": "",
                 "bdkReview": "", "disclosureClass": "", "index": "", "market": "", "isLate": "",
                 "mainSector": "", "sector": "", "subSector": "", "fromSrc": "N", "srcCategory": ""}
        for ad, url in {"memberDisclosureQuery": "https://www.kap.org.tr/tr/api/memberDisclosureQuery",
                        "disclosure/members/byCriteria": "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria",
                        "disclosure/list/main": "https://www.kap.org.tr/tr/api/disclosure/list/main"}.items():
            for g in (govde, {**govde, "fromDate": "01.01.2016", "toDate": "31.12.2016"}):
                try:
                    r = c.post(url, json=g, timeout=30, headers={"Content-Type": "application/json",
                                                                "Origin": "https://www.kap.org.tr",
                                                                "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"})
                    sat.append(f"  POST {ad} ({g['fromDate']}): {r.status_code}, {tarih_ozeti(r.text)}")
                except Exception as e:
                    sat.append(f"  POST {ad}: {type(e).__name__}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))


if __name__ == "__main__":
    main()
