"""Sektöre göre adil değer ARALIĞI (yalnızca bilgi; puan ve kararı etkilemez).

Kullanıcı isteği (08.12.2026): "Havacılıkta F/K hep şu kadardan olur, şu marjlar, son 3 bilanço, sektörün
durumu; adil değer şu aralıkta olabilir." Adil değer yayınlayanların yöntemine bakılarak kuruldu:
  - InvestingPro: birden çok modelin ortalaması, benzer şirketler otomatik ve sektöre uygun modeller,
    aşırı uçlar atılır, sonuçla birlikte belirsizlik düzeyi verilir.
  - Simply Wall St "Fair Ratio": şirketin büyümesine ve riskine göre piyasanın ödemesi beklenen F/K;
    benzerler sektör, büyüme aşaması ve marja göre seçilir.
  - Morningstar: tek fiyat yerine adil değer + belirsizlik; belirsizlik arttıkça bant genişler.
  - Aracı kurumlar (İş Yatırım vb.): ağırlıkla indirgenmiş nakit akımı (İNA) + benzer şirket çarpanları.
    İNA için kâr tahmini gerekir; ücretsiz kaynakta yok, bu yüzden burada İNA yok (kurum hedefleri
    "Kurum tahminleri" sekmesinde ayrıca gösterilir).

Yöntem:
  1. Benzer grup: config/alt_sektor.yaml (iş modeli, ör. havayolu ≠ havalimanı), yoksa BIST sektörü.
  2. "Normal" çarpan bandı: grup şirketlerinin (kendisi dahil) son 5 yıllık ortalama F/K ve FD/FAVÖK'lerinin
     %25–%75 aralığı (en az 3 şirket). Az ise şirketin kendi geçmiş ortalaması ±%15. Ortalamalar 27.12.2026'dan beri kendi
     haftalık hesabımız (`src/carpan_gecmisi.py`); eskiden İş Yatırım'ın dönemi yazmayan ortalamalarıydı.
  3. Bant içindeki yer: ortadan başlar; FAVÖK marjı grubun 3 puan üstündeyse yukarı, altındaysa aşağı;
     son 3 bilançoda (yıllıklandırılmış) net marj 1 puandan fazla iyileştiyse yukarı, kötüleştiyse aşağı.
  3b. PD/DD–ROE modeli (bankalar ve holdingler için özellikle): özkaynak kârlılığı yüksek şirket daha yüksek
     PD/DD hak eder. Grubun bugünkü "PD/DD ÷ ROE" oranlarının %25–%75 aralığı × şirketin ROE'si = hedef PD/DD.
  4. Fiyat: F/K modelinde fiyat × hedef F/K / F/K; FD/FAVÖK modelinde (hedef × FAVÖK − net borç) / pay.
  5. Sonuç aralık olarak (modellerin alt / orta / üst fiyatlarının ortancası); tek model ya da kendi geçmişi
     kullanıldıysa belirsizlik "yüksek" yazılır.
  6. Kullanılamaz aralık verilmez (10.12.2026, ASTOR 77,57–246,94 TL): modellerin orta fiyatları birbirinden
     fiyatın %50'sinden fazla uzaksa ya da aralık fiyatın %60'ından genişse "belirsiz" denir, aralık gösterilmez;
     modeller ayrı ayrı ve ayrışmanın nedeniyle listelenir. Eskiden bu durumda en uçtaki iki model birleştirilip
     fiyatın yarısından iki katına uzanan aralık gösteriliyordu.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src import finans_adil
from src import fiyat_olcek

KOK = Path(__file__).resolve().parents[1]
ALT_SEKTOR_DOSYASI = KOK / "config" / "alt_sektor.yaml"
GRUP_MIN = 3
KENDI_BANT = 0.15
LIKIT_MIN_MN_USD = 1.0
MARJ_ESIK = 0.03
TREND_ESIK = 0.01
# (ad, güncel sütun, tarihsel ortalama sütunu, makul üst sınır)
MODELLER = [("F/K", "fk", "fk_tarihsel_ort", 40.0), ("FD/FAVÖK", "fd_favok", "fd_favok_tarihsel_ort", 25.0)]
# Sektöre uygun olmayan modeller (InvestingPro da modelleri sektöre göre eşler; denetim 08.12.2026):
# finans şirketlerinde ve holdinglerde FAVÖK anlamlı değil; GYO'larda kâr değerleme kazancıyla oynadığı için
# yalnızca PD/DD kullanılır.
FAVOKSUZ = ("Banka", "Sigorta", "Aracı kurum", "Finansal kiralama/faktoring", "Holding", "Yatırım ortaklığı")
YALNIZ_PDDD = ("GYO",)
AYRISMA_MAX = 0.5            # modellerin orta fiyatları arası fark / fiyat; üstünde aralık verilmez
GENISLIK_MAX = 0.6           # (üst − alt) / fiyat; üstünde aralık verilmez
UC_UST, UC_ALT = 1.0, -0.6   # InvestingPro gibi: fiyata göre +%100 üstü / −%60 altı sonuç güvenilmez sayılır
ROE_MIN = 0.03
# Aralık neden verilmedi (sonuc["durum"]): yöntemler ayrışıyor / aralık çok geniş / bütün sonuçlar aşırı uçta
AYRISIK, GENIS, UCTA = "ayrisik", "genis", "ucta"
GENIS_NEDEN = "Hesabın verdiği aralık, tek bir adil değer demek için çok geniş."
# Yöntemin ekrandaki sade adı ve oranı
YONTEM_ADI = {"F/K": ("Net kâra göre", "F/K"), "FD/FAVÖK": ("Faaliyet kârı ve borca göre", "FD/FAVÖK"),
              "PD/DD": ("Özkaynağa göre", "PD/DD"), "PD/DD–ROE": ("Özkaynak kârlılığına göre", "PD/DD"),
              "F/K (tekrarlayan kâr)": ("Tekrarlayan kâra göre", "F/K"),
              "Gerekçeli PD/DD": ("Özkaynak kârlılığına göre", "PD/DD"),
              "Gerekçeli PD/DD (reel)": ("Özkaynak kârlılığına göre", "PD/DD")}
BENZER_YONTEM = ("Yöntem Simply Wall St'in \"adil F/K\" yaklaşımına (şirketin marjı ve gidişatına göre "
                 "sektörün normal çarpanı) ve Morningstar'ın aralıklı adil değerine benzer; aracı kurumlar "
                 "ise çoğunlukla kâr tahminine dayalı indirgenmiş nakit akımı (İNA) kullanır.")


def alt_sektor_haritasi(dosya: Path = ALT_SEKTOR_DOSYASI) -> dict[str, str]:
    try:
        veri = yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return {str(k).upper(): ad for ad, g in (veri.get("gruplar") or {}).items() for k in (g or {}).get("uyeler", [])}


def is_sektoru_haritasi(resmi: dict[str, str] | None = None) -> dict[str, str]:
    """Asıl işe göre sektör (12.12.2026): alt grubu olan hisse için alt grup (FROTO -> Otomotiv üreticileri), olmayan
    için resmi BIST sektörü. Ekranda ve sepetteki sektör sınırında kullanılır; canlı puanı etkilemez."""
    return {**{str(k).upper(): v for k, v in (resmi or {}).items()}, **alt_sektor_haritasi()}


def grup_uyeleri(kod: str, evren: pd.DataFrame, alt: dict[str, str]) -> tuple[str | None, list[str]]:
    """(grup adı, üyeler). Alt sektördeyse o grup; değilse BIST sektöründen alt sektöre ayrılmamış olanlar."""
    if kod in alt:
        ad = alt[kod]
        return ad, [k for k, g in alt.items() if g == ad and k in evren.index]
    sektor = evren["sektor"].get(kod) if "sektor" in evren else None
    if sektor is None or pd.isna(sektor):
        return None, [kod]
    return str(sektor), [k for k in evren.index[evren["sektor"] == sektor] if k not in alt or k == kod]


def _sayi(r, k):
    v = r.get(k) if hasattr(r, "get") else None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) or np.isinf(v) else v


def _donem(uyeler: pd.DataFrame, sutun: str, ust_sinir: float) -> str:
    """Ortalamaların dönemi: ' (Oca 2022 – Ara 2026)'; grupta en erken başlangıç, yeni halka açılan varsa notuyla."""
    from src import carpan_gecmisi as cg

    b, s = f"{sutun}_bas", f"{sutun}_son"
    if b not in uyeler or s not in uyeler:
        return ""
    v = pd.to_numeric(uyeler[sutun], errors="coerce")
    x = uyeler[(v > 0) & (v <= ust_sinir) & uyeler[b].notna()]
    m = cg.donem_metni(x[b].min(), x[s].max()) if len(x) else ""
    if not m:
        return ""
    kisa = (pd.to_datetime(x[b]) > pd.to_datetime(x[b]).min() + pd.DateOffset(months=12)).any()
    return f" ({m}{', bazılarında daha kısa' if kisa else ''})"


def marj_trendi(gelir_serileri: pd.DataFrame | None, ceyrek: int = 3) -> dict | None:
    """Son 3 bilançoda yıllıklandırılmış net marj ve net kâr değişimi (enflasyondan etkilenmesin diye marj)."""
    gs = gelir_serileri
    if gs is None or gs.empty or "net_kar_yillik" not in gs or "satis_yillik" not in gs:
        return None
    d = gs[["net_kar_yillik", "satis_yillik"]].dropna()
    d = d[d["satis_yillik"] > 0]
    if len(d) < ceyrek + 1:
        return None
    simdi, once = d.iloc[-1], d.iloc[-1 - ceyrek]
    marj_s, marj_o = simdi["net_kar_yillik"] / simdi["satis_yillik"], once["net_kar_yillik"] / once["satis_yillik"]
    kar = (simdi["net_kar_yillik"] / once["net_kar_yillik"] - 1) if once["net_kar_yillik"] > 0 else None
    return {"marj_simdi": float(marj_s), "marj_once": float(marj_o), "degisim": float(marj_s - marj_o),
            "kar_degisim": None if kar is None else float(kar)}


def hesapla(kod: str, evren: pd.DataFrame | None, fiyat: float | None, net_borc_tl: float | None = None,
            trend: dict | None = None, alt: dict[str, str] | None = None, tekrar: dict | None = None,
            varsayim: dict | None = None) -> dict:
    """tekrar: finans_adil.tek_seferlik çıktısı (finans şirketlerinde tekrarlayan kâr oranı).
    varsayim: finans_adil.varsayimlar çıktısı (gerekçeli PD/DD için özkaynak maliyeti ve büyüme)."""
    kod = kod.upper()
    sonuc = {"kod": kod, "modeller": [], "alt": None, "ust": None, "orta": None, "gerekceler": [],
             "belirsizlik": None, "grup": None, "uyeler": [], "neden": None, "yontem": BENZER_YONTEM}
    if evren is None or kod not in evren.index or not fiyat:
        sonuc["neden"] = "Hisse tarama verisinde yok ya da fiyat alınamadı."
        return sonuc
    alt = alt_sektor_haritasi() if alt is None else alt
    grup, uyeler = grup_uyeleri(kod, evren, alt)
    sonuc["grup"] = grup
    r = evren.loc[kod]
    hacim = pd.to_numeric(evren.get("hacim_3a_mn_usd"), errors="coerce") if "hacim_3a_mn_usd" in evren else None
    likit = [u for u in uyeler if u == kod or hacim is None or (pd.notna(hacim.get(u)) and hacim.get(u) >= LIKIT_MIN_MN_USD)]
    sonuc["uyeler"] = likit
    if finans_adil.finans_mi(grup):
        # Finans şirketleri (14.12.2026): birleşik finans havuzu + tekrarlayan kâr (src/finans_adil.py)
        sonuc["modeller"], sonuc["uyeler"] = finans_adil.modeller(kod, evren, fiyat, (tekrar or {}).get("oran", 1.0),
                                                                  varsayim, tekrar)
        sonuc["uyeler"] = [kod] + sonuc["uyeler"]
        sonuc["tek_seferlik"] = finans_adil.tek_seferlik_metni(tekrar)
        sonuc["genislik_tabani"] = "orta"
        gerekceli = any(m["model"].startswith("Gerekçeli PD/DD") for m in sonuc["modeller"])
        if finans_adil.GEREKCELI:
            # finans_adil_gerekceli: tek seferlik ayıklandıysa ve varsayıma dayalı model varsa belirsizlik artar
            sonuc["kademe"] = int(bool(tekrar and tekrar.get("ceyrekler"))) + int(gerekceli)
        if gerekceli or (finans_adil.GEREKCELI and grup != finans_adil.BANKA
                         and not finans_adil.kendi_grubu_yeter(evren, kod)):
            formul = ("ROE / reel özkaynak maliyeti ile (enflasyon muhasebesi uyguladığı için kârlılık reel)"
                      if any(m["model"] == "Gerekçeli PD/DD (reel)" for m in sonuc["modeller"])
                      else "(ROE − g) / (k − g) ile")
            sonuc["yontem"] = ("Finans şirketlerinde FAVÖK anlamlı değil. Bu şirketin kendi grubunda yeterli emsal "
                               "olmadığı için bankalarla kıyaslanmaz: PD/DD şirketin kendi tekrarlayan özkaynak "
                               f"kârlılığından {formul}, F/K banka dışı finans şirketlerinin bugünkü "
                               "F/K'sıyla hesaplanır. Model, bugünkü tekrarlayan kârlılığın sürdüğünü varsayar.")
        else:
            sonuc["yontem"] = ("Finans şirketlerinde FAVÖK anlamlı olmadığı için değer özkaynak kârlılığı ve defter "
                               "değerine (hak edilen PD/DD) ve tekrarlayan kâra göre F/K'ya dayanır; emsaller şirketin "
                               "kendi grubundaki likit şirketlerdir.")
        return _topla(sonuc, fiyat, r)

    # Bant içindeki yer: marj ve son 3 bilanço gidişatı
    yer = 0.5
    marj = _sayi(r, "favok_marji")
    marj_sutun, marj_ad = ("favok_marji", "FAVÖK marjı") if marj is not None else ("net_marj", "net marjı")
    marj = marj if marj is not None else _sayi(r, "net_marj")
    es_marj = [_sayi(evren.loc[u], marj_sutun) for u in likit if u != kod]
    es_marj = [m for m in es_marj if m is not None]
    if marj is not None and len(es_marj) >= 2:
        fark = marj - float(np.median(es_marj))
        if fark >= MARJ_ESIK:
            yer += 0.2
            sonuc["gerekceler"].append(f"{marj_ad} %{marj * 100:.0f}, benzerlerinden ({_yuzde(np.median(es_marj))}) iyi")
        elif fark <= -MARJ_ESIK:
            yer -= 0.2
            sonuc["gerekceler"].append(f"{marj_ad} %{marj * 100:.0f}, benzerlerinden ({_yuzde(np.median(es_marj))}) zayıf")
        else:
            sonuc["gerekceler"].append(f"{marj_ad} benzerleriyle aynı düzeyde")
    if trend:
        if trend["degisim"] >= TREND_ESIK:
            yer += 0.15
            sonuc["gerekceler"].append(f"son 3 bilançoda net marj iyileşiyor ({_yuzde(trend['marj_once'])} → "
                                       f"{_yuzde(trend['marj_simdi'])})")
        elif trend["degisim"] <= -TREND_ESIK:
            yer -= 0.15
            sonuc["gerekceler"].append(f"son 3 bilançoda net marj geriliyor ({_yuzde(trend['marj_once'])} → "
                                       f"{_yuzde(trend['marj_simdi'])})")
        else:
            sonuc["gerekceler"].append("son 3 bilançoda net marj yatay")
    yer = min(max(yer, 0.1), 0.9)
    yer_trend = 0.5 + (0.15 if trend and trend["degisim"] >= TREND_ESIK else
                       -0.15 if trend and trend["degisim"] <= -TREND_ESIK else 0.0)

    # Fiyat tutarlılığı (eder_denetimi 15.12.2026): çarpanlar ve piyasa değeri bugünkü fiyata ölçeklenir
    c_olcek, p_olcek = fiyat_olcek.olcekler(r, fiyat)
    pdg = _sayi(r, "piyasa_degeri_mn_tl")
    pdg = pdg * 1e6 * p_olcek if pdg else None
    kendi_kullanildi = False
    for ad, sutun, tarihsel, ust_sinir in MODELLER:
        if grup in YALNIZ_PDDD or (ad == "FD/FAVÖK" and grup in FAVOKSUZ):
            continue
        simdi = _sayi(r, sutun)
        if not simdi or simdi <= 0:
            continue
        # FD/FAVÖK: oranı hesapladığımız tanımla (src/oranlar.py: FD = PD + net borç + azınlık, FAVÖK son 12 ay)
        favok_h, nb_h, az_h = _sayi(r, "favok_soy"), _sayi(r, "net_borc"), _sayi(r, "azinlik") or 0.0
        if ad == "FD/FAVÖK" and favok_h is not None and nb_h is not None:
            nb_model, az_model = nb_h, az_h
        else:
            nb_model, az_model, favok_h = net_borc_tl, 0.0, None
        if ad == "FD/FAVÖK" and (nb_model is None or not pdg):
            continue
        if ad == "F/K":
            simdi = simdi * c_olcek
        else:
            if favok_h is None:
                # FAVÖK, çarpanın hesaplandığı piyasa değerinden geri bulunur
                favok_h = (pdg / c_olcek + nb_model + az_model) / simdi
            if favok_h <= 0:
                continue
            simdi = (pdg + nb_model + az_model) / favok_h
        if simdi <= 0 or simdi > ust_sinir * 3:
            continue
        degerler = [_sayi(evren.loc[u], tarihsel) for u in likit]
        degerler = [v for v in degerler if v and 0 < v <= ust_sinir]
        if len(degerler) >= GRUP_MIN:
            alt_c, orta_c, ust_c = (float(np.percentile(degerler, q)) for q in (25, 50, 75))
            kaynak = f"{grup}: {len(degerler)} şirketin son 5 yıl ortalamaları" + _donem(evren.loc[likit], tarihsel, ust_sinir)
        else:
            kendi = _sayi(r, tarihsel)
            if not kendi or kendi <= 0 or kendi > ust_sinir:
                continue
            alt_c, orta_c, ust_c = kendi * (1 - KENDI_BANT), kendi, kendi * (1 + KENDI_BANT)
            kaynak = "şirketin kendi ortalaması" + _donem(evren.loc[[kod]], tarihsel, ust_sinir) + "; yeterli benzer şirket yok"
            kendi_kullanildi = True
        hedefler = [alt_c + max(yer - 0.25, 0) * (ust_c - alt_c), alt_c + yer * (ust_c - alt_c),
                    alt_c + min(yer + 0.25, 1) * (ust_c - alt_c)]
        if ad == "F/K":
            fiyatlar = [fiyat * h / simdi for h in hedefler]
        else:
            fiyatlar = [fiyat * (h * favok_h - nb_model - az_model) / pdg for h in hedefler]
        if fiyatlar[1] <= 0:
            continue
        sonuc["modeller"].append({"model": ad, "simdi": simdi, "bant": (alt_c, orta_c, ust_c), "hedef": hedefler[1],
                                  "fiyatlar": [max(f, 0.0) for f in fiyatlar], "kaynak": kaynak,
                                  "sektor_simdi": _sektor_simdi(evren, likit, sutun, kod, ust_sinir),
                                  "borc_orani": (nb_model + az_model) / pdg if ad == "FD/FAVÖK" else None})
    # PD/DD–ROE: ROE'ye göre hak edilen PD/DD (grubun bugünkü oranları)
    pddd, roe = _sayi(r, "pddd"), _sayi(r, "roe")
    pddd = pddd * c_olcek if pddd else pddd
    if grup in YALNIZ_PDDD and pddd and pddd > 0:
        es = [_sayi(evren.loc[u], "pddd") for u in likit if u != kod]
        es = [v for v in es if v and 0 < v <= 10]
        if len(es) >= GRUP_MIN:
            a, o, u_ = (float(np.percentile(es, q)) for q in (25, 50, 75))
            hedefler = [a + 0.25 * (u_ - a), o, a + 0.75 * (u_ - a)]
            sonuc["modeller"].append({
                "model": "PD/DD", "simdi": pddd, "bant": (a, o, u_), "hedef": o,
                "fiyatlar": [fiyat * h / pddd for h in hedefler],
                "kaynak": f"{grup}: {len(es)} şirketin bugünkü PD/DD'si", "sektor_simdi": None})
    elif pddd and pddd > 0 and roe and roe >= ROE_MIN:
        oranlar = []
        for u in likit:
            if u == kod:
                continue
            pu, ru = _sayi(evren.loc[u], "pddd"), _sayi(evren.loc[u], "roe")
            if pu and pu > 0 and ru and ru >= ROE_MIN:
                oranlar.append(pu / ru)
        if len(oranlar) >= GRUP_MIN:
            a, o, u_ = (float(np.percentile(oranlar, q)) * roe for q in (25, 50, 75))
            hedefler = [a + max(yer_trend - 0.25, 0) * (u_ - a), a + yer_trend * (u_ - a),
                        a + min(yer_trend + 0.25, 1) * (u_ - a)]
            sonuc["modeller"].append({
                "model": "PD/DD–ROE", "simdi": pddd, "bant": (a, o, u_), "hedef": hedefler[1],
                "fiyatlar": [fiyat * h / pddd for h in hedefler], "roe": roe,
                "kaynak": f"{grup}: {len(oranlar)} şirketin bugünkü PD/DD'si ve özkaynak kârlılığı",
                "sektor_simdi": None})
    return _topla(sonuc, fiyat, r)


def _topla(sonuc: dict, fiyat: float, r) -> dict:
    if not sonuc["modeller"]:
        sonuc["neden"] = ("Şirketin F/K, FD/FAVÖK ya da PD/DD'si hesap için uygun değil (ör. zarar ediyor, FAVÖK yok "
                          "ya da geçmiş ortalaması bilinmiyor); aralık verilemiyor.")
        return sonuc
    for x in sonuc["modeller"]:
        p = x["fiyatlar"][1] / fiyat - 1
        x["potansiyel"] = p
        x["kullanildi"] = UC_ALT <= p <= UC_UST
    m = [x for x in sonuc["modeller"] if x["kullanildi"]]
    if not m:
        sonuc["belirsizlik"] = "çok yüksek"
        sonuc["durum"] = UCTA
        sonuc["neden"] = ("Modellerin hepsi aşırı uçta kaldı (fiyata göre +%100 üstü ya da −%60 altı). Kâr geçici olarak "
                          "çok düşük/yüksek ya da çarpanlar olağan dışı; güvenilir bir aralık verilemiyor.")
        return sonuc
    kendi_kullanildi = any("kendi" in x["kaynak"] for x in m)
    sonuc["alt"] = float(np.median([x["fiyatlar"][0] for x in m]))
    sonuc["orta"] = float(np.median([x["fiyatlar"][1] for x in m]))
    sonuc["ust"] = float(np.median([x["fiyatlar"][2] for x in m]))
    ortalar = [x["fiyatlar"][1] for x in m]
    ayrisma = (max(ortalar) - min(ortalar)) / fiyat
    sonuc["ayrisma"] = ayrisma
    taban = sonuc["orta"] if sonuc.get("genislik_tabani") == "orta" else fiyat
    sonuc["genislik"] = (sonuc["ust"] - sonuc["alt"]) / taban
    if ayrisma > AYRISMA_MAX or sonuc["genislik"] > GENISLIK_MAX:
        sonuc["belirsizlik"] = "çok yüksek"
        sonuc["durum"] = AYRISIK if ayrisma > AYRISMA_MAX else GENIS
        sonuc["neden"] = ayrisma_nedeni(m, fiyat, r) if ayrisma > AYRISMA_MAX else GENIS_NEDEN
        sonuc["alt"] = sonuc["orta"] = sonuc["ust"] = None
    else:
        if len(m) == 1 or kendi_kullanildi:
            sonuc["belirsizlik"] = "yüksek"
        else:
            sonuc["belirsizlik"] = "orta" if ayrisma > 0.25 else "düşük"
        if sonuc.get("kademe"):
            sira = ["düşük", "orta", "yüksek"]
            sonuc["belirsizlik"] = sira[min(sira.index(sonuc["belirsizlik"]) + sonuc["kademe"], 2)]
    return sonuc


def yontem_fiyatlari(s: dict) -> list[dict]:
    """Aralık verilemeyen hissede her yöntemin sonucu: [{ad, oran, alt, orta, ust, fark, sayildi}], düşük fiyattan
    yükseğe, aşırı uçta kalıp hesaba katılmayanlar sonda. Aralık varsa ya da hiç yöntem yoksa boş."""
    if not s.get("durum"):
        return []
    satirlar = []
    for m in s["modeller"]:
        ad, oran = YONTEM_ADI.get(m["model"], (m["model"], ""))
        a, o, u = m["fiyatlar"]
        satirlar.append({"ad": ad, "oran": oran, "alt": a, "orta": o, "ust": u, "fark": m["potansiyel"],
                         "sayildi": m["kullanildi"]})
    return sorted(satirlar, key=lambda x: (not x["sayildi"], x["orta"]))


def sayilmayanlar(s: dict) -> list[dict]:
    """Aralık verilen hissede aşırı uçta kalıp hesaba katılmayan yöntemler: [{ad, oran, orta, fark}], düşük fiyattan
    yükseğe. Aralık olduğundan güvenli görünmesin diye ilk ekranda yazılır (27.12.2026)."""
    if s.get("alt") is None:
        return []
    return sorted(({"ad": YONTEM_ADI.get(m["model"], (m["model"], ""))[0], "oran": YONTEM_ADI.get(m["model"], ("", ""))[1],
                    "orta": m["fiyatlar"][1], "fark": m["potansiyel"]} for m in s["modeller"] if not m.get("kullanildi", True)),
                  key=lambda x: x["orta"])


def kisa_neden(s: dict) -> str:
    """İlk ekrandaki kısa neden (fiyatlar tabloda durur, burada yinelenmez)."""
    if s.get("durum") == UCTA:
        tek = len(s["modeller"]) == 1
        return ("Sonuç" if tek else "Bütün sonuçlar") + (" bugünkü fiyattan aşırı uzak, adil değer sayılmaz. Kâr geçici "
                                                         "olarak çok yüksek ya da düşük olabilir.")
    if s.get("durum") == GENIS:
        return GENIS_NEDEN
    if s.get("durum") != AYRISIK:
        return ""
    m = sorted([x for x in s["modeller"] if x["kullanildi"]], key=lambda x: x["fiyatlar"][1])
    dusuk, yuksek = m[0], m[-1]
    ad = lambda x: YONTEM_ADI.get(x["model"], (x["model"],))[0]  # noqa: E731
    if dusuk["potansiyel"] < 0 < yuksek["potansiyel"]:
        metin = f"{ad(yuksek)} ucuz, {ad(dusuk)[0].lower() + ad(dusuk)[1:]} pahalı görünüyor."
    else:
        metin = "Yöntemlerin verdiği fiyatlar birbirinden çok uzak."
    if any((x.get("borc_orani") or 0) > 1 for x in m):
        metin += " Net borcu piyasa değerinden büyük, bu yüzden borcu sayan sonuç küçük değişiklikle bile çok oynar."
    return metin


def ayrisma_nedeni(modeller: list[dict], fiyat: float, r) -> str:
    """Modeller neden birbirinden uzak: sade Türkçe açıklama (aralık verilmediğinde gösterilir)."""
    sirali = sorted(modeller, key=lambda x: x["fiyatlar"][1])
    dusuk, yuksek = sirali[0], sirali[-1]
    metin = ("Yöntemler birbirinden çok uzak, tek bir aralık yanıltıcı olur: "
             + ", ".join(f"{x['model']}'a göre {_sayi_tr(x['fiyatlar'][1], 2)} TL" for x in sirali)
             + f" (fiyat {_sayi_tr(fiyat, 2)} TL).")
    adlar = {dusuk["model"], yuksek["model"]}
    if "F/K" in adlar and "FD/FAVÖK" in adlar:
        nm, fm = _sayi(r, "net_marj"), _sayi(r, "favok_marji")
        ek = f" (FAVÖK marjı {_yuzde(fm)}, net marj {_yuzde(nm)})" if nm is not None and fm is not None else ""
        if yuksek["model"] == "FD/FAVÖK":
            metin += (" Şirket FAVÖK'üne göre ucuz, net kârına göre pahalı görünüyor: FAVÖK'ün net kâra dönüşümü "
                      f"benzerlerinden zayıf{ek}; finansman gideri, kur ya da parasal kayıp kârı eritiyor olabilir.")
        else:
            metin += (" Şirket net kârına göre ucuz, FAVÖK'üne göre pahalı görünüyor: net kâr esas faaliyet dışı "
                      f"gelirlerle şişmiş olabilir{ek}; düzeltilmiş F/K'ya bakın.")
    elif adlar & {"PD/DD–ROE", "PD/DD", "F/K (tekrarlayan kâr)", "Gerekçeli PD/DD", "Gerekçeli PD/DD (reel)"}:
        metin += " Özkaynağa göre değer ile kâra göre değer ayrışıyor; özkaynak kârlılığı geçici olarak yüksek ya da düşük olabilir."
    return metin


def _sektor_simdi(evren, uyeler, sutun, kod, ust_sinir) -> float | None:
    d = [_sayi(evren.loc[u], sutun) for u in uyeler if u != kod]
    d = [v for v in d if v and 0 < v <= ust_sinir]
    return float(np.median(d)) if len(d) >= GRUP_MIN else None


def _yuzde(v: float) -> str:
    return ("-" if v < 0 else "") + f"%{abs(v) * 100:.0f}"


def _sayi_tr(v: float, basamak: int = 1) -> str:
    return f"{v:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ozet_metni(s: dict, fiyat: float | None) -> str:
    """Sade Türkçe: 'Havalimanı ve yer hizmetleri şirketleri genelde 9–13 F/K'dan işlem görür; ...'"""
    if not s.get("modeller") or s.get("alt") is None:
        return s.get("neden") or "Aralık verilemiyor."
    parcalar = []
    for m in [x for x in s["modeller"] if x.get("kullanildi", True)]:
        a, _, u = m["bant"]
        if m["model"] == "PD/DD":
            parcalar.append(f"{s['grup']} şirketleri bugün genelde {_sayi_tr(a, 2)}–{_sayi_tr(u, 2)} PD/DD ile "
                            f"fiyatlanıyor ({s['kod']} şu an {_sayi_tr(m['simdi'], 2)}); GYO'larda kâr, değerleme "
                            "kazancıyla oynadığı için yalnızca PD/DD kullanılır")
        elif m["model"] == "Gerekçeli PD/DD":
            v = m["varsayim"]
            roe_ek = (f" (tek seferlik kâr hariç; dahil {_yuzde(m['roe_ham'])})"
                      if m.get("roe_ham") and abs(m["roe_ham"] - m["roe"]) > 0.005 else "")
            g = min(v["g"], v["k"] - finans_adil.MIN_FARK)
            parcalar.append(f"Özkaynak kârlılığı {_yuzde(m['roe'])}{roe_ek}. Özkaynak maliyeti {_yuzde(v['k'])} "
                            f"({v['k_metin']}) ve uzun vadeli büyüme {_yuzde(g)} ({v['g_metin']}) varsayımıyla bu "
                            f"kârlılık {_sayi_tr(a, 2)}–{_sayi_tr(u, 2)} PD/DD'yi hak ediyor ({s['kod']} şu an "
                            f"{_sayi_tr(m['simdi'], 2)}); kârlılık düşerse değer de düşer")
        elif m["model"] == "Gerekçeli PD/DD (reel)":
            v = m["varsayim"]
            kr = finans_adil.reel_k(v["k"], v["g"])
            parcalar.append(f"Özkaynak kârlılığı {_yuzde(m['roe'])}; şirket enflasyon muhasebesi uyguladığı için bu "
                            f"kârlılık enflasyondan arındırılmış (reel). Reel özkaynak maliyeti yaklaşık {_yuzde(kr)} "
                            f"(özkaynak maliyeti {_yuzde(v['k'])}, enflasyon beklentisi {_yuzde(v['g'])}) ve reel büyüme "
                            f"olmadığı varsayımıyla bu kârlılık {_sayi_tr(a, 2)}–{_sayi_tr(u, 2)} PD/DD'yi hak ediyor "
                            f"({s['kod']} şu an {_sayi_tr(m['simdi'], 2)}); kârlılık düşerse değer de düşer")
        elif m["model"] == "F/K (tekrarlayan kâr)":
            parcalar.append(f"{m['kaynak'].split(':')[0].capitalize()} bugün genelde {_sayi_tr(a)}–{_sayi_tr(u)} F/K ile işlem görüyor "
                            f"({s['kod']} tekrarlayan kârla {_sayi_tr(m['simdi'])})")
        elif m["model"] == "PD/DD–ROE" and finans_adil.finans_mi(s.get("grup")):
            roe_ek = (f" (tek seferlik kâr hariç; dahil {_yuzde(m['roe_ham'])})"
                      if m.get("roe_ham") and abs(m["roe_ham"] - m["roe"]) > 0.005 else "")
            parcalar.append(f"Özkaynak kârlılığı {_yuzde(m['roe'])}{roe_ek}; {m['kaynak'].split(':')[0]} arasında bu kârlılık bugün "
                            f"genelde {_sayi_tr(a, 2)}–{_sayi_tr(u, 2)} PD/DD ile fiyatlanıyor ({s['kod']} şu an "
                            f"{_sayi_tr(m['simdi'], 2)})")
        elif m["model"] == "PD/DD–ROE":
            parcalar.append(f"Özkaynak kârlılığı {_yuzde(m['roe'])}; {s['grup']} grubunda bu kârlılık bugün genelde "
                            f"{_sayi_tr(a, 2)}–{_sayi_tr(u, 2)} PD/DD ile fiyatlanıyor ({s['kod']} şu an "
                            f"{_sayi_tr(m['simdi'], 2)})")
        elif "kendi" in m["kaynak"]:
            donem = m["kaynak"].partition("(")[2].partition(")")[0]
            parcalar.append(f"{s['kod']} {f'{donem} arasında' if donem else 'geçmişte'} ortalama {_sayi_tr(m['bant'][1])} {m['model']}'dan işlem görmüş "
                            f"(şu an {_sayi_tr(m['simdi'])}); yeterli benzer şirket olmadığı için kendi geçmişi esas alındı")
        else:
            cumle = (f"{s['grup']} grubundaki şirketler genelde {_sayi_tr(a)}–{_sayi_tr(u)} {m['model']}'dan işlem görür "
                     f"({s['kod']} şu an {_sayi_tr(m['simdi'])})")
            if m.get("sektor_simdi"):
                fark = m["sektor_simdi"] / m["bant"][1] - 1
                if abs(fark) >= 0.15:
                    cumle += (f"; sektör şu an geçmişinin {_yuzde(abs(fark))} "
                              + ("altında" if fark < 0 else "üstünde") + " fiyatlanıyor")
            parcalar.append(cumle)
    metin = ". ".join(parcalar) + "."
    if s["gerekceler"]:
        metin += " " + s["kod"] + ": " + "; ".join(s["gerekceler"]) + "."
    metin += f" Adil aralık {_sayi_tr(s['alt'], 2)}–{_sayi_tr(s['ust'], 2)} TL"
    if fiyat:
        metin += f" (şu anki fiyat {_sayi_tr(fiyat, 2)} TL)"
    return metin + "."
