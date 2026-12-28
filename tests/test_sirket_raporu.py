import pandas as pd
import pytest

from src import sirket_raporu as sr

AYAR = sr.ayarlari_oku()

BILANCO = pd.DataFrame(
    {
        "2026Q3": [500, 300, 80, 20, 200, 100, 150, 40, 1000, 450, 450],
        "2026Q2": [480, 290, 70, 20, 190, 100, 150, 40, 980, 440, 440],
        "2026Q1": [470, 280, 60, 20, 185, 100, 150, 40, 960, 420, 420],
        "2025Q4": [460, 270, 50, 20, 180, 100, 150, 40, 940, 400, 400],
        "2025Q3": [450, 260, 40, 20, 170, 100, 150, 40, 900, 360, 360],
    },
    index=[
        "Dönen Varlıklar", "Ticari Alacaklar", "Nakit ve Nakit Benzerleri", "Finansal Yatırımlar",
        "Kısa Vadeli Yükümlülükler", "Finansal Borçlar", "Uzun Vadeli Yükümlülükler", "Finansal Borçlar",
        "TOPLAM VARLIKLAR", "Özkaynaklar", "Ana Ortaklığa Ait Özkaynaklar",
    ],
)
GELIR_YIL = pd.DataFrame({"2025": [1000, 120, 100], "2024": [800, 90, 80]},
                         index=["Satış Gelirleri", "FAALİYET KARI (ZARARI)", "Ana Ortaklık Payları"])
# Kaynaktaki gibi birikimli: çeyrek tutarları 2026: Q1 −5, Q2 30, Q3 5; 2025: Q3 15, Q4 20
GELIR_CEYREK = pd.DataFrame({"2026Q3": [30], "2026Q2": [25], "2026Q1": [-5], "2025Q4": [80], "2025Q3": [60]},
                            index=["FAALİYET KARI (ZARARI)"])


def test_normalize_turkce():
    assert sr.normalize("ÖZKAYNAKLAR") == sr.normalize("Özkaynaklar") == "ozkaynaklar"
    assert sr.normalize("Kısa Vadeli Yükümlülükler") == "kisavadeliyukumlulukler"


def test_kalem_toplama_ve_tam_eslesme():
    assert sr.kalem(BILANCO, "Finansal Borçlar", topla=True) == 140
    assert sr.kalem(BILANCO, "Finansal Borçlar") == 100
    assert sr.kalem(BILANCO, "Özkaynaklar") == 450        # 'Ana Ortaklığa Ait' ile karışmaz
    assert sr.kalem(BILANCO, "Yok Böyle Kalem") is None


def test_bilanco_ozeti():
    b = sr.bilanco_ozeti(BILANCO, GELIR_YIL, GELIR_CEYREK)
    assert b["cari_oran"] == pytest.approx(2.5)
    assert b["net_borc"] == pytest.approx(140 - 80 - 20)
    assert b["ozkaynak_orani"] == pytest.approx(0.45)
    assert b["ozkaynak_buyume_1y"] == pytest.approx(450 / 360 - 1)
    assert b["satis_buyume"] == pytest.approx(0.25)
    assert b["net_kar"] == 100 and b["faaliyet_kari_son4"] == [5, 30, -5, 20]


def test_bilanco_yorumu_isaretler():
    b = sr.bilanco_ozeti(BILANCO, GELIR_YIL, GELIR_CEYREK)
    maddeler = {m.baslik: m for m in sr.bilanco_yorumu(b, roe=35, roe_medyan=20, enflasyon=0.21,
                                                        esikler=AYAR["bilanco_esikleri"], banka=False)}
    assert maddeler["Borç durumu"].durum == "iyi"            # net borç / özkaynak ≈ 0.09
    assert b["kv_borc_payi"] == pytest.approx(100 / 140)     # bilgi: kısa vadeli finansal borç payı
    assert "bir yıl içinde ödenecek" in maddeler["Borç durumu"].metin
    assert maddeler["Kısa vadeli ödeme gücü"].durum == "iyi"
    assert maddeler["Kârlılık"].durum == "iyi"               # ROE %35 > enflasyon + 5
    assert maddeler["Son 4 çeyrek faaliyet kârı"].durum == "zayif"


