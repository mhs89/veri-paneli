"""Tüm BIST'i tarar, en iyi adayları ve takip listesini puanlar.

Kullanım:
    python -m src.tarama                 # tüm BIST taraması + takip listesi
    python -m src.tarama THYAO ASELS     # yalnızca belirli hisseler
"""
from __future__ import annotations

import sys
import threading
import time
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from src import bilanco, getiri, metrikler, temel_skor, veri

KOK = Path(__file__).resolve().parent.parent


def takip_listesi() -> list[str]:
    with open(KOK / "config" / "takip_listesi.yaml", encoding="utf-8") as f:
        return [h["kod"] for h in yaml.safe_load(f)["hisseler"]]


def sektor_medyanlarini_doldur(tum: dict[str, dict]) -> None:
    df = pd.DataFrame([{"kod": k, "sektor": m.get("sektor"), "fk": m.get("fk")} for k, m in tum.items()])
    df = df[df["fk"].fillna(0) > 0]
    medyan = df.groupby("sektor")["fk"].median().to_dict()
    for m in tum.values():
        if m.get("sektor") in medyan:
            m["sektor_fk_medyan"] = medyan[m["sektor"]]


EVREN_ALANLARI = ["roe", "favok_marji", "net_marj", "sektor", "sektor_grubu", "yabanci_payi",
                  "fk", "pddd", "fd_favok", "temettu_verimi", "net_borc_favok", "nakit_donusumu", "cari_oran",
                  "duz_fk"]
HESAP_ALANLARI = ("fk", "pddd", "fd_favok", "roe", "favok_marji", "net_marj", "net_borc_favok", "nakit_donusumu",
                  "cari_oran", "duz_fk")


def _evrenle_birlestir(m: dict, satir: pd.Series | None) -> dict:
    """İş Yatırım tarama ekranındaki değerlerle eksik alanları doldurur."""
    if satir is None:
        return m
    hesap = satir.get("oran_kaynak") == "hesap"
    for alan in EVREN_ALANLARI:
        deger = satir.get(alan)
        bos = deger is None or (isinstance(deger, float) and pd.isna(deger))
        if hesap and alan in HESAP_ALANLARI:
            # Mali tablolardan bizim hesapladığımız oran (src/oranlar.py) kaynağın hazır oranının yerine geçer;
            # finans şirketinde tanımsız oran (FD/FAVÖK, net borç/FAVÖK...) boş kalır, kaynaktan doldurulmaz.
            m[alan] = None if bos else deger
        elif m.get(alan) is None and not bos:
            m[alan] = deger
    degisim = yabanci_degisim_puan(satir.get("yabanci_payi"), satir.get("yabanci_degisim_1a_puan"))
    if degisim is not None:
        m["yabanci_payi_degisim_1ay"] = degisim
    return m


def yabanci_degisim_puan(pay, goreli_yuzde) -> float | None:
    """İş Yatırım'ın "yabancı oranı 1 aylık değişimi"ni yüzde puana (oran olarak) çevirir.

    Kaynak sayıyı yabancı payının GÖRELİ yüzde değişimi olarak veriyor, yüzde puan değil: 09.12.2026'da
    599 hissenin 94'ünde "düşüş" yabancı payının tamamından büyüktü (ör. ADEL pay %0,12, değişim -0,37),
    bu yüzde puan olsaydı imkânsızdı. Eskiden sayı doğrudan yüzde puan sayılıyordu; küçük paylı hisseler
    kolayca 1 ya da 5 alıyordu. Şimdi: puan farkı = bugünkü pay − bugünkü pay / (1 + değişim/100).
    Pay bilinmiyorsa çevrilemez (None; skor nötr kalır).
    """
    try:
        pay, r = float(pay), float(goreli_yuzde)
    except (TypeError, ValueError):
        return None
    if pd.isna(pay) or pd.isna(r) or r <= -100 or pay < 0:
        return None
    return pay - pay / (1 + r / 100)


def _kap_bayraklari(m: dict, b: dict, satir: pd.Series | None) -> None:
    """Kaynağın bilançosu boş geldiyse ya da KAP ile tutmadıysa kırmızı bayraklar KAP raporundan (src/kap_denetimi.py). İkisi
    de yoksa bayrak "yok" sayılmaz, hisse "boş" olur: eksik veri puanı yükseltip listeye sokmasın (AYGAZ 22.12.2026)."""
    from src import kap_denetimi as kd

    if satir is None or "veri_durumu" not in satir.index:
        return
    bos = not b.get("dolu")
    if kd.kullanilir_mi(satir.get("veri_durumu")):        # KAP raporu okunmuş
        if bos or satir.get("veri_durumu") == kd.KAPTAN:
            kap = satir.get("kap_bayrak")
            m["kirmizi_bayraklar"] = kap.split("; ") if isinstance(kap, str) and kap and not bilanco.finansal_mi(m) else []
    elif bos:
        m["veri_durumu"], m["veri_notu"] = kd.BOS, "kaynağın bilançosu boş geldi"


