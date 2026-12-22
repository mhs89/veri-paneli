import time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True)
U = "http://localhost:8501/"
def bekle(p, n=100):
    p.wait_for_selector(".st-key-sayfa", timeout=60000)
    for _ in range(n):
        time.sleep(1)
        if not p.locator('[data-testid="stStatusWidget"]').count() and not p.locator('[data-stale="true"]').count(): break
    time.sleep(1)
def tik(p, anahtar):
    p.locator(f'.st-key-satir_dugme_{anahtar} button').click(); time.sleep(.5); bekle(p)
S = [(k, a, t) for k in ("THYAO", "LINK", "ALBRK", "KRDMD", "KCHOL") for a, t in (("ilk", None), ("dosya", "dosya_alma"), ("bilanco", "hisse_acik_bilanco"))]
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema in ("light", "dark"):
        for kod, ad, t in S:
            if tema == "dark" and kod != "LINK": continue
            c = b.new_context(viewport={"width": 390, "height": 844 if ad == "ilk" else 1700}, device_scale_factor=2, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
            p = c.new_page(); z = time.time(); p.goto(U + f"?s=hisse&h={kod}")
            try:
                p.wait_for_selector(".st-key-satir_dugme_dosya_alma button", timeout=150000); bekle(p); sn = time.time() - z
                if t: tik(p, t)
                print(f"{kod} {ad} {tema} {sn:.0f}sn genislik={p.evaluate('document.documentElement.scrollWidth')} istisna={p.locator('[data-testid=stException]').count()}")
                if ad == "bilanco": time.sleep(6); print("METIN", p.locator(".st-key-icerik_bilanco").inner_text().replace("\n", " / ")[:2200])
                if ad == "dosya": print("METIN", p.locator(".st-key-satirlar_dosya").inner_text().replace("\n", " / ")[:3000])
            except Exception as e: print("HATA", kod, ad, str(e)[:300])
            p.screenshot(path=str(C / f"{kod}_{ad}_{tema}.png")); c.close()
    b.close()
