import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
kod = sys.argv[1]
Path("ekran").mkdir(exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    s = b.new_page()        # ilk açılış yavaş: bölüm görünene dek ısıt
    s.goto(f"http://localhost:8501/?s=hisse&h={kod}")
    for _ in range(30):
        time.sleep(15)
        if s.locator(".bolum", has_text="Fiyat ve seviyeler").count(): break
    s.close()
    for tema in ("light", "dark"):
        c = b.new_context(viewport={"width": 390, "height": 5200}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page()
        try:
            s.goto(f"http://localhost:8501/?s=hisse&h={kod}")
            s.get_by_text("Bilanço", exact=False).first.wait_for(timeout=200000)
            time.sleep(30 if tema == "light" else 20)
            metin = s.locator("section.stMain, [data-testid=stMain]").first.inner_text()
            Path(f"ekran/{kod}-{tema}.txt").write_text(metin)
            def y(ad):
                e = s.locator(".bolum", has_text=ad)
                return e.first.bounding_box()["y"] if e.count() else None
            ust, alt = y("Borcun kaynağı") or y("Bilanço"), y("Fiyat ve seviyeler")
            print(kod, tema, "genislik", s.evaluate("document.documentElement.scrollWidth"), ust, alt)
            s.screenshot(path=f"ekran/{kod}-{tema}.png", clip={"x": 0, "y": max(ust - 12, 0), "width": 390, "height": min((alt or ust + 1500) - ust, 2200)})
            if kod == "NETAS" and tema == "light":
                e = s.locator("[data-testid=stExpander]", has_text="Benzer şirketler tablosu").first
                e.locator("summary").click(); time.sleep(6)
                e.screenshot(path=f"ekran/{kod}-sektor.png")
            n = y("Neden alınır")
            if n and tema == "light":
                s.screenshot(path=f"ekran/{kod}-neden.png", clip={"x": 0, "y": n - 10, "width": 390, "height": min(ust - n, 1800)})
        except Exception as h:
            print("HATA", kod, tema, str(h)[:300]); s.screenshot(path=f"ekran/{kod}-{tema}-hata.png")
        c.close()
    b.close()