def test_net_nakit():
    b = {"net_borc": -50e6, "ozkaynak": 100e6, "toplam_varlik": 200e6, "ozkaynak_orani": 0.5}
    m = sr.bilanco_yorumu(b, None, None, 0.21, AYAR["bilanco_esikleri"], banka=False)
    assert any(x.baslik == "Borç durumu" and x.durum == "iyi" and "Net nakit" in x.metin for x in m)


def test_oran_yorumu_ucuz_pahali():
    assert sr.oran_yorumu("fk", 5, 10, 0.2).durum == "iyi"
    assert sr.oran_yorumu("fk", 15, 10, 0.2).durum == "zayif"
    assert sr.oran_yorumu("fk", 10.5, 10, 0.2).durum == "orta"
    assert sr.oran_yorumu("fk", -3, 10, 0.2).durum == "zayif"
    assert sr.oran_yorumu("pddd", None, 1, 0.2).durum == "bilinmiyor"


def test_sektor_medyanlari_negatif_fk_haric():
    df = pd.DataFrame({"fk": [5, 10, -4, None], "pddd": [1, 2, 3, 4], "roe": [10, -5, 20, None]})
    m = sr.sektor_medyanlari(df)
    assert m["fk"] == 7.5 and m["pddd"] == 2.5 and m["roe"] == 10


def test_sektor_bul_ipucuyla_once_dogru_sektor():
    cagrilan = []
    uyeler = {"01": ["AKBNK", "GARAN"], "02": ["THYAO", "PGSUS"]}

    def fn(sid):
        cagrilan.append(sid)
        return pd.DataFrame({"symbol": uyeler[sid], "name": uyeler[sid]})

    liste = [{"id": "01", "name": "Bankacılık"}, {"id": "02", "name": "Ulaştırma"}]
    ad, df = sr.sektor_bul("pgsus", "Ulaştırma ve Depolama", liste, fn)
    assert ad == "Ulaştırma" and cagrilan == ["02"] and "THYAO" in set(df["symbol"])


def test_deger_sutunu():
    df = pd.DataFrame({"symbol": ["A"], "name": ["a"], "criteria_28": [5.0]})
    assert sr.deger_sutunu(df, "28") == "criteria_28"
    df = pd.DataFrame({"symbol": ["A"], "name": ["a"], "criteria_Cari F/K": [5.0]})
    assert sr.deger_sutunu(df, "28") == "criteria_Cari F/K"


def test_sektor_siralamasi():
    t = pd.DataFrame({"fk": [5, 8, 3, -1, 6, 9], "roe": [10, 30, 20, 5, 1, 2]}, index=list("ABCDEF"))
    s = sr.sektor_siralamasi("A", t)
    assert s["fk"] == (2, 5) and s["roe"] == (3, 6)
    # 5'ten az şirketlik grupta sıra yazılmaz (TTKOM analizi)
    assert sr.sektor_siralamasi("A", t.loc[list("ABCD")]) == {}


def test_az_sirketli_grupta_kendi_gecmisiyle_kiyas():
    m = sr.kendi_gecmisi_yorumu("fk", 6.0, 10.0, 0.15, 2)
    assert m.durum == "iyi" and "kendi geçmişine göre" in m.metin and "sektöre göre" not in m.metin.lower()
    assert sr.kendi_gecmisi_yorumu("pddd", 1.2, None, 0.15, 2).durum == "bilinmiyor"


