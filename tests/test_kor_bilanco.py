"""Kör bilanço alıştırması: eşikler, yargı, karne, kayıt ve soru dosyasının kuralları."""
import json
import re

import pytest

from src import kor_bilanco as kb

OLCU = {"satis0": 90, "brut": 30, "brut0": 25, "ana": 15, "ana0": 12, "net": 10, "net0": 8, "cfo": 12, "cfo0": 5, "favok": 20, "net_borc": 20,
        "cari": 1.4, "pd_var": True, "fk": 6, "pddd": 1.0, "fk_ort": 10, "pddd_ort": 1.5, "gidis": 0.25}


def _soru(getiri=0.5, bist=0.2, **isaret):
    return {"id": "k01", "sektor": "Gıda, içecek", "olcu": OLCU, "isaret": {**dict.fromkeys(kb.NEDENLER, 0), **isaret},
            "cevap": {"getiri": getiri, "bist": bist}}


def _veri(sorular=(), n=500, pay=0.5, ayirir=False):
    g = {k: {y: {"n": n, "pay": pay, "ayirir": ayirir} for y in "+-"} for k in kb.NEDENLER}
    return {"gecmis": {"taban": {"n": 3000, "pay": 0.44}, **g}, "sorular": list(sorular)}


def test_isaretler_on_kayit_esikleri():
    assert set(kb.isaretler(OLCU).values()) == {1}
    kotu = kb.isaretler({**OLCU, "satis0": 110, "ana": -1, "ana0": 5, "net": 10, "cfo": -3, "net_borc": 80, "favok": 20, "fk": 15, "gidis": -0.2})
    assert set(kotu.values()) == {-1}
    ara = kb.isaretler({**OLCU, "satis0": 100, "ana": 6, "ana0": 6, "net": 10, "cfo": 6, "net_borc": 50, "favok": 20, "fk": 9, "gidis": 0.0})
    assert set(ara.values()) == {0}
    x = kb.isaretler({**OLCU, "net": -4, "fk": None, "pddd": 2.0, "cfo": 5})        # zararda, PD/DD ortancanın üstünde
    assert (x["ucuz"], x["nakit"], x["kaynak"]) == (-1, 0, 0)
    assert kb.isaretler({**OLCU, "fk_ort": None})["ucuz"] is None and kb.isaretler({**OLCU, "pd_var": False})["ucuz"] is None
    assert kb.isaretler({**OLCU, "net_borc": -5, "favok": -1})["borc"] == 1 and kb.isaretler({**OLCU, "net_borc": 5, "favok": -1})["borc"] == -1


@pytest.mark.parametrize("karar,getiri,isaret,baslik", [
    (kb.AL, 0.5, 1, "Gerekçen sağlamdı, karar da tuttu"), (kb.AL, 0.5, -1, "Karar tuttu ama tablo gerekçeni desteklemiyordu"),
    (kb.AL, 0.1, 1, "Gerekçen sağlamdı, karar bu kez tutmadı"), (kb.ALMA, 0.1, -1, "Gerekçen sağlamdı, karar da tuttu"),
    (kb.ALMA, 0.5, 0, "Karar tutmadı, tablo da gerekçeni desteklemiyordu")])
def test_yargi_gerekce_ile_sonucu_ayirir(karar, getiri, isaret, baslik):
    s = _soru(getiri, borc=isaret, nakit=-1, satis=1)
    y = kb.yargi(_veri(), s, karar, "borc")
    assert y["baslik"] == baslik and y["saglam"] == ("sağlamdı" in baslik)


def test_okuma_rakamlari():
    o = {k: (m, i) for k, _, m, i in kb.okuma(_soru(borc=1))}
    assert o["borc"] == ("1,0 yıllık FAVÖK", 1) and o["satis"][0] == "geçen yıla göre reel +%11" and o["ucuz"][0] == "F/K 6,0, ortanca 10,0; PD/DD 1,0, ortanca 1,5"
    s = _soru()
    s["olcu"] = {**OLCU, "fk": None, "pddd": None, "net_borc": -4, "net": -3.2}
    o = {k: m for k, _, m, _ in kb.okuma(s)}
    assert o["ucuz"] == "zararda, F/K yok; özkaynak eksi" and o["borc"] == "net borç yok" and "net −3,2" in o["nakit"]


