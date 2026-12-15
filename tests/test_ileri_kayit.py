from datetime import date

import numpy as np
import pandas as pd

from src import ileri_kayit as ik


def _veri():
    idx = pd.date_range("2026-12-04", periods=60, freq="W-FRI")
    kap = pd.DataFrame({k: np.linspace(10, 10 * (1 + i / 10), 60) for i, k in enumerate("ABCDEFGHIJKL")}, index=idx)
    endeks = pd.Series(np.linspace(100, 120, 60), index=idx)
    tufe = pd.Series(np.linspace(1, 1.3, 60), index=idx)
    return kap, endeks, tufe


def test_ay_kayitli_ve_hafta():
    kap, _, _ = _veri()
    assert ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2026, 12, 31))
    assert not ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2027, 1, 2))
    assert ik.hafta(kap.index, date(2026, 12, 10)) == pd.Timestamp("2026-12-04")
    assert ik.hafta(kap.index, date(2026, 1, 1)) is None


def test_degerlendir_ve_rapor():
    kap, endeks, tufe = _veri()
    kayit = {"tarih": "2026-12-10", "hafta": "2026-12-04", "evren": list(kap.columns),
             "listeler": {ik.LISTELER[0]: ["L", "K"], ik.LISTELER[1]: ["A"], ik.LISTELER[2]: []}}
    s = ik.degerlendir(kayit, kap, endeks, tufe, np.random.default_rng(0))
    assert len(s) == 3
    b = s[0]["bugüne kadar"]
    assert b["getiri"] > b["bist"] and b["yuzdelik"] > 0.8      # en çok yükselen iki hisse
    assert s[0]["6 ay"]["getiri"] is not None and s[0]["12 ay"]["getiri"] is not None
    assert s[2]["bugüne kadar"]["getiri"] is None               # boş liste
    metin, ozet = ik.rapor(s)
    assert ozet[-1] == "Yatırım tavsiyesi değildir." and len(ozet) <= 10 and "| 2026-12-10 |" in metin


def test_izleme_listesi_kendi_haftasindan_ve_ozet():
    kap, endeks, tufe = _veri()
    l2 = ik.LISTELER[3]
    kayit = {"tarih": "2026-12-10", "hafta": "2026-12-04", "evren": list(kap.columns),
             "listeler": {ik.LISTELER[0]: ["L", "K"], ik.LISTELER[2]: ["A"], l2: ["L"]},
             "liste_hafta": {l2: "2026-12-11"}}
    s = ik.degerlendir(kayit, kap, endeks, tufe, np.random.default_rng(0))
    assert [x["liste"] for x in s] == [ik.LISTELER[0], ik.LISTELER[2], l2]   # kayıtta olmayan liste atlanır
    oz = {o["kural"]: o for o in ik.izleme_ozeti(s, [kayit], kap, date(2027, 2, 15))}
    assert set(oz) == set(ik.IZLEME)
    assert oz[l2]["kalan_ay"] == 10 and oz[l2]["getiri"] > 0
    a, b = pd.Timestamp("2026-12-11"), kap.index[-1]
    assert abs(oz[l2]["canli_skor"] - ik.getiri(kap, ["L", "K"], a, b)) < 1e-12
    assert oz[ik.LISTELER[4]]["getiri"] is None and oz[ik.LISTELER[4]]["kalan_ay"] == 12


def test_canli_kesit_bicak_yalniz_yuksek_skorda(monkeypatch):
    from src import canli_takip as ct
    from src import tarama

    monkeypatch.setattr(tarama, "puanla", lambda ev: pd.DataFrame({"kod": ev, "skor": [4.0, 3.0, 3.8]}))
    monkeypatch.setattr(tarama, "spekulatif_mi", lambda df: pd.Series([False, False, True], index=df.index))
    sorulan = []

    def bul(kod):
        sorulan.append(kod)
        return ct.BICAK if kod == "A" else None
    monkeypatch.setattr(ct, "etiket_bulucu", lambda: (bul, {}))
    k = ik.canli_kesit(["A", "B", "C"])
    assert k["bicak"].tolist() == [True, False, False] and k["spek"].tolist() == [False, False, True]
    assert sorted(sorulan) == ["A", "C"] and tarama.ES_ZAMANLI.sayi == 1


