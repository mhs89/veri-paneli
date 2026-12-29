"""4 Ocak 2027 ilk karar kaydından önce kapatılan dört açık (22.12.2026): eksik veride hedef yazılmaz, sıra
tarama -> dengeleme -> kayıt, yedek koşu eksik sektörü tamamlar, Ocak dengelemesi Aralık TÜFE'sini bekler."""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src import birlesik_strateji as bs
from src import ileri_kayit as ik

KOK = Path(__file__).resolve().parent.parent
ARALIK8 = {"tarih": "2026-12-08", "mod": "birlesik", "reel_faiz": 0.059,
           "dagilim": {"hisse": 0.4, "altin": 0.2, "fon": 0.4}, "hisseler": [{"kod": "ESKI", "fiyat": 10.0}],
           "fiyatlar": {"BIST100": 100.0, "altin": 1.0, "fon": 1.0}, "fon_kodu": "Katılım fonu (PPK)", "not": ""}


def _gun(y, a, g):
    class Sahte(date):
        @classmethod
        def today(cls):
            return cls(y, a, g)
    return Sahte


def _borsapy(monkeypatch, faiz=36.0, tufe=(("2026-11-01", 31.0), ("2026-12-01", 30.0))):
    """borsapy'nin faiz ve TÜFE kaynakları; None = kaynak yanıt vermiyor."""
    import borsapy as bp

    class T:
        def history(self, *a, **k):
            if faiz is None:
                raise ConnectionError("yok")
            return pd.DataFrame({"lending": [faiz]}, index=[pd.Timestamp("2026-12-10")])

    class E:
        def tufe(self, *a, **k):
            if tufe is None:
                raise ConnectionError("yok")
            return pd.DataFrame({"YearlyInflation": [v for _, v in tufe]}, index=pd.to_datetime([t for t, _ in tufe]))
    monkeypatch.setattr(bp, "TCMB", T)
    monkeypatch.setattr(bp, "Inflation", E)


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    """bs.main'i geçici klasörde, sahte fiyatla koşturur. Haftanın listesi 4 Ocak'ta dondurulmuş."""
    from src import canli_takip, tms29

    klasor, takip = tmp_path / "data" / "birlesik", tmp_path / "data" / "takip"
    klasor.mkdir(parents=True)
    takip.mkdir(parents=True)
    (tmp_path / "raporlar").mkdir()
    (klasor / "dengeleme_2026-12-08.json").write_text(json.dumps(ARALIK8), encoding="utf-8")
    (takip / "liste_2027-01-04.csv").write_text("kod,skor\nYENI,4.5\n", encoding="utf-8")
    monkeypatch.setattr(bs, "KLASOR", klasor)
    monkeypatch.setattr(bs, "RAPOR", tmp_path / "raporlar" / "birlesik_son.md")
    monkeypatch.setattr(canli_takip, "KLASOR", takip)
    monkeypatch.setattr(canli_takip.listeler, "__defaults__", (takip,))
    monkeypatch.setattr(tms29, "yukle", lambda *a: True)
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
    idx = pd.date_range("2026-01-02", "2027-01-01", freq="W-FRI")
    kap = pd.DataFrame({"ESKI": 11.0, "YENI": 20.0}, index=idx)
    s = lambda v: pd.Series(v, index=idx)
    monkeypatch.setattr(bs, "veri_topla", lambda: (kap, s(110.0), {"YENI"}, s(1.1), s(1.05), "Katılım fonu (PPK)", {}))
    puan = pd.Series({"YENI": 4.5})
    monkeypatch.setattr(bs, "hedef_olustur", lambda k, e, b, t, reel, bugun, takip=None: (
        ["YENI"], puan, bs.DAGILIM[bs.rejim(reel)], ["YENI"], puan))
    monkeypatch.setattr(bs, "date", _gun(2027, 1, 4))
    return klasor


# ------------------------------------------------ 1. eksik veri
@pytest.mark.parametrize("eksik", [{"faiz": None}, {"tufe": None}, {"faiz": None, "tufe": None}])
def test_veri_yoksa_hedef_yazilmaz_ve_is_kirmizi(ortam, monkeypatch, eksik):
    _borsapy(monkeypatch, **eksik)
    kod = bs.main()
    assert [p.name for p in ortam.glob("dengeleme_*.json")] == ["dengeleme_2026-12-08.json"]
    assert json.loads((ortam / "dengeleme_2026-12-08.json").read_text(encoding="utf-8")) == ARALIK8  # eskiye dokunulmaz
    assert bs.hedef(ortam)["dagilim"]["hisse"] == 0.4 and kod == 1


