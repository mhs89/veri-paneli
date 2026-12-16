"""Adil yeniden test (11 Ara 2026, kullanıcı isteği: "Test et şu uygulamayı çok iyi hale getirelim").

Yöntem denetimi (11.12.2026) eski testlerde şu sorunları buldu: getiri temettüsüz ölçülüyordu; tek ölçüt
"rastgele portföylerin %90'ı" kullanıcının asıl hedefini (enflasyonu açık farkla yenmek) sormuyordu; veri
2019/20-2025 ile kısaydı; nakit (fon) kıyası testten teste değişiyordu; rastgele portföyler her hafta yeniden
dengeleniyordu. Bu test aynı fikirleri tek bir ortak, önceden kayıtlı yöntemle yeniden sınar ve kullanıcının
kabul ettiği iki katmanlı yapının (Mustafa, 11.12.2026) adaylarını da aynı yöntemle ölçer.

SINANANLAR (kurallar config/on_kayit.yaml adil_test kaydında, sonuçlardan önce sabitlendi):
  Hisse seçen eski fikirler (10 hisse, Ocak ve Temmuz'da yeniden dengeleme):
    A. Düşük oynaklık: en likit 100 içinde son 26 haftada oynaklığı en düşük 10.
    B. Temettü verimi: en likit 100 içinde son 52 haftanın temettü katkısı toplamı en yüksek 10 (verim artık
       fiyatla aynı ölçekte; eski testte bedelsizler yüzünden yanlış olabiliyordu).
    C. Birleşik puan (uygulamanın hisse seçimi): momentum + temettü verimi + esas faaliyet kârı payı sırası;
       6 hisse en likit 30'dan, 4 diğerlerinden; spekülatifler hariç. Esas faaliyet verisi 2018'den.
    D. Kuzey K1 (src/kuzey_testi.py, değiştirilmeden; yalnız temettü eklendi, nakit ortak fon serisi).
  Katman 2 (geniş sepet): en likit 50 hisse; ağırlık eşit × (0,5 + birleşik sıra), yani en iyi sıradaki hisse
    en kötüdekinin yaklaşık 3 katı; sıra = değer (temettü verimi), kalite (esas faaliyet kârı payı, 2018'den),
    momentum (26 hafta, endekse göre) sıralarının ortalaması; spekülatifler sıfır ağırlık.
  Katman 1 (dağılım; hisse tarafı BIST 100 toplam getiri):
    K1a. Sabit karışım: %50 hisse, %20 gram altın, %10 dolar, %20 katılım fonu, her Ocak yeniden dengeleme.
    K1b. Reel faiz rejimi (uygulamadaki dağılım, src/birlesik_test.DAGILIM): reel faiz < 0 ise %70/%15/%15,
         0-%5 ise %60/%20/%20, %5+ ise %40/%20/%40 (hisse/altın/fon), Ocak ve Temmuz'da karar.

ORTAK YÖNTEM
  Dönem 2010-07-01 - 2025-12-31 (fon vekili için politika faizi 2010 ortasından var). Alt dönemler 2010-07 -
  2017 ve 2018-2025. Birleşik ve geniş sepet için asıl karar 2018-07 sonrası (esas faaliyet verisi), Kuzey
  2019-04 sonrası. 2026 hiç kullanılmaz (temiz ileri izleme 10.12.2026'da başladı).
  Getiri: temettü dahil (src/toplam_getiri.py, %15 stopaj sonrası). Karar Cuma kapanışıyla, işlem bir sonraki
  haftanın kapanışında; değişen payın gidiş-dönüş maliyeti %0,4. Ağırlıklar iki dengeleme arasında fiyatla kayar.
  Borsadan çıkan hisse (2015 sonundan beri arşivde) son fiyatından %30 kayıpla çıkar, para fona geçer.
  Nakit: katılım para piyasası fonu (gerçek veri varsa), öncesi politika faizinin %85'i; fon kazancından stopaj.

ÖLÇÜT (iki soru, ayrı ayrı):
  HEDEF: (1) 12 aylık pencerelerin (her ay başı) reel %10+ getiri oranı BIST 100 toplam getirininkinden ve sabit
    %60/%20/%20 karışımınkinden düşük değil, (2) yıllık reel getiri katılım fonunun üstünde, (3) iki alt dönemde
    de yıllık getiri BIST 100 toplam getirinin altında değil (karar dönemi tek parçaysa bu madde yok).
  BECERİ: aynı evrenden, aynı tarihlerde, aynı sayıda (aynı ağırlık kalıbıyla) rastgele seçilen 500 portföyün
    en az %95'inden yüksek yıllık getiri (4 fikir birlikte sınandığı için eski %90 yerine %95). Etki büyüklüğü
    (rastgele ortancaya göre yıllık fark) ve %90 güven aralığı, testin yakalayabileceği en küçük fark ve Deflated
    Sharpe bilgi olarak yazılır. Dağılım rejimi için rastgele kıyas: rejim sırası 500 kez karıştırılır.
  KARAR: hedef + beceri = "geçti"; yalnız hedef = "hedefe uygun, beceri kanıtı yok" (basit sepet/endeks de
    aynı işi görüyor demektir); hedef yoksa "geçmedi".

    python -m src.adil_test -> raporlar/adil_test_<tarih>.md
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "adil_test"
BAS = pd.Timestamp("2010-07-01")
BIT = pd.Timestamp("2025-12-31")
ALT_DONEMLER = (("2010-07 - 2017", pd.Timestamp("2010-07-01"), pd.Timestamp("2017-12-31")),
                ("2018 - 2025", pd.Timestamp("2018-01-01"), BIT))
ESAS_BAS = pd.Timestamp("2018-07-01")
N_HISSE = 10
LIKIT = 100
SEPET = 50
MALIYET = 0.004
AYRILIS = -0.30
RASTGELE_ADET = 500
TOHUM = 2026
BECERI_ESIK = 0.95
ACIK_FARK = 0.10
KARISIM = {"hisse": 0.6, "altin": 0.2, "fon": 0.2}
SABIT_DOLARLI = {"hisse": 0.5, "altin": 0.2, "dolar": 0.1, "fon": 0.2}
FON_VEKIL_ORAN = 0.85


# ----------------------------------------------------------------- yardımcılar
def dengeleme_tarihleri(idx: pd.DatetimeIndex, bas: pd.Timestamp, bit: pd.Timestamp, aylar=(1, 7)) -> list[pd.Timestamp]:
    """Her Ocak ve Temmuz'un (aylar) ilk haftası, [bas - 7 gün, bit] içinde."""
    t = idx[(idx >= bas - pd.Timedelta(days=7)) & (idx <= bit)]
    out, gorulen = [], set()
    for d in t:
        if d.month in aylar and (d.year, d.month) not in gorulen:
            gorulen.add((d.year, d.month))
            out.append(d)
    return out


