"""Test dalı: son finansal raporun PDF dipnotlarından döviz pozisyonu ve yatırım sayfaları."""
import gzip, io, json, re, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import httpx
from src import kap_bilanco as kb, kap_denetimi as kd, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
rapor = kd.depo_oku()["rapor"]
isler = [(k, r["no"]) for k, r in sorted(rapor.items()) if r.get("no") and r.get("son") and r["son"]["bicim"] == "genel"][i::n]
EK = re.compile(r'href="(https://www\.kap\.org\.tr/tr/api/file/download/[0-9a-f]+)">([^<]*)<')
def k_(m): return m.replace("İ", "i").replace("I", "ı").lower()
DOVIZ = ("finansal yükümlülük", "döviz pozisyon"), ("yabancı para pozisyon", "finansal yükümlülük"), ("parasal olan diğer yükümlülük",)
YAT = "yapılmakta olan yatırım"
TARIH = re.compile(r"[^.]{0,250}(?:devreye al|devreye gir|tamamlan|üretime (?:geç|başla)|faaliyete (?:geç|başla))[^.]{0,250}")
def bir(x):
    kod, no = x
    from pypdf import PdfReader
    try:
        t0 = time.time()
        def al(u, b=60):
            y = httpx.get(u, headers=ka.BASLIK, timeout=b, follow_redirects=True); y.raise_for_status(); return y
        s = kd.dene(lambda: al(kb.URL.format(no=no)).text)
        s = s.replace("\\/", "/").replace('\\"', '"').replace("\\u003e", ">").replace("\\u003c", "<")
        ekler = list(dict.fromkeys(EK.findall(s)))
        tr = [e for e in ekler if not re.search(r"\b(ing|eng|english|ingilizce|en)\b", e[1].lower().replace("i̇", "i"))]
        out = {"no": no, "ekler": [a for _, a in ekler], "doviz": [], "yatirim": [], "cumle": []}
        for u, ad in tr[:2]:
            y = kd.dene(lambda: al(u, 90))
            bas = y.content.find(b"%PDF", 0, 4096)
            if bas < 0:
                out.setdefault("degil", []).append([ad, y.content[:4].hex()]); continue
            r = PdfReader(io.BytesIO(y.content[bas:])); out["sayfa"] = len(r.pages); toplam = 0
            for j, p in enumerate(r.pages):
                if time.time() - t0 > 100: out["sure"] = j; break
                m = p.extract_text() or ""; toplam += len(m); d = re.sub(r"\s+", " ", k_(m))
                if any(all(a in d for a in g) for g in DOVIZ): out["doviz"].append([j, m[:9000]])
                if YAT in d and len(out["yatirim"]) < 5: out["yatirim"].append([j, m[:6000]])
                if re.search("yatırım|tesis|fabrika|santral", d):
                    out["cumle"] += [c.group(0) for c in TARIH.finditer(d) if re.search(r"20(2[6-9]|3\d)", c.group(0))][:3]
            out["karakter"] = toplam
            if toplam > 20000: break
        out["sn"] = round(time.time() - t0, 1)
        return kod, out
    except Exception as e:
        return kod, {"no": no, "hata": f"{type(e).__name__}: {e}"[:200]}
if __name__ == "__main__":
    t0 = time.time()
    with ProcessPoolExecutor(3) as h:
        out = dict(h.map(bir, isler))
    Path("cikti").mkdir(exist_ok=True)
    Path(f"cikti/pdf_{i}.json.gz").write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode()))
    print("hisse", len(out), "hata", sum("hata" in v for v in out.values()), "doviz", sum(bool(v.get("doviz")) for v in out.values()), "sn", round(time.time() - t0))