def test_gecmis_cumlesi():
    v = _veri(pay=0.49, ayirir=True)
    assert "Borcu düşük 500 raporda BIST 100'ü geçme payı %49, bütün raporlarda %44. Az da olsa ayırıyor." == kb.gecmis_cumlesi(v, "borc", kb.AL)
    y = kb.gecmis_cumlesi(v, "borc", kb.ALMA)
    assert "gerisinde kalma payı %51, bütün raporlarda %56" in y and "tersine" in y
    assert "tek başına ayırmıyor" in kb.gecmis_cumlesi(_veri(), "borc", kb.AL)
    assert "100'den az" in kb.gecmis_cumlesi(_veri(n=99), "borc", kb.AL)


def test_karne_fazla_guven():
    sorular = [{**_soru(borc=-1, ucuz=1), "id": f"k{i:02d}"} for i in range(1, 11)]
    v = _veri(sorular, ayirir=True)
    c = lambda neden, n, bas=1: [{"soru": f"k{i:02d}", "karar": kb.AL, "neden": neden} for i in range(bas, bas + n)]
    assert "en az 3 kez" in kb.karne(v, c("borc", 2))["hukum"]
    k = kb.karne(v, c("borc", 3) + c("ucuz", 2, 4))
    assert k["satirlar"] == [("borc", 3, 0, 3), ("ucuz", 2, 2, 2)] and (k["n"], k["saglam"], k["tuttu"]) == (5, 2, 5)
    assert k["hukum"].startswith("Borç işaretine fazla güveniyorsun: 3 kararda seçtin, tablo 3 kez")
    assert "görülmüyor" in kb.karne(v, c("ucuz", 4))["hukum"]
    assert "tek başına ayırmamış" in kb.karne(_veri(sorular), c("ucuz", 4))["hukum"]


def test_kayit_ilk_cevap_gecerli():
    a = {"soru": "k01", "karar": kb.AL, "neden": "borc", "tarih": "2026-12-29"}
    m = kb.metin([a, {**a, "karar": kb.ALMA}])
    assert kb.ayristir(m) == [a] and kb.ayristir(None) == []
    with pytest.raises(ValueError):
        kb.metin([{**a, "neden": "his"}])


# ------------------------------------------------------------------ gerçek soru dosyası

def test_soru_dosyasi():
    v = kb.oku()
    s = v["sorular"]
    assert len(s) == 10 and len({x["id"] for x in s}) == 10 and len({x["cevap"]["kod"] for x in s}) == 10
    assert max(sum(y["cevap"]["yil"] == x["cevap"]["yil"] for y in s) for x in s) <= 2 and max(sum(y["sektor"] == x["sektor"] for y in s) for x in s) <= 2
    assert sum(x["cevap"]["durum"] == "cikti" for x in s) == 2
    for x in s:
        assert kb.isaretler(x["olcu"]) == x["isaret"], x["id"]                      # saklanan işaret eşiklerle aynı
        assert x["cevap"]["seri"][0][1:] == [100, 100] and 40 <= len(x["cevap"]["seri"]) <= 60
        assert abs(x["cevap"]["seri"][-1][1] / 100 - 1 - x["cevap"]["getiri"]) < 0.01 and abs(x["cevap"]["seri"][-1][2] / 100 - 1 - x["cevap"]["bist"]) < 0.01


def test_soru_ekrani_adi_ve_yili_ele_vermez():
    """Soru tarafındaki hiçbir metinde kod, ad, yıl, tarih ya da KAP numarası yok."""
    for s in kb.oku()["sorular"]:
        metin = json.dumps([s["id"], s["sektor"], kb.tablo(s)], ensure_ascii=False)
        c = s["cevap"]
        assert not re.search(r"\b20[12]\d\b", metin) and "enflasyon" not in metin.lower() and "parasal" not in metin.lower()
        assert not any(p in metin for p in (c["kod"], c["no"], c["ad"].split()[0]))