def likit_evren(tutar_ort: pd.DataFrame, kapanis: pd.DataFrame, t: pd.Timestamp, n: int) -> list[str]:
    s = tutar_ort.loc[t].dropna()
    s = s[kapanis.loc[t].reindex(s.index).notna()]
    return list(s.nlargest(n).index)


def tutma_getirisi(getiri: pd.DataFrame, cikislar: dict[str, pd.Timestamp], nakit: pd.Series,
                   ayrilis: float = AYRILIS) -> pd.DataFrame:
    """Elde tutulan hissenin haftalık getirisi: borsadan çıktıktan sonraki ilk hafta `ayrilis`, sonra nakit;
    fiyatsız (işlem görmeyen) haftalar 0."""
    R = getiri.copy()
    n = nakit.reindex(R.index).fillna(0.0)
    for kod, c in cikislar.items():
        if kod not in R:
            continue
        sonra = R.index[R.index > pd.Timestamp(c)]
        if len(sonra):
            R.loc[sonra, kod] = n.loc[sonra].values
            R.at[sonra[0], kod] = ayrilis
    return R.fillna(0.0)


def portfoy(R: pd.DataFrame, secimler: dict, nakit: pd.Series, maliyet: float = MALIYET,
            gecikme: int = 1, ek_maliyet: dict | None = None) -> pd.Series:
    """Haftalık portföy değeri. secimler: karar tarihi -> [kodlar] (eşit ağırlık) ya da {kod: ağırlık}
    (toplamı <= 1; kalan nakitte). İşlem `gecikme` hafta sonra o haftanın kapanışında; arada ağırlık kayar.
    ek_maliyet: karar tarihi -> {kod: ek gidiş-dönüş maliyeti} (az işlem gören hisse kayması; yoksa 0)."""
    idx = R.index
    pos = {t: i for i, t in enumerate(idx)}
    kolon = {k: j for j, k in enumerate(R.columns)}
    Rv = R.to_numpy(dtype=float)
    nv = nakit.reindex(idx).fillna(0.0).to_numpy(dtype=float)
    uygula, ek_i = {}, {}
    for t, s in secimler.items():
        if t in pos and pos[t] + gecikme < len(idx):
            uygula[pos[t] + gecikme] = s
            ek_i[pos[t] + gecikme] = (ek_maliyet or {}).get(t) or {}
    ek_son: dict[str, float] = {}
    if not uygula:
        return pd.Series(dtype=float)
    adimlar = sorted(uygula)
    deger = np.full(len(idx), np.nan)
    eski: dict[str, float] = {}
    nakit_deger = 1.0
    for j, i in enumerate(adimlar):
        son = adimlar[j + 1] if j + 1 < len(adimlar) else len(idx) - 1
        V = sum(eski.values()) + nakit_deger
        s = uygula[i]
        if isinstance(s, dict):
            w = {k: float(v) for k, v in s.items() if k in kolon and v > 0}
        else:
            ks = [k for k in s if k in kolon]
            w = {k: 1.0 / len(ks) for k in ks} if ks else {}
        hedef = {k: V * v for k, v in w.items()}
        hedef_nakit = V - sum(hedef.values())
        ek_son.update(ek_i.get(i) or {})
        kesinti = sum(abs(hedef.get(k, 0.0) - eski.get(k, 0.0)) * (maliyet + ek_son.get(k, 0.0))
                      for k in set(hedef) | set(eski)) / 2
        olcek = (V - kesinti) / V if V > 0 else 1.0
        hedef = {k: v * olcek for k, v in hedef.items()}
        hedef_nakit *= olcek
        deger[i] = V - kesinti
        if son <= i:
            eski, nakit_deger = hedef, hedef_nakit
            continue
        ng = np.cumprod(1 + nv[i + 1:son + 1])
        if hedef:
            kodlar = list(hedef)
            g = np.cumprod(1 + Rv[i + 1:son + 1][:, [kolon[k] for k in kodlar]], axis=0)
            a = np.array([hedef[k] for k in kodlar])
            yol = g @ a
            eski = dict(zip(kodlar, g[-1] * a))
        else:
            yol, eski = 0.0, {}
        deger[i + 1:son + 1] = yol + hedef_nakit * ng
        nakit_deger = hedef_nakit * ng[-1]
    return pd.Series(deger, index=idx).dropna()


