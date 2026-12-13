import pandas as pd

from src import evds


def _yanit(url, k):
    return {"items": [
        {"Tarih": "01-01-2024", "TP_APIFON4": "42.5", "TP_TRY_MT06": None, "TP_KTF17": None},
        {"Tarih": "05-01-2024", "TP_APIFON4": "42.5", "TP_TRY_MT06": "44.1", "TP_KTF17": "55.3"},
        {"Tarih": "12-01-2024", "TP_APIFON4": "45.0", "TP_TRY_MT06": "45.0", "TP_KTF17": "56.0"},
    ]}


def test_anahtar_yoksa_atlar(monkeypatch):
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
    assert evds.cek(evds.SERILER) is None
    assert evds.main() == 0


def test_ayristir_ve_haftalik():
    df = evds.cek(evds.SERILER, indir=_yanit)
    assert list(df.columns) == ["politika", "mevduat", "ticari"]
    h = evds.haftalik(df)
    assert h.loc["2024-01-12", "politika"] == 45.0
    assert abs(h.loc["2024-01-05", "kredi_mevduat_farki"] - 11.2) < 1e-9


def test_ilk_adres_basarisizsa_ikinciyi_dener():
    cagri = []

    def indir(url, k):
        cagri.append(url)
        if "evds3" in url:
            raise OSError("kapalı")
        return _yanit(url, k)
    assert evds.cek(evds.SERILER, indir=indir) is not None
    assert len(cagri) == 2 and "evds2" in cagri[1]


def test_politika_faizi_dosyadan(tmp_path):
    yol = tmp_path / "f.csv"
    evds.haftalik(evds.cek(evds.SERILER, indir=_yanit)).to_csv(yol)
    s = evds.politika_faizi(yol)
    assert s.iloc[-1] == 45.0
