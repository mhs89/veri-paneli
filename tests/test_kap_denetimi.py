"""KAP kontrolü: aynı oranlar KAP raporundan, fark ve boş tablo kararı, liste ve sepet kapısı (ağ yok)."""
import copy
from datetime import date

import pandas as pd
import pytest

from src import kap_denetimi as kd, oranlar as o, tms29

_KAR = kd.kar_degisimi             # conftest testlerde kapatıyor; asıl fonksiyon burada sınanır
K3, K4 = 1.07 ** 3, 1.07 ** 4   # Aralık 2025 -> Eylül 2026 ve Eylül 2025 -> Eylül 2026


@pytest.fixture(autouse=True)
def _tufe(monkeypatch):
    monkeypatch.setattr(tms29, "_ENDEKS", {f"{y}Q{q}": 100 * 1.07 ** ((y - 2020) * 4 + q) for y in range(2020, 2028) for q in (1, 2, 3, 4)})


def _akim(net, satis=None, **ek):
    s = satis if satis is not None else net * 10
    return {"satis": s, "net": net, "net_toplam": net, "brut": s * .3, "pazarlama": 0.0, "genel_yonetim": -s * .1, "arge": 0.0,
            "amortisman": s * .05, "cfo": net, "istirak": 0.0} | ek


def _bil(oz, borc=500e6):
    return {"ozkaynak": oz, "ozkaynak_toplam": oz, "nakit": 100e6, "fin_yatirim": 0.0, "borc_kv": borc, "borc_uv_kv": 0.0,
            "borc_uv": 0.0, "donen": 2e9, "kvy": 1e9, "azinlik": 0.0}


def _rapor(nominal=False):
    k = 1.0 if nominal else K3
    ort = {"bicim": "genel", "nitelik": "Konsolide", "ceyrek": None, "ceyrek0": None}
    son = ort | {"baslangic": "2026-01-01", "bitis": "2026-09-30", "ay": 9, "kum": _akim(90e6), "kum0": _akim(60e6),
                 "bil": _bil(1e9), "bil0": _bil(800e6 * k), "bil0_tarih": "2025-12-31"}
    yil = ort | {"baslangic": "2025-01-01", "bitis": "2025-12-31", "ay": 12, "kum": _akim(100e6), "kum0": _akim(70e6),
                 "bil": _bil(800e6), "bil0": None, "bil0_tarih": "2024-12-31"}
    gecen = ort | {"baslangic": "2025-01-01", "bitis": "2025-09-30", "ay": 9, "kum": _akim(50e6), "kum0": _akim(40e6),
                   "bil": _bil(600e6), "bil0": None, "bil0_tarih": "2024-12-31"}
    return {"no": "1", "tarih": "2026-11-05", "son": son, "yil": yil, "gecen": gecen}


def _kaynak(r, nominal=False):
    """Kaynağın KAP ile aynı rakamları verdiği durum."""
    ky = kd.kalemler(r, nominal)
    return ky, o.hesapla(ky, "sanayi", 5e9, "x", nominal=nominal)


def test_son_on_iki_ay_son_raporun_tlsinde():
    h = kd.hesapla(_rapor(), 5e9, "x")
    assert h["net_soy"] == pytest.approx(90e6 + 100e6 * K3 - 60e6, abs=1)
    assert h["roe"] == pytest.approx(h["net_soy"] / ((1e9 + 600e6 * K4) / 2), abs=1e-4)      # geçen yılın özkaynağı bugünün TL'siyle
    assert h["net_borc"] == 400e6
    once = 60e6 + 70e6 * K3 - 40e6 * K4
    assert h["net_kar_buyume_reel"] == pytest.approx(h["net_soy"] / once - 1, abs=1e-3)


def test_enflasyon_muhasebesi_uygulamayan_kap_raporundan_anlasilir():
    assert kd.nominal_mi(_rapor()) is False and kd.nominal_mi(_rapor(True)) is True
    assert kd.hesapla(_rapor(True), 5e9, "x")["net_soy"] == pytest.approx(130e6)
    r = _rapor()
    r["yil"] = None
    assert kd.nominal_mi(r) is None


