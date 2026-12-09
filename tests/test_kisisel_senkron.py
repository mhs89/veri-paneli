import io
import tarfile

from src import kisisel_senkron as ks


def _arsiv(dosyalar: dict[str, bytes]) -> bytes:
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as tar:
        for ad, icerik in dosyalar.items():
            bilgi = tarfile.TarInfo(ad)
            bilgi.size = len(icerik)
            tar.addfile(bilgi, io.BytesIO(icerik))
    return tampon.getvalue()


def test_yalniz_izinli_klasorler_acilir(tmp_path):
    veri = _arsiv({
        "u-gizli-abc/raporlar/tarama_2026-12-09.md": b"# rapor",
        "u-gizli-abc/data/skor_gecmisi.csv": b"a,b",
        "u-gizli-abc/portfoy/pozisyonlar.yaml": b"gizli",
        "u-gizli-abc/src/kotu.py": b"print(1)",
        "u-gizli-abc/raporlar/../../disari.txt": b"x",
    })
    assert ks.arsivi_ac(veri, tmp_path) == 2
    assert (tmp_path / "raporlar" / "tarama_2026-12-09.md").read_bytes() == b"# rapor"
    assert (tmp_path / "data" / "skor_gecmisi.csv").exists()
    assert not (tmp_path / "portfoy").exists() and not (tmp_path / "src").exists()
    assert not (tmp_path.parent / "disari.txt").exists()