def varlik_dagilimi(getiri: pd.DataFrame, hedefler: dict[pd.Timestamp, dict[str, float]], maliyet: float = MALIYET) -> pd.Series:
    """Varlık sınıfları (kolonlar: hisse, altin, dolar, fon) arasında dağılım; hedefler: tarih -> ağırlık."""
    sifir = pd.Series(0.0, index=getiri.index)
    return portfoy(getiri.fillna(0.0), hedefler, sifir, maliyet, gecikme=1)


# ----------------------------------------------------------------- ölçüler
def _ilk_sonra(s: pd.Series, t: pd.Timestamp):
    i = s.index.searchsorted(t)
    return (s.index[i], float(s.iloc[i])) if i < len(s) else (None, None)


def _son_once(s: pd.Series, t: pd.Timestamp):
    i = s.index.searchsorted(t, side="right") - 1
    return (s.index[i], float(s.iloc[i])) if i >= 0 else (None, None)


def yillik(s: pd.Series, bas: pd.Timestamp, bit: pd.Timestamp) -> float | None:
    s = s.dropna()
    a, va = _ilk_sonra(s, bas)
    b, vb = _son_once(s, bit)
    if a is None or b is None or b <= a or not va:
        return None
    yil = (b - a).days / 365.25
    return float((vb / va) ** (1 / yil) - 1) if yil > 0.5 else None


def kayan_12(s: pd.Series, tufe: pd.Series, bas: pd.Timestamp, bit: pd.Timestamp) -> pd.Series:
    """Her ay başından 12 ay sonrasına reel getiri (pencere bit'i aşmaz)."""
    s, tufe = s.dropna(), tufe.dropna()
    out = {}
    for ay in pd.date_range(bas, bit, freq="MS"):
        a, va = _ilk_sonra(s, ay)
        if a is None:
            continue
        hedef = a + pd.DateOffset(months=12)
        if hedef > bit + pd.Timedelta(days=7):
            break
        b, vb = _ilk_sonra(s, hedef - pd.Timedelta(days=3))
        if b is None or (b - hedef).days > 20:
            continue
        _, ta = _son_once(tufe, a)
        _, tb = _son_once(tufe, b)
        if ta and tb:
            out[a] = (vb / va) / (tb / ta) - 1
    return pd.Series(out, dtype=float)


def en_buyuk_dusus(s: pd.Series, bas, bit) -> float | None:
    d = s[(s.index >= bas) & (s.index <= bit)].dropna()
    return float((d / d.cummax() - 1).min()) if len(d) > 1 else None


def olc(s: pd.Series, tufe: pd.Series, bas, bit) -> dict:
    k = kayan_12(s, tufe, bas, bit)
    y = yillik(s, bas, bit)
    yt = yillik(tufe, bas, bit)
    return {"yillik": y, "reel": (1 + y) / (1 + yt) - 1 if y is not None and yt is not None else None,
            "acik_fark": float((k >= ACIK_FARK).mean()) if len(k) else None,
            "reel_ortanca_12": float(k.median()) if len(k) else None, "pencere": len(k),
            "dusus": en_buyuk_dusus(s, bas, bit)}


def hedef_karari(st: dict, bist: dict, karisim: dict, fon: dict, alt: list[tuple[dict, dict]] | None) -> tuple[bool, list]:
    """Önceden kayıtlı hedef sorusu. alt: [(strateji, bist) ...] alt dönem ölçüleri (yoksa madde yok)."""
    def ge(a, b):
        return a is not None and b is not None and a >= b - 1e-12
    maddeler = [("12 ayda reel %10+ oranı BIST 100 toplam getiriden düşük değil", ge(st["acik_fark"], bist["acik_fark"])),
                ("12 ayda reel %10+ oranı %60/%20/%20 karışımdan düşük değil", ge(st["acik_fark"], karisim["acik_fark"])),
                ("Yıllık reel getiri katılım fonunun üstünde", st["reel"] is not None and fon["reel"] is not None
                 and st["reel"] > fon["reel"])]
    if alt:
        maddeler.append(("İki alt dönemde de yıllık getiri BIST 100 toplam getirinin altında değil",
                         all(ge(a["yillik"], b["yillik"]) for a, b in alt)))
    return all(v for _, v in maddeler), maddeler