def test_tutan_hissede_kaynagin_hesabi_kalir():
    r = _rapor()
    ky, h = _kaynak(r)
    h2, ek = kd.kontrol("AAA", h, ky, r, 5e9, "x", False)
    assert h2 is h and ek["veri_durumu"] == kd.TUTUYOR and ek["kap_no"] == "1"


def test_konsolide_olmayan_rakam_kaptan_duzelir():
    """EKGYO: kaynak konsolide olmayan raporu veriyor; oranlar KAP'taki konsolide rapordan."""
    r = _rapor()
    solo = copy.deepcopy(r)
    solo["son"]["kum"] = _akim(140e6, 850e6)
    ky, h = _kaynak(solo)
    h2, ek = kd.kontrol("EKGYO", h, ky, r, 5e9, "GYO", False)
    assert ek["veri_durumu"] == kd.KAPTAN and h2["net_soy"] == pytest.approx(90e6 + 100e6 * K3 - 60e6, abs=1)
    k = kd.hesapla(r, 5e9, "GYO")
    assert ek["kap_kar_degisim"] == pytest.approx(k["net_kar_buyume_reel"], abs=1e-3)      # düşen bıçak kontrolü de KAP kârıyla
    assert "net kâr" in ek["veri_notu"] and kd.kullanilir_mi(ek["veri_durumu"])


def test_bos_tablo_kaptan_dolar_kap_da_yoksa_listeye_giremez():
    """AYGAZ, ALBTN (22.12.2026): kaynak tabloyu boş verince puan yükseliyordu."""
    r = _rapor()
    h, ek = kd.kontrol("AYGAZ", {"oran_notu": "mali tablo alınamadı"}, {}, r, 5e9, "x", False)
    assert ek["veri_durumu"] == kd.KAPTAN and h["fk"] and h["roe"]
    _, tam = _kaynak(r)
    h, ek = kd.kontrol("AYGAZ", {**tam, "satis_soy": None}, {}, r, 5e9, "x", False)          # yalnız satış boş
    assert ek["veri_durumu"] == kd.KAPTAN and h["satis_soy"]
    for rapor in (None, {"no": "1", "tarih": "2026-11-05", "son": None}):
        _, ek = kd.kontrol("AYGAZ", {}, {}, rapor, 5e9, "x", False)
        assert ek["veri_durumu"] == kd.BOS and not kd.kullanilir_mi(ek["veri_durumu"])


def test_kap_okunamazsa_ve_eski_rapor_varsa_dogrulanmis_sayilmaz():
    r = _rapor()
    ky, h = _kaynak(r)
    assert kd.kontrol("AAA", h, ky, None, 5e9, "x", False)[1]["veri_durumu"] == kd.OKUNAMADI
    yeni = {**h, "son_ceyrek": "2026Q4"}
    h2, ek = kd.kontrol("AAA", yeni, ky, r, 5e9, "x", False)
    assert ek["veri_durumu"] == kd.OKUNAMADI and h2 is yeni          # eski KAP raporu yeni çeyreğin yerine geçmez
    _, ek = kd.kontrol("AAA", {**h, "son_ceyrek": "2026Q2"}, ky, r, 5e9, "x", False)
    assert ek["veri_durumu"] == kd.KAPTAN                            # KAP'ta yeni rapor var, kaynak geride


def test_yil_sonu_raporu_olmayan_yeni_sirket_kismen_karsilastirilir():
    r = _rapor()
    ky, h = _kaynak(r)
    r["yil"] = None
    assert kd.kontrol("YENI", h, ky, r, 5e9, "x", False)[1]["veri_durumu"] == kd.KISMEN
    ky["ana_net"]["2026Q3"] *= 1.3
    assert kd.kontrol("YENI", h, ky, r, 5e9, "x", False)[1]["veri_durumu"] == kd.TUTMUYOR


def test_pay_grubu_orani_tutarliysa_kabul():
    """KRDMD: kaynak hem rakamı hem piyasa değerini D grubu payı kadar veriyor."""
    r = _rapor()
    ky, h = _kaynak(r)
    kucuk = {k: (v * .684 if k in kd.BUYUKLUK and v is not None else v) for k, v in h.items()}
    assert kd.kontrol("KRDMD", kucuk, ky, r, 5e9, "x", False)[1]["veri_durumu"] == kd.TUTUYOR
    assert kd.kontrol("AAA", kucuk, ky, r, 5e9, "x", False)[1]["veri_durumu"] == kd.KAPTAN


