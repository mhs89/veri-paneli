"""Birleşik strateji – canlı (8 Ara 2026, kullanıcı kararı: "uygulayalım").

Kurallar `src/birlesik_test.py` ile aynıdır (test edilen hâli değiştirilmeden):
  - Dağılım reel faize göre: eksi -> %70 hisse / %15 altın / %15 katılım fonu; 0-5 puan -> %60/%20/%20;
    5 puan ve üstü -> %40/%20/%40.
  - Hisse tarafı (12.12.2026, kullanıcı kararı "Sepeti listeye bağla"): sepet takip listesinden seçilir. Takip
    listesi = son haftalık taramada canlı skoru eşiği geçen, düşen bıçak olmayan hisseler (canli_takip.takip_secimi).
    Canlı skora göre en iyi 6 BIST 30 + 4 diğer, hisse başına hisse payının en çok onda biri (23.12.2026, testteki
    gibi; boş kalan yer katılım fonunda durur, aşağıda HISSE_USTU); aynı resmi sektörden en çok 2 hisse (12.12.2026,
    config/kurallar.yaml portfoy.sepet_sektor_hisse_max, test edilmedi); listede 10'dan az hisse varsa sepet o kadar hisse
    tutar. Gerekçe: M1 kıyasında canlı skor faktör karışımından iyi çıktı (DURUM.md).
    Eski faktör puanı (momentum + temettü verimi + esas faaliyet kârı payı sıralarının ortalaması, BIST 100,
    spekülatifler hariç) hesaplanmaya devam eder; en iyi 10'u bilgi olarak "faktor_adaylari" alanına yazılır.
  - Yılda iki dengeleme: Ocak ve Temmuz. Bir önceki ayın TÜFE'si ve o haftanın taraması beklenir; faiz ya da TÜFE yoksa
    yeni hedef yazılmaz, eskisi kalır (22.12.2026, src/dengeleme_kosulu.py). Arada hedef değişmez.
Temmuz karşılaştırması (22.12.2026, Mustafa "Evet, değiştir"): Temmuz'da strateji ile basit %60/%20/%20 yalnız bilgi
olarak karşılaştırılır, sepet kapanmaz; karar Ocak 2028'de verilir. 8 Ara 2026'daki kural (gerideyse basit dağılıma
kalıcı dönüş) kalktı: hisse yükselirken daha az hisse tutan dağılım kural kötü olmasa da geride kalıyordu.

    python -m src.birlesik_strateji -> data/birlesik/*.json, data/birlesik/takip.csv, raporlar/birlesik_son.md
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import dengeleme_kosulu as dk
from src.birlesik_test import DAGILIM, SABIT, hisse_sec, puanla, rejim
from src.dengeleme_kosulu import dengeleme_gerekli, yarim_yil

KOK = Path(__file__).resolve().parent.parent
KLASOR = KOK / "data" / "birlesik"
RAPOR = KOK / "raporlar" / "birlesik_son.md"
# Hisse payının tek hisseye giden en büyük kısmı (23.12.2026, Mustafa "Buna göre düzenle"): testte 10 yer vardı ve boş yer
# fonda duruyordu (model_testi.sepet 1/10); canlı ise parayı bulduğu hisselere bölüyor, 5 hissede %20'ye çıkıyordu.
HISSE_USTU = 0.10


def hisse_orani(n: int, ust: float | None = HISSE_USTU) -> tuple[float, float]:
    """n hisselik sepette (hisse başına, boş kalan): hisse payının kesirleri. ust None ise eski kayıt: pay eşit bölünür."""
    if n <= 0:
        return 0.0, 0.0 if ust is None else 1.0
    her = 1 / n if ust is None else min(ust, 1 / n)
    return her, max(0.0, 1 - n * her)


# ----------------------------------------------------------------- kayıtlar
def kayitlar(klasor: Path | None = None) -> list[dict]:
    klasor = klasor or KLASOR
    if not klasor.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(klasor.glob("dengeleme_*.json"))]


def dengeleme_durumu(klasor: Path | None = None) -> dict | None:
    """Son dengeleme denemesinin durumu ({'tarih', 'durum': 'bekliyor'|'tamam', 'neden'}); dosya yoksa None."""
    try:
        return json.loads(((klasor or KLASOR) / "durum.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sonraki_dengeleme(bugun: date) -> date:
    """Sonraki dengeleme ayının ilk günü (Ocak ya da Temmuz); bu ay dengeleme ayıysa bu ay."""
    if bugun.month in (1, 7):
        return date(bugun.year, bugun.month, 1)
    return date(bugun.year, 7, 1) if bugun.month < 7 else date(bugun.year + 1, 1, 1)


def hedef_basligi(g: dict, bugun: date) -> str:
    """Özet dağılım başlığı (14.12.2026): 'Değişiklik yok' yerine hedefi ve sonraki dengelemeyi söyler."""
    aylar = {1: "Ocak", 7: "Temmuz"}
    oran = lambda k: f"%{round(g.get(k, 0) * 100):.0f}"
    return (f"Hedef: {oran('hisse')} hisse, {oran('altin')} altın, {oran('fon')} fon · sonraki dengeleme "
            f"{aylar[sonraki_dengeleme(bugun).month]}")


def donem_getirisi(kayit: dict, fiyat: dict[str, float]) -> dict[str, float]:
    """Kayıttan bugüne strateji ve basit dağılımın getirisi (fiyat bulunmayan varlık 0 getiri sayılır)."""
    def r(ad, giris):
        f = fiyat.get(ad)
        return f / giris - 1 if f and giris else 0.0
    d = kayit["dagilim"]
    hisseler = kayit["hisseler"]
    bos = 0.0                                  # sepette boş kalan yer: katılım fonunda (kaydın kendi kuralıyla)
    if kayit.get("mod") == "sabit":
        hisse_r = r("BIST100", kayit["fiyatlar"].get("BIST100"))
    else:
        her, bos = hisse_orani(len(hisseler), kayit.get("hisse_ustu"))
        hisse_r = her * float(sum(r(h["kod"], h["fiyat"]) for h in hisseler))
    from src import vergi
    alt, fon_brut = r("altin", kayit["fiyatlar"].get("altin")), r("fon", kayit["fiyatlar"].get("fon"))
    fon = vergi.net_getiri(fon_brut)          # fon kazancından stopaj; hisse ve altında stopaj yok
    b100 = r("BIST100", kayit["fiyatlar"].get("BIST100"))
    fon_payi = d["fon"] + d["hisse"] * bos
    st = d["hisse"] * hisse_r + d["altin"] * alt + fon_payi * fon
    sab = SABIT["hisse"] * b100 + SABIT["altin"] * alt + SABIT["fon"] * fon
    return {"strateji": st, "sabit": sab, "bist100": b100,
            "strateji_brut": st + fon_payi * (fon_brut - fon), "sabit_brut": sab + SABIT["fon"] * (fon_brut - fon)}


def toplam_deger(kayitlar_: list[dict], fiyat: dict[str, float]) -> dict[str, float]:
    """Başlangıçtan bugüne birikimli değer (1 = başlangıç)."""
    v = {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0, "strateji_brut": 1.0, "sabit_brut": 1.0}
    for i, k in enumerate(kayitlar_):
        g = k.get("kapanis_getiri") if i < len(kayitlar_) - 1 else donem_getirisi(k, fiyat)
        if g:
            for a in v:
                v[a] *= 1 + g.get(a, g.get(a.replace("_brut", ""), 0.0))
    return v


def mod_sec(bugun: date, onceki: list[dict], deger: dict[str, float]) -> tuple[str, str]:
    """Mod ve Temmuz karşılaştırması. 22.12.2026'dan beri Temmuz'da yalnız bilgi yazılır, sepet kapanmaz; basit
    dağılıma geçiş ancak Mustafa'nın Ocak 2028 kararıyla olur. Elle 'sabit' yapılmış kayıt öyle kalır."""
    simdiki = onceki[-1].get("mod", "birlesik") if onceki else "birlesik"
    if simdiki == "sabit":
        return "sabit", "daha önce basit dağılıma dönüldü"
    if bugun.month == 7 and onceki:
        durum = "gerisinde" if deger["strateji"] < deger["sabit"] else "gerisinde değil"
        return "birlesik", (f"Temmuz karşılaştırması (yalnız bilgi): strateji başlangıçtan beri "
                            f"%{(deger['strateji']-1)*100:+.0f}, basit dağılım %{(deger['sabit']-1)*100:+.0f}; strateji "
                            f"{durum}. Sepet ve dağılım kuralı sürer, karar Ocak 2028'de")
    return "birlesik", ""


