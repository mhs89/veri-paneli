import sys, time
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright


def cek(is_):
    kod, tema = is_
    with sync_playwright() as p:
        b = p.chromium.launch()
        c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page()
        try:
            s.goto(f"http://localhost:8501/?s=hisse&h={kod}")
            s.get_by_text("Tek bir adil değer verilemiyor").first.wait_for(timeout=300000); time.sleep(15)
            print("OK", kod, tema, "genislik", s.evaluate("document.documentElement.scrollWidth"), "|", " / ".join(s.locator("table.tb").first.all_inner_texts()).replace("\n", " "))
        except Exception as h:
            print("HATA", kod, tema, str(h)[:300])
        s.screenshot(path=f"ekran/{kod}-{tema}.png")
        if (kod, tema) == ("THYAO", "light"):
            try:
                s.get_by_text("Adil değer nasıl hesaplanıyor").first.click(); time.sleep(8)
                e = s.get_by_text("Tek bir aralık verilmedi").first
                e.evaluate("e => e.scrollIntoView({block: 'center'})"); time.sleep(2)
                s.screenshot(path="ekran/THYAO-hesap.png")
            except Exception as h:
                print("HATA hesap", str(h)[:300])
        b.close()


with ThreadPoolExecutor(2) as h:
    list(h.map(cek, [("THYAO", "light"), ("THYAO", "dark"), ("AKBNK", "light"), ("KRDMD", "light"), ("NETCD", "light")]))