def test_fon_fiyati_yoksa_dengeleme_yapilmaz(ortam, monkeypatch):
    """29.12.2026 provası "EKSİK: fon fiyatı": fiyatsız dengeleme fonu 0 getiriyle sayardı; beklenir, iş kırmızı."""
    _borsapy(monkeypatch)
    idx = pd.date_range("2026-01-02", "2027-01-01", freq="W-FRI")
    kap = pd.DataFrame({"ESKI": 11.0, "YENI": 20.0}, index=idx)
    s = lambda v: pd.Series(v, index=idx)
    monkeypatch.setattr(bs, "veri_topla", lambda: (kap, s(110.0), {"YENI"}, s(1.1), None, None, {}))
    assert bs.main() == 1
    assert [p.name for p in ortam.glob("dengeleme_*.json")] == ["dengeleme_2026-12-08.json"]
    d = json.loads((ortam / "durum.json").read_text(encoding="utf-8"))
    assert d["durum"] == "bekliyor" and "fon" in d["neden"]


def test_yedek_kaynak_evds(ortam, monkeypatch):
    from src import evds
    _borsapy(monkeypatch, faiz=None, tufe=None)
    monkeypatch.setattr(evds, "politika_faizi_yedek", lambda *a, **k: 0.36)
    monkeypatch.setattr(evds, "tufe_yillik_yedek", lambda *a, **k: (pd.Timestamp("2026-12-31"), 0.30))
    assert bs.main() == 0
    h = bs.hedef(ortam)
    assert h["tarih"] == "2027-01-04" and h["dagilim"]["hisse"] == 0.4 and h["veri_kaynagi"] == "faiz EVDS, TÜFE EVDS"


def test_yedek_kaynak_hesabi():
    """EVDS yıllık TÜFE aylık endeksten, politika faizi son değerden; oranlar ondalık."""
    from src import evds

    def indir(adres, k):
        if evds.MAKRO["tufe"][0] in adres:
            return {"items": [{"Tarih": f"{2025 + i // 12}-{i % 12 + 1}", "TP_TUKFIY2025_GENEL": str(100 + i)} for i in range(24)]}
        if evds.MAKRO_ARSIV["tufe"] in adres:
            return {"items": []}
        return {"items": [{"Tarih": "10-12-2026", evds.POLITIKA_YEDEK.replace(".", "_"): "36"},
                          {"Tarih": "11-12-2026", evds.POLITIKA_YEDEK.replace(".", "_"): None}]}
    ay, t = evds.tufe_yillik_yedek(indir=indir)
    assert ay.to_period("M") == pd.Period("2026-12") and abs(t - (123 / 111 - 1)) < 1e-9
    assert evds.politika_faizi_yedek(indir=indir) == 0.36


def test_ekranda_eksik_veri_normal_gorunmez():
    assert bs.ne_olursa(None)["simdi"] is None
    import streamlit_app as sa
    m = sa._reel_faiz_nedeni({"reel_faiz": None, "dagilim": {"hisse": 0.6}})
    assert "alınamadı" in m and "varsayılan" not in m


# ------------------------------------------------ 4. Aralık TÜFE'si beklenir
def test_aralik_tufesi_gelmeden_dengeleme_yapilmaz(ortam, monkeypatch):
    kasim = (("2026-10-01", 32.0), ("2026-11-01", 30.08))
    _borsapy(monkeypatch, tufe=kasim)
    assert bs.main() == 0                                   # açıklama günü: beklemek hata değil
    assert len(list(ortam.glob("dengeleme_*.json"))) == 1
    d = json.loads((ortam / "durum.json").read_text(encoding="utf-8"))
    assert d["durum"] == "bekliyor" and "Aralık 2026" in d["neden"]
    monkeypatch.setattr(bs, "date", _gun(2027, 1, 6))       # açıklama günü geçti, veri hâlâ yok: kırmızı
    assert bs.main() == 1 and len(list(ortam.glob("dengeleme_*.json"))) == 1