# ----------------------------------------------------------------- kapı ile bağ
def kapi_dagilima_bagli() -> bool:
    """config/kurallar.yaml → piyasa_rejimi.dagilima_uygula (tek kural kaynağı)."""
    try:
        from src.temel_skor import kurallari_oku
        return bool((kurallari_oku().get("piyasa_rejimi") or {}).get("dagilima_uygula", False))
    except Exception:
        return False


def kapiya_gore_dagilim(dagilim: dict, rejim_kapi: str | None, bagli: bool | None = None) -> tuple[dict, str]:
    """Piyasa kapısı ile dağılımı tek kuralda birleştirir. Döndürür: (geçerli dağılım, açıklama).

    bagli=False (varsayılan kural): dağılım aynen kalır; açıklama kapı kapalıysa iki kuralın kapsamını söyler.
    bagli=True: kapı kapalıyken hisse payı katılım fonuna eklenir (yeni hisse alımı yok)."""
    bagli = kapi_dagilima_bagli() if bagli is None else bagli
    d = {k: float(dagilim.get(k, 0.0)) for k in ("hisse", "altin", "fon")}
    if rejim_kapi != "dusus" or d["hisse"] <= 0:
        return d, ""
    if bagli:
        return ({"hisse": 0.0, "altin": d["altin"], "fon": d["fon"] + d["hisse"]},
                f"Kapı kapalı: dağılımın %{d['hisse']*100:.0f} hisse payı kapı açılana kadar katılım fonunda bekler.")
    # 12.12.2026 testi (2010-2025, seç 2010-20 / sına 2021-25): dağılımı kapıya bağlamak getiriyi ve düşüşü
    # iyileştirmedi (rastgele kapıların %36'sından iyi). Özet'te tek talimat dağılım hedefidir; kapı yalnız bilgi.
    return d, (f"BIST 100 40 haftalık ortalamanın altında; bu yalnız bilgi, talimatı değiştirmez. Dağılım kapıdan "
               f"bağımsız kuralla belirlendi: 2010-2025 testinde dağılımı kapıya bağlamak getiriyi ve düşüşü "
               f"iyileştirmedi. Kâğıttaki %{d['hisse']*100:.0f} hisse payına dengeleme günü (sonraki: Ocak/Temmuz) gidilir.")