def test_nakit_ve_faaliyet_maddeleri():
    ms = sr.nakit_ve_faaliyet_maddeleri({"esas_soy": 50e9, "fin_parasal_soy": -12e9, "fcf_soy": -39e9,
                                         "nakit_donusumu": 0.6, "favok_fin_karsilama": 3.0})
    d = {m.baslik: m for m in ms}
    assert d["Serbest nakit akışı"].durum == "zayif"
    assert d["Kâr kalitesi"].durum == "zayif" and "0,80" in d["Kâr kalitesi"].metin
    assert d["FAVÖK / finansman gideri"].durum == "orta"
    assert sr.nakit_ve_faaliyet_maddeleri({}) == []


@pytest.mark.parametrize("sonuc,beklenen", [
    ({"on_filtre": True, "skor": 3.8, "veri_kapsami": 0.75}, "uygun"),
    ({"on_filtre": True, "skor": 3.2, "veri_kapsami": 0.75}, "sinirda"),
    ({"on_filtre": True, "skor": 2.5, "veri_kapsami": 0.75}, "uygun_degil"),
    ({"on_filtre": True, "skor": 4.5, "veri_kapsami": 0.4}, "veri_yok"),
    ({"on_filtre": True, "skor": None, "veri_kapsami": 0.4, "elenme_nedeni": "Veri yetersiz (kapsam %40)"}, "veri_yok"),
    ({"on_filtre": False, "skor": None, "veri_kapsami": 0.75, "elenme_nedeni": "Düşük likidite"}, "elendi"),
])
def test_kriter_karari(sonuc, beklenen):
    assert sr.kriter_karari(sonuc, AYAR["kriter_karari"])[0] == beklenen


def test_markdown_uretir():
    r = sr.Rapor(kod="XYZ", ad="Örnek", sektor="Ulaştırma",
                 oran_maddeleri=[sr.oran_yorumu("fk", 5, 10, 0.2)],
                 bilanco_maddeleri=sr.bilanco_yorumu(sr.bilanco_ozeti(BILANCO, GELIR_YIL, GELIR_CEYREK), 35, 20, 0.21,
                                                     AYAR["bilanco_esikleri"], False),
                 skor={"on_filtre": True, "skor": 3.8, "veri_kapsami": 0.8, "p_degerleme": 4.2},
                 karar=("uygun", "Skor 3.80"))
    md = sr.markdown(r)
    assert "XYZ şirket raporu" in md and "Kriterlerimize uyuyor" in md and "F/K" in md


def test_skor_uyarilari():
    u = sr.skor_uyarilari({"deger_tuzagi": True, "kirmizi_bayraklar": "Satışlar düşüyor; Kâr nakde dönmüyor"})
    assert len(u) == 3 and "Değer tuzağı" in u[0] and u[2] == "Kırmızı bayrak: Kâr nakde dönmüyor"
    assert sr.skor_uyarilari({"deger_tuzagi": False, "kirmizi_bayraklar": ""}) == []


def test_endeks_emsalleri_yedegi(monkeypatch):
    from src import evren, sektor_durumu

    monkeypatch.setattr(sektor_durumu, "sektor_bul", lambda kod: ("Ulaştırma", "XULAS"))
    monkeypatch.setattr(evren, "endeks_uyeleri", lambda e: {"PGSUS", "TAVHL"})
    ad, df = sr.endeks_emsalleri("thyao")
    assert ad == "Ulaştırma" and set(df["symbol"]) == {"THYAO", "PGSUS", "TAVHL"}
    monkeypatch.setattr(sektor_durumu, "sektor_bul", lambda kod: (None, None))
    assert sr.endeks_emsalleri("XYZ")[0] is None


def test_ceyreklestir_birikimliden_ceyrege():
    sutunlar = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3"]
    assert sr.ceyreklestir([981.0, 585.0, 258.0, 1188.0, 691.0], sutunlar) == [396.0, 327.0, 258.0, 497.0, None]
    assert sr.ceyreklestir([5.0, None], ["2026Q2", "2026Q1"]) == [None, None]
    assert sr.ceyreklestir([10.0, 8.0], ["2025", "2024"]) == [10.0, 8.0]  # yıllık tabloya dokunmaz