def test_kullanilan_enflasyon_ayi_kayda_gecer(ortam, monkeypatch):
    _borsapy(monkeypatch, tufe=(("2026-11-01", 30.08), ("2026-12-01", 31.5)))
    assert bs.main() == 0
    h = bs.hedef(ortam)
    assert h["tufe_ay"] == "2026-12" and abs(h["reel_faiz"] - 0.045) < 1e-9 and h["dagilim"]["hisse"] == 0.6
    assert json.loads((ortam / "durum.json").read_text(encoding="utf-8"))["durum"] == "tamam"
    assert "Aralık 2026" in bs.RAPOR.read_text(encoding="utf-8")


def test_kural_her_dengelemede_onceki_ay():
    from src import dengeleme_kosulu as dk
    assert dk.beklenen_ay(date(2027, 1, 4)) == "2026-12" and dk.beklenen_ay(date(2027, 7, 5)) == "2027-06"
    assert dk.aciklama_gunu("2026-12") == date(2027, 1, 4)
    assert dk.aciklama_gunu("2030-06") == date(2030, 7, 5)   # takvimde yoksa ayın 5'i


# ------------------------------------------------ 2. sıra: tarama -> dengeleme -> kayıt
def test_bu_haftanin_listesi_yoksa_dengeleme_yapilmaz(ortam, monkeypatch, tmp_path):
    _borsapy(monkeypatch)
    y = tmp_path / "data" / "takip"
    (y / "liste_2027-01-04.csv").rename(y / "liste_2026-12-28.csv")
    assert bs.main() == 1 and len(list(ortam.glob("dengeleme_*.json"))) == 1


@pytest.fixture
def kayit_ortami(ortam, tmp_path, monkeypatch):
    """ik.main'i geçici klasörde koşturur; Aralık kaydı var, Ocak kaydı yok."""
    import borsapy as bp
    from src import esit_agirlik, evren, ileri_olcum, kagit_test_sepeti
    from src import resmi_veri, tms29
    from src import toplam_getiri as tg

    monkeypatch.setattr(resmi_veri, "duzeltme_hazir", lambda *a: True)      # kendi testi: tests/test_resmi_veri.py
    monkeypatch.setattr(tms29, "yukle", lambda *a: tms29.ayarla({"2026Q3": 1.0}, "sahte") or True)
    klasor = tmp_path / "data" / "ileri_kayit"
    klasor.mkdir(parents=True)
    tum = {ad: ["A"] for ad in ik.LISTELER}
    (klasor / "kayit_2026-12-10.json").write_text(json.dumps(
        {"tarih": "2026-12-10", "hafta": "2026-12-04", "listeler": tum, "evren": ["A", "B"]}), encoding="utf-8")
    monkeypatch.setattr(ik, "KLASOR", klasor)
    monkeypatch.setattr(ik.kayitlar, "__defaults__", (klasor,))
    monkeypatch.setattr(ik, "KOK", tmp_path)
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 4))

    class Endeks:
        def __init__(self, *a):
            self.components = [{"symbol": "A"}, {"symbol": "B"}]
    monkeypatch.setattr(bp, "Index", Endeks)
    idx = pd.date_range("2026-01-02", "2027-01-01", freq="W-FRI")
    s = pd.Series(np.linspace(100, 110, len(idx)), index=idx)
    fiyat = {k: pd.DataFrame({"Close": s, "Volume": 1.0}) for k in ("A", "B")}
    monkeypatch.setattr(tg, "uzun_veri_toplam", lambda *a: (fiyat, s, s, {}, None))
    monkeypatch.setattr(ik, "takip_son", lambda gun: ["A"])
    monkeypatch.setattr(ik, "m2_sec", lambda *a: ["B"])
    monkeypatch.setattr(ik, "mali_kapsama", lambda ev, g: len(ev), raising=False)

    def ekle(k, gun, *a):
        eksik = [ad for ad in ik.LISTELER[3:] if ad not in k["listeler"]]
        k["listeler"].update({ad: ["B"] for ad in eksik})
        return bool(eksik)
    monkeypatch.setattr(ik, "izlemeyi_ekle", ekle)
    monkeypatch.setattr(ik, "dagilim_satiri", lambda *a: {"kural": "D"})
    monkeypatch.setattr(ik, "y_satiri", lambda *a: {"kural": "Y"})
    monkeypatch.setattr(ik, "y_hisseleri", lambda *a: [])
    monkeypatch.setattr(evren, "sektor_haritasi", lambda *a, **k: {"A": "Banka", "B": "Enerji", "YENI": "Gıda", "ESKI": "Gıda"})
    monkeypatch.setattr(ileri_olcum, "yaz", lambda *a: [])      # ayrı testi var; ağa çıkıyor
    monkeypatch.setattr(esit_agirlik, "havuz", lambda: {"bist30": ["A"], "diger": ["B"]})
    monkeypatch.setattr(kagit_test_sepeti, "secim", lambda gun, *a: {
        "secim": gun.isoformat(), "hafta": "2027-01-01", "hisseler": {"A": 0.1}, "fonda": 0.9, "skor": {"A": 3.6},
        "havuz": {"likit30": ["A"], "diger": ["B"]}, "sektor": {"A": "Banka", "B": "Enerji"}})
    return klasor