# ----------------------------------------------------------------- canlı veri
def _politika_faizi() -> float | None:
    import borsapy as bp
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna().sort_index()
        faiz = faiz / 100 if faiz.median() > 1 else faiz
        return float(faiz.iloc[-1])
    except Exception as e:
        print(f"[uyari] politika faizi: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _yillik_tufe() -> tuple[pd.Timestamp, float] | None:
    import borsapy as bp
    try:
        t = bp.Inflation().tufe(start=(date.today() - pd.Timedelta(days=400)).isoformat()).sort_index()
        tufe = pd.to_numeric(t["YearlyInflation"], errors="coerce").dropna() / 100
        ay = pd.Timestamp(tufe.index[-1])
        return (ay.tz_localize(None) if ay.tzinfo else ay), float(tufe.iloc[-1])
    except Exception as e:
        print(f"[uyari] yıllık TÜFE: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def faiz_ve_tufe() -> tuple[float, tuple[pd.Timestamp, float]] | None:
    """Bugünkü politika faizi ve bilinen son yıllık TÜFE (ay, değer); oranlar ondalık. Reel faizin iki bileşeni
    (beklenti takvimi aynı tanımı kullanır, 16.12.2026). Yalnız ekranlar içindir: kaynak susarsa son resmi sayı
    (src/resmi_veri.py). Dengeleme kendi verisini `dengeleme_verisi` ile alır, eski sayıyla hedef yazmaz."""
    from src import resmi_veri

    d = resmi_veri.durum()
    if any(d[k]["hal"] in ("yok", "kullanilmaz") for k in ("politika", "tufe")):
        return None
    return d["politika"]["deger"] / 100, (pd.Timestamp(d["tufe"]["tarih"] + "-01"), d["tufe"]["deger"] / 100)


def dengeleme_verisi(bugun: date) -> dict:
    """Dengelemenin faizi ve TÜFE'si: önce borsapy, eksikse ya da beklenen ay orada yoksa EVDS (22.12.2026).
    Dönüş: faiz, tufe, tufe_ay ('2026-12'), reel, kaynak; alınamayan alan None."""
    from src import evds

    faiz, kf = _politika_faizi(), "borsapy"
    if faiz is None:
        faiz, kf = evds.politika_faizi_yedek(), "EVDS"
    t, kt = _yillik_tufe(), "borsapy"
    ay = lambda x: str(pd.Timestamp(x[0]).to_period("M")) if x else ""
    if ay(t) < dk.beklenen_ay(bugun):
        y = evds.tufe_yillik_yedek()
        if ay(y) > ay(t):
            t, kt = y, "EVDS"
    return {"faiz": faiz, "tufe": t[1] if t else None, "tufe_ay": ay(t) or None,
            "reel": faiz - t[1] if faiz is not None and t else None, "kaynak": f"faiz {kf}, TÜFE {kt}"}


def _reel_faiz() -> float | None:
    ft = faiz_ve_tufe()
    return None if ft is None else ft[0] - ft[1][1]


def fon_kodu_ayikla(fon_ad: str | None) -> str | None:
    """'Katılım fonu (PPK)' -> 'PPK'."""
    if not fon_ad or "(" not in fon_ad:
        return None
    return fon_ad.split("(", 1)[1].split(")", 1)[0].strip().upper() or None


def kayitli_fon_fiyati(fon_ad: str, baslangic: str) -> float | None:
    from src import katilim_fonu
    kod = fon_kodu_ayikla(fon_ad)
    if not kod:
        return None
    _, s = katilim_fonu.seri(kod, baslangic)
    return float(s.dropna().iloc[-1]) if s is not None and len(s.dropna()) else None


def veri_topla():
    from src import evren as ev
    from src.fikir_testi import _temettuler
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    fiyatlar, endeks, karsilastirma, _, _ = veri_hazirla({**kural, "evren_endeks": "XU100", "periyot": "2y"})
    bist100 = ev.endeks_uyeleri("XU100") or set(fiyatlar)
    bist30 = ev.endeks_uyeleri("XU030")
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items() if k in bist100}).reindex(endeks.index)
    altin = karsilastirma.get("Gram altın")
    fon_ad = next((k for k in karsilastirma if k.startswith("Katılım fonu")), None)
    fon = karsilastirma.get(fon_ad) if fon_ad else None
    temettu = _temettuler(sorted(kapanis.columns))
    return kapanis, endeks, bist30, altin, fon, fon_ad, temettu


