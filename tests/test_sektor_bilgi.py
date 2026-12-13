import pandas as pd

from src import evds, sektor_bilgi as sb


def _kko(tmp_path, aylar=130):
    idx = pd.date_range("2015-01-31", periods=aylar, freq="ME")
    df = pd.DataFrame({"kko_top": 75.0, "kko_29": [70.0 + (i % 5) for i in range(aylar)], "kko_10": 72.0}, index=idx)
    yol = tmp_path / "kko.csv"
    df.to_csv(yol)
    return yol, df


def test_nace_eslemesi():
    assert sb.nace_kodu("FROTO", "Metal eşya, makine", "Otomotiv üreticileri") == "29"
    assert sb.nace_kodu("TUPRS", "Kimya, petrol, plastik", None) == "19"
    assert sb.nace_kodu("ULKER", "Gıda, içecek", None) == "10"
    assert sb.nace_kodu("BIMAS", "Ticaret", "Gıda perakendesi") is None
    assert sb.nace_kodu("THYAO", "Ulaştırma", "Havayolu") is None
    assert sb.nace_kodu("AKBNK", "Banka", None) is None
    assert sb.nace_kodu("X", None, None) is None


def test_kko_satiri(tmp_path):
    yol, df = _kko(tmp_path)
    m = sb.kko_satiri("FROTO", "Metal eşya, makine", "Otomotiv üreticileri", dosya=yol)
    son = df.index[-1]
    assert m.startswith(f"Sektör kapasite kullanımı (motorlu kara taşıtı, TCMB, {sb.AYLAR[son.month - 1]} {son.year}): %")
    assert "12 ay önce" in m and "10 yıllık ortalama" in m and "imalat geneli %75,0" in m
    assert sb.kko_satiri("AKBNK", "Banka", None, dosya=yol) is None
    df.loc[df.index[-12:], "kko_10"] = float("nan")   # yayımdan kalkmış seri gösterilmez
    df.to_csv(yol)
    assert sb.kko_satiri("ULKER", "Gıda, içecek", None, dosya=yol) is None
    assert sb.kko_satiri("FROTO", "Metal eşya, makine", "Otomotiv üreticileri", dosya=tmp_path / "yok.csv") is None


def test_yabanci_akis_satiri(tmp_path):
    idx = pd.date_range("2026-09-04", periods=14, freq="W-FRI")
    pd.DataFrame({"yabanci_hisse_net": [10.0] * 10 + [-50.0] * 4}, index=idx).to_csv(tmp_path / "ek.csv")
    m = sb.yabanci_akis_satiri(dosya=tmp_path / "ek.csv")
    assert "son 4 hafta net satım 200 milyon $" in m
    assert "son 13 hafta net alım" not in m and "son 13 hafta net satım 110 milyon $" in m
    assert sb.yabanci_akis_satiri(dosya=tmp_path / "yok.csv") is None


def test_kko_seriler_aylik():
    def indir(adres, k):
        kodlar = adres.split("series=")[1].split("&")[0].split("-")
        return {"items": [{"Tarih": t, **{c.replace(".", "_"): "70.5" for c in kodlar}} for t in ("2024-1", "2024-2")]}
    m = evds.kko_seriler(indir=indir)
    assert set(evds.KKO_SEKTOR) == set(m.columns) and len(m) == 2
    assert m.index[0] == pd.Timestamp("2024-01-31")