def _oku(klasor, ad):
    return json.loads((klasor / ad).read_text(encoding="utf-8"))


def test_kayit_dengelemeden_once_yazilmaz(kayit_ortami):
    ik.main()
    assert [p.name for p in kayit_ortami.glob("kayit_*")] == ["kayit_2026-12-10.json"]


def test_zincir_yeni_sepeti_kaydeder(kayit_ortami, monkeypatch):
    _borsapy(monkeypatch)
    assert bs.main() == 0 and ik.main() == 0
    k = _oku(kayit_ortami, "kayit_2027-01-04.json")
    assert k["listeler"]["Sepet"] == ["YENI"]
    assert k["dengeleme"] == {"tarih": "2027-01-04", "tufe_ay": "2026-12", "bekliyor": False}
    assert k["sektor"]["A"] == "Banka" and k["esit_havuz"]


def test_tufe_cok_gecikirse_kayit_ayin_15inde_eldeki_sepetle(kayit_ortami, monkeypatch):
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 15))
    ik.main()
    k = _oku(kayit_ortami, "kayit_2027-01-15.json")
    assert k["listeler"]["Sepet"] == ["ESKI"] and k["dengeleme"]["bekliyor"] is True


def test_is_akislari_ayni_sirada():
    def adimlar(d, is_):
        z = yaml.safe_load((KOK / ".github" / "workflows" / d).read_text(encoding="utf-8"))
        return z["jobs"][is_], [str(a.get("run", "")) for a in z["jobs"][is_]["steps"]]

    def sira(run, m):
        return next(i for i, r in enumerate(run) if r.strip() == f"python -m src.{m}")
    h, hr = adimlar("haftalik.yml", "tarama")
    a, ar = adimlar("ileri_kayit.yml", "ileri-kayit")
    assert sira(hr, "tarama") < sira(hr, "birlesik_strateji")
    assert sira(ar, "tarama") < sira(ar, "birlesik_strateji") < sira(ar, "ileri_kayit")
    for is_, r in ((h, hr), (a, ar)):   # hata yutulmaz, yedek kaynağın anahtarı var, iki iş aynı anda yazmaz
        ad = is_["steps"][sira(r, "birlesik_strateji")]
        assert not ad.get("continue-on-error") and "EVDS_API_KEY" in ad["env"]
        assert is_["concurrency"]["group"] == "canli-zincir" and is_["concurrency"]["cancel-in-progress"] is False
    prova = yaml.safe_load((KOK / ".github/workflows/ileri_kayit.yml").read_text(encoding="utf-8"))["jobs"]["prova"]
    assert not any("kisisel-kaydet" in str(s.get("uses", "")) or "git push" in str(s.get("run", "")) for s in prova["steps"])


