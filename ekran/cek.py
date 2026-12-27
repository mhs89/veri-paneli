import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True)
U = "http://localhost:8501/?s=fonlar"
KOD = sys.argv[1].split(",")
def bekle(p):
    for _ in range(90):
        time.sleep(.4)
        if not p.locator('[data-testid="stStatusWidget"]').count() and not p.locator('[data-stale="true"]').count(): break
    time.sleep(.7)
def tasan(p, G):
    return p.evaluate("G=>[...document.querySelectorAll('[data-testid=stMain] *')].filter(e=>e.getBoundingClientRect().right>G+1 && !e.closest('[data-testid=stDataFrame]') && !e.closest('canvas,svg,summary')).slice(0,4).map(e=>e.tagName+'.'+e.className.toString().slice(0,40)+':'+(e.innerText||'').slice(0,40))", G)
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema, G in (("light", 390), ("dark", 390), ("light", 360)):
        c = b.new_context(viewport={"width": G, "height": 1000}, device_scale_factor=2, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
        p = c.new_page(); p.goto(U); p.wait_for_selector(".bolum", timeout=60000); bekle(p)
        for k in KOD:
            i = p.get_by_placeholder("Fon kodunu yazın, ör. KTV"); i.fill(k); i.press("Enter"); bekle(p)
            print(tema, G, k, "tasan", tasan(p, G), "istisna", p.locator('[data-testid=stException]').count())
            if G == 390 and (tema == "light" or k == KOD[0]): p.screenshot(path=str(C / f"ara_{k}_{tema}.png"))
        if G == 390:
            for ad in ("Karışık katılım fonu", "Değişken ve karma fon", "Fon sepeti fonu"):
                e = p.locator(".bolum", has_text=ad).last; e.scroll_into_view_if_needed(); p.evaluate("e=>e.scrollIntoView({block:'start'})", e.element_handle()); time.sleep(.5)
                p.screenshot(path=str(C / f"tur_{ad.split()[0]}_{tema}.png"))
        c.close()
    b.close()
