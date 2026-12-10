"""Akıl sağlığı denetimi: kullanıcının elle bulduğu hata türleri kural olarak yakalanmalı."""
import json

import pandas as pd

from src import akil_sagligi as az
from src import sirket_raporu as sr

AGIRLIK = {"degerleme": 0.20, "kalite": 0.20, "bilanco": 0.15, "trend_goreceli_guc": 0.15, "asagi_yon_riski": 0.10,
           "fon_yabanci_akisi": 0.05, "kurum_hedef_revizyon": 0.05, "makro_sektor": 0.10}
ESIK = {"uygun_skor": 3.5, "sinirda_skor": 3.0}


def _rapor(**kw):
    r = sr.Rapor(kod=kw.pop("kod", "XXX"))
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def _kurallar(bulgular):
    return {b.kural for b in bulgular}


def test_holding_sayilan_isletme_sirketi_ve_skor_bilgi_ekrani_farki():
    # TAVHL: skor Holding, elle eşleme Ulaştırma
    b = az.sektor_kontrolu("TAVHL", {"sektor": "Holding"}, "TAV HAVALİMANLARI HOLDİNG A.Ş.", {"TAVHL": "Ulaştırma"})
    assert "skor_ile_bilgi_ekrani_farkli" in _kurallar(b)
    # Elle eşlemede olmayan, adında holding geçmeyen XHOLD üyesi
    b = az.sektor_kontrolu("ABCDE", {"sektor": "Holding"}, "ÖRNEK CAM FABRİKALARI A.Ş.", {})
    assert "holding_adi_yok" in _kurallar(b)
    # Gerçek holding işaretlenmez
    assert not az.sektor_kontrolu("KCHOL", {"sektor": "Holding"}, "KOÇ HOLDİNG A.Ş.", {})


def test_sektor_endeksinde_olmayan_hisse_diger_grubunda_puanlanir():
    b = az.sektor_kontrolu("MPARK", {"sektor": None}, "MLP SAĞLIK", {"MPARK": "Sağlık"})
    assert "skor_sektoru_yok" in _kurallar(b)


def test_ham_sektor_adi():
    r = _rapor(kod="MPARK", sektor="Sağlık", skor={"sektor": "EĞİTİM SAĞLIK SPOR VE EĞLENCE HİZMETLERİ"})
    assert "ham_sektor_adi" in _kurallar(az.sektor_kontrolu("MPARK", {"sektor": "Sağlık"}, None, {}, r))


def test_finansal_sirkette_sanayi_olcutleri():
    # ISMEN: aracı kuruma FD/FAVÖK, net borç ve bilanço puanı 5/5
    r = _rapor(kod="ISMEN", banka=False,
               oran_maddeleri=[sr.Madde("FD/FAVÖK", "iyi", "FD/FAVÖK 0,5, sektör ortalaması 5,3.")],
               bilanco_maddeleri=[sr.Madde("Borç durumu", "iyi", "Net nakit pozisyonunda.")],
               skor={"p_bilanco": 5.0})
    k = _kurallar(az.finansal_kontrolu("ISMEN", "Aracı kurum", r))
    assert k == {"fdfavok_finansal", "sanayi_bilanco_olcutu", "bilanco_puani_finansal"}
    # Sanayi şirketinde aynı maddeler sorun değil
    assert not az.finansal_kontrolu("TUPRS", "Kimya, petrol, plastik", r)


def test_imkansiz_degerler():
    b = az.asiri_deger_kontrolu("X", {"roe": 62.1, "pddd": -1.0, "net_marj": 1.07, "yabanci_payi": 1.4})
    assert {"roe_imkansiz", "pddd_aykiri", "net_marj_imkansiz", "yabanci_payi_aralik_disi"} <= _kurallar(b)
    assert not az.asiri_deger_kontrolu("Y", {"roe": 0.25, "pddd": 1.2, "net_marj": 0.1, "yabanci_payi": 0.4})


