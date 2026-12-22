import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True)
U = "http://localhost:8501/"
def bekle(p):
    p.wait_for_selector(".st-key-sayfa", timeout=60000)
    for _ in range(90):
        time.sleep(.5)
        if not p.locator('[data-testid="stStatusWidget"]').count() and not p.locator('[data-stale="true"]').count(): break
    time.sleep(.8)
S = [("1_bugun", ""), ("2_hisse", "?s=hisse&h=ORNA"), ("3_listeler", "?s=listeler"), ("4_piyasa", "?s=piyasa"), ("4_emtia", "?s=emtia"), ("4_emtia_320", "?s=emtia"), ("4_emtia_360", "?s=emtia"), ("5_fonlar", "?s=fonlar"),
     ("6_diger", "?s=diger"), ("6_haberler", "?s=diger&b=haberler"), ("6_sektor", "?s=diger&b=sektor"), ("6_veri", "?s=diger&b=veri")]
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema in ("light", "dark"):
        for ad, q in S:
            if tema == "dark" and ad not in ("1_bugun", "4_emtia"): continue
            G = int(ad[-3:]) if ad[-3:].isdigit() else 390
            c = b.new_context(viewport={"width": G, "height": 844}, device_scale_factor=1.5, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
            p = c.new_page(); t = time.time(); p.goto(U + q)
            try:
                p.wait_for_selector(".bolum, .karar", timeout=60000); ilk = time.time() - t
                bekle(p); sn = time.time() - t
                boy = p.evaluate("Math.max(...[...document.querySelectorAll('[data-testid=stMain],section')].map(e=>e.scrollHeight))")
                p.set_viewport_size({"width": G, "height": min(int(boy) + 60, 9000)}); time.sleep(1.5)
                tas = p.evaluate("G=>[...document.querySelectorAll('.stMain *, [data-testid=stMain] *')].filter(e=>e.getBoundingClientRect().right>G+1 && !e.closest('[data-testid=stDataFrame]') && !e.closest('canvas,svg,summary')).slice(0,4).map(e=>e.tagName+'.'+e.className.toString().slice(0,40)+':'+(e.innerText||'').slice(0,40))", G)
                print(f"{ad} {tema} ilk={ilk:.1f}sn tam={sn:.1f}sn boy={boy} tasan={tas} istisna={p.locator('[data-testid=stException]').count()}")
            except Exception as e: print("HATA", ad, tema, str(e)[:300])
            p.screenshot(path=str(C / f"{ad}_{tema}.png")); c.close()
    b.close()
