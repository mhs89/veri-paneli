"""Tanı 1 (yalnız test dalı): İş Yatırım ortalamasının tanımı yazıyor mu, eski günlerin değeri duruyor mu? Bizim ortalama hesaplanmaz."""
import re
import subprocess
import sys

sys.path.insert(0, ".")
import httpx

yaz = lambda *a: print(*a, flush=True)  # noqa: E731
U = "https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/gelismis-hisse-arama.aspx"
try:
    c = httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=60, follow_redirects=True)
    h = c.get(U).text
    yaz("sayfa", len(h))
    for m in list(re.finditer(r"[Tt]arihsel|TARİHSEL|[Oo]rt\. F/K|geçmiş \d|yıllık ort", h))[:25]:
        yaz("..", re.sub(r"\s+", " ", h[max(0, m.start() - 160):m.end() + 200]))
    js = [x for x in re.findall(r'src="([^"]+\.js[^"]*)"', h) if re.search("isyat|stock|hisse|screener|arama", x, re.I)][:20]
    yaz("js", js)
    for j in js:
        t = c.get(httpx.URL(U).join(j)).text
        for m in list(re.finditer(r"[Tt]arihsel|HistoricalAv|hist_avg", t))[:4]:
            yaz(j[-50:], re.sub(r"\s+", " ", t[max(0, m.start() - 150):m.end() + 200]))
except Exception as e:
    yaz("sayfa hata", type(e).__name__, e)


def g(*a):
    return subprocess.run(["git", "-C", "_kisisel", *a], capture_output=True, text=True, errors="replace").stdout


yaz("dallar", g("branch", "-a").split())
yaz("kayit sayisi", g("rev-list", "--all", "--count").strip())
ad = g("log", "--all", "-S", "fk_tarihsel_ort", "--format=@%cd", "--date=short", "--name-only")
gor = {}
gun = None
for s in ad.splitlines():
    if s.startswith("@"):
        gun = s[1:]
    elif s:
        gor.setdefault(re.sub(r"\d{4}-\d{2}-\d{2}|\d{8}", "TARIH", s), []).append(gun)
for k, v in gor.items():
    yaz("dosya", k, len(v), min(v), max(v))
yaz("paket", [x for x in g("ls-files").split("\n") if re.search(r"evren|paket|hazir|veri_kopya|\.pkl", x)][:20])