# Arayüz, taramayı çalıştırdığı iş parçacığında bunu ayarlayarak hisseleri aynı anda puanlatır (sayi, baslatici:
# havuzdaki her iş parçacığında bir kez çalışan fonksiyon). Ayarlanmamışsa (GitHub Actions) hisseler sırayla puanlanır.
ES_ZAMANLI = threading.local()


def puanla(kodlar: list[str], evren_df: pd.DataFrame | None = None, bilanco_kontrol: bool = True) -> pd.DataFrame:
    """Verilen hisseleri puanlar. evren_df verilirse oranlar sektör içi sıralamayla puanlanır."""
    kurallar = temel_skor.kurallari_oku()
    kurallar["getiri_varsayimlari"] = getiri.varsayimlari_guncelle(kurallar["getiri_varsayimlari"])
    endeks = metrikler._guvenli(lambda: veri.endeks_gecmisi("XU100", "2y"))

    def bir(i_k):
        i, k = i_k
        m = metrikler.topla(k, endeks)
        satir = evren_df.loc[k] if evren_df is not None and k in evren_df.index else None
        m = _evrenle_birlestir(m, satir)
        if satir is not None and "veri_durumu" in satir.index:
            m["veri_durumu"], m["veri_notu"] = satir.get("veri_durumu"), satir.get("veri_notu")
        if bilanco_kontrol:
            b = metrikler._guvenli(lambda k=k, i=i: bilanco.topla(k, tanilama=(i == 0), finansal=bilanco.finansal_mi(m)), {}, etiket=f"{k} bilanço") or {}
            m["kirmizi_bayraklar"] = b.get("kirmizi_bayraklar", [])
            _kap_bayraklari(m, b, satir)
            m.setdefault("nakit_donusumu", b.get("nakit_donusumu"))
            m.setdefault("esas_faaliyet_payi", b.get("esas_faaliyet_payi"))
            if m.get("roe") is None:
                m["roe"] = b.get("roe_bilanco")
        return k, m

    paralel = max(int(getattr(ES_ZAMANLI, "sayi", 1) or 1), 1)
    bitti = getattr(ES_ZAMANLI, "bitti", None)  # her hisse bitince (ya da atlanınca) haber: ilerleme çubuğu
    atlanan: list[str] = []
    if paralel > 1 and len(kodlar) > 1:
        tum, atlanan = _paralel_puanla(bir, kodlar, paralel, bitti)
    else:
        tum = {}
        for i_k in enumerate(kodlar):
            k, m = bir(i_k)
            tum[k] = m
            if bitti:
                bitti(k)
    sektor_medyanlarini_doldur(tum)

    # Sektör içi puanlar: evren varsa evrenle birlikte, yoksa yalnızca bu hisseler arasında
    taban = pd.DataFrame.from_dict(tum, orient="index")
    if "sektor_grubu" in taban:   # Metal eşya, makine iş alanına bölünür (evrenle aynı gruplar)
        from src import evren as _evren
        taban["sektor_grubu"] = [_evren.puan_grubu(k, g) if isinstance(g, str) else g
                                 for k, g in zip(taban.index, taban["sektor_grubu"])]
    if evren_df is not None:
        taban = pd.concat([evren_df.drop(index=taban.index, errors="ignore"), taban])
    gp_df = temel_skor.goreceli_puanlar(taban, min_grup=kurallar.get("skor", {}).get("sektor_ici_min_hisse", 5)) \
        if len(taban) >= 20 else None

    satirlar = []
    for kod, m in tum.items():
        gp = gp_df.loc[kod].to_dict() if gp_df is not None and kod in gp_df.index else None
        s = temel_skor.degerlendir(kod, m, kurallar, gp)
        s["sektor"] = m.get("sektor_grubu") or m.get("sektor")
        if "veri_durumu" in m:
            s["veri_durumu"], s["veri_notu"] = m["veri_durumu"], m["veri_notu"]
        s.update({"kapanis": m.get("kapanis"), "hedef_potansiyel": m.get("hedef_potansiyel"), "hedef_ort": m.get("hedef_ort"),
                  "goreceli_guc_26h": m.get("goreceli_guc_26h")})
        s.update(getiri.potansiyel_hesapla(m, kurallar["getiri_varsayimlari"], kurallar["satis"]["stop_yuzde_max"]))
        konsensus = getiri.kurum_konsensusu(m)
        s["kurum_dagilim"] = (
            f"{m['kurum_al']}/{m.get('kurum_tut', 0)}/{m.get('kurum_sat', 0)}" if m.get("kurum_al") is not None else None
        )
        s["konsensus"] = konsensus
        s["kurumla_uyum"] = getiri.kurumla_uyum(s["skor"], konsensus)
        satirlar.append(s)
    df = pd.DataFrame(satirlar).sort_values("skor", ascending=False, na_position="last")
    df.attrs["atlanan"] = atlanan
    return df


