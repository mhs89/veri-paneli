"""Tek seferlik kaynak yoklaması (14.12.2026): tahvil faizi, MKK yatırımcı sayısı, aracı kurum haber kaynakları.

Actions'ta koşar, ~15 satırlık özet yazar (raporlar/kaynak_yoklama_ozet.txt). Puanı etkilemez.
"""
from __future__ import annotations

import io
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (veri-paneli)"}
OZET = Path("raporlar/kaynak_yoklama_ozet.txt")
AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]


def al(url: str, veri: bytes | None = None, baslik: dict | None = None, sure: int = 25) -> tuple[int, bytes]:
    istek = urllib.request.Request(url, data=veri, headers={**UA, **(baslik or {})})
    try:
        with urllib.request.urlopen(istek, timeout=sure) as y:
            return y.status, y.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:
        return -1, str(type(e).__name__).encode()


def tahvil() -> list[str]:
    s = []
    try:
        import borsapy as bp
        df = bp.bonds()
        s.append(f"doviz.com (borsapy): {len(df)} satır " + "; ".join(f"{r.get('maturity')} {r.get('yield')}"
                                                                for r in df.to_dict('records')[:3]))
    except Exception as e:
        s.append(f"doviz.com (borsapy): HATA {type(e).__name__}: {str(e)[:80]}")
    kod, b = al("https://www.ziraatbank.com.tr/tr/_layouts/15/Ziraat/FaizOranlari/Ajax.aspx/GetZBBonoTahvilOran",
                json.dumps({"kiymetTipi": "DIBS"}).encode(),
                {"Content-Type": "application/json; charset=utf-8", "Origin": "https://www.ziraatbank.com.tr",
                 "Referer": "https://www.ziraatbank.com.tr/tr/bireysel/yatirim/hazine-bonosu-ve-devlet-tahvili"})
    metin = b.decode("utf-8", "ignore")
    s.append(f"Ziraat bono/tahvil: HTTP {kod}, {len(metin)} bayt, TRT ISIN {len(set(re.findall(r'TRT[0-9]{6}[A-Z0-9]{3}', metin)))}")
    for ad, url in (("doviz.com ham", "https://www.doviz.com/tahvil"), ("BloombergHT", "https://www.bloomberght.com/tahvil")):
        kod, b = al(url)
        m = re.findall(r"(?:2 Y[ıi]ll[ıi]k|TR2YT|Gösterge)[^0-9%]{0,200}?(\d{2}[.,]\d{1,2})", b.decode("utf-8", "ignore"))
        s.append(f"{ad}: HTTP {kod}, {len(b)} bayt, aday değerler {m[:3]}")
    import os
    k = os.environ.get("EVDS_API_KEY", "").strip()
    if not k:
        s.append("EVDS: anahtar yok")
        return s
    bulunan = []
    for taban in ("https://evds2.tcmb.gov.tr/service/evds/", "https://evds3.tcmb.gov.tr/igmevdsms-dis/"):
        kod, b = al(taban + "categories/type=json", baslik={"key": k})
        try:
            kategoriler = json.loads(b)
        except Exception:
            s.append(f"EVDS kategori {taban.split('/')[2]}: HTTP {kod}, JSON değil: {b[:60]!r}")
            continue
        for kat in kategoriler:
            kid = kat.get("CATEGORY_ID")
            kod2, b2 = al(taban + f"datagroups/mode=2&code={kid}&type=json", baslik={"key": k})
            if kod2 != 200 or not b2:
                continue
            try:
                gruplar = json.loads(b2)
            except Exception:
                continue
            for g in gruplar:
                ad = f"{g.get('DATAGROUP_NAME', '')} {g.get('DATAGROUP_NAME_ENG', '')}"
                if re.search(r"DİBS|Gösterge|Tahvil|Government Bond|Benchmark", ad, re.I):
                    bulunan.append(f"{g.get('DATAGROUP_CODE')}={g.get('DATAGROUP_NAME_ENG') or g.get('DATAGROUP_NAME')}"
                                   f" ({g.get('FREQUENCY_STR', '')})")
        break
    s.append(f"EVDS tahvil grupları ({len(bulunan)}): " + " | ".join(bulunan[:8]))
    return s


def mkk() -> list[str]:
    from pypdf import PdfReader
    s, bugun = [], date.today()
    for liste in ("https://www.mkk.com.tr/tr/veri-hizmetleri/sistem-istatistikleri",
                  "https://www.mkk.com.tr/en/data-services/system-statistics"):
        kod, b = al(liste)
        linkler = sorted(set(re.findall(r'href="([^"]+?\.pdf)"', b.decode("utf-8", "ignore"))), reverse=True)
        s.append(f"MKK liste {liste.split('/')[-1]}: HTTP {kod}, {len(linkler)} pdf; ilk: {[urllib.parse.unquote(x)[-60:] for x in linkler[:3]]}")
        for l in linkler[:1]:
            url = l if l.startswith("http") else "https://www.mkk.com.tr" + l
            kod, pb = al(url)
            if kod == 200 and pb[:4] == b"%PDF":
                metin = " ".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(pb)).pages)
                m = re.search(r"(?:Pay Senetleri Bakiyeli Yat[ıi]r[ıi]mc[ıi] Say[ıi]s[ıi]|Equities[^0-9]{0,40}Balance[^0-9]{0,40})([\s0-9.,]+)", metin)
                s.append(f"  PDF okundu; satır: {m.group(0)[:200] if m else metin[:200]!r}")
    for geri in range(1, 5):
        ay = (bugun.month - geri - 1) % 12 + 1
        yil = bugun.year if bugun.month - geri >= 1 else bugun.year - 1
        klasor = f"{yil + (ay == 12):d}-{ay % 12 + 1:02d}"
        for ek in ("", "_TR"):
            ad = urllib.parse.quote(f"MKK_SİSTEM_ISTATISTIKLERI_{AYLAR[ay - 1]}_{yil}{ek}.pdf")
            kod, b = al(f"https://www.mkk.com.tr/sites/default/files/{klasor}/{ad}")
            if kod == 200 and b[:4] == b"%PDF":
                metin = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(b)).pages)
                m = re.search(r"Pay Senetleri Bakiyeli Yat[ıi]r[ıi]mc[ıi] Say[ıi]s[ıi]([\s0-9.]+)", metin)
                s.append(f"MKK {AYLAR[ay - 1]} {yil}{ek}: bulundu; pay bakiyeli: {m.group(1).split()[:13] if m else 'okunamadı'}")
                return s
        s.append(f"MKK {AYLAR[ay - 1]} {yil}: yok ({kod})")
    return s