def test_yabanci_degisimi_birim_hatasi():
    # Kaynak göreli % veriyor: pay %0,12 iken -%0,37 olağan (yüzde puan sanılırsa imkânsız görünürdü)
    assert not az.yabanci_birim_kontrolu("ADEL", {"yabanci_payi": 0.0012, "yabanci_degisim_1a_puan": -0.37})
    assert not az.yabanci_birim_kontrolu("X", {"yabanci_payi": 0.40, "yabanci_degisim_1a_puan": -1.5})
    # -%100'ün altı ya da önceki payı %100 üstüne çıkaran değişim imkânsız
    assert az.yabanci_birim_kontrolu("X", {"yabanci_payi": 0.05, "yabanci_degisim_1a_puan": -120})
    assert az.yabanci_birim_kontrolu("X", {"yabanci_payi": 0.9, "yabanci_degisim_1a_puan": -50})


def test_roe_birim_hatasi_rapor_ile_tarama_arasinda():
    # ROE %0,8 iken raporda %80 görünmesi
    r = _rapor(oranlar={"roe": 80.0})
    assert "roe_birim" in _kurallar(az.rapor_birim_kontrolu("X", {"roe": 0.008}, r))
    assert not az.rapor_birim_kontrolu("X", {"roe": 0.008}, _rapor(oranlar={"roe": 0.8}))


def test_emsal_buyukluk_uyumsuzlugu():
    # MPARK: sektör ortalaması 46 kat küçük şirketlerden
    r = _rapor(oranlar={"piyasa_degeri": 80798.0}, medyanlar={"piyasa_degeri": 1770.0},
               oran_maddeleri=[sr.Madde("F/K", "iyi", "...")])
    b = az.emsal_kontrolu("MPARK", r)
    assert b and b[0].ciddiyet == "yüksek" and b[0].kural == "emsal_kucuk"
    assert not az.emsal_kontrolu("X", _rapor(oranlar={"piyasa_degeri": 5000.0}, medyanlar={"piyasa_degeri": 3000.0}))


def test_veri_yok_yuzunden_karar_degisiyor():
    skor = {"skor": 3.47, "p_degerleme": 4.0, "p_kalite": 4.0, "p_bilanco": 3.5, "p_trend_goreceli_guc": 3.0,
            "p_asagi_yon_riski": 3.0, "p_fon_yabanci_akisi": 3.0, "p_kurum_hedef_revizyon": None, "p_makro_sektor": None}
    b = az.veri_yok_kontrolu("X", skor, AGIRLIK, ESIK)
    assert b[0].kural == "karar_notr_yuzunden" and b[0].ciddiyet == "yüksek"
    skor["skor"] = 3.2
    skor.update({"p_degerleme": 3.2, "p_kalite": 3.2})
    assert az.veri_yok_kontrolu("X", skor, AGIRLIK, ESIK)[0].kural == "notr_puan"


def test_modeller_arasi_ayrisma():
    adil = {"modeller": [{"model": "F/K", "fiyatlar": [9, 10, 11], "kullanildi": True},
                         {"model": "FD/FAVÖK", "fiyatlar": [18, 20, 22], "kullanildi": True}],
            "ayrisma": 0.7, "orta": 7.0, "belirsizlik": "yüksek"}
    k = _kurallar(az.ayrisma_kontrolu("X", {"skor": 3.8}, adil, 14.0, ESIK))
    assert {"adil_model_ayrisma", "skor_uygun_adil_pahali"} <= k
    assert "puan_aralik_disi" in _kurallar(az.ayrisma_kontrolu("X", {"skor": 3.0, "p_kalite": 7}, None, None, ESIK))