def test_zincir_durumu(tmp_path):
    from src import dengeleme_kosulu as dk

    for ad in ("birlesik", "takip", "ileri_kayit"):
        (tmp_path / "data" / ad).mkdir(parents=True)
    (tmp_path / "data/birlesik/dengeleme_2026-12-08.json").write_text(json.dumps(ARALIK8), encoding="utf-8")
    (tmp_path / "data/takip/liste_2026-12-28.csv").write_text("kod\nA\n", encoding="utf-8")
    d = dk.zincir_durumu(date(2027, 1, 4), tmp_path)
    assert d == {"tarama": True, "dengeleme": True, "kayit": True}
    assert not any(dk.zincir_durumu(date(2027, 1, 3), tmp_path).values())       # ayın 4'ünden önce iş yok
    (tmp_path / "data/takip/liste_2027-01-04.csv").write_text("kod\nA\n", encoding="utf-8")
    assert not dk.zincir_durumu(date(2027, 1, 5), tmp_path)["tarama"]
    (tmp_path / "data/birlesik/dengeleme_2027-01-05.json").write_text(json.dumps({**ARALIK8, "tarih": "2027-01-05"}), encoding="utf-8")
    kayit = {"tarih": "2027-01-05", "hafta": "2027-01-01", "evren": ["A"], "sektor": {"A": "Banka"}, "esit_havuz": {}, "test_sepeti": {},
             "listeler": {ad: ["A"] for ad in ik.LISTELER}}
    yol = tmp_path / "data/ileri_kayit/kayit_2027-01-05.json"
    yol.write_text(json.dumps(kayit), encoding="utf-8")
    assert not any(dk.zincir_durumu(date(2027, 1, 7), tmp_path).values())       # hepsi tamam: iş hemen çıkar
    assert dk.zincir_durumu(date(2027, 1, 6), tmp_path)["kayit"]                # 4'ü ve 6'sı her ay koşar (eskisi gibi)
    yol.write_text(json.dumps({**kayit, "sektor": {}}), encoding="utf-8")
    assert dk.zincir_durumu(date(2027, 1, 7), tmp_path)["kayit"]                # eksik kayıt: yeniden dene
    assert dk.zincir_durumu(date(2027, 2, 4), tmp_path) == {"tarama": False, "dengeleme": False, "kayit": True}


# ------------------------------------------------ 3. yedek koşu sektör bilgisini tamamlar
def test_yedek_kosu_eksik_sektoru_tamamlar(kayit_ortami, monkeypatch):
    from src import evren
    _borsapy(monkeypatch)
    bs.main()
    monkeypatch.setattr(ik, "izlemeyi_ekle", lambda *a: (_ for _ in ()).throw(TimeoutError("yarıda kaldı")))
    with pytest.raises(TimeoutError):
        ik.main()
    assert not _oku(kayit_ortami, "kayit_2027-01-04.json").get("sektor")
    monkeypatch.setattr(ik, "izlemeyi_ekle", lambda *a: False)
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 6))
    ik.main()
    k = _oku(kayit_ortami, "kayit_2027-01-04.json")
    assert k["sektor"] == {"A": "Banka", "B": "Enerji", "YENI": "Gıda"}
    # dolu olan değişmez, yalnız eksik kod eklenir
    k["sektor"] = {"A": "Banka"}
    (kayit_ortami / "kayit_2027-01-04.json").write_text(json.dumps(k), encoding="utf-8")
    monkeypatch.setattr(evren, "sektor_haritasi", lambda *a, **kw: {"A": "BAŞKA", "B": "Enerji"})
    ik.main()
    assert _oku(kayit_ortami, "kayit_2027-01-04.json")["sektor"] == {"A": "Banka", "B": "Enerji"}


def test_gecmis_kayda_sektor_yazilmaz(kayit_ortami):
    ik.main()   # 10 Aralık kaydı 3 günden eski
    assert "sektor" not in _oku(kayit_ortami, "kayit_2026-12-10.json")