def test_kalem_madde_numarali_adlar():
    df = pd.DataFrame({"2026Q3": [5.2, 330.0, 7.0]},
                      index=["16.1 Ödenmiş Sermaye", "XVI. ÖZKAYNAKLAR", "   13.1 Ödenmiş Sermaye Farkı"])
    assert sr.kalem(df, "Ödenmiş Sermaye") == 5.2
    assert sr.kalem(df, "Özkaynaklar") == 330.0


class _SahteTicker:
    _symbol = "KTLEV"

    def __init__(self, dolu_grup):
        self.dolu = dolu_grup

    def _tablo(self, quarterly, financial_group):
        if financial_group != self.dolu:
            raise RuntimeError("No financial data available")
        return pd.DataFrame({"2026Q3": [1.0]}, index=["NET DÖNEM KARI (ZARARI)"])

    get_balance_sheet = get_income_stmt = get_cashflow = _tablo


def test_tablo_getir_finans_sirketi_ucuncu_format(monkeypatch):
    monkeypatch.setattr(sr, "uzun_ceyrekler", lambda kod, grup, adet=12: (_ for _ in ()).throw(RuntimeError("ag yok")))
    df, grup, hata = sr.tablo_getir(_SahteTicker(sr.GRUP_FINANS_DIGER), "gelir", True, False)
    assert grup == "XI_29K" and not df.empty and hata is None
    assert grup in sr.FINANS_GRUPLARI


def test_tablo_getir_uzun_ceyrek_once(monkeypatch):
    uzun = pd.DataFrame({f"2026Q{q}": [float(q)] for q in (3, 2, 1)}, index=["Satış Gelirleri"])
    monkeypatch.setattr(sr, "uzun_ceyrekler", lambda kod, grup, adet=12: uzun if grup == "XI_29" else pd.DataFrame())
    df, grup, _ = sr.tablo_getir(_SahteTicker("yok"), "bilanco", True, False)
    assert grup == "XI_29" and df.shape == (1, 3)


def test_olustur_ilerleme_adimlarini_sirayla_bildirir(monkeypatch):
    """Hisse sayfasındaki yüzde çubuğu için: adımlar artan oranla ve adlarıyla bildirilir."""
    from src import sirket_raporu as sr, tarama

    def puanla(kodlar, evren_df=None):
        raise RuntimeError("çevrimdışı test")

    monkeypatch.setattr(tarama, "puanla", puanla)
    monkeypatch.setattr(sr, "sektor_bul", lambda kod, ipucu, liste: (None, pd.DataFrame(columns=["symbol", "name"])))
    monkeypatch.setattr(sr, "endeks_emsalleri", lambda kod: (None, pd.DataFrame(columns=["symbol", "name"])))
    monkeypatch.setattr(sr, "mali_tablolar", lambda kod, banka: (pd.DataFrame(), pd.DataFrame(), pd.DataFrame()))
    adimlar = []
    sr.olustur("THYAO", oranlar=pd.DataFrame(), sektor_listesi=[], ilerleme=lambda o, m: adimlar.append((o, m)))
    oranlar = [o for o, _ in adimlar]
    assert oranlar == sorted(oranlar) and 0 < oranlar[0] and oranlar[-1] < 1
    assert any("Bilanço" in m for _, m in adimlar) and any("Puan kartı" in m for _, m in adimlar)