def test_aday_hisseleri_durum_ve_sira():
    kayit = {"hafta": "2026-12-04", "listeler": {ik.LISTELER[0]: ["Z"], ik.LISTELER[2]: ["A", "B"],
                                                  ik.LISTELER[5]: ["B"]},
             "liste_hafta": {ik.LISTELER[5]: "2026-12-11"}, "skorlar": {"A": 3.1, "B": 4.2}}
    a = ik.aday_hisseleri(kayit)
    assert [x["kural"] for x in a] == [ik.LISTELER[2], ik.LISTELER[5]]
    assert a[0]["durum"] == "İzlemede" and a[1]["durum"].startswith("Elendi")
    assert [h["kod"] for h in a[0]["hisseler"]] == ["B", "A"] and a[1]["tarih"] == "2026-12-11"


def _donem_veri():
    idx = pd.date_range("2026-12-04", periods=70, freq="W-FRI")
    # A..L yükselişi artan; M..P düz
    kol = {k: np.linspace(10, 10 * (1 + i / 10), 70) for i, k in enumerate("ABCDEFGHIJKL")}
    kol.update({k: np.full(70, 10.0) for k in "MNOP"})
    kap = pd.DataFrame(kol, index=idx)
    return kap, pd.Series(np.linspace(100, 120, 70), index=idx), pd.Series(np.linspace(1, 1.3, 70), index=idx)


def _kayit(tarih, hafta, kap, iyi):
    sek = {k: ("S1" if k in "ABCDEFGH" else "S2") for k in kap.columns}
    return {"tarih": tarih, "hafta": hafta, "evren": list(kap.columns), "sektor": sek,
            "listeler": {ik.LISTELER[0]: ["A", "B"], ik.LISTELER[1]: ["A"], "M2 ilk 10": iyi,
                         "L2 düşük oynaklık bileşeni": ["M", "N"], "Q istikrarlı kâr + düşen borç": []}}


def test_donem_degerlendir_ara_ve_tam():
    kap, endeks, tufe = _donem_veri()
    ok = ik._on_kayit()
    aylar = [*ok["karar_penceresi"]["ceyrek_aylari"], ok["karar_penceresi"]["bitis_ayi"]]
    haftalar = ["2027-01-01", "2027-04-02", "2027-07-02", "2027-10-01", "2027-12-31"]
    ks = [_kayit("2026-12-10", "2026-12-04", kap, ["A"])]   # ön kayıttan önce: karara girmez
    ks += [_kayit(f"{a}-04", h, kap, ["K", "L"]) for a, h in zip(aylar[:2], haftalar[:2])]
    ara = {d["kural"]: d for d in ik.donem_degerlendir(ks, kap, endeks, tufe, rng=np.random.default_rng(0))}
    assert ara["M2 ilk 10"]["kademe"] == "Ara sonuç, karar değil" and ara["M2 ilk 10"]["donem"] == 2
    assert ara[ik.LISTELER[0]]["kademe"] == "Kıyas (canlı)"
    # Temmuz kaydı yok: Nisan listesi Ekim'e kadar tutulur; Ocak 2028 kaydıyla pencere tamam
    ks += [_kayit(f"{a}-04", h, kap, ["K", "L"]) for a, h in zip([aylar[3], aylar[4]], [haftalar[3], haftalar[4]])]
    ks.append(_kayit("2027-04-20", "2027-04-16", kap, ["M"]))  # aynı ayın sonraki kaydı sayılmaz
    tam = {d["kural"]: d for d in ik.donem_degerlendir(ks, kap, endeks, tufe, rng=np.random.default_rng(0))}
    m2 = tam["M2 ilk 10"]
    assert m2["donem"] == 3 and m2["rastgele_yuzdelik"] > 0.95 and m2["sektor_yuzdelik"] > 0.95
    assert m2["karar_yuzdeligi"] == min(m2["rastgele_yuzdelik"], m2["sektor_yuzdelik"])
    assert m2["getiri"] > m2["canli_skor"] and m2["kademe"] == "Canlıya aday"
    assert tam["L2 düşük oynaklık bileşeni"]["kademe"] == "Elenir"            # düz hisseler
    q = tam["Q istikrarlı kâr + düşen borç"]
    assert q["getiri"] == 0 and q["kademe"] == "Ölçülemedi"                  # hiç hisse seçilmedi


def test_donem_degerlendir_kayit_yokken():
    kap, endeks, tufe = _donem_veri()
    d = ik.donem_degerlendir([_kayit("2026-12-10", "2026-12-04", kap, ["A"])], kap, endeks, tufe)
    assert all(x["getiri"] is None for x in d)


def test_sektor_esli_rastgele_ayni_sektorden():
    sek = {"A": "S1", "B": "S1", "C": "S2", "D": "S2"}
    r = ik._rastgele(np.random.default_rng(1), list("ABCD"), ["A", "C"], sek)
    assert sek[r[0]] == "S1" and sek[r[1]] == "S2" and len(set(r)) == 2