def yarim_yil_getirileri(s: pd.Series, bas, bit) -> pd.Series:
    """Ocak ve Temmuz başlarında örneklenmiş, çakışmayan 6 aylık log getiriler."""
    s = s.dropna()
    noktalar = []
    for t in pd.date_range(bas, bit, freq="MS"):
        if t.month in (1, 7):
            a, v = _ilk_sonra(s, t)
            if a is not None and a <= bit:
                noktalar.append((t, v))
    if len(noktalar) < 2:
        return pd.Series(dtype=float)
    return pd.Series({noktalar[i][0]: np.log(noktalar[i + 1][1] / noktalar[i][1]) for i in range(len(noktalar) - 1)})


def beceri(strateji: pd.Series, rastgele: list[pd.Series], bas, bit, esik: float = BECERI_ESIK,
           tekrar: int = 2000, tohum: int = TOHUM) -> dict | None:
    """Yüzdelik, rastgele ortancaya göre yıllık fark ve %90 güven aralığı (6 aylık bloklarla bootstrap),
    yakalanabilecek en küçük fark (rastgele dağılımın eşiği - ortancası)."""
    ys = yillik(strateji, bas, bit)
    yr = np.array([y for y in (yillik(r, bas, bit) for r in rastgele) if y is not None])
    if ys is None or len(yr) < 20:
        return None
    yuzdelik = float((yr < ys).mean())
    norm = pd.DataFrame({i: r / r.dropna().iloc[0] for i, r in enumerate(rastgele) if len(r.dropna())})
    medyan_yol = norm.median(axis=1)
    fark = (yarim_yil_getirileri(strateji, bas, bit) - yarim_yil_getirileri(medyan_yol, bas, bit)).dropna()
    aralik = (None, None)
    if len(fark) >= 4:
        rng = np.random.default_rng(tohum)
        ort = np.array([rng.choice(fark.values, size=len(fark), replace=True).mean() for _ in range(tekrar)])
        aralik = tuple(float(np.exp(2 * q) - 1) for q in np.quantile(ort, [0.05, 0.95]))
    return {"strateji": ys, "rastgele_medyan": float(np.median(yr)), "esik_deger": float(np.quantile(yr, esik)),
            "yuzdelik": yuzdelik, "gecti": yuzdelik >= esik, "adet": len(yr),
            "fark": float((1 + ys) / (1 + np.median(yr)) - 1), "aralik": aralik,
            "en_kucuk_fark": float((1 + np.quantile(yr, esik)) / (1 + np.median(yr)) - 1),
            "donem": len(fark)}


def karar(hedef: bool, bec: dict | None) -> str:
    if hedef and bec is not None and bec["gecti"]:
        return "GEÇTİ"
    if hedef:
        return "hedefe uygun, beceri kanıtı yok"
    return "geçmedi"


# ----------------------------------------------------------------- seçim kuralları
def sec_dusuk_oynaklik(kapanis: pd.DataFrame, evren: list[str], t, n=N_HISSE) -> list[str]:
    oyn = kapanis[evren].loc[:t].tail(27).pct_change(fill_method=None).std()
    sayi = kapanis[evren].loc[:t].tail(27).notna().sum()
    return list(oyn[sayi >= 20].dropna().nsmallest(n).index)


def sec_temettu(verim: pd.DataFrame, evren: list[str], t, n=N_HISSE) -> list[str]:
    v = verim.loc[t].reindex(evren)
    return list(v[v > 0].dropna().nlargest(n).index)


def sira_puani(evren: list[str], *olcutler: pd.Series) -> pd.Series:
    """Ölçütlerin yüzdelik sıralarının ortalaması; eksik veri orta sıra (src/birlesik_test.puanla ile aynı)."""
    df = pd.DataFrame({i: o.reindex(evren) for i, o in enumerate(olcutler)})
    return df.rank(pct=True).fillna(0.5).mean(axis=1)


def sec_birlesik(momentum: pd.Series, verim: pd.Series, esas: pd.Series, evren: list[str], spek: pd.Series,
                 otuz: set[str]) -> list[str]:
    from src.birlesik_test import hisse_sec

    uygun = [k for k in evren if not bool(spek.get(k, False))]
    if not uygun:
        return []
    return hisse_sec(sira_puani(uygun, momentum, verim, esas), otuz)


def sepet_agirlik(momentum: pd.Series, verim: pd.Series, esas: pd.Series, evren: list[str], spek: pd.Series) -> dict[str, float]:
    """Katman 2: eşit × (0,5 + sıra puanı), spekülatifler 0, toplam 1."""
    uygun = [k for k in evren if not bool(spek.get(k, False))]
    if not uygun:
        return {}
    p = sira_puani(uygun, verim, esas, momentum)
    w = 0.5 + p
    w = w / w.sum()
    return {k: float(v) for k, v in w.items()}


def rastgele_secimler(evrenler: dict, kalip: dict, rng: np.random.Generator) -> dict:
    """Stratejiyle aynı tarihlerde aynı evrenden aynı sayıda (ağırlıklıysa aynı ağırlıklar karışık sırayla)."""
    out = {}
    for t, s in kalip.items():
        ev = evrenler.get(t) or []
        n = len(s)
        if not n or not ev:
            out[t] = [] if not isinstance(s, dict) else {}
            continue
        sec = list(rng.choice(ev, size=min(n, len(ev)), replace=False))
        if isinstance(s, dict):
            w = rng.permutation(np.array(list(s.values())))[:len(sec)]
            out[t] = dict(zip(sec, w))
        else:
            out[t] = sec
    return out


