import re, time
from pathlib import Path
from playwright.sync_api import sync_playwright
Path("ekran").mkdir(exist_ok=True)
U = "http://localhost:8501/?s=diger&b=kor"
def metin(s): return s.locator("[data-testid=stMain], section.stMain").first.inner_text()
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    s = b.new_page(); s.goto(U); s.get_by_text("Kör bilanço").first.wait_for(timeout=240000); time.sleep(5); s.close()
    for tema in ("light", "dark"):
        c = b.new_context(viewport={"width": 390, "height": 1900}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page(); hata = []
        s.on("pageerror", lambda e: hata.append(str(e)[:200]))
        try:
            s.goto(U); s.get_by_text("Kararın", exact=True).first.wait_for(timeout=120000); time.sleep(3)
            s.screenshot(path=f"ekran/1-soru-{tema}.png"); Path(f"ekran/1-soru-{tema}.txt").write_text(metin(s)); Path(f"ekran/1-kaynak-{tema}.html").write_text(s.content())
            print(tema, "genislik", s.evaluate("document.documentElement.scrollWidth"))
            for i in range(10):
                kr = "Alırım" if i % 3 else "Almam"; nd = {"Almam": "Borcu yüksek", "Alırım": "Fiyatı ucuz" if i % 2 else "Kâr nakde dönüyor"}[kr]
                s.get_by_role("button", name=kr, exact=True).or_(s.get_by_role("radio", name=kr, exact=True)).first.click(); time.sleep(1.5)
                s.get_by_text(nd, exact=True).first.click(); time.sleep(1.5)
                if i == 0: s.screenshot(path=f"ekran/2-secim-{tema}.png")
                s.get_by_role("button", name="Cevabı aç").click(); s.get_by_text("Sonraki 12 ay").first.wait_for(timeout=30000); time.sleep(3)
                if i in (0, 4) or i == 9 or tema == "light": s.screenshot(path=f"ekran/3-cevap{i + 1:02d}-{tema}.png")
                Path(f"ekran/3-cevap{i + 1:02d}-{tema}.txt").write_text(metin(s))
                if i < 9: s.get_by_role("button", name="Sıradaki soru").click(); s.get_by_text("Kararın", exact=True).first.wait_for(timeout=30000); time.sleep(1.5); Path(f"ekran/s{i + 2:02d}-{tema}.txt").write_text(metin(s))
            s.set_viewport_size({"width": 390, "height": 2600}); time.sleep(2); s.screenshot(path=f"ekran/4-bitti-{tema}.png")
        except Exception as h:
            print("HATA", tema, str(h)[:400]); s.screenshot(path=f"ekran/hata-{tema}.png"); Path(f"ekran/hata-{tema}.txt").write_text(metin(s))
        print(tema, "js hata", hata[:3]); c.close()
    b.close()