# ------------------------------------------------ prova ve Temmuz karşılaştırması
def test_prova_hicbir_kayda_yazmaz(kayit_ortami, monkeypatch, tmp_path):
    from src import evds, prova
    _borsapy(monkeypatch, tufe=(("2026-11-01", 30.08),))
    monkeypatch.setattr(prova, "date", _gun(2026, 12, 29))
    monkeypatch.setattr(prova, "OZET", tmp_path / "ozet.txt")
    monkeypatch.setattr(evds, "politika_faizi_yedek", lambda *a, **k: 0.36)
    monkeypatch.setattr(evds, "tufe_yillik_yedek", lambda *a, **k: (pd.Timestamp("2026-11-30"), 0.3008))
    monkeypatch.setattr(ik, "mali_kapsama", lambda ev, g: len(ev))
    monkeypatch.setattr(ik, "kayit_kur", lambda gun, *a: {
        "tarih": gun.isoformat(), "hafta": "2026-12-25", "evren": ["A", "B"],
        "listeler": {ik.LISTELER[0]: ["A"], ik.LISTELER[1]: [], ik.LISTELER[2]: ["B"]}})
    monkeypatch.setattr(bs, "sektor_haritasi_guvenli", lambda: {"YENI": "Gıda"})
    monkeypatch.setattr(bs, "veri_topla", lambda f=bs.veri_topla: (*f()[:2], {f"B{i}" for i in range(30)}, *f()[3:]))
    once = {p: p.read_bytes() for p in (tmp_path / "data").rglob("*") if p.is_file()}
    prova.main()
    assert {p: p.read_bytes() for p in (tmp_path / "data").rglob("*") if p.is_file()} == once
    m = (tmp_path / "ozet.txt").read_text(encoding="utf-8")
    assert "SONUÇ: hepsi dolu" in m and "Mali veri: evrendeki" in m, m
    assert "04.01.2027 dengelemesi Aralık 2026 TÜFE'sini bekler" in m and "eldeki Kasım 2026" in m
    assert "Test sepeti (kâğıtta): 1 hisse" in m and "Fiyatı inmeyen hisse: 0, çok işlem görenlerden 0." in m
    assert "YENI" not in m and "ESKI" not in m      # özet herkese açık: hisse kodu yok


def test_test_sepeti_ayri_alanda_ve_hatasi_kaydi_bozmaz(kayit_ortami, monkeypatch):
    from src import dengeleme_kosulu as dk
    from src import kagit_test_sepeti as kts
    _borsapy(monkeypatch)
    bs.main()
    asil = kts.secim
    monkeypatch.setattr(kts, "secim", lambda *a: (_ for _ in ()).throw(TimeoutError("kaynak yok")))
    assert ik.main() == 1                                       # öbür listeler yazılır, iş kırmızı: yedek koşu tamamlar
    k = _oku(kayit_ortami, "kayit_2027-01-04.json")
    assert "test_sepeti" not in k and dk.kayit_eksikleri(k) == ["test sepeti"]
    monkeypatch.setattr(kts, "secim", asil)
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 6))
    assert ik.main() == 0
    y = _oku(kayit_ortami, "kayit_2027-01-04.json")
    assert y.pop("test_sepeti")["hisseler"] == {"A": 0.1} and y == k     # kilitli listeler ve öbür alanlar aynı
    izleme = json.loads((ik.KOK / "raporlar" / "izleme.json").read_text(encoding="utf-8"))
    assert izleme["kurallar"][-1]["kural"] == izleme["hisseler"][-1]["kural"] == "Test sepeti (kâğıtta)"
    assert all(d["kural"] != "Test sepeti (kâğıtta)" for d in izleme["on_kayit_2027"])


def test_temmuzda_geride_kalan_sepet_kapanmaz(ortam, monkeypatch):
    """8 Aralık kuralı Temmuz'da gerideyse sepeti kalıcı kapatıyordu; artık yalnız bilgi (Mustafa 22.12.2026)."""
    from src import canli_takip
    _borsapy(monkeypatch, tufe=(("2027-06-01", 28.0),))
    monkeypatch.setattr(bs, "date", _gun(2027, 7, 5))
    monkeypatch.setattr(canli_takip, "listeler", lambda *a: {date(2027, 7, 5): pd.DataFrame({"kod": ["YENI"]})})
    monkeypatch.setattr(bs, "toplam_deger", lambda *a: {"strateji": 1.05, "sabit": 1.30, "bist100": 1.4})
    assert bs.main() == 0
    h = bs.hedef(ortam)
    assert h["mod"] == "birlesik" and [x["kod"] for x in h["hisseler"]] == ["YENI"] and "Ocak 2028" in h["not"]


def test_kagit_strateji_beklemeyi_ve_nedenini_yazar(ortam, monkeypatch):
    from datetime import datetime

    import streamlit_app as sa
    _borsapy(monkeypatch, tufe=(("2026-11-01", 30.08),))
    bs.main()

    class Saat(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 4, 9, 0, tzinfo=tz)
    yazilan = []
    monkeypatch.setattr(sa, "datetime", Saat)
    monkeypatch.setattr(sa.st, "markdown", lambda m, **k: yazilan.append(m))
    monkeypatch.setattr(sa.st, "caption", lambda m, **k: yazilan.append(m))
    sa.strateji_dagilimi({"kapi": {"rejim": "yukselis", "fark": 0.05}})
    m = " ".join(yazilan)
    assert "Aralık 2026 TÜFE'si bekleniyor" in m and "08.12" in m or "8 Aralık" in m
    assert "%40" in m and "%60" not in m