def rejim_hedefleri(reel: pd.Series, tarihler) -> dict[pd.Timestamp, dict[str, float]]:
    from src.birlesik_test import DAGILIM, rejim
    return {t: dict(DAGILIM[rejim(reel.get(t))]) for t in tarihler}


def nakit_getirisi(idx: pd.DatetimeIndex, faiz: pd.Series | None, fon: pd.Series | None, vergi_orani: float) -> pd.Series:
    """Haftalık fon getirisi: gerçek fon verisi başladıktan sonra fon, öncesi politika faizinin %85'i; stopaj sonrası."""
    vekil = pd.Series(0.0, index=idx)
    if faiz is not None and len(faiz):
        f = faiz[~faiz.index.duplicated(keep="last")].sort_index()
        f = (f / 100 if f.median() > 1 else f).reindex(idx, method="ffill")
        vekil = ((1 + f * FON_VEKIL_ORAN) ** (1 / 52) - 1).fillna(0.0)
    r = vekil
    if fon is not None and len(fon.dropna()) > 20:
        fg = fon.reindex(idx, method="ffill").pct_change(fill_method=None)
        bas = fon.dropna().index[0]
        r = fg.where((idx > bas + pd.Timedelta(days=7)) & fg.notna(), vekil)
    return r * (1 - vergi_orani)


# ----------------------------------------------------------------- rapor
def _y(v, isaret=True):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.1f}" if isaret else f"%{v*100:.0f}"


def tablo(satirlar: list[dict]) -> str:
    """tabulate gerektirmeyen basit Markdown tablo."""
    if not satirlar:
        return ""
    bas = list(satirlar[0])
    out = ["| " + " | ".join(bas) + " |", "|" + "|".join("---" for _ in bas) + "|"]
    for r in satirlar:
        out.append("| " + " | ".join(str(r.get(c, "")) for c in bas) + " |")
    return "\n".join(out)


def satir(ad: str, o: dict) -> dict:
    return {"Seri": ad, "Yıllık": _y(o["yillik"]), "Yıllık reel": _y(o["reel"]),
            "12 ayda reel %10+": _y(o["acik_fark"], False), "12 ay reel ortanca": _y(o["reel_ortanca_12"]),
            "En büyük düşüş": _y(o["dusus"])}


def bolum(ad: str, kural: str, bas, bit, olcumler: dict, hedef: tuple[bool, list], bec: dict | None,
          dsr: str | None = None, sonuc: str | None = None) -> str:
    gecti, maddeler = hedef
    sonuc = sonuc or karar(gecti, bec)
    md = [f"### {ad}: **{sonuc}**", "", f"_{kural}_ Karar dönemi {bas:%m.%Y} - {bit:%m.%Y}.", "",
          tablo([satir(k, v) for k, v in olcumler.items()]), "", "Hedef sorusu:"]
    md += [f"- {'✅' if v else '❌'} {m}" for m, v in maddeler]
    if bec is not None:
        lo, hi = bec["aralik"]
        md += ["", f"Beceri sorusu: yıllık getiri {_y(bec['strateji'])}, aynı kalıptaki {bec['adet']} rastgele portföyün "
               f"ortancası {_y(bec['rastgele_medyan'])}, en iyi %5'in eşiği {_y(bec['esik_deger'])}. Strateji rastgelelerin "
               f"**%{bec['yuzdelik']*100:.0f}**'inden iyi ({'✅' if bec['gecti'] else '❌'} eşik %{BECERI_ESIK*100:.0f}).",
               f"Etki: rastgele ortancaya göre yılda {_y(bec['fark'])}"
               + (f", %90 güven aralığı {_y(lo)} ile {_y(hi)} ({bec['donem']} altı aylık dönem)." if lo is not None else ".")
               + f" Bu test ancak yılda yaklaşık {_y(bec['en_kucuk_fark'])} ve üstü bir üstünlüğü güvenle ayırt edebilir."]
    if dsr:
        md += ["", dsr]
    return "\n".join(md)


# ----------------------------------------------------------------- ana akış
def _gunluk_haftalik(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None)
    return s.sort_index().resample("W-FRI").last().ffill()


