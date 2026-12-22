import re, html
import httpx
from src import kap_anlasma as ka
ETIKET = ["Hasılat", "BRÜT KAR", "ESAS FAALİYET KARI", "FİNANSMAN GELİRİ (GİDERİ) ÖNCESİ", "Yatırım Faaliyetlerinden Gelirler", "Yatırım Faaliyetlerinden Giderler",
 "Finansman Gelirleri", "Finansman Giderleri", "Net Parasal Pozisyon", "SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ", "DÖNEM KARI (ZARARI)", "Ana Ortaklık Payları",
 "Ana Ortaklığa Ait Özkaynaklar", "Nakit ve Nakit Benzerleri", "Toplam Finansal Borçlar", "İŞLETME FAALİYETLERİNDEN NAKİT AKIŞLARI", "Esas Faaliyetlerden Diğer Gelirler", "Esas Faaliyetlerden Diğer Giderler",
 "XXV. DÖNEM NET", "DÖNEM NET KARI", "Grubun Karı", "ÖZKAYNAKLAR", "Dönem Net Karı", "NET FAİZ", "Özsermaye Toplamı", "Uzun Vadeli Borçlanmalar", "Kısa Vadeli Borçlanmalar", "Yatırım Amaçlı Gayrimenkul"]
SAYI = re.compile(r"^-?\(?[\d\.]+(,\d+)?\)?$")
def sayfa(url):
    m = httpx.get(url, headers=ka.BASLIK, timeout=30, follow_redirects=True).text
    for a, b in (('\\u003c', '<'), ('\\u003e', '>'), ('\\u0026', '&'), ('\\"', '"'), ('\\n', ' '), ('\\t', ' '), ('\\r', ' ')): m = m.replace(a, b)
    return m
def satirlar(url, azami=60):
    d = sayfa(url); out = []
    m = re.search(r"Sunum Para Birimi(.{0,600})", re.sub(r"<[^>]*>", "|", d)); 
    out.append(("PARA", re.findall(r"[\d\.]*\s?(?:TL|USD|EUR)", m.group(1))[:2] if m else None))
    t = [re.sub(r"\s+", " ", html.unescape(x)).strip() for x in re.sub(r"<[^>]*>", "\n", d).split("\n")]
    t = [x for x in t if x]
    say = {}
    for i, x in enumerate(t):
        if len(x) > 110 or not any(x.lower().startswith(e.lower()) for e in ETIKET) or say.get(x, 0) >= 3: continue
        s = []
        for y in t[i + 1:i + 40]:
            if SAYI.match(y): s.append(y)
            elif s and not re.match(r"^[\d,\-\. ]+$", y): break
        if len(s) >= 2:
            say[x] = say.get(x, 0) + 1; out.append((x[:60], s[:7]))
        elif x.startswith("Hasılat") and not say.get("_h"):
            say["_h"] = 1; out.append(("HAM", t[i:i + 40]))
    return out[:azami]
