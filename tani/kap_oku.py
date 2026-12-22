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
    say = {}
    for p in d.split("<tr")[1:]:
        p = p[:20000].split("</tr>")[0]
        p = re.sub(r'<div class="gwt-Label taxonomy-label-field.*?</div>', "|", p, flags=re.S) if False else p
        t = [re.sub(r"\s+", " ", html.unescape(x)).strip() for x in re.sub(r"<[^>]*>", "\n", p).split("\n")]
        t = [x for x in t if x]
        if not t: continue
        for e in ETIKET:
            i = next((k for k, x in enumerate(t[:6]) if x.lower().startswith(e.lower())), None)
            if i is None: continue
            s = [x for x in t[i:] if SAYI.match(x)]
            if len(s) >= 2 and say.get(t[i], 0) < 3:
                say[t[i]] = say.get(t[i], 0) + 1
                out.append((t[i][:60], s[:6]))
            break
    return out[:azami]
