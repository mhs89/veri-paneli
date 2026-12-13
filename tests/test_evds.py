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


def _ek_yanit(url, k):
    if "TP.MKNETHAR" in url:
        return {"items": [
            {"Tarih": "05-01-2024", "TP_MKNETHAR_M7": "120.5", "TP_MKNETHAR_M1": "30000"},
            {"Tarih": "12-01-2024", "TP_MKNETHAR_M7": "-50", "TP_MKNETHAR_M1": "29800"},
        ]}
    if "TP.PYUK" in url:
        return {"items": [{"Tarih": "29-12-2023", "TP_PYUK3": "10", "TP_PYUK1": "28000"},
                          {"Tarih": "05-01-2024", "TP_PYUK3": "999", "TP_PYUK1": "1"}]}
    if "TP.BEKA" in url:
        return {"items": [{"Tarih": "15-12-2012", "TP_BEKA_S01_E_U": "5.9"}]}
    return {"items": [{"Tarih": "2023-12", "TP_PKAUO_S01_E_U": "38.0"},
                      {"Tarih": "2024-1", "TP_PKAUO_S01_E_U": "36.5"}]}


def test_ek_seriler_akis_beklenti_ve_reel_faiz():
    faiz = pd.DataFrame({"politika": [42.5, 45.0]}, index=pd.to_datetime(["2024-01-05", "2024-02-02"]))
    h = evds.ek_seriler(faiz, indir=_ek_yanit)
    assert h.loc["2024-01-12", "yabanci_hisse_net"] == -50
    assert h.loc["2024-01-05", "yabanci_hisse_stok"] == 30000   # çakışan haftada yeni seri geçerli
    assert h.loc["2023-12-29", "yabanci_hisse_net"] == 10          # öncesi arşivden
    # Ocak beklentisi ay sonuna tarihlenir: Ocak içinde hâlâ Aralık değeri geçerli (ileriye bakış yok)
    assert h.loc["2024-01-12", "enf_bekl_12a"] == 38.0
    assert h.loc["2024-02-02", "enf_bekl_12a"] == 36.5
    assert abs(h.loc["2024-02-02", "beklenen_reel_faiz"] - 8.5) < 1e-9


def test_ek_seriler_anahtar_yoksa_none(monkeypatch):
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
    assert evds.ek_seriler() is None