def test_roe_her_zaman_yuzde_ve_enflasyon_kiyasi_yalnizca_banka_sigortada():
    b = sr.bilanco_ozeti(BILANCO, GELIR_YIL, GELIR_CEYREK)
    es = AYAR["bilanco_esikleri"]
    # %0,8 ROE ekranda %80 görünmemeli
    k = {m.baslik: m for m in sr.bilanco_yorumu(b, 0.8, 20, 0.30, es, banka=False, sektor="Ticaret")}["Kârlılık"]
    assert "%0,8" in k.metin or "%1" in k.metin
    assert "%80" not in k.metin
    # Sanayi şirketinde (TMS 29) ROE enflasyonla değil sektörle kıyaslanır
    k = {m.baslik: m for m in sr.bilanco_yorumu(b, 25, 20, 0.30, es, banka=False, sektor="Ticaret")}["Kârlılık"]
    assert "Enflasyon" not in k.metin and "Sektörün üstünde" in k.metin and k.durum == "iyi"
    # Sigortada enflasyon kıyası kalır, cari oran gösterilmez
    m = {x.baslik: x for x in sr.bilanco_yorumu(b, 25, 20, 0.30, es, banka=False, sektor="Sigorta")}
    assert "Enflasyon" in m["Kârlılık"].metin and "Kısa vadeli ödeme gücü" not in m


def test_hata_veren_mali_tablo_formati_bir_sure_yeniden_denenmez(monkeypatch):
    """İş Yatırım bir hisse için hata verince aynı format 20 dk içinde yeniden istenmez (her deneme 30 sn sürebiliyor)."""
    from src import sirket_raporu as sr

    sr._GRUP_HATA.clear()
    cagri = []

    from borsapy.exceptions import APIError as sr_hata

    class Ticker:
        _symbol = "ZZZZ"

        def get_balance_sheet(self, quarterly, financial_group):
            cagri.append(financial_group)
            raise sr_hata("API Error")

        get_income_stmt = get_cashflow = get_balance_sheet

    def uzun(kod, grup, adet=12):
        cagri.append("uzun_" + grup)
        hata = sr._grup_hatali_mi(kod, grup)
        if hata:
            raise RuntimeError(hata)
        sr._grup_hatasi_kaydet(kod, grup, sr_hata("API Error"))
        raise sr_hata("API Error")

    monkeypatch.setattr(sr, "uzun_ceyrekler", uzun)
    df, grup, hata = sr.tablo_getir(Ticker(), "bilanco", True, False)
    assert df.empty and grup is None and hata
    ilk = len(cagri)
    assert ilk == 8  # 4 format (UFRS_K dahil) x (uzun yol + borsapy yolu)
    df, grup, hata = sr.tablo_getir(Ticker(), "bilanco", True, False)
    assert len(cagri) == ilk and "önbellekte" in hata  # ikinci kez hiç istek yok
    # süre dolunca yeniden denenir
    for k in list(sr._GRUP_HATA):
        sr._GRUP_HATA[k] = (sr._GRUP_HATA[k][0] - sr._HATA_SURE - 1, sr._GRUP_HATA[k][1])
    sr.tablo_getir(Ticker(), "bilanco", True, False)
    assert len(cagri) > ilk
    sr._GRUP_HATA.clear()


def test_veri_yok_yaniti_hata_olarak_hatirlanmaz():
    """'Bu formatta veri yok' hızlı bir yanıttır; yalnız isteğin kendisi başarısızsa format atlanır."""
    from borsapy.exceptions import APIError, DataNotAvailableError
    from src import sirket_raporu as sr

    sr._GRUP_HATA.clear()
    sr._grup_hatasi_kaydet("ZZZZ", "UFRS", DataNotAvailableError("No financial data"))
    assert sr._grup_hatali_mi("ZZZZ", "UFRS") is None
    sr._grup_hatasi_kaydet("ZZZZ", "UFRS", APIError("Failed to fetch"))
    assert sr._grup_hatali_mi("ZZZZ", "UFRS") == "APIError"
    sr._GRUP_HATA.clear()