def rss_say(url: str) -> str:
    kod, b = al(url)
    if kod != 200 or not b:
        return f"HTTP {kod}"
    try:
        ogeler = ET.fromstring(b).iter("item")
        basliklar = [o.findtext("title") or "" for o in ogeler]
        return f"HTTP 200, {len(basliklar)} başlık; örnek: {basliklar[0][:70] if basliklar else '-'}"
    except Exception as e:
        return f"HTTP 200 ama XML değil ({type(e).__name__})"


def haber() -> list[str]:
    s = []
    q = urllib.parse.quote('(BofA OR "aracı kurum" OR "en çok alan" OR "yabancı kurum" OR AKD) hisse aldı')
    s.append("Google News aracı kurum sorgusu: " + rss_say(f"https://news.google.com/rss/search?q={q}&hl=tr&gl=TR&ceid=TR:tr"))
    for ad, url in {"Borsagündem": "https://www.borsagundem.com.tr/rss", "Borsagündem2": "https://www.borsagundem.com.tr/rss.xml",
                    "Rotaborsa": "https://www.rotaborsa.com/feed", "Rotaborsa2": "https://www.rotaborsa.com/rss",
                    "Paraanaliz": "https://www.paraanaliz.com/feed/", "Hisse.net": "https://www.hisse.net/rss",
                    "Ekonomim": "https://www.ekonomim.com/rss", "Foreks": "https://www.foreks.com/rss/"}.items():
        r = rss_say(url)
        host = url.split("/")[2]
        kod, rb = al(f"https://{host}/robots.txt")
        engel = "?" if kod != 200 else ("rss/feed engelli" if re.search(r"Disallow:\s*/(rss|feed)", rb.decode('utf-8', 'ignore'), re.I) else "serbest")
        s.append(f"{ad}: {r} | robots: {engel}")
    return s


def dogrula() -> list[str]:
    from src import bist_baglam as bb, hareket_analizi as ha, sektor_gelismeleri as sg, tahvil as th
    s = [f"tahvil.oku: {th.oku()}"]
    kod, b = al(bb.MKK_LISTE)
    linkler = [l for l in re.findall(r'href="([^"]+?\.pdf)"', b.decode("utf-8", "ignore")) if "SYSTEM_STATISTICS" in l.upper()]
    s.append(f"MKK linkler: {linkler[:4]}")
    if linkler:
        from pypdf import PdfReader
        url = linkler[0] if linkler[0].startswith("http") else "https://www.mkk.com.tr" + linkler[0]
        k2, pb = al(url)
        metin = " ".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(pb)).pages) if pb[:4] == b"%PDF" else ""
        i = metin.find("6.505.013")
        if i < 0:
            i = metin.find("Equities")
        s.append(f"SAYILAR: {re.findall(r'[0-9][0-9.,]*', metin)[:80]}")
        s.append(f"PDF {k2} {len(pb)}; başlık: {metin[:300]!r}; Equities çevresi: {metin[max(0, i - 150):i + 250]!r}")
    seri = bb.yatirimci_oku()
    s.append(f"MKK: {len(seri)} ay; {bb.yatirimci_satiri(seri)}")
    for kod, ad in (("THYAO", "Türk Hava Yolları"), ("KTLEV", "Katılımevim"), ("ASELS", "Aselsan")):
        h = sg.hisse(kod, ad, gun=30, en_fazla=40)
        kaynak = sorted({k.get("kaynak", "") for k in h})[:6]
        etiket = [k["baslik"][:60] for k in h if ha.olay_siniflandir(k).get("kisa_vade")]
        s.append(f"{kod}: {len(h)} haber, kaynaklar {kaynak}; aracı kurum etiketli {len(etiket)}: {etiket[:2]}")
    return s


def main() -> None:
    satirlar = [f"Kaynak yoklaması {date.today()}"]
    for ad, f in (("DOĞRULA", dogrula),):
        try:
            satirlar += [f"[{ad}] {x}" for x in f()]
        except Exception as e:
            satirlar.append(f"[{ad}] HATA {type(e).__name__}: {str(e)[:100]}")
    OZET.parent.mkdir(exist_ok=True)
    OZET.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print("\n".join(satirlar))


if __name__ == "__main__":
    main()