# ------------------------------------------------ provada bulunan beşinci açık: tek eksik çeyrek
def test_tek_eksik_ceyrek_arsive_girer(tmp_path):
    """Arşivde yalnız son çeyrek eksikse istek tek dönemlik oluyordu; İş Yatırım 4'ten az dönemde boş tablo döner, çeyrek
    hiç gelmiyordu (22.12.2026 provası: 100 hissenin 91'inde 2026Q3 yoktu, M2 ve Q eksik veriyle seçiliyordu)."""
    from borsapy._providers.isyatirim import get_isyatirim_provider
    from src import temel_test as tt

    carpan = 1.0

    def getir(kod, donemler, grup):
        satir = {"itemDescTr": "Satış Gelirleri", **{f"value{i}": carpan * p for i, (_, p) in enumerate(donemler, 1)}}
        return get_isyatirim_provider()._parse_financial_response({"value": [satir] if len(donemler) == 4 else []}, donemler)
    tt.mali_veri("X", [(2025, 3), (2025, 4), (2026, 1), (2026, 2)], getir=getir, arsiv=tmp_path)
    carpan = 100.0      # kaynak eski dönemleri sonradan yeniden yazar
    v = tt.mali_veri("X", [(2025, 3), (2025, 4), (2026, 1), (2026, 2), (2026, 3)], getir=getir, arsiv=tmp_path)
    assert v["satis"] == {"2025Q3": 9.0, "2025Q4": 12.0, "2026Q1": 3.0, "2026Q2": 6.0, "2026Q3": 900.0}  # eskiler ezilmez
    assert "2026Q3" in v["_ceyrekler"]


def test_mali_veri_eksikken_kayit_yazilmaz(kayit_ortami, monkeypatch):
    _borsapy(monkeypatch)
    bs.main()
    monkeypatch.setattr(ik, "mali_kapsama", lambda ev, g: 1)          # 2 hissenin 1'i
    assert ik.main() == 1 and not list(kayit_ortami.glob("kayit_2027*"))
    monkeypatch.setattr(ik, "mali_kapsama", lambda ev, g: 2)
    assert ik.main() == 0 and list(kayit_ortami.glob("kayit_2027*"))


# ------------------------------------------------ fiyatı inmeyen hisse (23.12.2026, config/ileri_kayit_2027_fiyat.yaml)
def _inmeyen(monkeypatch, kodlar, hacim=None):
    """Kaynak bu hisseleri yeniden istenmesine rağmen vermedi."""
    from src import evren, fiyat_tamamla
    monkeypatch.setattr(fiyat_tamamla, "tamamla", lambda *a: kodlar)

    def ev(**k):
        if hacim is None:
            raise TimeoutError
        return pd.DataFrame({"hacim_3a_mn_usd": hacim})
    monkeypatch.setattr(evren, "evren_verisi", ev)


BUYUK = pd.Series(range(500, 300, -1), index=[f"X{i}" for i in range(200)], dtype=float)


def test_cok_islem_goren_hisse_eksikse_kayit_ertesi_gune_kalir(kayit_ortami, monkeypatch):
    from src import dengeleme_kosulu as dk
    from src import fiyat_tamamla
    _borsapy(monkeypatch)
    bs.main()
    _inmeyen(monkeypatch, ["X5"], BUYUK)
    assert ik.main() == 1 and not list(kayit_ortami.glob("kayit_2027*"))
    kok = kayit_ortami.parent.parent.parent
    assert dk.zincir_durumu(date(2027, 1, 5), kok)["kayit"]                 # ertesi günkü zamanlayıcı koşusu yeniden dener
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 5))
    monkeypatch.setattr(fiyat_tamamla, "tamamla", lambda *a: [])
    assert ik.main() == 0
    dosya = [p.name for p in kayit_ortami.glob("kayit_2027*")]
    k = _oku(kayit_ortami, "kayit_2027-01-05.json")
    assert dosya == ["kayit_2027-01-05.json"] and k["fiyati_inmeyen"] == [] and k["hafta"] == "2027-01-01"
    assert k["test_sepeti"]["secim"] == "2027-01-05"
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 6))                       # yedek koşu ikinci kayıt yazmaz, yazılanı değiştirmez
    assert ik.main() == 0
    assert [p.name for p in kayit_ortami.glob("kayit_2027*")] == dosya and _oku(kayit_ortami, dosya[0]) == k