HISSE_SURE_SN = 180      # arayüz taramasında bir hisse bundan uzun sürerse beklenmez, atlanır


def _paralel_puanla(bir, kodlar: list[str], paralel: int, bitti=None,
                    hisse_sure: float | None = None, saat=time.monotonic) -> tuple[dict, list[str]]:
    """Hisseleri aynı anda (en çok `paralel` tanesi) puanlar; takılan hisse taramayı durdurmaz.

    11.12.2026: 15 hisselik takip listesi taraması 2 dakika boyunca %0'da kaldı. İlerleme yalnızca yeni hisse
    başlayınca artıyordu ve bir hisse için süre sınırı yoktu. Artık her biten hisse sayılır; HISSE_SURE_SN'yi aşan
    hisse beklenmez ve yeri sıradaki hisseye verilir (onun iş parçacığı arka planda kendiliğinden biter).
    Döndürür: (kod -> metrikler, verilen sırayla; atlanan kodlar)."""
    import queue

    hisse_sure = HISSE_SURE_SN if hisse_sure is None else hisse_sure
    baslatici = getattr(ES_ZAMANLI, "baslatici", None)
    kuyruk: queue.Queue = queue.Queue()
    sira = list(enumerate(kodlar))
    suren: dict[str, float] = {}  # kod -> başlama anı
    sonuc: dict = {}
    atlanan: list[str] = []

    def calis(i_k):
        try:
            if baslatici:
                baslatici()
            kuyruk.put(("tamam", i_k[1], bir(i_k)))
        except BaseException as e:  # noqa: BLE001 - hata ana akışa iletilir
            kuyruk.put(("hata", i_k[1], e))

    def bitir(k: str) -> None:
        suren.pop(k, None)
        if bitti:
            bitti(k)

    while sira or suren:
        while sira and len(suren) < paralel:
            i_k = sira.pop(0)
            suren[i_k[1]] = saat()
            threading.Thread(target=calis, args=(i_k,), name=f"puanla_{i_k[1]}", daemon=True).start()
        try:
            tur, k, deger = kuyruk.get(timeout=1.0)
        except queue.Empty:
            tur = None
        if tur is not None and k in suren:
            if tur == "tamam":
                sonuc[k] = deger[1]
            else:
                atlanan.append(k)
                print(f"[uyari] {k}: {type(deger).__name__}: {deger}, atlandı", file=sys.stderr)
            bitir(k)
        simdi = saat()
        for k, t0 in list(suren.items()):
            if simdi - t0 > hisse_sure:
                atlanan.append(k)
                print(f"[uyari] {k}: {hisse_sure:.0f} sn içinde bitmedi, atlandı", file=sys.stderr)
                bitir(k)
    return {k: sonuc[k] for k in kodlar if k in sonuc}, atlanan


