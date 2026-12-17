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


def test_gizli_repodan_silinen_alarm_uygulamada_da_silinir(tmp_path):
    """17.12.2026: alarm geçince gizli repodan silinen ALARM.md uygulamanın klasöründe kalıyordu."""
    (tmp_path / "raporlar").mkdir()
    (tmp_path / "raporlar" / "ALARM.md").write_text("# eski alarm", encoding="utf-8")
    (tmp_path / "raporlar" / "eski_rapor.md").write_text("# kalır", encoding="utf-8")
    assert ks.arsivi_ac(_arsiv({"u-gizli-abc/raporlar/makro_son.md": b"# yeni"}), tmp_path) == 1
    assert not (tmp_path / "raporlar" / "ALARM.md").exists()
    assert (tmp_path / "raporlar" / "eski_rapor.md").exists()  # yalnız listedeki dosyalar silinir


def test_arsivde_alarm_varsa_ya_da_arsiv_bossa_silinmez(tmp_path):
    (tmp_path / "raporlar").mkdir()
    alarm = tmp_path / "raporlar" / "ALARM.md"
    alarm.write_text("# eski", encoding="utf-8")
    assert ks.arsivi_ac(_arsiv({}), tmp_path) == 0
    assert alarm.exists()
    ks.arsivi_ac(_arsiv({"u-gizli-abc/raporlar/ALARM.md": b"# yeni alarm"}), tmp_path)
    assert alarm.read_text(encoding="utf-8") == "# yeni alarm"
