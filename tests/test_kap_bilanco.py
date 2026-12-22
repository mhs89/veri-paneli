"""KAP "Finansal Rapor" okuyucusu: sayfa -> özet, dönem sütunları, doğru raporun seçimi (ağ yok, küçük örnek sayfalar)."""
from datetime import date, datetime

import pytest

from src import kap_bilanco as kb

AKIM_SUTUN = ["01.01.2026 - 30.09.2026", "01.01.2025 - 30.09.2025", "01.07.2026 - 30.09.2026", "01.07.2025 - 30.09.2025"]


def _tablo(bicim, rol, sutunlar, satirlar):
    b = "".join(f'<td class="context-header x"><div class="content-tr">{s}</div><div class="content-en">{s}</div></td>'
                for s in sutunlar)
    for i, (alan, degerler) in enumerate(satirlar):
        b += (f'<tr class="{bicim}_role_{rol}-row-{i} presentation-enabled data-input-row"><td><div class="taxonomy-field-name">'
              f'{alan}|http</div></td>' + "".join(f'<td class="taxonomy-context-value x">{d}</td>' for d in degerler) + "</tr>")
    return b


def _sayfa(bicim="general", nitelik="Konsolide", carpan="1.000", gelir=None, sutun=AKIM_SUTUN, para="TL", bil=None):
    gelir = gelir or [("ifrs-full_Revenue", ["1.000", "800", "400", "300"]), ("ifrs-full_GrossProfit", ["300", "200", "120", "80"]),
                      ("ifrs-full_AdministrativeExpense", ["-50", "-40", "-20", "-10"]),
                      ("ifrs-full_ProfitLossBeforeTax", ["130", "-20", "70", "-5"]),
                      ("ifrs-full_ProfitLoss", ["110", "-30", "60", "-10"]),
                      ("ifrs-full_ProfitLossAttributableToOwnersOfParent", ["100", "-30", "55", "-10"])]
    bil = bil or [("ifrs-full_Assets", ["5.000", "4.000"]), ("ifrs-full_CashAndCashEquivalents", ["200", "100"]),
                  ("kap-fr_CurrentBorowings", ["500", ""]), ("ifrs-full_LongtermBorrowings", ["700", "900"]),
                  ("ifrs-full_EquityAttributableToOwnersOfParent", ["2.000", "1.500"]), ("ifrs-full_Equity", ["2.100", "1.600"])]
    nakit = [("ifrs-full_CashFlowsFromUsedInOperatingActivities", ["90", "(15)"]),
             ("ifrs-full_AdjustmentsForDepreciationAndAmortisationExpense", ["40", "30"])]
    d = (f"<div>Sunum Para Birimi</div><div>{carpan} {para}</div><div>Finansal Tablo Niteliği</div><div>{nitelik}</div>"
         + _tablo(bicim, "210000", ["30.09.2026", "31.12.2025"], bil) + _tablo(bicim, "310000", sutun, gelir)
         + _tablo(bicim, "520000", sutun[:2], nakit))
    return d.replace('"', '\\"').replace("<", "\\u003c").replace(">", "\\u003e")   # sayfadaki kaçışlı hali


def test_sayi_bicimleri():
    assert kb.sayi("-1.234.567") == -1234567 and kb.sayi("(12)") == -12 and kb.sayi("1.234,5") == 1234.5
    assert kb.sayi(" ") is None and kb.sayi("Dipnot") is None and kb.sayi("0") == 0


def test_sanayi_raporu_ozeti_tl_ve_donemler():
    o = kb.ozetle(kb.ayristir(_sayfa()))
    assert (o["bicim"], o["nitelik"], o["ay"], o["bitis"], o["bil0_tarih"]) == ("genel", "Konsolide", 9, "2026-09-30", "2025-12-31")
    assert o["kum"]["satis"] == 1_000_000 and o["kum0"]["satis"] == 800_000          # "1.000 TL" sunumu tam TL'ye çevrilir
    assert o["ceyrek"]["net"] == 55_000 and o["ceyrek0"]["net"] == -10_000           # ana ortaklık payı
    assert o["kum"]["net_toplam"] == 110_000 and o["kum"]["cfo"] == 90_000 and o["kum0"]["cfo"] == -15_000
    assert o["ceyrek"]["cfo"] is None                                                # nakit akışı yalnız birikimli
    assert o["kum"]["yat_gelir"] == 0.0                                              # raporda olmayan satır 0
    assert o["bil"]["borc_kv"] == 500_000 and o["bil"]["ozkaynak"] == 2_000_000 and o["bil"]["ozkaynak_toplam"] == 2_100_000


