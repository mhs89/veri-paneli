"""Ekran görüntüsü için uygulama, yalnız uydurma örnek veriyle (ORN* kodları gerçek hisse değildir)."""
import datetime as dt, json, os, runpy, sys, tempfile, time
from pathlib import Path
KOK = Path(__file__).resolve().parent.parent
os.chdir(KOK); sys.path[:0] = [str(KOK), str(KOK / "tests")]
import numpy as np, pandas as pd, pytest, streamlit as st

@st.cache_resource
def kur():
    import test_arayuz_duman as t
    kl = Path(tempfile.mkdtemp()); (kl / "makro_son.md").write_text("# Makro 2026-12-21\n\nÖrnek.\n")
    os.environ["RAPOR_KLASORU"] = str(kl)
    f = t.sahte_veri
    f = getattr(f, "_get_wrapped_function", lambda: getattr(f, "__wrapped__", f))()
    mp = pytest.MonkeyPatch(); f(mp, None)
    KOD = [f"ORN{h}" for h in "ABCDEFGHIJKLMNOP"] + [f"ORNK{h}" for h in "ABCDEFGHIJKL"]
    N = len(KOD)
    UZUN = ["ÖRNEK GAYRİMENKUL YATIRIM ORTAKLIĞI", "ÖRNEK DEMİR ÇELİK SANAYİ VE TİCARET", "ÖRNEK ELEKTRİK ÜRETİM", "ÖRNEK GIDA"]
    AD = {k: f"{UZUN[i % 4]} {k[3:]} A.Ş." for i, k in enumerate(KOD)}
    import borsapy as bp
    from src import (adil_aralik as aa, birlesik_strateji as bs, canli_takip as ct, etiketler, evren, gun_hareketleri as gh, piyasa,
                     portfoy_kayit as pk, sirket_raporu as sr, veri, veri_sagligi as vs, sektor_durumu as sd, tarama, kuresel, metrikler, temel_skor)
    mp.setattr(bp, "companies", lambda: pd.DataFrame({"ticker": KOD, "name": [AD[k] for k in KOD]}))
    rng = np.random.default_rng(4)
    gun = pd.bdate_range(end="2026-12-21", periods=520)
    fiy = 40 * np.exp(np.cumsum(rng.normal(0.0008, 0.018, 520)))
    fiy = fiy / fiy[-1] * 52.4
    def gecmis(kod, periyot="5y", onbellek=True):
        n = {"5d": 5, "1y": 260}.get(periyot, 520)
        d = pd.DataFrame({"Open": fiy, "High": fiy * 1.01, "Low": fiy * .99, "Close": fiy, "Volume": rng.integers(1e6, 4e6, 520).astype(float)}, index=gun)
        return d.tail(n)
    mp.setattr(veri, "fiyat_gecmisi", gecmis)
    from src import seviyeler
    mp.setattr(seviyeler, "analiz", lambda kod: seviyeler.seviye_analizi(gecmis(kod)))
    sepet = [{"kod": k, "puan": round(4.4 - i * .08, 2), "bist30": i < 6} for i, k in enumerate(KOD[:10])]
    mp.setattr(bs, "hedef", lambda *a, **k: {"tarih": "2026-12-08", "reel_faiz": 0.059, "kaynak": "takip", "hisseler": sepet,
        "faktor_adaylari": [{"kod": "ORNP", "puan": .84, "bist30": True}], "dagilim": {"hisse": .4, "altin": .2, "fon": .4}})
    df = pd.DataFrame({"kod": KOD, "bolum": ["BIST 100"] * N, "skor": [4.4 - i * .03 for i in range(N)], "kapanis": [50.0] * N})
    mp.setattr(ct, "listeler", lambda *a, **k: {dt.date(2026, 12, 21): df})
    mp.setattr(gh, "cek", lambda: pd.DataFrame({"fiyat": np.linspace(8.42, 1290.5, N), "degisim": np.array([.012, -.006, .003, .021, -.034, .0, .008, -.012, .0165, -.0025] + list(np.linspace(.098, -.097, N - 10))),
        "islem_tl": [5e8] * N, "gun": [dt.date(2026, 12, 21)] * N}, index=KOD))
    mp.setattr(piyasa, "ozet", lambda *a, **k: [{"ad": a_, "deger": d, "degisim_gun": g} for a_, d, g in [("BIST 100", 11240.5, .004),
        ("BIST 30", 12410.2, .006), ("BIST Yıldız", 13800.1, -.002), ("Dolar/TL", 44.1234, .001), ("Euro/TL", 51.2345, -.001),
        ("Gram altın", 6120.4, .008), ("Ons altın ($)", 4312.55, .006), ("Ons gümüş ($)", 64.1, -.011), ("Gram gümüş", 92.1, -.01), ("Brent petrol ($)", 68.2, .0)]])
    SERI = {"USD": (44.12, .35), "EUR": (51.23, .3), "gram-altin": (6120.4, .55), "gram-gumus": (92.1, .8), "BRENT": (68.2, -.12)}
    def _seri(tur, kod, donem="1y"):
        son, art = SERI[kod]; g = pd.bdate_range(end="2026-12-21", periods=260); r = np.random.default_rng(len(kod) * 7)
        y = np.linspace(-art / (1 + art), 0, 260) + np.cumsum(r.normal(0, .008, 260)) * np.linspace(1, 0, 260)
        return pd.Series(son * (1 + y), index=g)
    mp.setattr(piyasa, "_seri", _seri)
    import borsapy as bp
    class Endeks:
        def __init__(self, kod): self.kod = kod
        def history(self, period="1y", **k):
            g = pd.bdate_range(end="2026-12-21", periods=260); y = np.cumsum(np.random.default_rng(3).normal(.0006, .012, 260))
            return pd.DataFrame({"Close": 11240.5 * np.exp(y - y[-1]), "Volume": 1e9}, index=g)
    mp.setattr(bp, "Index", Endeks)
    kl_ = [("S&P 500 vadeli", "Küresel", 6012.5, .004), ("DAX", "Küresel", 24110.0, -.003), ("Nikkei 225", "Küresel", 48210.0, .006), ("Bitcoin ($)", "Küresel", 91250.0, -.021),
           ("Dolar endeksi (DXY)", "Dolar ve ABD faizi", 98.4, -.002), ("EUR/USD", "Dolar ve ABD faizi", 1.1611, .001), ("Brent petrol ($)", "Petrol", 68.2, .0), ("Dolar/TL", "Türkiye", 44.12, .001),
           ("Ons altın ($)", "Değerli metaller", 4312.5, .006), ("Platin ($)", "Değerli metaller", 1712.0, .012), ("Paladyum ($)", "Değerli metaller", 1480.0, -.008), ("Altın/gümüş oranı", "Değerli metaller", 67.3, .017)]
    mp.setattr(kuresel, "topla", lambda: [{"ad": a_, "grup": g_, "tur": "fiyat", "deger": v_, "degisim": c_, "degisim_bp": None, "zaman": dt.datetime(2026, 12, 21, 18)} for a_, g_, v_, c_ in kl_]
        + [{"ad": a_, "grup": g_, "tur": "faiz", "deger": v_, "degisim": None, "degisim_bp": c_, "zaman": dt.datetime(2026, 12, 21, 18)} for a_, g_, v_, c_ in [("ABD 10 yıllık faiz", "Dolar ve ABD faizi", 4.12, -3.0), ("TR 10 yıllık tahvil", "Türkiye", 30.1, 12.0)]])
    mp.setattr(pk, "favori_yerel_oku", lambda *a, **k: ["ORNA", "ORNC", "ORNKB", "ORNKH"])
    mp.setattr(evren, "sektor_haritasi", lambda: {k: "Sanayi" for k in KOD})
    mp.setattr(evren, "endeks_uyeleri", lambda e: KOD)
    aralik = {"kod": "ORNA", "alt": 48.2, "ust": 61.3, "orta": 54.6, "belirsizlik": "orta", "grup": "Sanayi", "uyeler": KOD[:6], "gerekceler": [], "neden": None,
              "yontem": "Örnek.", "modeller": [{"model": "F/K", "bant": (6, 8, 10), "fiyatlar": (48.2, 54.6, 61.3), "hedef": 8, "simdi": 7.7, "kaynak": "örnek", "kullanildi": True, "potansiyel": .04}]}
    mp.setattr(aa, "hesapla", lambda *a, **k: dict(aralik))
    d0 = [dict(ad=a_, tarih=dt.date(2026, 12, 21), gun=1, durum="güncel", siklik="hafta içi her gün") for a_, *_ in vs.KAYNAKLAR]
    if os.environ.get("BOZUK"):
        d0[8].update(tarih=dt.date(2026, 12, 5), gun=17, durum="gecikti")
    mp.setattr(vs, "durum", lambda *a, **k: [dict(x) for x in d0])
    semb = KOD[:8]
    mp.setattr(sr, "piyasa_oranlari", lambda: pd.DataFrame({"fk": [7.7, 9.5, 12, 8, 11, 14, 10, 9], "pddd": [1.1, 1.8, 4, 2, 1.5, 2.2, 3, 1.9],
        "fd_favok": [4.2, 6, 9, 5, 7, 8, 6, 7], "roe": [24, 18, 35, 20, 22, 15, 19, 21], "piyasa_degeri": [43000, 73000, 40000, 9000, 22000, 61000, 18000, 30000],
        "temettu": [2, 0, 5, 1, 3, 2, 0, 1]}, index=semb))
    mp.setattr(sr, "sektorler", lambda: [{"id": "02", "name": "Sanayi"}])
    mp.setattr(sr, "sektor_uyeleri", lambda sid: pd.DataFrame({"symbol": semb, "name": [AD[k].title() for k in semb]}))
    tp = metrikler.topla
    mp.setattr(metrikler, "topla", lambda kod, endeks=None: {**tp(kod), "sektor": "Sanayi", "kapanis": 52.4, "fk": 7.7, "pddd": 1.1, "hedef_ort": 66.0, "hedef_potansiyel": .26})
    from src import kap_sinyalleri as ks
    hs = ks.hisse
    mp.setattr(ks, "hisse", lambda kod: {**hs(kod), "tedbir": False})
    simdi = dt.datetime.now()
    BAS = ["Özel Durum Açıklaması (Genel): Şirketimizin bağlı ortaklığının yurt dışı enerji ihalesine ilişkin sözleşme imzalaması hakkında",
           "Pay Geri Alım Programı Kapsamında Gerçekleştirilen İşlemler", "Finansal Rapor (Konsolide), 2026/9 aylık dönem",
           "Kar Payı Dağıtım İşlemlerine İlişkin Bildirim", "Yeni İş İlişkisi", "Kurumsal Yönetim Uyum Raporu", "Bağımsız Denetim Kuruluşunun Belirlenmesi"]
    mp.setattr(ks, "bildirimler", lambda kod, limit=100: [{"tarih": simdi - dt.timedelta(days=i * (1 if kod == "ORNA" else 2) + .2), "baslik": BAS[(i + len(kod)) % 7], "url": "https://example.com/k"} for i in range(5)])
    mp.setattr(sd, "ozet", lambda kod, kap=True: {"sektor": "Sanayi", "endeks": "XUSIN", "uyarilar": [{"tur": "zayif", "metin": "Sektör endeksi 40 haftalık ortalamasının %6 altında."}, {"tur": "bilgi", "metin": "Son 13 haftada BIST 100'den 3,2 puan zayıf."}],
        "kap": [{"tarih": f"{(simdi - dt.timedelta(days=i * 4)):%d.%m.%Y}", "baslik": BAS[i % 7], "url": "https://example.com/k", "etiket": ""} for i in range(9)]})
    from src import kurum_raporlari as kr, sektor_gelismeleri as sg
    mp.setattr(kr, "liste", lambda kod: {"sayfa": "https://example.com", "raporlar": [{"kurum": k, "tarih": f"{(simdi - dt.timedelta(days=6 * i)):%d.%m.%Y}", "oneri": o, "hedef": h, "link": "https://example.com/r.pdf"}
        for i, (k, o, h) in enumerate([("Örnek Yatırım Menkul Değerler", "AL", 71.5), ("Deneme Yatırım", "AL", 68.0), ("Numune Menkul", "TUT", 57.0), ("Temsil Yatırım", "AL", 66.4), ("Misal Menkul", "TUT", 55.0), ("Şablon Yatırım", "SAT", 46.0)])]})
    HB = ["Örnek Şirket üçüncü çeyrekte beklentinin üzerinde net kâr açıkladı, analistler hedef fiyatları gözden geçiriyor", "Sanayi üretimi kasımda yüzde 1,4 arttı",
          "Merkez Bankası faiz kararını açıkladı: piyasalar yıl sonu için ne bekliyor", "Çelik fiyatlarında gerileme sürüyor", "Borsa İstanbul'da haftanın öne çıkan şirket haberleri", "Enerji maliyetleri yılbaşında yeniden belirlenecek"]
    mp.setattr(sg, "_getir", lambda sorgu, gun: [{"baslik": HB[(i + len(sorgu)) % 6], "link": f"https://example.com/h{i}", "kaynak": "Örnek Haber Ajansı", "tarih": dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=7 * i)} for i in range(6)])
    (kl / "piyasa_degerleme.json").write_text(json.dumps({"tarih": "2026-12-21", "bugun": {"tarih": "2026-12-21", "fk": 8.8, "pddd": .99},
        "kiyas": {"fk": {"yuzdelik_10y": .5, "ortanca_10y": 9.0, "ifade": "geçmişinin olağan aralığında"}, "pddd": {"yuzdelik_10y": .01, "ortanca_10y": 1.6, "ifade": "geçmişine göre ucuz"}}}))
    fon = lambda kod, ad, u, b, f, on=False: {"kod": kod, "ad": ad, "puan": 80 if on else 55, "oneri": on, "uygun": True, "ucret": u, "buyukluk": b, "takip_fark": f, "akran_fark": f, "reel_net": f - .02, "neden": "", "gerekce": "Ücreti düşük, kıyasını yakından izliyor."}
    (kl / "fonlar.json").write_text(json.dumps({"tarih": "2026-12-21", "yil": 3, "eksik": [], "endeks_hisseleri": {"XU030": KOD, "tarih": "2026-12-21"}, "kovalar": {
        "bist30": {"ad": "BIST 30 endeks fonu", "pay_notu": "Hisse payının yarısı", "kiyas": "BIST 30 fiyat endeksi", "kiyas_yillik": .31, "stopaj": 0.0, "fonlar": [fon("OR1", "ÖRNEK PORTFÖY BIST 30 ENDEKSİ HİSSE SENEDİ (TL) FONU (HİSSE SENEDİ YOĞUN FON)", 1.5, 1.5e8, .057, True), fon("OR2", "İKİNCİ", 2.0, 2.2e9, .044), fon("OR3", "ÜÇÜNCÜ", 2.9, 9e8, -.012)]},
        "altin": {"ad": "Altın fonu", "pay_notu": "Altın payı", "kiyas": "Gram altın (TL)", "kiyas_yillik": .52, "stopaj": .175, "fonlar": [fon("OR4", "ÖRNEK PORTFÖY ALTIN KATILIM FONU", 1.1, 2.4e10, -.021, True), fon("OR5", "B", 1.9, 1.1e10, -.034)]},
        "katilim": {"ad": "Katılım para piyasası fonu", "pay_notu": "Fon payı", "kiyas": "Kovadaki fonların ortancası", "stopaj": .175, "fonlar": [fon("OR6", "ÖRNEK PORTFÖY KATILIM PARA PİYASASI FONU", 1.0, 1e10, .005, True), fon("OR7", "C", 1.6, 4e9, -.003)]}}}))
    (kl / "dusus_dayanim.json").write_text(json.dumps({"tarih": "2026-12-19", "son_hafta": "2026-12-18", "endeks_degisim": -.21, "endeks_son": 11240, "zirve": {"dusus_esigi": 9554, "zirveden": -.02},
        "donem": {"suren": False, "zirve": "2026-05-08", "dip": "2026-09-25", "derinlik": .21, "sinyal": "2026-11-13", "toparlanma_esigi": 9000, "esige_kalan": 0, "tutma_bitis": "2027-11-12", "tutuluyor": True},
        "hisseler": [{"kod": k, "sira": i + 1, "secili": i < 10, "degisim": .12 - i * .02, "goreceli": .33 - i * .02, "sinyalden_beri": .08 - i * .013} for i, k in enumerate(KOD)]}))
    mp.setattr(birlesik := bs, "_reel_faiz", lambda: .059)
    ol = sr.olustur
    def olustur(*a, **k):
        r = ol(*a, **k); r.skor = {**(r.skor or {}), "on_filtre": True, "skor": 3.8, "veri_kapsami": .95, "p_degerleme": 4.1, "p_kalite": 3.9, "p_bilanco": 4.2, "p_trend_goreceli_guc": 3.1, "p_asagi_yon_riski": 3.4}
        r.karar = ("uygun", "Skor 3.80 / 5. Eşik 3.5; kriterlerimize uyuyor.")
        r.oran_maddeleri.append(sr.Madde("FD/FAVÖK", "zayif", "FD/FAVÖK 9,0, sektör ortalaması 6,5. Sektöre göre %38 daha pahalı."))
        return r
    mp.setattr(sr, "olustur", olustur)
    import test_temel_ozet as tt
    DON = [f"{y}Q{q}" for y in (2026, 2025, 2024, 2023) for q in (4, 3, 2, 1)][1:13]
    class T:
        def __init__(self, kod): self.info = dict(trailingPE=7.7, priceToBook=1.15, enterpriseToEbitda=10.07, marketCap=43e9, floatShares=17.47)
        def get_balance_sheet(self, **k):
            b = tt._bilanco(420.0) * 6.4e7; return pd.DataFrame({d: (b.iloc[:, 0] if i < 4 else b.iloc[:, 4] * .86) for i, d in enumerate(DON)})
        def get_income_stmt(self, **k):
            c = [130, 120, 110, 100, 90, 85, 80, 75, 71, 66, 60, 55]
            bir = {}; prev = None
            for d, v in zip(DON[::-1], c[::-1]): bir[d] = (0 if d.endswith("Q1") else bir.get(prev, 0)) + v; prev = d
            g = tt._gelir(); kat = g.iloc[:, 0] / g.iloc[0, 0]
            return pd.DataFrame({d: kat * bir[d] * 8.7e7 for d in DON})
        def get_cashflow(self, **k): raise RuntimeError("yok")
    mp.setattr(bp, "Ticker", T)
    st.cache_data.clear()
    return True

_rc = st.set_page_config
kur()
runpy.run_path(str(KOK / "streamlit_app.py"), run_name="__main__")