def temettu_carpani(katki_net: pd.DataFrame):
    """Kuzey için: (kod, a, b) -> a'dan (hariç) b'ye (dahil) net temettü çarpanı."""
    birikim = (1 + katki_net.fillna(0.0)).cumprod()
    idx = birikim.index

    def f(kod, a, b):
        if kod not in birikim:
            return 1.0
        i = idx.searchsorted(pd.Timestamp(a), side="right") - 1
        j = idx.searchsorted(pd.Timestamp(b), side="right") - 1
        if j < 0:
            return 1.0
        va = birikim[kod].iloc[i] if i >= 0 else 1.0
        return float(birikim[kod].iloc[j] / va)
    return f


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import katilim_fonu, tms29, vergi
    from src import kuzey_testi as kt
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src.birlesik_test import reel_faiz
    from src.teknik_filtreler import spekulatif
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] adil_test için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kural = kurallari_oku()["geri_test"]
    evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
    fiyatlar, endeks, enflasyon, katki, bilgi = tg.uzun_veri_toplam(evren, "2008-01-01")
    fiyatlar = {k: v[v.index <= BIT] for k, v in fiyatlar.items()}
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    endeks = endeks[endeks.index <= BIT]
    idx = endeks.index
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    katki = katki.reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    toplam = tg.toplam_getiri(getiri, katki)
    tufe = enflasyon.reindex(idx, method="ffill")

    # Nakit, altın, dolar, faiz, TÜFE yıllık
    faiz = None
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    ayar = kural.get("nakit_fon_kodu") or "otomatik"
    fon_kod, fon = katilim_fonu.seri(ayar, "2010-01-01")
    fon_r = nakit_getirisi(idx, faiz, _gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    varlik = {}
    for ad, kod in (("altin", "gram-altin"), ("dolar", "USD")):
        try:
            varlik[ad] = _gunluk_haftalik(bp.FX(kod).history(start="2009-01-01")["Close"]).reindex(idx, method="ffill")
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    t_ay = bp.Inflation().tufe(start="2008-01-01")
    t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
    tufe_yillik = pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100
    reel = reel_faiz(faiz, tufe_yillik, idx)

    # Borsadan çıkanlar ve tutma getirisi
    R = tutma_getirisi(toplam, dict(st.CIKISLAR), fon_r)
    R_fiyat = tutma_getirisi(getiri, dict(st.CIKISLAR), fon_r)

    # BIST 100 toplam getiri tahmini (işlem tutarı ağırlıklı likit 100 temettüsü, bir hafta gecikmeli)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = likit_evren(tutar_ort, kapanis, t, LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    fon_seri = (1 + fon_r).cumprod()
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "fon": fon_r,
                       **{k: v.pct_change(fill_method=None) for k, v in varlik.items()}}, index=idx)
    ocak = dengeleme_tarihleri(idx, BAS, BIT, aylar=(1,))
    karisim = varlik_dagilimi(vg, {t: KARISIM for t in [idx[idx.searchsorted(BAS - pd.Timedelta(days=7))]] + ocak})
    kiyaslar = {"BIST 100 (toplam getiri, tahmini)": bist_tr, "BIST 100 (fiyat)": endeks,
                "%60 hisse / %20 altın / %20 fon": karisim, "Katılım fonu (vergi sonrası)": fon_seri}

    def kiyas_olc(bas, bit):
        return {k: olc(v, tufe, bas, bit) for k, v in kiyaslar.items()}

    tarihler = dengeleme_tarihleri(idx, BAS, BIT)
    evrenler = {t: likit_evren(tutar_ort, kapanis, t, LIKIT) for t in tarihler}
    verim = katki.rolling(52, min_periods=1).sum()
    momentum = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    spek = spekulatif(kapanis).fillna(False)
    esas = pd.DataFrame(index=idx)
    try:
        esas = st.uygulama_verisi(fiyatlar, idx, LIKIT, enflasyon=enflasyon)["esas"]
    except Exception as e:
        print(f"[uyari] esas faaliyet verisi alınamadı: {type(e).__name__}: {e}", file=sys.stderr)
    esas = esas.reindex(index=idx, columns=kapanis.columns)

    kurallar = {
        "A. Düşük oynaklık": ({t: sec_dusuk_oynaklik(kapanis, evrenler[t], t) for t in tarihler}, BAS,
                               "En likit 100 içinde son 26 haftada oynaklığı en düşük 10 hisse."),
        "B. Temettü verimi": ({t: sec_temettu(verim, evrenler[t], t) for t in tarihler}, BAS,
                              "En likit 100 içinde son 52 haftanın temettü verimi en yüksek 10 hisse."),
        "C. Birleşik puan": ({t: sec_birlesik(momentum.loc[t], verim.loc[t], esas.loc[t], evrenler[t], spek.loc[t],
                                              set(evrenler[t][:30])) for t in tarihler}, ESAS_BAS,
                             "Momentum + temettü verimi + esas faaliyet payı; 6 hisse en likit 30'dan, 4 diğerlerinden."),
        "Katman 2. Geniş sepet": ({t: sepet_agirlik(momentum.loc[t], verim.loc[t], esas.loc[t], evrenler[t][:SEPET],
                                                    spek.loc[t]) for t in tarihler}, ESAS_BAS,
                                  "En likit 50, değer + kalite + momentum sırasıyla hafif ağırlıklı."),
    }
    rng = np.random.default_rng(TOHUM)
    bolumler, ozet_satir, n_deneme, v_sr = [], [], dg.deneme_sayisi() + 7, dg.sharpe_varyansi("6 ay")
    for ad, (secim, karar_bas, aciklama) in kurallar.items():
        s = portfoy(R, secim, fon_r)
        s_fiyat = portfoy(R_fiyat, secim, fon_r)
        ev = {t: (evrenler[t][:SEPET] if ad.startswith("Katman 2") else evrenler[t]) for t in tarihler}
        rastgele = [portfoy(R, rastgele_secimler(ev, secim, rng), fon_r) for _ in range(RASTGELE_ADET)]
        o = {ad + " (temettülü)": olc(s, tufe, karar_bas, BIT), ad + " (eski usul, temettüsüz)": olc(s_fiyat, tufe, karar_bas, BIT),
             **kiyas_olc(karar_bas, BIT)}
        alt = None
        if karar_bas <= ALT_DONEMLER[0][1]:
            alt = [(olc(s, tufe, a, b), olc(bist_tr, tufe, a, b)) for _, a, b in ALT_DONEMLER]
        k = kiyas_olc(karar_bas, BIT)
        hk = hedef_karari(o[ad + " (temettülü)"], k["BIST 100 (toplam getiri, tahmini)"], k["%60 hisse / %20 altın / %20 fon"],
                          k["Katılım fonu (vergi sonrası)"], alt)
        bec = beceri(s, rastgele, karar_bas, BIT)
        fazla = dg.fazla_getiri(s, tufe, karar_bas, BIT, ay=6)
        dg.deneme_kaydet(TEST_ADI, ad, "6 ay", fazla)
        bolumler.append(bolum(ad, aciklama, karar_bas, BIT, o, hk, bec,
                              dg.dsr_md(ad, dg.deflated_sharpe(fazla, n_deneme, v_sr))))
        ozet_satir.append({"Fikir": ad, "Sonuç": karar(hk[0], bec), "Yıllık (temettülü)": _y(o[ad + " (temettülü)"]["yillik"]),
                           "Rastgele yüzdelik": _y(bec["yuzdelik"], False) if bec else "–"})

    # D. Kuzey K1
    try:
        kv = kt.veri_yukle(BIT)
        kesitler = {}
        for t in kv["tarihler"]:
            df = kt.kesit_isaretli(t, kv["gunluk"], kv["endeks"], kv["pay"], kv["mali"], kv["sektor"])
            if len(df):
                kesitler[t] = df
        kt_t = sorted(kesitler)
        tm = temettu_carpani(katki * tg.NET_ORAN)
        k1 = kt.simule(kesitler, kv["gunluk"], "K1", BIT, fon_seri, kv["sektor"], temettu=tm)
        k1_fiyat = kt.simule(kesitler, kv["gunluk"], "K1", BIT, fon_seri, kv["sektor"])
        yollar: list = []
        kt.rastgele_kiyas(k1, kt_t, kt.havuzlar(kesitler), kv["gunluk"], BIT, fon_seri, adet=RASTGELE_ADET,
                          temettu=tm, esik=BECERI_ESIK, yollar=yollar)
        kb = kt_t[0]
        o = {"D. Kuzey K1 (temettülü)": olc(k1.deger, tufe, kb, BIT),
             "D. Kuzey K1 (eski usul, temettüsüz)": olc(k1_fiyat.deger, tufe, kb, BIT), **kiyas_olc(kb, BIT)}
        k = kiyas_olc(kb, BIT)
        hk = hedef_karari(o["D. Kuzey K1 (temettülü)"], k["BIST 100 (toplam getiri, tahmini)"],
                          k["%60 hisse / %20 altın / %20 fon"], k["Katılım fonu (vergi sonrası)"], None)
        bec = beceri(k1.deger, yollar, kb, BIT)
        fazla = dg.fazla_getiri(k1.deger, tufe, kb, BIT, ay=6)
        dg.deneme_kaydet(TEST_ADI, "D. Kuzey K1", "6 ay", fazla)
        bolumler.append(bolum("D. Kuzey K1", "Aylık kontrol; adil değerin %20+ altında, kârlı, büyüyen, borcu makul; "
                              "aynı işlem takvimiyle rastgele hisse.", kb, BIT, o, hk, bec,
                              dg.dsr_md("D. Kuzey K1", dg.deflated_sharpe(fazla, n_deneme, v_sr))))
        ozet_satir.append({"Fikir": "D. Kuzey K1", "Sonuç": karar(hk[0], bec),
                           "Yıllık (temettülü)": _y(o["D. Kuzey K1 (temettülü)"]["yillik"]),
                           "Rastgele yüzdelik": _y(bec["yuzdelik"], False) if bec else "–"})
    except Exception as e:
        print(f"[uyari] Kuzey K1: {type(e).__name__}: {e}", file=sys.stderr)
        bolumler.append(f"### D. Kuzey K1: çalıştırılamadı\n\nHata: {type(e).__name__}.")

    # Katman 1: dağılım
    katman1 = []
    if {"altin", "dolar"} <= set(varlik):
        ilk = [idx[idx.searchsorted(BAS - pd.Timedelta(days=7))]]
        sabit = varlik_dagilimi(vg, {t: SABIT_DOLARLI for t in ilk + ocak})
        rt = tarihler
        rh = rejim_hedefleri(reel, rt)
        rejimli = varlik_dagilimi(vg, rh)
        karis = [varlik_dagilimi(vg, dict(zip(rt, rng.permutation(np.array(list(rh.values()), dtype=object)))))
                 for _ in range(RASTGELE_ADET)]
        for ad, s, bec in (("Katman 1a. Sabit karışım (%50/%20/%10/%20, dolarlı)", sabit, None),
                           ("Katman 1b. Reel faiz rejimi", rejimli, beceri(rejimli, karis, BAS, BIT))):
            o = {ad: olc(s, tufe, BAS, BIT), **kiyas_olc(BAS, BIT)}
            k = kiyas_olc(BAS, BIT)
            alt = [(olc(s, tufe, a, b), olc(bist_tr, tufe, a, b)) for _, a, b in ALT_DONEMLER]
            hk = hedef_karari(o[ad], k["BIST 100 (toplam getiri, tahmini)"], k["%60 hisse / %20 altın / %20 fon"],
                              k["Katılım fonu (vergi sonrası)"], alt)
            fazla = dg.fazla_getiri(s, tufe, BAS, BIT, ay=6)
            dg.deneme_kaydet(TEST_ADI, ad, "6 ay", fazla)
            altlar = tablo([{"Alt dönem": n, "Strateji": _y(a["yillik"]), "BIST 100 toplam": _y(b["yillik"]),
                             "Strateji düşüş": _y(a["dusus"]), "BIST 100 düşüş": _y(b["dusus"])}
                            for (n, _, _), (a, b) in zip(ALT_DONEMLER, alt)])
            sonuc = karar(hk[0], bec) if bec else ("hedefe uygun" if hk[0] else "geçmedi")
            katman1.append(bolum(ad, "Hisse tarafı BIST 100 toplam getiri; altın gram altın, dolar USD/TL.", BAS, BIT,
                                 o, hk, bec, sonuc=sonuc) + "\n\n" + altlar)
            ozet_satir.append({"Fikir": ad, "Sonuç": sonuc,
                               "Yıllık (temettülü)": _y(o[ad]["yillik"]),
                               "Rastgele yüzdelik": _y(bec["yuzdelik"], False) if bec else "–"})
    else:
        katman1.append("Altın ya da dolar geçmişi alınamadı; Katman 1 sınanamadı.")

    kar = bilgi.get("karsilastirma") or {}
    kaynak = bilgi.get("kaynak") or {}
    metin = f"""# Adil yeniden test ({date.today():%d.%m.%Y})

Kurallar ve ölçütler sonuçlardan önce kaydedildi (config/on_kayit.yaml, adil_test, 11.12.2026; ayrıntı
`src/adil_test.py` başında). Dönem {BAS:%m.%Y} - {BIT:%m.%Y}; 2026 kullanılmadı. Getiriler temettü dahil.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.

## Özet

{tablo(ozet_satir)}

"Hedefe uygun, beceri kanıtı yok": kullanıcının hedefini (enflasyonu açık farkla yenmek, BIST 100 ve sabit
karışım kadar iyi olmak, fonu geçmek) tuttu, ama aynı kalıptaki rastgele seçimlerden ayırt edilemedi. Yani benzer
sonucu geniş bir sepet de verebilirdi.

## Hisse seçen fikirler

{chr(10).join(b + chr(10) + chr(10) for b in bolumler)}
## Katman 1: dağılım

{chr(10).join(b + chr(10) + chr(10) for b in katman1)}
## Veri ve sınırlar

- **Temettü kaynağı:** TradingView {kaynak.get('TradingView', 0)} hisse, İş Yatırım {kaynak.get('İş Yatırım', 0)}, temettüsü
  bulunamayan {kaynak.get('yok', 0)} (TradingView temettülü seri {bilgi.get('tv_gelen', 0)}/{bilgi.get('tv_denenen', 0)} hissede geldi).
  Veri hatası sayılıp atılan haftalık katkı: {bilgi.get('atilan', 0)}.
- **İki kaynağın uyumu:** iki kaynakta da temettüsü olan {kar.get('hisse_yil', 0)} hisse-yılda İş Yatırım / TradingView
  oranının ortancası {('%.2f' % kar['oran_ortanca']) if kar.get('oran_ortanca') else '–'}, ±%25 içinde kalan pay
  {_y(kar.get('yakin_pay'), False) if kar.get('yakin_pay') is not None else '–'}.
- **BIST 100 toplam getiri tahminidir:** fiyat endeksine en likit 100 hissenin işlem tutarı ağırlıklı temettüsü eklendi.
- **Hayatta kalma:** borsadan çıkanlar 2015 sonundan beri dahil; 2010-2015 arasında çıkanlar yok (bu, BIST 100'e
  karşı stratejiler lehine, rastgele kıyasta ise iki tarafa eşit çalışır). Asıl güvenilir alt dönem 2018-2025.
- **Esas faaliyet verisi 2018'den:** birleşik puan ve geniş sepet bu yüzden 2018-07'den değerlendirildi.
- **Fon:** {('gerçek fon ' + str(fon_kod) + ' verisi ve öncesi') if fon is not None else 'gerçek fon verisi yok;'} politika faizinin %85'i, stopaj sonrası.
- **Uygulamadaki temettü verimi:** canlı kod hisse başı nominal temettüyü bedelsizlere göre düzeltilmiş fiyata bölüyor;
  bedelsiz yapmış hisselerde verim olduğundan yüksek çıkabilir. Bu testte verim fiyatla aynı ölçekte hesaplandı.
- Deflated Sharpe bilgi içindir; deneme sayısı {n_deneme}.

Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
    yol = KOK / "raporlar" / f"adil_test_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
