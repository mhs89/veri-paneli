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


def arsivi_ac(veri: bytes, hedef: Path = KOK, klasorler: tuple[str, ...] = KLASORLER) -> int:
    """GitHub tarball'ındaki (üst klasör 'sahip-repo-sha/') izinli klasörleri hedefe yazar. Yazılan dosya sayısı."""
    sayi = 0
    hedef = hedef.resolve()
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
            kaynak = tar.extractfile(uye)
            if kaynak is None:
                continue
            yol.parent.mkdir(parents=True, exist_ok=True)
            with open(yol, "wb") as f:
                shutil.copyfileobj(kaynak, f)
            sayi += 1
    return sayi


def indir(token: str, repo: str, dal: str = "main", hedef: Path = KOK) -> int:
    istek = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/tarball/{dal}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(istek, timeout=60) as y:
        return arsivi_ac(y.read(), hedef)