def sektor_siniri() -> int | None:
    from src.temel_skor import kurallari_oku

    v = (kurallari_oku().get("portfoy") or {}).get("sepet_sektor_hisse_max")
    return int(v) if v else None


def sektor_haritasi_guvenli() -> dict[str, str]:
    """Asıl işe göre sektör haritası: resmi sektör (src/evren.sektor_haritasi) üstüne config/alt_sektor.yaml
    (12.12.2026, FROTO Otomotiv sayılır, "Metal eşya, makine" değil); alınamazsa boş (sınır uygulanmaz)."""
    try:
        from src import sektor_eslesme
        from src.adil_aralik import is_sektoru_haritasi
        from src.evren import sektor_haritasi
        return is_sektoru_haritasi(sektor_eslesme.tamamla(sektor_haritasi() or {}))
    except Exception as e:
        print(f"[uyari] sektör haritası: {type(e).__name__}", file=sys.stderr)
        return {}


def sektorle_sinirla(skor: pd.Series, harita: dict[str, str], en_cok: int | None) -> pd.Series:
    """Puan sırasıyla gider, aynı sektörden en çok `en_cok` hisse bırakır (sektörü bilinmeyen serbest)."""
    if not en_cok or not harita:
        return skor
    sayi: dict[str, int] = {}
    tut = []
    for k in skor.sort_values(ascending=False, kind="mergesort").index:
        s = harita.get(k)
        if s:
            if sayi.get(s, 0) >= en_cok:
                continue
            sayi[s] = sayi.get(s, 0) + 1
        tut.append(k)
    return skor.loc[tut]


