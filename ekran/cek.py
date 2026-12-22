import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True); U = "http://localhost:8501/"
kod = sys.argv[1]
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema in ("light", "dark"):
        c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1.5, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
        p = c.new_page(); t = time.time(); p.goto(U + f"?s=hisse&h={kod}")
        try:
            p.wait_for_selector(".neden", timeout=150000); ilk = time.time() - t
            for _ in range(60):
                time.sleep(1)
                if not p.locator('[data-testid="stStatusWidget"]').count(): break
            tam = time.time() - t
            boy = p.evaluate("Math.max(...[...document.querySelectorAll('[data-testid=stMain],section')].map(e=>e.scrollHeight))")
            p.set_viewport_size({"width": 390, "height": min(int(boy) + 60, 9000)}); time.sleep(2)
            m = p.locator("[data-testid=stMain]").inner_text()
            print(f"SAYFA {kod} {tema} ilk={ilk:.0f}sn tam={tam:.0f}sn boy={boy} istisna={p.locator('[data-testid=stException]').count()}")
            if tema == "light": print("METIN", m[m.find("Neden alınır"):][:2600].replace("\n", " / "))
        except Exception as e: print("HATA", kod, tema, str(e)[:300])
        p.screenshot(path=str(C / f"{kod}_{tema}.png")); c.close()
    b.close()