def evren_taramasi(kurallar: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Ana evren BIST 100; ayrıca BIST 100 dışındaki likit hisselerden gelecek vadedenler.

    Sektör içi puanlar tüm likit hisseler üzerinden hesaplanır. Ön skorla seçilen adaylar ve
    takip listesi ayrıntılı (fiyat, kurum, bilanço) puanlanır.
    Döndürür: (puan tablosu: 'bolum' sütunu 'BIST 100' / 'BIST 100 dışı', evren verisi).
    """
    from src import evren

    kurallar = kurallar or temel_skor.kurallari_oku()
    ayar = kurallar.get("tarama", {})
    takip = takip_listesi()
    try:
        ev = evren.evren_verisi()
    except Exception as e:
        print(f"[uyari] tüm BIST verisi alınamadı, yalnızca takip listesi: {e}", file=sys.stderr)
        df = puanla(takip)
        df["bolum"], df["takipte"] = "Takip listesi", True
        return df, None
    hacim = ev["hacim_3a_mn_usd"] if "hacim_3a_mn_usd" in ev else pd.Series(0.0, index=ev.index)
    pdeg = ev["piyasa_degeri_mn_tl"] if "piyasa_degeri_mn_tl" in ev else pd.Series(0.0, index=ev.index)
    likit = ev[(hacim.fillna(0) >= ayar.get("min_hacim_mn_usd", 1.0))
               & (pdeg.fillna(0) >= ayar.get("min_piyasa_degeri_mn_tl", 5000)) | ev["bist100"]]
    gp = temel_skor.goreceli_puanlar(likit, min_grup=kurallar.get("skor", {}).get("sektor_ici_min_hisse", 5))

    def on_skor(kodlar, momentum=False):
        skor = {}
        for kod in kodlar:
            p = temel_skor.grup_puanlari(likit.loc[kod].to_dict(), gp.loc[kod].to_dict())
            s = sum(v if v is not None else 3.0 for v in (p["degerleme"], p["kalite"]))
            g = likit.loc[kod].get("getiri_1y_goreceli")
            if momentum and g is not None and not pd.isna(g):
                s += 1.0 if g > 0.10 else (-1.0 if g < -0.10 else 0.0)
            skor[kod] = s
        return pd.Series(skor, dtype=float).sort_values(ascending=False)

    b100 = likit.index[likit["bist100"]].tolist()
    disi = likit.index[~likit["bist100"]].tolist()
    ana_aday = on_skor(b100).head(ayar.get("aday_sayisi", 40)).index.tolist()
    disi_aday = on_skor(disi, momentum=True).head(ayar.get("disi_aday_sayisi", 20)).index.tolist()
    kodlar = list(dict.fromkeys(ana_aday + takip + disi_aday))
    df = puanla(kodlar, likit)
    df["takipte"] = df["kod"].isin(takip)
    df["bolum"] = df["kod"].map(lambda k: "BIST 100" if k in set(b100) else ("BIST 100 dışı" if k in set(disi) else "Takip listesi"))
    return df, likit


BASLIKLAR = {
    "kod": "Hisse", "sektor": "Sektör", "kapanis": "Fiyat", "skor": "Skor (1-5)", "veri_kapsami": "Veri kapsamı",
    "p_degerleme": "Değerleme", "p_kalite": "Kalite", "p_bilanco": "Bilanço", "p_trend_goreceli_guc": "Trend",
    "p_asagi_yon_riski": "Risk", "p_fon_yabanci_akisi": "Fon/yabancı",
    "p_kurum_hedef_revizyon": "Hedef revizyon", "hedef_potansiyel": "Hedefe uzaklık", "geri_alim": "Geri alım (90g)",
    "elenme_nedeni": "Not",
}


OYNAKLIK_BASLIK = "Oynaklık (yıllık)"
OYNAKLIK_ACIKLAMA = ("Son 1 yılın günlük getirilerinden yıllık oynaklık. Yalnız bilgi: skoru, takip listesini ve "
                     "sepeti değiştirmez. Risk puanı da kendi içinde oynaklığa bakar.")


def okunur_tablo(df: pd.DataFrame) -> pd.DataFrame:
    """Rapor için Türkçe başlıklı, boş alanları '–' ile gösteren tablo.

    `oynaklik` sütunu varsa (arayüz taramasında `tarama_etiketleri` ekler) Risk'ten sonra yalnız bilgi olarak gösterilir."""
    t = df.copy()
    basliklar = dict(BASLIKLAR)
    if "oynaklik" in t:
        sira = list(basliklar.items())
        i = [k for k, _ in sira].index("p_asagi_yon_riski") + 1
        basliklar = dict(sira[:i] + [("oynaklik", OYNAKLIK_BASLIK)] + sira[i:])
        t["oynaklik"] = pd.to_numeric(t["oynaklik"], errors="coerce").map(
            lambda v: f"%{v * 100:.0f}" if pd.notna(v) else "–")
    for k in basliklar:
        if k not in t:
            t[k] = None
    try:  # ekranda asıl işe göre sektör (12.12.2026); puan BIST sektörünü kullanmaya devam eder
        from src.adil_aralik import alt_sektor_haritasi
        alt = alt_sektor_haritasi()
        t["sektor"] = [alt.get(str(k).upper(), s) for k, s in zip(t["kod"], t["sektor"])]
    except Exception:
        pass
    t["veri_kapsami"] = t["veri_kapsami"].map(lambda v: f"%{v*100:.0f}" if pd.notna(v) else "–")
    t["hedef_potansiyel"] = t["hedef_potansiyel"].map(lambda v: f"{v:+.0%}" if pd.notna(v) else "–")
    t["elenme_nedeni"] = t.apply(lambda r: r["elenme_nedeni"] or ("" if r["on_filtre"] else "Elendi"), axis=1)
    # Skor ve puanlar her zaman iki ondalık (tavan kuralından gelen 3 → "3.00"); geri alım sayısı tam sayı kalır
    ondalik = ["kapanis", "skor", "p_degerleme", "p_kalite", "p_bilanco", "p_trend_goreceli_guc",
               "p_asagi_yon_riski", "p_fon_yabanci_akisi", "p_kurum_hedef_revizyon"]
    for c in ondalik:
        t[c] = pd.to_numeric(t[c], errors="coerce").astype(float)
    t = t[list(basliklar)].rename(columns=basliklar)
    return t.map(lambda v: "–" if v is None or (isinstance(v, float) and pd.isna(v)) else (f"{v:.2f}" if isinstance(v, float) else v))


GRUP_ADLARI = {
    "p_degerleme": "değerleme", "p_kalite": "kalite", "p_makro_sektor": "sektör trendi", "p_bilanco": "bilanço", "p_trend_goreceli_guc": "trend/göreceli güç",
    "p_asagi_yon_riski": "düşük risk", "p_fon_yabanci_akisi": "fon/yabancı akışı",
    "p_kurum_hedef_revizyon": "kurum hedef revizyonu",
}

ACIKLAMA = """
## Tablo nasıl okunur

- **Skor (1-5):** Hissenin temel ve teknik puanlarının ağırlıklı ortalaması. 4 ve üstü güçlü, 3 civarı nötr, 2 ve altı zayıf.
- **Veri kapsamı:** Skorun ne kadarının gerçek veriye dayandığı. %60'ın altındaysa skor güvenilir değildir.
- **Değerleme:** F/K, PD/DD, FD/FAVÖK ve temettü verimine göre ne kadar ucuz (5 = çok ucuz).
- **Değerleme ve kalite puanları sektör içi sıralamadır:** hisse kendi sektöründeki (banka, holding, GYO ayrı) hisselerle karşılaştırılır. Sektörde 5'ten az hisse varsa tüm BIST'le karşılaştırılır.
- **Kalite:** ROE, FAVÖK marjı ve kârın nakde dönüşümü (5 = çok kaliteli). Kırmızı bayrak (brüt marj kırılması, kârın nakde dönmemesi, geçmiş rakamların değiştirilmesi) her biri 1 puan düşürür.
- **Olası değer tuzağı:** Değerleme 4 ve üstü ama kalite 2 ve altı; ucuzluğun bir nedeni olabilir.
- **Tavan kuralı:** Değerleme, kalite veya bilançoda 1,5 ve altı puan alan hissenin toplam skoru en fazla 3 olur. Eksik veri nötr (3) sayılır, hisseyi öne geçirmez.
- **Bilanço:** Borçluluk ve nakit durumu (5 = çok sağlam). Bankalarda sermaye yeterliliği ve takipteki krediler.
- **Trend:** Son 26 haftada BIST 100'e göre performans ve uzun vadeli ortalamanın üstünde olup olmadığı (5 = güçlü yükseliş).
- **Risk:** Fiyat oynaklığı ve kurum hedeflerinin ne kadar dağınık olduğu (5 = düşük risk).
- **Oynaklık (yıllık, yalnız ekranda):** Son 1 yılın günlük getirilerinden yıllık oynaklık. Bilgi içindir; skoru, takip listesini ve sepeti değiştirmez.
- **Fon/yabancı:** Yabancı payının son 1 aydaki değişimi, yüzde puan (5 = 1 puandan fazla artış). Fon akışı henüz skora girmiyor.
- **Hedef revizyon:** Kurumlar hedef fiyatı yükseltiyor mu düşürüyor mu (5 = yükseltiyor).
- **Hedefe uzaklık:** Kurumların ortalama hedef fiyatının bugünkü fiyata göre ne kadar yukarıda olduğu (nominal TL).
- **Potansiyel (reel):** Kurum ortalama hedefine uzaklığın enflasyondan arındırılmış hali.
- **Fona göre fazla:** Hedefe ulaşırsa katılım fonunda beklemekten ne kadar fazla kazandırır. Negatifse fonda beklemek daha mantıklı olabilir.
- **Kurum AL/TUT/SAT:** Hedef fiyat veren kurumların öneri sayıları. **Uyum:** bizim skorumuzla kurumların aynı yönde olup olmadığı.
- **Elendi:** İşlem hacmi çok düşük, son 4 çeyrekte faaliyet zararı var veya iflas riski göstergesi kötü olan hisseler puanlanmaz.
"""


def hisse_yorumu(r: pd.Series) -> str:
    """Her hisse için tek satırlık, kurallardan üretilmiş açıklama."""
    if not r["on_filtre"]:
        return f"- **{r['kod']}:** Puanlanmadı. {r['elenme_nedeni']}."
    puanlar = {ad: r[k] for k, ad in GRUP_ADLARI.items() if pd.notna(r[k])}
    eksik = [ad for k, ad in GRUP_ADLARI.items() if pd.isna(r[k])]
    guclu = [f"{ad} ({p:.1f})" for ad, p in puanlar.items() if p >= 4]
    zayif = [f"{ad} ({p:.1f})" for ad, p in puanlar.items() if p <= 2]
    if pd.isna(r["skor"]):
        return f"- **{r['kod']}:** Puanlanmadı (veri yetersiz, kapsam %{(r.get('veri_kapsami') or 0)*100:.0f})."
    parcalar = [f"Skor {r['skor']:.2f}."]
    if guclu:
        parcalar.append("Güçlü yanı: " + ", ".join(guclu) + ".")
    if zayif:
        parcalar.append("Zayıf yanı: " + ", ".join(zayif) + ".")
    if pd.notna(r.get("hedef_potansiyel")):
        parcalar.append(f"Kurum hedeflerine uzaklık {r['hedef_potansiyel']:+.0%}")
        if pd.notna(r.get("pot_reel")):
            parcalar[-1] += f" (enflasyon sonrası {r['pot_reel']:+.0%}, katılım fonuna göre {r['fona_gore']:+.0%})"
        parcalar[-1] += "."
    def _metin(v):
        return v if isinstance(v, str) and v.strip() and v.lower() != "nan" else None
    if _metin(r.get("konsensus")):
        uyum = _metin(r.get("kurumla_uyum"))
        parcalar.append(f"Kurum görüşü: {r['konsensus']} ({_metin(r.get('kurum_dagilim')) or 'tek kurum'})"
                        + (f", bizim skorla {uyum.lower()}." if uyum else "."))
    if r.get("deger_tuzagi"):
        parcalar.append("**Olası değer tuzağı:** ucuz ama kalitesi zayıf.")
    if r.get("kirmizi_bayraklar"):
        parcalar.append(f"**Kırmızı bayrak:** {r['kirmizi_bayraklar']}.")
    if r["veri_kapsami"] < 0.6:
        parcalar.append(f"Dikkat: veri kapsamı %{r['veri_kapsami']*100:.0f}, skor güvenilir değil.")
    if eksik:
        parcalar.append("Gelmeyen veri: " + ", ".join(eksik) + ".")
    return f"- **{r['kod']}:** " + " ".join(parcalar)


def aciklama_bolumu(df: pd.DataFrame) -> str:
    gecen = df[df["on_filtre"] & df["skor"].notna()]
    ozet = (
        f"\n## Takip listesi özeti\n\nTakip listesindeki {len(df)} hisseden {len(gecen)} tanesi puanlandı.\n"
    )
    yorumlar = "\n## Hisse hisse açıklama\n\n" + "\n".join(hisse_yorumu(r) for _, r in df.iterrows()) + "\n"
    return ozet + yorumlar + ACIKLAMA


GETIRI_BASLIKLARI = {
    "kod": "Hisse", "kapanis": "Fiyat", "hedef_ort": "Ort. hedef", "pot_nominal": "Potansiyel (TL)",
    "pot_reel": "Potansiyel (reel)", "fona_gore": "Fona göre fazla",
    "kurum_dagilim": "Kurum AL/TUT/SAT", "konsensus": "Kurum görüşü", "skor": "Bizim skor", "kurumla_uyum": "Uyum",
}


def getiri_tablosu(df: pd.DataFrame) -> pd.DataFrame:
    t = df.copy()
    for k in GETIRI_BASLIKLARI:
        if k not in t:
            t[k] = None
    t = t.sort_values("pot_reel", ascending=False, na_position="last")
    for k in ["pot_nominal", "pot_reel", "fona_gore"]:
        t[k] = t[k].map(lambda v: f"{v:+.0%}" if pd.notna(v) else "–")
    t = t[list(GETIRI_BASLIKLARI)].rename(columns=GETIRI_BASLIKLARI)
    return t.map(lambda v: "–" if v is None or (isinstance(v, float) and pd.isna(v)) else (f"{v:.2f}" if isinstance(v, float) else v))


def _fon_notu() -> str:
    v = getiri.varsayimlari_guncelle(temel_skor.kurallari_oku()["getiri_varsayimlari"])
    return (f"%{v['katilim_fonu_12ay']*100:.0f} ({v['katilim_fonu_kaynak']}). "
            f"Enflasyon varsayımı %{v['enflasyon_12ay']*100:.0f} ({v['enflasyon_kaynak']}).")


def spekulatif_mi(df: pd.DataFrame, asiri: float = 1.0, zayif_skor: float = 3.0) -> pd.Series:
    """Aşırı yükselmiş (6 ayda endeksin %100'den fazla önünde) VE temeli zayıf (skor < 3 veya değer tuzağı) hisseler.
    Temeli sağlam olup yükselenler elenmez."""
    gg = pd.to_numeric(df.get("goreceli_guc_26h"), errors="coerce") if "goreceli_guc_26h" in df else pd.Series(float("nan"), index=df.index)
    zayif = (pd.to_numeric(df["skor"], errors="coerce") < zayif_skor) | df.get("deger_tuzagi", False).fillna(False).astype(bool)
    return ((gg > asiri) & zayif).fillna(False)


def etiket_bolumu(df: pd.DataFrame) -> str:
    """Etiketli hisseler (bilgi; skora ve sıralamaya girmez)."""
    if "etiket" not in df:
        return ""
    e = df[df["etiket"].fillna("").astype(bool)]
    if not len(e):
        return ""
    from src.etiketler import ETIKETLER
    satirlar = "\n".join(f"- **{r['kod']}** – {r['etiket']}: {r.get('etiket_aciklama') or ''}" for _, r in e.iterrows())
    tanim = "\n".join(f"- **{k}:** {v}" for k, v in ETIKETLER.items())
    return ("\n## Bilgi etiketleri\n\nSkora ve sıralamaya girmez. Geçmişte sonraki 12 aydaki sonuçları "
            "`raporlar/kazanan_analizi_*.md` 7. bölümde.\n\n" + tanim + "\n\n" + satirlar + "\n")


def kap_ekle(df: pd.DataFrame) -> pd.DataFrame:
    """Puanlanan hisselere KAP'tan geri alım ve tedbir bilgisini ekler (alınamazsa boş geçer)."""
    from src import kap_sinyalleri

    df = df.copy()
    df["tedbir"], df["geri_alim"] = False, "–"
    try:
        kap = kap_sinyalleri.toplu(df["kod"].tolist()).set_index("kod")
    except Exception as e:
        print(f"[uyari] KAP sinyalleri: {e}", file=sys.stderr)
        return df
    for c in ["tedbir", "tedbir_baslik", "tedbir_tarih", "geri_alim_90g", "geri_alim_son"]:
        df[c] = df["kod"].map(kap[c]) if c in kap else None
    df["tedbir"] = df["tedbir"].fillna(False).astype(bool)
    df["geri_alim"] = df.apply(lambda r: kap_sinyalleri.geri_alim_metni(r), axis=1)
    return df


def veri_engeli(df: pd.DataFrame) -> pd.Series:
    """Satış, kâr, borç ya da özkaynağı KAP raporuyla tutmayan, boş gelen ya da okunamayan hisseler (22.12.2026)."""
    from src import kap_denetimi as kd

    if "veri_durumu" not in df:
        return pd.Series(False, index=df.index)
    return ~df["veri_durumu"].map(kd.kullanilir_mi).astype(bool)


def haftalik_secim(df: pd.DataFrame, ayar: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Haftalık taramanın dondurduğu seçim: puanı olan, tedbirsiz, spekülatif olmayan, rakamı KAP ile tutan hisselerden
    skora göre BIST 100 ilk `rapor_ilk` ve BIST 100 dışı ilk `disi_rapor_ilk`. Canlı liste de aynı kuralı kullanır."""
    df = df[~veri_engeli(df)].sort_values("skor", ascending=False, na_position="last", kind="mergesort")
    puanli = df[df["skor"].notna() & ~df["tedbir"].astype(bool) & ~df["spekulatif"].astype(bool)]
    return (puanli[puanli["bolum"] == "BIST 100"].head(ayar.get("rapor_ilk", 15)),
            puanli[puanli["bolum"] == "BIST 100 dışı"].head(ayar.get("disi_rapor_ilk", 10)))


def main(argv: list[str]) -> int:
    from src import tms29

    duzeltme = tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (src/resmi_veri.py)
    kodlar = [k.upper() for k in argv[1:]]
    if not kodlar and not duzeltme:
        print("[hata] enflasyon verisi yok, şirket kârları düzeltilemiyor; tarama yapılmadı, eski liste ve puanlar geçerli", file=sys.stderr)
        return 1
    evren_df = None
    if kodlar:
        df = puanla(kodlar)
        df["takipte"] = True
    else:
        df, evren_df = evren_taramasi()
        if "takipte" not in df:
            df["takipte"] = True
    if evren_df is not None and len(df) and veri_engeli(df).mean() > 0.5:
        # Günlük oran işi günlerdir çalışmamış demektir: boş liste dondurulmaz, eski liste ve sepet kalır (iş kırmızı olur)
        print("[hata] hisselerin yarısından çoğunda KAP kontrolü yok (data/oranlar.csv eski ya da eksik); liste yazılmadı",
              file=sys.stderr)
        return 1
    ayar = temel_skor.kurallari_oku().get("tarama", {})
    if "bolum" not in df:
        df["bolum"] = "Takip listesi"
    df = kap_ekle(df)
    df["spekulatif"] = spekulatif_mi(df)
    # Bilgi etiketleri (dinlenmiş büyük, kaymağı yenmiş, spekülatif, değer tuzağı, bilanço sürprizi): skora girmez
    from src import etiketler
    df = metrikler._guvenli(lambda: etiketler.ekle(df, etiketler.piyasa_degeri_sirasi(evren_df)),
                            df.assign(etiket="", etiket_aciklama=""), etiket="etiketler")
    if evren_df is not None:
        from src import skor_gecmisi
        skor_gecmisi.kaydet(df)
    spekler = df[df["spekulatif"]]
    en_iyi, disi_en_iyi = haftalik_secim(df, ayar)
    tedbirli = df[df["tedbir"]]
    if evren_df is not None:
        from src import canli_takip
        metrikler._guvenli(lambda: canli_takip.dondur(pd.concat([en_iyi, disi_en_iyi])), etiket="canlı takip")
    takip_df = df[df["takipte"]]
    tablo = okunur_tablo(takip_df)
    cikti = KOK / "raporlar" / f"tarama_{date.today().isoformat()}.md"
    evren_metni = ""
    if evren_df is not None:
        uyari = df[df["deger_tuzagi"] | df["kirmizi_bayraklar"].fillna("").astype(bool)]
        evren_metni = (
            f"## BIST 100: en iyi {len(en_iyi)} hisse\n\n"
            f"{len(evren_df)} likit hisse (BIST 100 + yeterli hacimli diğerleri) sektör içi sıralandı; "
            "ön skoru en yüksek adaylar ayrıntılı puanlandı.\n\n"
            + okunur_tablo(en_iyi).to_markdown(index=False) + "\n\n"
            + f"## BIST 100 dışı: gelecek vadeden {len(disi_en_iyi)} hisse\n\n"
            "BIST 100'de olmayan ama likit hisseler. Ön elemede değerleme ve kaliteye ek olarak son 1 yılda endeksi "
            "geçip geçmediğine bakıldı. Küçük şirketler daha oynaktır; pozisyon küçük tutulmalı.\n\n"
            + (okunur_tablo(disi_en_iyi).to_markdown(index=False) if len(disi_en_iyi) else "Uygun hisse bulunamadı.") + "\n\n"
            + (("### Tedbirli hisseler (listeden çıkarıldı)\n\nBorsa İstanbul son 30 günde bu hisselere tedbir (VBTS) "
                "uyguladı: brüt takas, tek fiyat, kredili işlem / açığa satış yasağı gibi. Genelde aşırı spekülasyon "
                "işaretidir.\n\n" + "\n".join(f"- **{r['kod']}**: {r['tedbir_baslik']} ({r['tedbir_tarih']:%d.%m.%Y})"
                                                for _, r in tedbirli.iterrows()) + "\n\n") if len(tedbirli) else "")
            + (("### Spekülatif: aşırı yükselmiş ama temeli zayıf (listeden çıkarıldı)\n\n"
                "Son 6 ayda BIST 100'ün %100'den fazla önüne geçmiş ve skoru 3'ün altında ya da değer tuzağı. "
                "Temeli güçlü olup yükselen hisseler elenmez; onlarda çıkış, hedef değere ulaşınca yapılır.\n\n"
                + "\n".join(f"- **{r['kod']}**: 6 ayda endeksin %{r['goreceli_guc_26h']*100:.0f} önünde, skor "
                             + (f"{r['skor']:.1f}" if pd.notna(r['skor']) else "yok") for _, r in spekler.iterrows()) + "\n\n")
               if len(spekler) else "")
            + (("### Rakamı doğrulanamayanlar (listeden çıkarıldı)\n\nSatış, kâr, borç ya da özkaynağı şirketin KAP raporuyla "
                "tutmuyor ya da kaynaktan boş geldi. Düzelene kadar listeye ve sepete girmez.\n\n"
                + "\n".join(f"- **{r['kod']}**: {r.get('veri_notu') or 'kontrol edilemedi'}"
                            for _, r in df[veri_engeli(df)].iterrows()) + "\n\n") if veri_engeli(df).any() else "")
            + (("### Dikkat: değer tuzağı veya kırmızı bayrak\n\n" + "\n".join(hisse_yorumu(r) for _, r in uyari.iterrows()) + "\n\n")
               if len(uyari) else "")
        )
    from src import teknik
    piyasa = teknik.piyasa_durumu(metrikler._guvenli(lambda: veri.endeks_gecmisi("XU100", "2y"), etiket="XU100"))
    ust = (
        f"# Hisse taraması – {date.today().isoformat()}\n\n"
        f"{piyasa['metin']}\n\n"
        "Skor 1–5 arasıdır (5 en iyi). \"Veri kapsamı\" skorun ne kadarının gerçek veriye dayandığını gösterir; "
        "%60'ın altındaki skorlar güvenilir değildir. \"–\" o veri alınamadı demektir.\n"
        "Bilgi amaçlıdır, yatırım tavsiyesi değildir.\n\n"
    )
    getiri_metni = (
        "\n## Getiri potansiyeli ve kurum görüşü\n\n"
        "Reel potansiyele göre sıralıdır. Varsayımlar `config/kurallar.yaml` içindedir. Katılım fonu getirisi: "
        + _fon_notu() + "\n\n"
        + getiri_tablosu(pd.concat([en_iyi, disi_en_iyi, takip_df]).drop_duplicates("kod")).to_markdown(index=False) + "\n"
    )
    cikti.write_text(
        ust + evren_metni + "## Takip listesi\n\n" + tablo.to_markdown(index=False) + "\n" + getiri_metni
        + etiket_bolumu(df)
        + aciklama_bolumu(takip_df),
        encoding="utf-8",
    )
    print(tablo.to_string(index=False))
    print(aciklama_bolumu(df))
    print(f"\nKaydedildi: {cikti.relative_to(KOK)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