def sepet_sec(takip: pd.DataFrame, bist30: set[str], harita: dict[str, str] | None = None,
              en_cok: int | None = None) -> tuple[list[str], pd.Series]:
    """Takip listesinden (kod, skor) canlı skora göre sepet: 6 BIST 30 + 4 diğer; az hisse varsa o kadar.
    harita ve en_cok verilirse (12.12.2026) aynı sektörden en çok en_cok hisse, puanı yüksek olanlar."""
    if takip is None or takip.empty:
        return [], pd.Series(dtype=float)
    skor = pd.Series(pd.to_numeric(takip["skor"], errors="coerce").values,
                     index=takip["kod"].astype(str).str.upper()).dropna()
    skor = skor[~skor.index.duplicated()]
    return hisse_sec(sektorle_sinirla(skor, harita or {}, en_cok), bist30), skor


def faktor_puani(kapanis, endeks, temettu, bugun: date) -> pd.Series:
    """Eski sepet puanı (0-1): momentum, temettü verimi, esas faaliyet kârı payı sıralarının ortalaması."""
    from src import temel_test as tt
    from src.teknik_filtreler import spekulatif

    t = kapanis.index[-1]
    spek = spekulatif(kapanis).fillna(False)
    uygun = [k for k in kapanis.columns if pd.notna(kapanis.at[t, k]) and not bool(spek.at[t, k])
             and kapanis[k].notna().sum() >= 30]
    momentum = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0).loc[t]
    yq, cq = tt.aciklanmis_son_ceyrek(bugun)
    ceyrekler, (y, c) = [], (yq - 2, 1)
    while (y, c) <= (yq, cq):
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    esas = {}
    for k in uygun:
        try:
            esas[k] = tt.gostergeler(tt.mali_veri(k, ceyrekler), yq, cq, None).get("esas_faaliyet_payi")
        except Exception as e:
            print(f"[uyari] {k} bilanço: {e}", file=sys.stderr)
    tem = {k: (temettu[k][temettu[k].index > t - pd.Timedelta(days=365)].sum() / kapanis.at[t, k])
           for k in uygun if k in temettu}
    return puanla(uygun, momentum, pd.Series(tem, dtype=float), pd.Series(esas, dtype=float))


def _son_fiyat(kod: str) -> float | None:
    try:
        from src import veri
        s = veri.fiyat_gecmisi(kod, "1mo")["Close"].dropna()
        return float(s.iloc[-1]) if len(s) else None
    except Exception as e:
        print(f"[uyari] {kod} fiyat: {e}", file=sys.stderr)
        return None


def hedef_olustur(kapanis, endeks, bist30, temettu, reel, bugun: date, takip: pd.DataFrame | None = None):
    """Dönüş: (sepet, canlı skorlar, dağılım, faktör ilk 10, faktör puanları). takip verilmezse takip listesi okunur."""
    if takip is None:
        from src import canli_takip
        bul, _ = canli_takip.etiket_bulucu()
        _, takip, _ = canli_takip.takip_secimi(bul)
    secim, skor = sepet_sec(takip, bist30, sektor_haritasi_guvenli(), sektor_siniri())
    fpuan = faktor_puani(kapanis, endeks, temettu, bugun)
    return secim, skor, DAGILIM[rejim(reel)], hisse_sec(fpuan, bist30), fpuan


