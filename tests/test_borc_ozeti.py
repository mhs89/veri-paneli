"""src/borc_ozeti.py: borç bölümünün kısa durum özeti. Eşik sınırları, koşul cümleleri, çelişki, eksik veri."""
import pytest

from src import bilanco_analisti as ba, borc_kaynagi as bk, borc_ozeti as oz, hisse_ekrani as he
from test_borc_kaynagi import BUGUN, NETAS


def g(**ek):
    """Orta karar bir şirket (milyar TL); testler tek ölçüyü oynatır."""
    x = {"olculer": {"borc_favok": 2.0, "borc_favok0": 2.0, "ana_is_yon": "ayni"}, "net_borc": 20.0, "net_borc0": 20.0, "yuk_durum": "orta",
         "favok": 10.0, "favoksuz": False, "is12": 8.0, "net_faiz": 2.0, "kisa": 10.0, "brut": 25.0, "kasa": 5.0, "eksi": False,
         "t": {"is": 10.0, "sermaye": -2.0, "yatirim": -9.0, "faiz": -3.0, "ortak": 0.0, "diger_yatirim": 0.0, "artik": -1.0},
         "satis_mi": False, "sermaye_adi": "stoklar", "alacak": 4.0, "stok": 3.0, "ilk": "2024 sonundan",
         "yatirim": ("son 12 ayda", 6.0), "doviz_pay": None} | ek
    for k in ("net_borc", "net_borc0", "favok", "is12", "net_faiz", "kisa", "brut", "kasa", "alacak", "stok"):
        x[k] = None if x[k] is None else x[k] * 1e9
    x["t"] = x["t"] and {k: v * 1e9 for k, v in x["t"].items()}
    x["yatirim"] = x["yatirim"] and (x["yatirim"][0], x["yatirim"][1] * 1e9)
    return x


@pytest.mark.parametrize("yuk, vade, faiz, nakit, eksi, beklenen", [
    (0, 0, 0, False, False, "Rahat"), (0, 0, None, False, False, "Rahat"), (0, 0, 2, False, False, "İzlenmeli"), (2, 0, 0, False, False, "İzlenmeli"),
    (2, 2, 0, False, False, "Riskli"), (0, 2, 2, False, False, "Riskli"), (0, 0, 0, True, True, "Riskli"), (0, None, None, True, False, "Rahat"),
    (0, None, 0, False, False, None), (None, 0, 0, False, False, None), (2, None, 2, False, False, "Riskli")])
def test_duzey(yuk, vade, faiz, nakit, eksi, beklenen):
    assert oz.duzey(yuk, vade, faiz, nakit, eksi) == beklenen


@pytest.mark.parametrize("ek, olcu", [
    ({"kasa": 5, "is12": 5}, 0), ({"kasa": 4, "is12": 1}, 1), ({"kasa": 4, "is12": 0.9}, 2), ({"is12": None}, None), ({"is12": None, "kasa": 10}, 0)])
def test_vade_sinirlari(ek, olcu):
    assert oz.ozet(g(**ek))["olcu"]["vade"] == olcu


@pytest.mark.parametrize("faiz, olcu", [(10 / 3, 0), (3.4, 1), (10 / 1.5, 1), (6.7, 2), (-1, 0), (None, None)])
def test_faiz_sinirlari(faiz, olcu):
    assert oz.ozet(g(net_faiz=faiz))["olcu"]["faiz"] == olcu


def test_netas_riskli_ama_toparliyor():
    a = {"olculer": {"borc_favok": 3.7, "borc_favok0": 8.8, "ana_is_yon": "kara_gecti"}, "satirlar": [{"ad": "Borç yükü", "durum": "zayif"}]}
    b = bk.hesapla("NETAS", NETAS, "Teknoloji", bugun=BUGUN, analiz=a)
    o = b["ozet"]
    assert o["duzey"] == "Riskli" and o["bas"] == "Riskli ama toparlıyor"
    assert o["gidis"].lower().endswith("ana işi zarardan kâra geçti ve borç yükü azalıyor.")
    assert o["iyi"].startswith("8,6 milyar TL alacağını tahsil ederse")
    assert o["risk"].startswith("bir yılda ödeyeceği 3,1 milyar TL borcu") and "kasada 48" in o["risk"]


def test_gidis_ve_baglac():
    def bas(yon, f, f0, **ek):
        o = oz.ozet(g(olculer={"borc_favok": f, "borc_favok0": f0, "ana_is_yon": yon}, **ek))
        return o["bas"], o["gidis"]
    assert bas("dustu", 2.5, 2.0) == ("İzlenmeli, kötüleşiyor", "Ana iş kârı düşüyor ve borç yükü artıyor.")
    assert bas("artti", 2.5, 2.0) == ("İzlenmeli", "Ana iş kârı artıyor ama borç yükü artıyor.")
    assert bas("artti", 1.5, 2.0) == ("İzlenmeli ama toparlıyor", "Ana iş kârı artıyor ve borç yükü azalıyor.")
    assert bas("dustu", 1.0, 0.5, yuk_durum="iyi") == ("Rahat ama zayıflıyor", "Ana iş kârı düşüyor ve borç yükü artıyor.")
    assert oz.ozet(g(olculer={}))["gidis"] == ""


