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


def test_makro_seriler_aylik_ve_turevler():
    def yanit(url, k):
        if "TP.TUKFIY2025" in url:
            assert "frequency=5" in url and "aggregationTypes=avg" in url
            return {"items": [{"Tarih": f"{2023 + (i // 12)}-{i % 12 + 1}", "TP_TUKFIY2025_GENEL": str(100 + i)} for i in range(13)]}
        if "TP.DK.USD" in url:
            return {"items": [{"Tarih": "2024-1", "TP_DK_USD_A_YTL": "30.3"}]}
        raise RuntimeError("yok")   # diğerleri alınamadı: atlanmalı
    m = evds.makro_seriler(indir=yanit)
    assert list(m.columns) == ["tufe", "usdtry", "tufe_yillik"]
    assert m.index[-1] == pd.Timestamp("2024-01-31")
    assert m.loc["2024-01-31", "usdtry"] == 30.3
    assert round(m.loc["2024-01-31", "tufe_yillik"], 4) == 12.0


def test_makro_seriler_hic_veri_yoksa_none():
    assert evds.makro_seriler(indir=lambda u, k: (_ for _ in ()).throw(RuntimeError())) is None


def test_zincirle_ortak_ay_ve_bitisik():
    i = pd.to_datetime(["2024-01-31", "2024-02-29", "2024-03-31"])
    eski = pd.Series([50.0, 60.0, 66.0], i)
    yeni = pd.Series([10.0, 11.0, 12.0], pd.to_datetime(["2024-02-29", "2024-03-31", "2024-04-30"]))
    z = evds.zincirle(eski, yeni)
    assert list(z.round(4)) == [round(50 / 6, 4), 10.0, 11.0, 12.0]   # ortak son ay (mart) oranı 1/6
    z2 = evds.zincirle(pd.Series([5.0], i[:1]), pd.Series([20.0], i[1:2]))
    assert list(z2) == [20.0, 20.0]