def test_denetim_raporu_ve_sistemik_teshis(tmp_path):
    ev = pd.DataFrame({"sektor": ["Holding", "Aracı kurum", None], "roe": [0.1, 0.2, 0.15], "pddd": [1, 1, 1],
                       "yabanci_payi": [0.5, 0.05, 0.2], "yabanci_degisim_1a_puan": [-1, -150, 0.5],
                       "bist100": [True, True, True]}, index=["TAVHL", "ISMEN", "MPARK"])
    skor = {"skor": 3.6, **{f"p_{g}": 3.5 for g in AGIRLIK}, "p_makro_sektor": None, "kapanis": None}
    raporlar = {k: _rapor(kod=k, skor=dict(skor)) for k in ev.index}
    g = az.Girdi(evren=ev, raporlar=raporlar, sirketler={"ISMEN": "İŞ YATIRIM MENKUL DEĞERLER"}, kodlar=list(ev.index))
    bulgular = az.denetle(g, AGIRLIK, ESIK, adil_hesapla=False)
    metin = az.markdown(bulgular, g, AGIRLIK, "test")
    assert "Makro/sektör görünümü kriteri 3 hissenin 3'inde boş" in metin
    assert "TAVHL" in metin and "ISMEN" in metin and "yatırım tavsiyesi değildir" in metin
    assert "| Birim hatası | 1 |" in metin


def test_tradingview_hacimsiz_endeks_mumlari_atilmaz(monkeypatch):
    """Sektör endeksleri hacim yayınlamaz (mum 5 alanlı); borsapy bunları atıp 'No data received' veriyordu,
    makro/sektör puanı bu yüzden neredeyse tüm hisselerde boştu."""
    import websocket
    from borsapy._providers import tradingview as tv

    sp = tv.TradingViewProvider()

    class SahteWS:
        def __init__(self, url, on_open=None, on_message=None, on_error=None, header=None):
            self.on_message = on_message

        def run_forever(self):
            mumlar = [{"i": i, "v": [1_765_000_000 + i * 86400, 100 + i, 101 + i, 99 + i, 100.5 + i]} for i in range(3)]
            paket = json.dumps({"m": "timescale_update", "p": ["cs", {"$prices": {"s": mumlar}}]})
            self.on_message(self, f"~m~{len(paket)}~m~{paket}")

        def send(self, _):
            pass

        def close(self):
            pass

    monkeypatch.setattr(websocket, "WebSocketApp", SahteWS)
    df = sp.get_history("XKMYA", period="5d")
    assert len(df) == 3 and df["Close"].iloc[-1] == 102.5 and df["Volume"].isna().all()


def test_sirket_raporu_sektor_ortalamasi_benzer_buyuklukte_emsallerden():
    tum = pd.DataFrame({"piyasa_degeri": [600000, 70000, 65000, 90000, 1000, 800, 1200, 900],
                        "fk": [8, 10, 12, 11, 40, 50, 45, 60]},
                       index=["TUPRS", "SASA", "AYGAZ", "PETKM", "K1", "K2", "K3", "K4"])
    emsal, metin = sr.benzer_buyuklukte_emsaller("TUPRS", tum, 12)
    assert set(emsal.index) == {"SASA", "AYGAZ", "PETKM"} and "1/10" in metin
    assert sr.sektor_medyanlari(emsal)["fk"] == 11
    # Yakın büyüklükte 3 şirket yoksa sektörün en büyükleri
    emsal, metin = sr.benzer_buyuklukte_emsaller("TUPRS", tum.drop(index=["PETKM"]), 3)
    assert list(emsal.index) == ["SASA", "AYGAZ", "K3"] and "en büyük" in metin


def test_canli_raporlar_sure_dolunca_beklenmez(monkeypatch):
    import time

    monkeypatch.setattr(sr, "piyasa_oranlari", lambda: pd.DataFrame())
    monkeypatch.setattr(sr, "sektorler", lambda: [])

    def olustur(kod, **_):
        if kod == "YAVAS":
            time.sleep(3)
        return _rapor(kod=kod)

    monkeypatch.setattr(sr, "olustur", olustur)
    g = az.Girdi(evren=pd.DataFrame(), kodlar=["HIZLI", "YAVAS"])
    bas = time.time()
    az.canli_tamamla(g, es_zamanli=2, sure_dk=1 / 60)
    assert time.time() - bas < 2.5 and set(g.raporlar) == {"HIZLI"}


