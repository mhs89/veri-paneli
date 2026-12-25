import time
from playwright.sync_api import sync_playwright
YAZI = "Şirketine göre büyük"
with sync_playwright() as p:
    b = p.chromium.launch()
    for tema in ("light", "dark"):
        c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page()
        try:
            s.goto("http://localhost:8501/?s=listeler")
            s.get_by_text(YAZI).first.wait_for(timeout=150000); time.sleep(12)
            s.get_by_text("Kalan").first.click(); time.sleep(2)
            print("TASMA", tema, s.evaluate("() => [...document.querySelectorAll('table.tb')].map(t => [t.innerText.slice(0, 20), t.scrollWidth, t.parentElement.clientWidth])"))
            s.set_viewport_size({"width": 390, "height": 1900}); time.sleep(3)
            s.get_by_text(YAZI).first.evaluate("e => e.scrollIntoView({block: 'start'})"); time.sleep(1)
            s.mouse.wheel(0, -70); time.sleep(1)
        except Exception as h:
            print("HATA", tema, str(h)[:300])
        s.screenshot(path=f"ekran/listeler-{tema}.png")
    b.close()
