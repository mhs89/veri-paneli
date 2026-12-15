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


def _oncu(tmp_path, aylar=40):
    idx = pd.date_range("2023-01-31", periods=aylar, freq="ME")
    df = pd.DataFrame({"sue_toplam": [100.0 + i for i in range(aylar)],
                       "sue_otomotiv": [100.0] * (aylar - 3) + [110.0] * 3,
                       "sue_ev_aletleri": 100.0,
                       "elektrik_tuketim": [900.0] * (aylar - 1) + [990.0]}, index=idx)
    yol = tmp_path / "oncu.csv"
    df.to_csv(yol)
    return yol, df


def test_oncu_satiri(tmp_path):
    yol, df = _oncu(tmp_path)
    m = sb.oncu_satiri("FROTO", "Metal eşya, makine", "Otomotiv üreticileri", dosya=yol)
    assert m.startswith("Motorlu kara taşıtı üretimi (TÜİK")
    assert "önceki 3 aya göre +%10,0" in m and "aynı 3 ayına göre +%10,0" in m and "Satış değil üretim" in m
    assert "sanayi geneli yıllık +%" in m
    assert "Ev aletleri" in sb.oncu_satiri("ARCLK", "Metal eşya, makine", "Beyaz eşya ve elektronik", dosya=yol)
    e = sb.oncu_satiri("ENJSA", "Elektrik", "Elektrik üretimi", dosya=yol)
    assert e.startswith("Türkiye elektrik tüketimi") and "aynı ayına göre +%10,0" in e
    assert sb.oncu_satiri("AKBNK", "Banka", None, dosya=yol) is None
    assert sb.oncu_satiri("BIMAS", "Ticaret", "Gıda perakendesi", dosya=yol) is None
    assert sb.oncu_satiri("FROTO", "Metal eşya, makine", "Otomotiv yan sanayi", dosya=yol) is None   # seri yok
    assert sb.oncu_satiri("FROTO", "Metal eşya, makine", "Otomotiv üreticileri", dosya=tmp_path / "yok.csv") is None


def test_oncu_seriler_bitmemis_ay_atilir():
    def indir(adres, k):
        kodlar = adres.split("series=")[1].split("&")[0].split("-")
        return {"items": [{"Tarih": t, **{c.replace(".", "_"): "50.5" for c in kodlar}}
                          for t in ("2026-10", "2026-11", "2026-12")]}
    m = evds.oncu_seriler(indir=indir, bugun=pd.Timestamp("2026-12-13"))
    assert m.index[-1] == pd.Timestamp("2026-11-30")
    assert set(evds.ONCU) <= set(m.columns)


def test_okunur_tablo_oynaklik_yalniz_bilgi():
    from src import tarama
    df = pd.DataFrame({"kod": ["AAA"], "sektor": ["Banka"], "on_filtre": [True], "elenme_nedeni": [None],
                       "veri_kapsami": [0.9], "hedef_potansiyel": [0.1], "oynaklik": [0.321]})
    t = tarama.okunur_tablo(df)
    kol = list(t.columns)
    assert tarama.OYNAKLIK_BASLIK in kol and kol.index(tarama.OYNAKLIK_BASLIK) == kol.index("Risk") + 1
    assert t[tarama.OYNAKLIK_BASLIK].iloc[0] == "%32"
    assert tarama.OYNAKLIK_BASLIK not in tarama.okunur_tablo(df.drop(columns="oynaklik")).columns


def test_bilgi_satirlarinda_yabanci_akisi_yok(monkeypatch):
    """Yabancı akışı BIST geneli: yalnız Özet'te, hisse sayfasında tekrar etmez (15.12.2026)."""
    monkeypatch.setattr(sb, "kko_satiri", lambda *a: "kapasite")
    monkeypatch.setattr(sb, "oncu_satiri", lambda *a: None)
    monkeypatch.setattr(sb, "yabanci_akis_satiri", lambda *a, **k: "Yabancı yatırımcı hisse akışı ...")
    assert sb.bilgi_satirlari("THYAO", "Ulaştırma", None) == ["kapasite"]


def test_faiz_satiri_oncelik():
    """Hisse > alt grup > BIST sektörü; listede olmayana not yok (Mustafa 15.12.2026)."""
    assert "olumsuz" in sb.faiz_satiri("KTLEV", "Finansal kiralama/faktoring", None)
    assert "olumlu" in sb.faiz_satiri("GARAN", "Banka", None)
    assert "olumlu" in sb.faiz_satiri("FROTO", "Metal eşya, makine", "Otomotiv üreticileri")
    assert "karışık" in sb.faiz_satiri("ANSGR", "Sigorta", None)
    assert sb.faiz_satiri("THYAO", "Ulaştırma", "Havayolu") is None