def test_net_borca_nakit_akisi_satiri_eklenmez():
    df = pd.DataFrame({"2026Q3": [68e9, 18.9e9, 39.3e9]}, index=["  Finansal Borçlar", "  Finansal Borçlar", " Finansal Borçlardaki Değişim"])
    assert o.kalemleri_ayikla(df, "sanayi")["fin_borc"]["2026Q3"] == pytest.approx(86.9e9)


def test_rapor_secimi_konsolide_ve_duzeltilmis_rapor():
    r = _rapor()
    solo = {**r["son"], "nitelik": "Konsolide Olmayan"}
    sayfa = {"10": r["yil"], "11": {**r["yil"], "kum": _akim(1e6)}, "20": r["son"], "21": solo, "5": r["gecen"]}
    rap = {"10": [2025, 4, "2026-03-10"], "11": [2025, 4, "2026-03-01"], "20": [2026, 3, "2026-11-05"], "21": [2026, 3, "2026-11-06"],
           "5": [2025, 3, "2025-11-05"]}
    x = kd.rapor_sec(rap, lambda no: copy.deepcopy(sayfa[no]))
    assert x["no"] == "20" and x["yil"]["kum"]["net"] == 100e6 and x["gecen"]["bitis"] == "2025-09-30"
    bin_tl = {**sayfa, "10": kd._olcekle(r["yil"], 1e-3)}            # VAKFN 2025: "bin TL" yerine "TL" yazılmış rapor
    x = kd.rapor_sec({k: v for k, v in rap.items() if k != "11"}, lambda no: copy.deepcopy(bin_tl[no]))
    assert x["yil"]["bil"]["ozkaynak"] == pytest.approx(800e6)


def test_depo_yalniz_yeni_bildirimi_indirir(tmp_path):
    r, yol, inen = _rapor(), tmp_path / "kap.json", []
    satir = lambda no, y, c, g: {"subject": "Finansal Rapor", "stockCodes": "AAA, AAB", "disclosureIndex": no, "year": y, "period": c, "publishDate": g + " 18:00:00"}
    hepsi = [satir(20, 2026, 3, "05.11.2026"), satir(10, 2025, 4, "10.03.2026"), satir(5, 2025, 3, "05.11.2025"),
             {"subject": "Faaliyet Raporu", "stockCodes": "AAA", "disclosureIndex": 99}]
    sayfa = {"20": r["son"], "10": r["yil"], "5": r["gecen"]}

    def indir(no):
        inen.append(no)
        return copy.deepcopy(sayfa[no])
    sor = lambda a, b: hepsi if a <= date(2026, 11, 5) <= b else []
    d = kd.topla(["AAA"], yol, date(2026, 12, 22), sor=sor, indir=indir)
    assert set(d) == {"AAA"} and "AAB" in kd.depo_oku(yol)["liste"] and d["AAA"]["yil"] and d["AAA"]["gecen"] and sorted(inen) == ["10", "20", "5"]

    def kapali(a, b):
        raise OSError("KAP kapalı")
    d = kd.topla(["AAA"], yol, date(2026, 12, 23), sor=kapali, indir=indir)
    assert d["AAA"]["son"]["kum"]["net"] == 90e6 and len(inen) == 3   # depodan, yeniden indirilmedi


def test_kapi_liste_ve_sepet(monkeypatch):
    from src import canli_takip as ct, tarama
    df = pd.DataFrame({"kod": list("ABCD"), "skor": [4.5, 4.4, 4.3, 4.2], "tedbir": False, "spekulatif": False, "bolum": "BIST 100",
                       "veri_durumu": [kd.BOS, kd.TUTUYOR, kd.KAPTAN, None], "veri_notu": ""})
    assert list(tarama.haftalik_secim(df, {})[0]["kod"]) == ["B", "C"]
    assert not tarama.veri_engeli(df.drop(columns="veri_durumu")).any()
    csv = pd.DataFrame({"veri_durumu": [kd.TUTMUYOR, kd.TUTUYOR], "veri_notu": ["satış 1 / KAP 2", ""]}, index=["B", "C"])
    kalan, cikan = ct.veri_ayir(df, kd.engelliler(csv))
    assert "B" not in set(kalan["kod"]) and cikan == {"B": "satış 1 / KAP 2"}
    assert kd.engelliler(pd.DataFrame({"fk": [1]})) == {}