def test_finans_sirketlerinde_fdfavok_ve_borc_maddesi_yok():
    """Denetimin 09.12 bulgusu: ISMEN, A1CAP (aracı kurum), KTLEV (faktoring), ISGSY (yatırım ortaklığı)
    raporunda FD/FAVÖK ve "Borç durumu" sanayi şirketi gibi yorumlanıyordu."""
    ayar = sr.ayarlari_oku()["bilanco_esikleri"]
    b = {"ozkaynak": 1e9, "ozkaynak_orani": 0.3, "net_borc": -5e8, "cari_oran": 1.3, "net_borc_ozkaynak": -0.5}
    for sektor in ("Aracı kurum", "Finansal kiralama/faktoring", "Yatırım ortaklığı", "Sigorta"):
        assert sr.oran_kriterleri(_rapor(sektor=sektor)) == ("fk", "pddd")
        basliklar = {m.baslik for m in sr.bilanco_yorumu(b, 20.0, 10.0, 0.3, ayar, False, sektor)}
        assert not basliklar & {"Borç durumu", "Kısa vadeli ödeme gücü"}, sektor
        r = _rapor(kod="X", sektor=sektor, banka=False,
                   oran_maddeleri=[sr.Madde("F/K", "iyi", "")], bilanco_maddeleri=sr.bilanco_yorumu(b, 20.0, 10.0, 0.3, ayar, False, sektor))
        assert not az.finansal_kontrolu("X", sektor, r)
    assert sr.oran_kriterleri(_rapor(sektor="Holding")) == ("fk", "pddd")
    sanayi = {m.baslik for m in sr.bilanco_yorumu(b, 20.0, 10.0, 0.3, ayar, False, "Ulaştırma")}
    assert {"Borç durumu", "Kısa vadeli ödeme gücü"} <= sanayi
    assert sr.oran_kriterleri(_rapor(sektor="Ulaştırma")) == ("fk", "pddd", "fd_favok")


def test_adil_belirsiz_ve_genis_aralik_uyarisi():
    modeller = [{"model": "F/K", "fiyatlar": [45, 50, 55], "kullanildi": True},
                {"model": "FD/FAVÖK", "fiyatlar": [180, 200, 220], "kullanildi": True}]
    belirsiz = {"modeller": modeller, "ayrisma": 1.5, "alt": None, "orta": None, "ust": None,
                "belirsizlik": "çok yüksek", "neden": "Yöntemler birbirinden çok uzak."}
    b = az.ayrisma_kontrolu("ASTOR", {"skor": 3.0}, belirsiz, 100.0, ESIK)
    k = _kurallar(b)
    assert "adil_belirsiz" in k and "adil_model_ayrisma" not in k and "adil_model_uc" not in k
    assert "çok uzak" in next(x for x in b if x.kural == "adil_belirsiz").aciklama
    genis = {"modeller": modeller, "ayrisma": 0.3, "alt": 77.57, "orta": 160.0, "ust": 246.94, "belirsizlik": "yüksek"}
    assert "adil_aralik_genis" in _kurallar(az.ayrisma_kontrolu("ASTOR", {"skor": 3.0}, genis, 161.4, ESIK))
    dar = dict(genis, alt=150.0, ust=175.0)
    assert "adil_aralik_genis" not in _kurallar(az.ayrisma_kontrolu("ASTOR", {"skor": 3.0}, dar, 161.4, ESIK))


def test_ad_ile_finans_turu_uyusmazligi():
    b = az.sektor_kontrolu("XBNK", {"sektor": "Gıda, içecek"}, "ÖRNEK BANKASI T.A.Ş.", {})
    assert "ad_sektor_uyusmuyor" in _kurallar(b)
    # elle eşlenmişse ya da ad genel bir sözcükse (enerji, ticaret) uyarı yok
    assert "ad_sektor_uyusmuyor" not in _kurallar(
        az.sektor_kontrolu("XBNK", {"sektor": "Banka"}, "ÖRNEK BANKASI T.A.Ş.", {"XBNK": "Banka"}))
    assert "ad_sektor_uyusmuyor" not in _kurallar(
        az.sektor_kontrolu("ASTOR", {"sektor": "Metal eşya, makine"}, "ASTOR ENERJİ A.Ş.", {}))
