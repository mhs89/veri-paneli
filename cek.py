import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); s = b.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2, locale="tr-TR")
    s.goto(f"http://localhost:8501/?s=piyasa", timeout=60000)
    try:
        h = s.get_by_text("Faiz ve dağılım", exact=True).first; h.wait_for(timeout=300000); s.wait_for_timeout(30000)
        s.get_by_text("Merkez Bankası'nın sitesi").first.wait_for(timeout=60000)
        h.evaluate("e=>e.scrollIntoView({block:'start'})"); s.wait_for_timeout(3000); s.mouse.wheel(0,-60); s.wait_for_timeout(1500)
    except Exception as e:
        print(type(e).__name__)
    s.screenshot(path=sys.argv[1], type="jpeg", quality=70); t = s.inner_text("body")
    print("DeltaGenerator var mı:", "DeltaGenerator" in t); i = t.find("Faiz ve dağılım"); print(t[i:i+900])