def test_tek_kaynak_tarama_ile_ayni_oran():
    """Rapordaki F/K ve ROE taramadaki (evren) değerle aynı hattan gelir; evrende boşsa İş Yatırım kalır."""
    isy = pd.DataFrame({"fk": [8.0, 12.0], "roe": [20.0, 10.0], "piyasa_degeri": [1.0, 2.0]}, index=["AAA", "BBB"])
    ev = pd.DataFrame({"fk": [5.0, None], "roe": [0.30, None]}, index=["AAA", "BBB"])
    o = sr.tek_kaynak(isy, ev)
    assert o.at["AAA", "fk"] == 5.0 and o.at["AAA", "roe"] == pytest.approx(30.0)
    assert o.at["BBB", "fk"] == 12.0 and o.at["BBB", "roe"] == 10.0
    assert sr.tek_kaynak(isy, None) is isy


def test_uzun_ceyrekler_kalem_listesi_degisse_de_eski_donemler_kalir(monkeypatch):
    """ALBRK (14.12.2026): ikinci 4'lü istekte kalem listesi farklıydı, eski çeyrekler atılıyor ve
    reel kâr büyümesi hesaplanamıyordu. Ad + tekrar sırasıyla eşlenir."""
    import borsapy._providers.isyatirim as iy
    from src import sirket_raporu as sr

    class P:
        def _get_periods(self, yil, ceyrek, count=5):
            return [(2026, 9), (2026, 6), (2026, 3), (2025, 12), (2025, 9), (2025, 6), (2025, 3), (2024, 12)]

        def _fetch_financial_table(self, symbol, table_name, financial_group, periods):
            yeni = periods[0][0] == 2026
            ad = ["Net Kar", "Borç", "Borç"] + (["Yeni Kalem"] if yeni else ["Eski Kalem"])
            return pd.DataFrame({f"{y}Q{a // 3}": [float(y), 1.0, 2.0, 3.0] for y, a in periods}, index=ad)

    sr._UZUN_ONBELLEK.clear()
    sr._GRUP_HATA.clear()
    monkeypatch.setattr(iy, "get_isyatirim_provider", lambda: P())
    df = sr.uzun_ceyrekler("ZZZZ", "UFRS_K", adet=8)
    assert list(df.columns)[-1] == "2024Q4" and len(df.columns) == 8
    assert df.loc["Net Kar", "2025Q3"] == 2025.0
    assert list(df.loc["Borç", "2025Q3"]) == [1.0, 2.0]
    assert pd.isna(df.loc["Yeni Kalem", "2025Q3"])
    sr._UZUN_ONBELLEK.clear()


def test_eksi_ozkaynakta_pddd_ucuz_sayilmaz():
    """NETAS (28.12.2026): özkaynak eksiyken PD/DD −22, "sektörüne göre düşük" diye alma nedeni yazıyordu."""
    from src import hisse_dosyasi as hd
    for m in (sr.oran_yorumu("pddd", -22.0, 1.8, 0.15), sr.oran_yorumu("pddd", -22.0, None, 0.15),
              sr.kendi_gecmisi_yorumu("pddd", -22.0, 2.0, 0.15, 3)):
        assert m.durum == "zayif" and "Özkaynağı eksi" in m.metin
        assert hd.madde_gerekceleri([m], "iyi") == []
        assert hd.madde_gerekceleri([m], "zayif")[0]["kisa"] == "özkaynağı eksi: borçları varlıklarından fazla"


def test_ozkaynagi_eksi_sirketin_karliligi_ortancaya_ve_siraya_girmez():
    """NETAS, 28.12.2026: özkaynağı eksi, ama kâr / özkaynak %31 çıkıyordu (tabloda PD/DD −20,17)."""
    d = pd.DataFrame({"pddd": [-20.17, 1.0, 2.0, 3.0, 4.0], "roe": [31.0, 5.0, 10.0, 15.0, 20.0], "fk": [5.0] * 5}, index=list("ABCDE"))
    assert sr.sektor_medyanlari(d)["roe"] == 12.5 and sr.sektor_medyanlari(d)["pddd"] == 2.5
    assert "roe" not in sr.sektor_siralamasi("A", d) and "pddd" not in sr.sektor_siralamasi("A", d)
    assert sr.sektor_medyanlari(d.drop(columns="pddd"))["roe"] == 15.0