# ----------------------------------------------------------------- rapor
def rapor(son: dict, deger: dict, bugun: date, not_: str) -> str:
    d = son["dagilim"]
    if son.get("mod") == "sabit":
        hisse_md = f"- BIST 100 endeksi (endeks fonu ile), %{d['hisse']*100:.0f}"
    else:
        her, bos = hisse_orani(len(son["hisseler"]), son.get("hisse_ustu"))
        pay = d["hisse"] * her
        def _f(x):
            return f"{x:.2f}" if isinstance(x, (int, float)) and not pd.isna(x) else "–"
        grup = "BIST 100" if son.get("kaynak") != "takip" else "Diğer"
        hisse_md = "\n".join(f"| {h['kod']} | {'BIST 30' if h.get('bist30') else grup} | %{pay*100:.0f} | "
                             f"{_f(h.get('fiyat'))} | {_f(h.get('puan'))} |" for h in son["hisseler"])
        hisse_md = "| Hisse | Grup | Pay | Dengeleme fiyatı | Puan |\n|---|---|---|---|---|\n" + hisse_md
        if bos > 0:
            hisse_md += (f"\n\nSepette boş kalan %{d['hisse']*bos*100:.0f} katılım fonunda durur (hisse başına hisse payının en çok "
                         f"%{son['hisse_ustu']*100:.0f}'u).")
    yy = yarim_yil(bugun)
    sonraki = date(yy[0], 7, 1) if yy[1] == 1 else date(yy[0] + 1, 1, 1)
    rf = son.get("reel_faiz")
    bilesen = (f" (faiz %{son['faiz']*100:.1f}, {dk.ay_yaz(son['tufe_ay'])} yıllık TÜFE %{son['tufe']*100:.1f})"
               if rf is not None and son.get("tufe_ay") and son.get("faiz") is not None else "")
    return f"""# Birleşik strateji ({bugun:%d.%m.%Y})

**Mod:** {'Birleşik strateji' if son.get('mod', 'birlesik') == 'birlesik' else 'Basit %60 / %20 / %20'} ·
**Son dengeleme:** {date.fromisoformat(son['tarih']):%d.%m.%Y} · **Sonraki dengeleme:** {'Ocak' if sonraki.month == 1 else 'Temmuz'} {sonraki.year} ilk haftası

Reel faiz {f'%{rf*100:+.1f}' if rf is not None else 'bilinmiyor'}{bilesen} -> dağılım **%{d['hisse']*100:.0f} hisse,
%{d['altin']*100:.0f} gram altın, %{d['fon']*100:.0f} katılım fonu**. Arada hedef değişmez; dengeleme günü bu paylara dönülür.
Bu strateji kâğıt üzerinde izlenir, alım talimatı değildir (23.12.2026 denetimi); güncel öneri uygulamanın Bugün sayfasında.
{('> ' + not_) if not_ else ''}

## Hisse tarafı

{hisse_md}

## Başlangıçtan beri (kağıt üzerinde, temettü hariç)

| | Vergi sonrası | Vergi öncesi |
|---|---|---|
| Birleşik strateji | %{(deger['strateji']-1)*100:+.1f} | %{(deger.get('strateji_brut', deger['strateji'])-1)*100:+.1f} |
| Basit %60/%20/%20 (karşılaştırma) | %{(deger['sabit']-1)*100:+.1f} | %{(deger.get('sabit_brut', deger['sabit'])-1)*100:+.1f} |
| BIST 100 | %{(deger['bist100']-1)*100:+.1f} | %{(deger['bist100']-1)*100:+.1f} |

Vergi: katılım fonu kazancından %17,5 stopaj; BIST hisse alım-satım kazancı ve gram altında stopaj yok
(temettü %15 stopajlı, burada temettü hariç).

**Temmuz karşılaştırması:** Temmuz'da strateji ile basit %60/%20/%20 yalnız bilgi olarak karşılaştırılır; sepet
kapanmaz. Hangisiyle devam edileceğine Ocak 2028'de karar verilir.

Kurallar 2020-2025 verisiyle test edildi; sonuçlar `raporlar/birlesik_test_*.md` raporunda.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""


def _durum_yaz(bugun: date, durum: str, neden: str) -> None:
    (KLASOR / "durum.json").write_text(json.dumps({"tarih": bugun.isoformat(), "durum": durum, "neden": neden},
                                                  ensure_ascii=False), encoding="utf-8")


def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    bugun = date.today()
    onceki = kayitlar()
    son = onceki[-1] if onceki else None
    kapanis, endeks, bist30, altin, fon, fon_ad, temettu = veri_topla()
    fiyat = {k: float(v) for k, v in kapanis.iloc[-1].dropna().items()}
    for h in (son or {}).get("hisseler", []):   # sepetteki BIST 100 dışı hisseler
        if h.get("kod") and h["kod"] not in fiyat:
            f = _son_fiyat(h["kod"])
            if f:
                fiyat[h["kod"]] = f
    fiyat["BIST100"] = float(endeks.dropna().iloc[-1])
    if altin is not None and len(altin.dropna()):
        fiyat["altin"] = float(altin.dropna().iloc[-1])
    if fon is not None and len(fon.dropna()):
        fiyat["fon"] = float(fon.dropna().iloc[-1])
    # Dengelemede kaydedilen fon ile bugünkü fon aynı olmalı: ayar sonradan değişirse (ör. otomatik->PPK, sonra KTV)
    # farklı fonların fiyatları oranlanır ve getiri uydurma çıkar (10.12.2026: 2 günde +%80 görünüyordu).
    if son is not None and son.get("fon_kodu") and son.get("fon_kodu") != fon_ad:
        fiyat_kayitli = kayitli_fon_fiyati(son["fon_kodu"], son["tarih"])
        if fiyat_kayitli is not None:
            fiyat["fon"] = fiyat_kayitli
        else:
            fiyat.pop("fon", None)   # bulunamazsa 0 getiri sayılır; yanlış fonla oranlanmaz
            print(f"[uyari] kayıtlı fon ({son['fon_kodu']}) fiyatı alınamadı; fon getirisi 0 sayıldı", file=sys.stderr)
    deger = toplam_deger(onceki, fiyat) if onceki else {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0}
    not_, bekleme, kod = "", "", 0
    mod, vr = "", {}
    if dengeleme_gerekli(bugun, son):
        mod, not_ = mod_sec(bugun, onceki, deger)
        if mod != "sabit":                   # basit dağılım reel faize ve listeye bakmaz
            from src import canli_takip
            vr = dengeleme_verisi(bugun)
            tamam, bekleme, kirmizi = dk.kontrol(bugun, vr["faiz"], vr["tufe_ay"],
                                                 dk.liste_bu_hafta(canli_takip.listeler(), bugun))
            kod = 0 if tamam or not kirmizi else 1
        if not bekleme and ("fon" not in fiyat or not fon_ad):
            # 29.12.2026 provası: TEFAS bir kez yanıt vermedi. Fiyatsız dengeleme fonu 6 ay 0 getiriyle sayardı
            # (hatalı veri). Bu gün dengeleme yapılmaz, iş kırmızı biter; zamanlayıcı ayın 4-16'sı yeniden dener.
            bekleme, kod = "katılım fonu fiyatı alınamadı", 1
        KLASOR.mkdir(parents=True, exist_ok=True)
        if bekleme:
            _durum_yaz(bugun, "bekliyor", bekleme)
            print(f"[{'hata' if kod else 'bilgi'}] dengeleme yapılmadı, eski hedef geçerli: {bekleme}", file=sys.stderr)
            if son is None:
                return 1
            not_ = f"Yeni dengeleme bekliyor: {bekleme}. Eski hedef geçerli."
    if mod and not bekleme:
        reel = vr.get("reel")
        secim, puan, dag, faktor, fpuan = hedef_olustur(kapanis, endeks, bist30, temettu, reel, bugun)
        for k in secim:                      # takip listesinde BIST 100 dışı hisse olabilir: fiyatı ayrıca al
            if k not in fiyat:
                f = _son_fiyat(k)
                if f:
                    fiyat[k] = f
        if mod == "sabit":
            dag, secim = dict(SABIT), []
        else:
            from src import teknik
            dag, kapi_notu = kapiya_gore_dagilim(dag, teknik.piyasa_rejimi(endeks.dropna()))
            if kapi_notu and kapi_dagilima_bagli():
                not_ = (not_ + " " + kapi_notu).strip()
        if son is not None:                  # eski dönem ancak yeni hedef hazır olunca kapanır
            son["kapanis_getiri"] = donem_getirisi(son, fiyat)
            (KLASOR / f"dengeleme_{son['tarih']}.json").write_text(json.dumps(son, ensure_ascii=False, indent=1), encoding="utf-8")
        yeni = {"tarih": bugun.isoformat(), "mod": mod, "reel_faiz": reel, "rejim": None if reel is None else rejim(reel),
                "faiz": vr.get("faiz"), "tufe": vr.get("tufe"), "tufe_ay": vr.get("tufe_ay"), "veri_kaynagi": vr.get("kaynak"),
                "dagilim": dag, "hisse_ustu": None if mod == "sabit" else HISSE_USTU,
                "hisseler": [{"kod": k, "fiyat": fiyat.get(k), "puan": round(float(puan.get(k, np.nan)), 3),
                              "bist30": k in bist30} for k in secim],
                "kaynak": "takip",
                "faktor_adaylari": [{"kod": k, "puan": round(float(fpuan.get(k, np.nan)), 3), "bist30": k in bist30}
                                    for k in faktor],
                "fiyatlar": {k: fiyat.get(k) for k in ("BIST100", "altin", "fon")}, "fon_kodu": fon_ad, "not": not_}
        _durum_yaz(bugun, "tamam", "")
        (KLASOR / f"dengeleme_{bugun.isoformat()}.json").write_text(json.dumps(yeni, ensure_ascii=False, indent=1),
                                                                     encoding="utf-8")
        onceki = kayitlar()
        son = onceki[-1]
        deger = toplam_deger(onceki, fiyat)
        print(f"[bilgi] dengeleme yapıldı: {mod}, {', '.join(secim)}", file=sys.stderr)
    takip = KLASOR / "takip.csv"
    satir = pd.DataFrame([{"tarih": bugun.isoformat(), **{k: round(v, 5) for k, v in deger.items()}}])
    eski = pd.read_csv(takip) if takip.exists() else pd.DataFrame()
    pd.concat([eski, satir]).drop_duplicates("tarih", keep="last").to_csv(takip, index=False)
    metin = rapor(son, deger, bugun, not_ if bekleme else son.get("not", "") or not_)
    RAPOR.write_text(metin, encoding="utf-8")
    if not kod:                              # hata veren adımın son satırları herkese açık kayda yazılır: sepet görünmesin
        print(metin)
    return kod


def ne_olursa(reel: float | None) -> dict:
    """Özet'teki "reel faiz değişirse" paneli için. Paylar DAGILIM'dan, sınırlar ESIK_*'dan, döviz payı izlemedeki
    kuraldan (dagilim_izleme.DOVIZ_PAYI) gelir; elle yazılmış oran yok. Dönüş: {'simdi', 'esikler', 'satirlar'}."""
    from src import dagilim_izleme as di
    from src.birlesik_test import DAGILIM, ESIK_EKSI, ESIK_YUKSEK, rejim

    simdi = None if reel is None or pd.isna(reel) else rejim(reel)   # veri yoksa hiçbir bant "şu an" değildir
    esikler = []
    if simdi is not None:
        if simdi == "yuksek":
            esikler.append(("normal", ESIK_YUKSEK - reel))
        elif simdi == "normal":
            esikler += [("yuksek", ESIK_YUKSEK - reel), ("eksi", ESIK_EKSI - reel)]
        else:
            esikler.append(("normal", ESIK_EKSI - reel))
    eksi_doviz = dict(DAGILIM["eksi"])
    eksi_doviz["doviz"] = eksi_doviz["fon"] * di.DOVIZ_PAYI
    eksi_doviz["fon"] = eksi_doviz["fon"] - eksi_doviz["doviz"]
    satirlar = [
        {"rejim": "yuksek", "kosul": f"%{ESIK_YUKSEK*100:.0f} ve üstü", "dagilim": DAGILIM["yuksek"]},
        {"rejim": "normal", "kosul": f"%{ESIK_EKSI*100:.0f} ile %{ESIK_YUKSEK*100:.0f} arası", "dagilim": DAGILIM["normal"]},
        {"rejim": "eksi", "kosul": "eksi", "dagilim": DAGILIM["eksi"], "izleme": eksi_doviz,
         "izleme_notu": "izlemedeki döviz kuralı, canlıda değil"},
    ]
    return {"simdi": simdi, "esikler": esikler, "satirlar": satirlar,
            "doviz": ", ".join(f"%{v*100:.0f} {k}" for k, v in di.DOVIZ_DAGILIMI.items())}


def hedef(klasor: Path | None = None) -> dict | None:
    """Arayüz ve portföy için: son dengelemenin hedefi (dağılım, hisseler, mod). Kayıt yoksa None."""
    k = kayitlar(klasor)
    return k[-1] if k else None


if __name__ == "__main__":
    raise SystemExit(main())
