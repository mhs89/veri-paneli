"""Gizli repodaki çıktıları (raporlar/, data/) uygulamanın klasörüne indirir.

Ana repo herkese açıksa tarama, test ve denetim çıktıları ile veri arşivleri açık repoda tutulmaz:
GitHub Actions bunları gizli repoya (config/arayuz.yaml > github.kisisel_repo) yazar. Uygulama açılışta
ve yarım saatte bir o reponun arşivini (tarball) indirip bu klasörlere açar; kod aynı yerlerden okumaya devam eder.
"""
from __future__ import annotations

import io
import shutil
import tarfile
import urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KLASORLER = ("raporlar", "data", "config")  # config: gizli repodaki ayar dosyaları (ör. takip listesi)
# Gizli repodan silinince uygulamada da silinmesi gereken dosyalar (alarm geçince ALARM.md, 17.12.2026)
SILINENLER = ("raporlar/ALARM.md",)


def arsivi_ac(veri: bytes, hedef: Path = KOK, klasorler: tuple[str, ...] = KLASORLER) -> int:
    """GitHub tarball'ındaki (üst klasör 'sahip-repo-sha/') izinli klasörleri hedefe yazar. Yazılan dosya sayısı."""
    sayi = 0
    hedef = hedef.resolve()
    gelenler: set[str] = set()
    with tarfile.open(fileobj=io.BytesIO(veri), mode="r:gz") as tar:
        for uye in tar.getmembers():
            if not uye.isfile():
                continue
            parcalar = Path(uye.name).parts[1:]  # ilk parça GitHub'ın verdiği kök klasör
            if not parcalar or parcalar[0] not in klasorler or ".." in parcalar:
                continue
            yol = hedef.joinpath(*parcalar).resolve()
            if hedef not in yol.parents:
                continue
            gelenler.add("/".join(parcalar))
            kaynak = tar.extractfile(uye)
            if kaynak is None:
                continue
            yol.parent.mkdir(parents=True, exist_ok=True)
            with open(yol, "wb") as f:
                shutil.copyfileobj(kaynak, f)
            sayi += 1
    if sayi:  # boş/bozuk arşivde hiçbir şey silinmez
        for ad in SILINENLER:
            if ad.split("/")[0] in klasorler and ad not in gelenler:
                (hedef / ad).unlink(missing_ok=True)
    return sayi


def indir(token: str, repo: str, dal: str = "main", hedef: Path = KOK) -> int:
    istek = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/tarball/{dal}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(istek, timeout=60) as y:
        return arsivi_ac(y.read(), hedef)