def test_gunluk_hesap_yoksa_hicbir_hisse_dogrulanmis_sayilmaz():
    ev = pd.DataFrame({"fk": [5.0, 6.0]}, index=["A", "B"])
    assert set(o.evrene_uygula(ev, None)["veri_durumu"]) == {kd.OKUNAMADI}
    h = pd.DataFrame({"son_ceyrek": ["2026Q3"], "fk": [4.0], "veri_durumu": [kd.TUTUYOR]}, index=["A"])
    s = o.evrene_uygula(ev, h)["veri_durumu"]
    assert s["A"] == kd.TUTUYOR and s["B"] == kd.OKUNAMADI


def test_bos_bilancoda_bayrak_kaptan_kap_yoksa_hisse_bos_sayilir():
    from src import tarama
    satir = pd.Series({"veri_durumu": kd.TUTUYOR, "kap_bayrak": "Brüt marj kırılması (x)"})
    m = {"kirmizi_bayraklar": []}
    tarama._kap_bayraklari(m, {}, satir)
    assert m["kirmizi_bayraklar"] == ["Brüt marj kırılması (x)"]
    m = {"kirmizi_bayraklar": ["kaynaktan"]}
    tarama._kap_bayraklari(m, {"dolu": True}, satir)
    assert m["kirmizi_bayraklar"] == ["kaynaktan"]
    tarama._kap_bayraklari(m, {}, pd.Series({"veri_durumu": kd.OKUNAMADI, "kap_bayrak": float("nan")}))
    assert m["veri_durumu"] == kd.BOS


def test_baska_nitelikteki_yil_sonu_raporu_ancak_rakami_baglanirsa():
    """TRALT, JANTS: yıl sonu raporu "Konsolide Olmayan", yeni rapor konsolide; açılış özkaynağı aynıysa aynı tabandır."""
    r = _rapor()
    rap = {"10": [2025, 4, "2026-03-10"], "20": [2026, 3, "2026-11-05"]}
    for oz, beklenen in ((800e6, True), (650e6, False)):
        yil = {**r["yil"], "nitelik": "Konsolide Olmayan", "bil": _bil(oz)}
        x = kd.rapor_sec(rap, lambda no: copy.deepcopy({"10": yil, "20": r["son"]}[no]))
        assert bool(x["yil"]) is beklenen


def test_ara_donem_bilancosu_ve_ozel_hesap_yili():
    assert kd._takvim("2026-08-31") == (2026, 3) and kd._takvim("2026-10-31") == (2026, 3) and kd._takvim("2026-01-31") == (2025, 4)
    r = _rapor()
    r["son"]["bil0"] = _bil(800e6 * K3 * 1.01)                       # şirketin kendi çevirdiği yıl sonu: çarpan ondan ölçülür
    assert kd._yil_carpani(r) == pytest.approx(K3 * 1.01)
    r["son"]["bil0"] = _bil(800e6 * K3 * 1.2)                        # düzeltilmiş rapor: TÜFE modeli
    assert kd._yil_carpani(r) == pytest.approx(K3)


def test_kilitli_kural_kap_duzeltmesini_gormez(monkeypatch):
    """L2 ve Q (2027 ileri kaydı) verisi değişmez; canlı listenin düşen bıçak kontrolü KAP kârını kullanır."""
    df = pd.DataFrame({"veri_durumu": [kd.KAPTAN], "kap_kar_degisim": [-0.4]}, index=["EKGYO"])
    monkeypatch.setattr(o, "oku", lambda *a, **k: df)
    assert _KAR("EKGYO") == (True, -0.4) and _KAR("THYAO") == (False, None)
    with kd.kilitli_kural():
        assert _KAR("EKGYO") == (False, None)
    assert _KAR("EKGYO") == (True, -0.4)


def test_ilk_depo_okunur():
    d = kd.depo_oku(kd.KOK / "config" / "kap_rapor_ilk.json.gz")
    assert len(d["rapor"]) > 550 and "tarih" not in d and d["rapor"]["THYAO"]["son"]["bitis"] >= "2026-09-30"
