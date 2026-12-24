import json, sys, time
from datetime import datetime
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    for tema in ("light", "dark"):
        c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page()
        for ad, url, yazi in (("listeler", "/?s=listeler", "Şirketine göre büyük"), ("garan", "/?s=hisse&h=GARAN", "Fikrimi ne değiştirir")):
            try:
                s.goto("http://localhost:8501" + url)
                e = s.get_by_text(yazi).first
                e.wait_for(timeout=150000); time.sleep(6)
                if ad == "listeler":
                    for x in ("Kalan", "Tutarı doğrulanamadığı"):
                        s.get_by_text(x).first.click(); time.sleep(1)
                y = s.get_by_text(yazi).first.bounding_box()
                s.set_viewport_size({"width": 390, "height": 1900 if ad == "listeler" else 700}); time.sleep(2)
                s.get_by_text(yazi).first.evaluate("e => e.scrollIntoView({block: 'start'})"); time.sleep(1)
                s.mouse.wheel(0, -70); time.sleep(1)
            except Exception as h:
                print("HATA", ad, tema, str(h)[:300])
            s.screenshot(path=f"ekran/{ad}-{tema}.png")
            s.set_viewport_size({"width": 390, "height": 844})
    b.close()