def test_ayin_15inde_eldekiyle_yazilir_eksik_adiyla_gorunur(kayit_ortami, monkeypatch):
    _borsapy(monkeypatch)
    bs.main()
    _inmeyen(monkeypatch, ["X5", "X190"], BUYUK)
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 14))
    assert ik.main() == 1 and not list(kayit_ortami.glob("kayit_2027*"))
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 15))
    assert ik.main() == 0
    assert _oku(kayit_ortami, "kayit_2027-01-15.json")["fiyati_inmeyen"] == ["X190", "X5"]
    assert "Fiyatı inmeyen 2 hisse var (1 tanesi" in (ik.KOK / "raporlar" / "ileri_kayit_ozet.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("kod,hacim,erteler", [("X190", BUYUK, False), ("X190", None, True), ("B", BUYUK, True)])
def test_hangi_eksik_kaydi_erteler(kayit_ortami, monkeypatch, kod, hacim, erteler):
    """Az işlem gören ertelemez; hacim okunamazsa ya da hisse son kaydın evrenindeyse erteler."""
    _borsapy(monkeypatch)
    bs.main()
    _inmeyen(monkeypatch, [kod], hacim)
    assert ik.main() == int(erteler) and bool(list(kayit_ortami.glob("kayit_2027*"))) != erteler


def test_yarim_kalan_kayda_eksik_fiyatla_izleme_listesi_eklenmez(kayit_ortami, monkeypatch):
    _borsapy(monkeypatch)
    bs.main()
    ekle = ik.izlemeyi_ekle
    monkeypatch.setattr(ik, "izlemeyi_ekle", lambda *a: (_ for _ in ()).throw(TimeoutError("yarıda kaldı")))
    with pytest.raises(TimeoutError):
        ik.main()
    monkeypatch.setattr(ik, "izlemeyi_ekle", ekle)
    monkeypatch.setattr(ik, "date", _gun(2027, 1, 5))
    _inmeyen(monkeypatch, ["X5"], BUYUK)
    assert ik.main() == 1
    assert not any(a.startswith("L2") for a in _oku(kayit_ortami, "kayit_2027-01-04.json")["listeler"])


def test_reddedilen_fiyat_yeniden_istenir(monkeypatch):
    import sys
    import types

    from src import fiyat_tamamla as ft
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src import veri
    seri = pd.DataFrame({"Open": 10.0, "High": 10.0, "Low": 10.0, "Close": 10.0, "Volume": 5.0}, index=pd.bdate_range("2025-01-01", periods=300))
    say: dict = {}
    monkeypatch.setitem(sys.modules, "borsapy", types.SimpleNamespace(Ticker=lambda k: k))

    def tarihce(nesne, bas, ad):
        if isinstance(nesne, str):
            say[ad] = say.get(ad, 0) + 1
            if ad == "HIC" or (ad == "GEC" and say[ad] < 3):
                raise ConnectionError("429")
            if ad in ("BOS", "YENI"):
                return seri.iloc[:0] if ad == "BOS" else seri.iloc[-50:]
        return seri
    monkeypatch.setattr(st, "uzun_tarihce", tarihce)
    monkeypatch.setattr(veri, "_standartlastir", lambda d: d)
    f = {"TAM": seri}
    katki = pd.DataFrame(index=pd.date_range("2025-01-03", periods=60, freq="W-FRI"))
    monkeypatch.setattr(tg, "tv_katkisi", lambda *a: pd.Series(0.02, index=katki.index[:1]))
    assert ft.tamamla(f, katki, ["TAM", "GEC", "HIC", "BOS", "YENI"], "2025-01-01", 3, 0.0) == ["BOS", "HIC"]
    assert set(f) == {"TAM", "GEC"} and f["GEC"]["Volume"].iloc[5] == 25 and katki["GEC"].sum() == pytest.approx(0.02)
    assert say == {"GEC": 3, "HIC": 3, "BOS": 3, "YENI": 1}      # inen ve yeni hisse bir daha istenmez
