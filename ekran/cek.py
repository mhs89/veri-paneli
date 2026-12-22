import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
C = Path("cikti"); C.mkdir(exist_ok=True)
U = "http://localhost:8501/"
def bekle(p):
    p.wait_for_selector(".st-key-sayfa", timeout=60000)
    for _ in range(60):
        time.sleep(.5)
        if not p.locator('[data-testid="stStatusWidget"]').count() and not p.locator('[data-stale="true"]').count(): break
    time.sleep(.8)
def tik(p, anahtar):
    p.locator(f'.st-key-satir_dugme_{anahtar} button').click(); time.sleep(.5); bekle(p)
S = [("1_bugun", "", []), ("1_bugun_sepet", "", ["bugun_acik_sepet"]), ("1_bugun_takip", "", ["bugun_acik_takip"]), ("1_bugun_piyasa", "", ["bugun_acik_piyasa"]),
     ("2_hisse", "?s=hisse&h=ORNA", []), ("2_hisse_bilanco", "?s=hisse&h=ORNA", ["hisse_acik_bilanco"]), ("2_hisse_fiyat", "?s=hisse&h=ORNA", ["hisse_acik_fiyat"]),
     ("2_hisse_haber", "?s=hisse&h=ORNA", ["hisse_acik_haber"]), ("3_listeler", "?s=listeler", []), ("3_takip", "?s=listeler&b=takip", []), ("3_sepet", "?s=listeler&b=sepet", []),
     ("3_hareketler", "?s=listeler&b=hareketler", []), ("3_tarama", "?s=listeler&b=tarama", []), ("4_diger", "?s=diger", []), ("4_piyasa", "?s=diger&b=piyasa", []), ("4_emtia", "?s=diger&b=emtia", []),
     ("4_veri", "?s=fonlar", [])]
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    for tema in ("light", "dark"):
        for ad, q, tiklar in S:
            if tema == "dark" and ad not in ("1_bugun", "2_hisse_bilanco", "3_listeler", "4_diger"): continue
            uzun = bool(tiklar) or "b=" in q
            c = b.new_context(viewport={"width": 390, "height": 1500 if uzun else 844}, device_scale_factor=2, color_scheme=tema, is_mobile=True, has_touch=True, locale="tr-TR")
            p = c.new_page(); t = time.time(); p.goto(U + q)
            try:
                bekle(p); sn = time.time() - t
                for x in tiklar: tik(p, x)
                tas = p.evaluate("document.documentElement.scrollWidth")
                print(f"{ad} {tema} {sn:.1f}sn genislik={tas} istisna={p.locator('[data-testid=stException]').count()}")
                if ad == "1_bugun" and tema == "light":
                    print("DOM", p.locator('[class*="st-key-satir_bugun"]').first.evaluate("e=>e.outerHTML")[:1500])
            except Exception as e: print("HATA", ad, tema, str(e)[:300])
            p.screenshot(path=str(C / f"{ad}_{tema}.png")); c.close()
    b.close()
