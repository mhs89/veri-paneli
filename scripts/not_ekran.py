import sys, time
sys.path.insert(0, ".")
from playwright.sync_api import sync_playwright
from src import kap_anlasma as ka
temiz = ka.buyukler(ka.oku())[0].sort_values("tarih", ascending=False)
KOD = str(temiz.iloc[0]["kod"]); print("KOD", KOD, len(temiz))
OLCUM = "Son 10 yılda tutarı"
with sync_playwright() as p:
    b = p.chromium.launch()
    for ad, q, tema in (("listeler", "?s=listeler", "light"), ("listeler", "?s=listeler", "dark"), ("hisse", f"?s=hisse&h={KOD}", "light"), ("neden", f"?s=hisse&h={KOD}", "light")):
        c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme=tema, locale="tr-TR", timezone_id="Europe/Istanbul")
        s = c.new_page()
        try:
            s.goto("http://localhost:8501/" + q)
            s.get_by_text(OLCUM).first.wait_for(timeout=240000); time.sleep(20)
            if ad == "neden":
                s.get_by_text("1 ay", exact=False).first.wait_for(timeout=5000)
                d = s.locator(".st-key-hareket_donem button"); print("DONEM", d.all_inner_texts())
                d.nth(2).click(); time.sleep(20)
                e = s.get_by_text("büyükleri de tek başına").first; e.wait_for(timeout=60000)
            else:
                e = s.get_by_text(OLCUM).first
            e.evaluate("e => e.scrollIntoView({block: 'center'})"); time.sleep(2)
            print("OK", ad, tema, "|", e.inner_text(), "| genislik", s.evaluate("document.documentElement.scrollWidth"))
        except Exception as h:
            print("HATA", ad, tema, str(h)[:300])
        s.screenshot(path=f"ekran/{ad}-{tema}.png"); c.close()
    b.close()
