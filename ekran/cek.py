import sys, re, html
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import hazir_veri as hv, hisse_dosyasi as hd, hisse_ekrani as he, bilanco_analisti as ba, tms29, evren, sirket_raporu as sr
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True); g = []
sek = evren.sektor_haritasi()
tms29.yukle(); T = __import__("time").time()
with __import__("concurrent.futures", fromlist=["x"]).ThreadPoolExecutor(4) as h:
    R = dict(zip(sys.argv[1:], h.map(lambda q: (sr.olustur(q), hd.kap_oku(q)), sys.argv[1:])))
print("sure", round(__import__("time").time() - T), flush=True)
for kod in sys.argv[1:]:
    r, d = R[kod]
    a = ba.analiz(kod, d["k"], sek.get(kod), tms29.carpan)
    el = r.karar[1].removeprefix("Ön filtreden geçemedi: ").rstrip(".") if r.karar and r.karar[0] == "elendi" else None
    o = [m for m in r.oran_maddeleri if not (ba.listede_mi(kod) and m.baslik in ("F/K", "FD/FAVÖK"))]
    alma, almama = hd.adaylar(r.bilanco_maddeleri, o, a, None, None, el, sr.skor_uyarilari(r.skor) if r.skor else [])
    h = f"<h3>{kod}</h3>" + he.neden_html(alma, almama, hd.sinirlar(a)) + "<h4 class='b'>Bilanço</h4>" + he.bilanco_html({"analiz": a, "zaman": d["zaman"]})
    print("METIN", kod, re.sub(r"(\s*/\s*)+", " / ", html.unescape(re.sub(r"<[^>]+>", " / ", h))), flush=True)
    g.append((kod, h))
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema in ("light", "dark"):
        for kod, h in g:
            p = b.new_page(viewport={"width": 390, "height": 600}, device_scale_factor=2)
            r_ = "#fff;color:#31333f" if tema == "light" else "#0e1117;color:#fafafa"
            p.set_content(f"<body style='margin:14px;font-family:Source Sans 3,sans-serif;background:{r_}'><style>.b{{font-size:1.05rem;margin:22px 0 4px}}</style>{he.STIL}{h}")
            print(kod, tema, "genislik", p.evaluate("document.documentElement.scrollWidth"))
            p.screenshot(path=str(C / f"{kod}_{tema}.png"), full_page=True)
    b.close()