def test_sutun_sirasi_tarihten_okunur():
    ters = [AKIM_SUTUN[i] for i in (2, 3, 0, 1)]
    g = [("ifrs-full_Revenue", ["400", "300", "1.000", "800"]), ("ifrs-full_ProfitLoss", ["60", "-10", "110", "-30"])]
    o = kb.ozetle(kb.ayristir(_sayfa(gelir=g, sutun=ters)))
    assert o["kum"]["satis"] == 1_000_000 and o["ceyrek"]["satis"] == 400_000


def test_banka_uclu_sutunda_toplam_alinir():
    g = [("kap-fr_InterestIncomeOrExpense", ["70", "50", "30", "20"]), ("ifrs-full_ProfitLoss", ["40", "30", "15", "10"])]
    b = [("ifrs-full_Assets", ["1", "2", "3", "4", "5", "9"]), ("ifrs-full_Equity", ["10", "5", "15", "8", "4", "12"])]
    o = kb.ozetle(kb.ayristir(_sayfa("par-banks", gelir=g, bil=b)))
    assert o["bicim"] == "banka" and o["kum"]["net_faiz"] == 70_000
    assert o["bil"]["ozkaynak"] == 15_000 and o["bil0"]["ozkaynak"] == 12_000


def test_taninmayan_ya_da_yabanci_para_rapor_yorumlanmaz():
    assert kb.ozetle(kb.ayristir("<html>boş</html>")) is None
    assert kb.ozetle(kb.ayristir(_sayfa(para="USD"))) is None


def _b(no, gun, baslik="Finansal Rapor"):
    return {"tarih": datetime.fromisoformat(gun), "baslik": baslik, "url": f"https://www.kap.org.tr/tr/Bildirim/{no}"}


def _o(bitis, nitelik="Konsolide", ay=9, bil0="2025-12-31"):
    return {"bitis": bitis, "nitelik": nitelik, "ay": ay, "bil0_tarih": bil0}


def test_topla_konsolide_ve_yil_sonu_raporunu_secer():
    raporlar = {"100004": _o("2026-09-30", "Konsolide Olmayan"), "100003": _o("2026-09-30"),
                "100002": _o("2025-12-31", "Konsolide Olmayan", 12), "100001": _o("2025-12-31", "Konsolide", 12)}
    liste = [_b("100004", "2026-11-11"), _b("100003", "2026-11-09"), _b("100009", "2026-11-10", "Genel Kurul"),
             _b("100002", "2026-03-02"), _b("100001", "2026-03-01")]
    k = kb.topla(liste, raporlar.get)
    assert k["no"] == "100003" and k["yil"] is raporlar["100001"] and k["dokuz"] is None
    assert kb.topla([], raporlar.get) is None
    assert kb.topla([_b("100007", "2026-11-11")], raporlar.get)["son"] is None   # rapor var, tablosu okunamadı


def test_topla_yil_sonu_raporunda_dokuz_aylik_da_alinir():
    raporlar = {"200003": _o("2026-12-31", ay=12), "200002": _o("2026-09-30")}
    k = kb.topla([_b("200003", "2027-02-20"), _b("200002", "2026-11-05")], raporlar.get)
    assert k["dokuz"] is raporlar["200002"]


def test_indir_gecici_hatada_yeniden_dener(monkeypatch):
    import httpx
    from src import kap_anlasma as ka

    monkeypatch.setattr(ka.time, "sleep", lambda s: None)
    n = []

    def al(*a, **k):
        n.append(1)
        if len(n) < 3:
            raise httpx.RemoteProtocolError("koptu")
        return httpx.Response(200, text=_sayfa(), request=httpx.Request("GET", "https://x"))
    monkeypatch.setattr(httpx, "get", al)
    assert kb.indir("1")["ay"] == 9 and len(n) == 3
