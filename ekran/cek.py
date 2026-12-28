import time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True)
U = "http://localhost:8501/?s=fonlar"
def tasan(p, G):
    return p.evaluate("G=>[...document.querySelectorAll('[data-testid=stMain] *')].filter(e=>e.getBoundingClientRect().right>G+1 && !e.closest('[data-testid=stDataFrame]') && !e.closest('canvas,svg,summary')).slice(0,4).map(e=>e.tagName+':'+(e.innerText||'').slice(0,40))", G)
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema, G in (("light", 390), ("dark", 390), ("light", 360)):
        c = b.new_context(viewport={"width": G, "height": 1000}, device_scale_factor=2, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
        p = c.new_page(); p.goto(U); p.wait_for_selector(".bolum", timeout=60000); time.sleep(3)
        i = p.get_by_placeholder("Fon kodunu yazın, ör. KTV")
        i.tap()
        for harf, ad in (("A", "A"), ("ı", "Aı"), ("s", "Aıs")):          # Enter YOK: yazdıkça
            t = time.time(); p.keyboard.type(harf); time.sleep(1.6)
            g = p.locator('[data-testid="stButtonGroup"]').all_inner_texts()
            print(tema, G, ad, [x.replace("\n", " ")[:150] for x in g], "odak", i.evaluate("e=>e===document.activeElement"), "tasan", tasan(p, G), "istisna", p.locator('[data-testid=stException]').count(), "başlık", p.locator(".bolum").first.inner_text())
            p.screenshot(path=str(C / f"{ad}_{tema}_{G}.png"))
        i.fill("Q"); time.sleep(1.5); print("Q", p.locator('[data-testid="stButtonGroup"]').all_inner_texts()[:3] and "liste var")
        i.fill("A"); time.sleep(1.5); p.get_by_role("radio", name="AIS").or_(p.get_by_role("button", name="AIS")).first.tap(); time.sleep(2)
        print("dokun:", i.input_value(), p.locator(".bolum").first.inner_text()); p.screenshot(path=str(C / f"dokun_{tema}_{G}.png"))
        i.fill("ZZZ"); time.sleep(1.5); print("ZZZ", p.get_by_text("listede yok").count())
        c.close()
    b.close()
