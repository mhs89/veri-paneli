import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); s = b.new_page(viewport={"width": 412, "height": 2300}, device_scale_factor=2, locale="tr-TR")
    s.goto(f"http://localhost:{sys.argv[1]}", timeout=60000)
    try:
        s.get_by_text("Reel faiz 5 puanın altında").wait_for(timeout=240000); s.wait_for_timeout(8000)
    except Exception as e:
        print(type(e).__name__)
    s.screenshot(path=sys.argv[2], type="jpeg", quality=60); print(s.inner_text("body")[:1800])