def test_iyiye_gider_en_buyuk_kaleme_bagli():
    assert oz.ozet(g())["iyi"] == "yatırımı kazanca dönüşürse; son 12 ayda 6,0 milyar TL harcadı"
    t = {"is": 5.0, "sermaye": -9.0, "yatirim": -1.0, "faiz": -1.0, "ortak": 0.0, "diger_yatirim": 0.0, "artik": -1.0}
    assert oz.ozet(g(t=t))["iyi"] == "3,0 milyar TL stokunu satıp paraya çevirirse"
    assert oz.ozet(g(t=t, satis_mi=True, sermaye_adi=bk.SATIS))["iyi"] == "4,0 milyar TL alacağını tahsil ederse"
    assert oz.ozet(g(t=t | {"is": -20.0}))["iyi"].startswith("ana işi nakit kazanmaya başlarsa; 2024 sonundan beri 20,0 milyar TL")
    assert oz.ozet(g(t=t | {"sermaye": 0.0, "ortak": -20.0}))["iyi"] is None        # belirgin sebep temettü: koşul uydurulmaz
    assert oz.ozet(g(t=None))["iyi"] is None


def test_riske_girer_en_agir_olcuye_bagli():
    assert "yenileyemezse" in oz.ozet(g(kasa=1, is12=1))["risk"]
    assert oz.ozet(g(favok=-1, yuk_durum="zayif"))["risk"] == "ana işi kazanca geçmeden borçlanmayı sürdürürse"
    assert oz.ozet(g(net_faiz=20))["risk"] == "kazancı artmazsa; FAVÖK'ü ödediği net faizin yalnız 0,5 katı"
    assert oz.ozet(g(yuk_durum="zayif"))["risk"] == "FAVÖK'ü düşerse; net borcu zaten FAVÖK'ün 2,0 katı"
    assert "döviz" in oz.ozet(g(doviz_pay=0.5))["risk"] and "döviz" not in oz.ozet(g(doviz_pay=0.49))["risk"]


def test_rahatta_kosul_yok_eksik_veride_duzey_yok():
    o = oz.ozet(g(yuk_durum="iyi"))
    assert o["duzey"] == "Rahat" and o["iyi"] is o["risk"] is None and he.kosul_satirlari(o) == []
    o = oz.ozet(g(is12=None))
    assert o["duzey"] is None and o["bas"] == "Düzey yazılmadı" and "hesaplanamıyor" in o["gidis"] and o["iyi"] is o["risk"] is None


def test_holding_ve_gyo_favokle_olculmez():
    o = oz.ozet(g(olculer={"borc_ozkaynak": 0.9, "ana_is_yon": "artti"}, yuk_durum="zayif", net_faiz=20, favoksuz=True))
    assert o["olcu"]["faiz"] is None and o["risk"] == "varlıkları değer kaybederse; net borcu özkaynağının %90 kadarı"


def test_neden_alinir_ile_celismez():
    o = {"duzey": "Riskli", "olcu": {"yuk": 0, "vade": 2, "faiz": 1}}
    m = lambda konu, kisa: {"konu": konu, "kisa": kisa}
    assert oz.celisir(m("borc", "borç yükü düşük"), o) and oz.celisir(m("likidite", "kısa vadeli borcunu rahat öder"), o)
    assert not oz.celisir(m("borc", "borç yükü azalıyor"), o) and not oz.celisir(m("finansman", "x"), o) and not oz.celisir(m("borc", "x"), None)


def test_html_renk_ve_kacis():
    o = {"duzey": "İzlenmeli", "bas": "İzlenmeli", "gidis": "A<b", "iyi": "x'i öderse", "risk": None}
    assert "uyarirenk" in he.durum_html(o) and "A&lt;b" in he.durum_html(o)
    assert he.kosul_satirlari(o) == [["<b class='artis'>İyiye gider</b>", "X&#x27;i öderse."]]
    assert "sonuk" in he.durum_html(o | {"duzey": None})


def test_yatirim_ozeti():
    f = bk._yatirim_ozeti
    assert f("buyume", "artti", 2024) == {"metin": "Büyüme yatırımı yapıyor, kazancı da 2024 yılına göre arttı.", "renk": "artis"}
    assert f("buyume", "dustu", 2024)["metin"] == "Büyüme yatırımı yapıyor ama kazancı 2024 yılına göre düştü." and f("az", None, None)["renk"] == ""
    assert f(None, "artti", 2024) is None
