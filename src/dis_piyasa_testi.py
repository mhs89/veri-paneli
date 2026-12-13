"""Düşüşte dayananlar (Y) kuralının BIST dışı sınaması (ön kayıt: config/on_kayit.yaml, dayaniklilik_dis_piyasa).

Y kuralı dayaniklilik_birlesik ile aynen; veri yfinance. Çalıştırma: `python -m src.dis_piyasa_testi`.
Çıktı: raporlar/dis_piyasa_ozet_<tarih>.txt (kısa) ve raporlar/dis_piyasa_<tarih>.md.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at

TEST_ADI = "dayaniklilik_dis_piyasa"
KOK = Path(__file__).resolve().parent.parent
DUSUS, TOPARLANMA = 0.15, 0.10
Y_HISSE, Y_TUT, LIKIT, MIN_EVREN = 10, 52, 100, 20
Y_BAS = pd.Timestamp("2008-01-01")
O1_BIT, O2_BAS, BIT = pd.Timestamp("2018-12-31"), pd.Timestamp("2019-01-01"), pd.Timestamp("2025-12-31")
ADAY, IZLEME, MIN_SINYAL = 0.95, 0.90, 8
UST, ALT = 1.50, -0.75   # veri hatası sınırı (haftalık getiri)
INDIR_BAS, INDIR_BIT = "2006-01-01", "2026-01-01"
YUKSEK_ENF = "Arjantin"

PIYASALAR = {
    "Brezilya": {"ek": ".SA", "endeks": ["^BVSP", "BOVA11.SA"], "kodlar": (
        "PETR4 VALE3 ITUB4 BBDC4 BBAS3 ABEV3 B3SA3 WEGE3 ITSA4 RENT3 SUZB3 GGBR4 JBSS3 ELET3 CMIG4 CPLE6 SBSP3 "
        "EQTL3 RADL3 LREN3 CSNA3 USIM5 GOAU4 BRFS3 EMBR3 CCRO3 TIMS3 VIVT3 KLBN11 PRIO3 HYPE3 MULT3 CYRE3 MRVE3 "
        "TOTS3 RAIL3 BRAP4 ENGI11 TAEE11 CPFE3 EGIE3 SANB11 BPAC11 CSAN3 UGPA3 BRKM5 MGLU3 NATU3 AZUL4 GOLL4 "
        "MRFG3 BEEF3 SLCE3 ENEV3 ASAI3 VBBR3 CMIN3 CXSE3 BBSE3 PSSA3 IRBR3 DXCO3 FLRY3 SMTO3 ECOR3 EZTC3 "
        "ALPA4 CYRE3 SAPR11 TRPL4 BRSR6 ODPV3 POMO4 RAPT4 TUPY3 FRAS3 KEPL3 ARZZ3 GRND3 JHSF3 EVEN3")},
    "Polonya": {"ek": ".WA", "endeks": ["WIG20.WA", "^WIG20"], "kodlar": (
        "PKO PEO PZU KGH PKN LPP CDR DNP ALR SPL MBK PGE OPL CPS KRU ACP CCC JSW TPE ENA PCO ALE KTY BDX MIL "
        "BHW ING LWB ATT GTC EUR CIE ECH DOM ASB BFT 11B TEN PEP KER NEU PXM BRS MRC CAR AMC APR DVL GPW TXT "
        "XTB EAT MBR STP ZEP BOS PEN SNK ABE MAB WWL VRG OPN ELT STX FTE TOR RBW CMR")},
    "Güney Afrika": {"ek": ".JO", "endeks": ["^J203.JO", "J203.JO", "^JN0U.JO", "STX40.JO"], "kodlar": (
        "NPN PRX BHG AGL BTI CFR FSR SBK ABG NED CPI SLM OMU DSY MTN VOD SOL IMP AMS SSW ANG GFI HAR KIO EXX "
        "SHP WHL PIK TFG TRU MRP CLS BID BVT REM RNI INL INP NPH APN GRT RDF NRP MNP MCG TBS AVI SPP DCP SNT "
        "RBP ARI KST SAP NTC LHC MEI PPH HMN RES SAC ITE CML OCE SUI JSE AFE MTM BAW")},
    "Arjantin": {"ek": ".BA", "endeks": ["^MERV"], "kodlar": (
        "GGAL YPFD PAMP BMA TXAR ALUA CEPU TGSU2 TGNO4 EDN CRES LOMA BBAR SUPV COME BYMA VALO MIRG TRAN CVH "
        "HARG AGRO LEDE METR IRSA MOLI SEMI BOLT CGPA2 CAPX CELU CTIO DGCU2 FERR GCLA INVJ LONG MORI PATA "
        "RICH ROSE")},
}


def dusus_donemleri(endeks: pd.Series, dusus: float = DUSUS, toparlanma: float = TOPARLANMA) -> list[dict]:
    """dayaniklilik_testi.dusus_donemleri ile aynı durum makinesi (yalnız o gün bilinen bilgi)."""
    s = endeks.dropna()
    out, zirve_t, zirve, dip_t, dip, icinde = [], None, -np.inf, None, np.inf, False
    for t, v in s.items():
        if not icinde:
            if v > zirve:
                zirve_t, zirve = t, v
            if v <= (1 - dusus) * zirve:
                icinde, dip_t, dip = True, t, v
            continue
        if v < dip:
            dip_t, dip = t, v
        elif v >= (1 + toparlanma) * dip:
            out.append({"zirve": zirve_t, "dip": dip_t, "sinyal": t, "derinlik": float(dip / zirve - 1)})
            icinde, zirve_t, zirve, dip_t, dip = False, t, v, None, np.inf
    return out


def sinif_y(yz: float | None, ustun: bool, n_sinyal: int) -> str:
    if yz is None or yz < IZLEME:
        return "ELENDİ"
    if yz >= ADAY and ustun and n_sinyal >= MIN_SINYAL:
        return "CANLIYA ADAY"
    return "İZLEMEDE"


def temizle(R: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    hata = (R > UST) | (R < ALT)
    return R.mask(hata, 0.0), int(hata.to_numpy().sum())


def _haftalik(df: pd.DataFrame, nasil: str) -> pd.DataFrame:
    r = df.resample("W-FRI")
    return r.sum(min_count=1) if nasil == "toplam" else r.last()


def indir(kodlar: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    d = yf.download(kodlar, start=INDIR_BAS, end=INDIR_BIT, interval="1d", auto_adjust=False,
                    group_by="column", threads=True, progress=False)
    if d is None or d.empty:
        return {}
    if not isinstance(d.columns, pd.MultiIndex):
        d.columns = pd.MultiIndex.from_product([d.columns, kodlar])
    d.index = pd.to_datetime(d.index).tz_localize(None)
    out = {}
    for alan in ("Close", "Adj Close", "Volume"):
        if alan in d.columns.get_level_values(0):
            out[alan] = d[alan].dropna(axis=1, how="all")
    return out


def endeks_al(adaylar: list[str], kapanis: pd.DataFrame) -> tuple[pd.Series, str]:
    for k in adaylar:
        try:
            v = indir([k]).get("Close")
        except Exception as e:  # noqa: BLE001 - kaynak denemesi
            print(f"[uyarı] {k}: {e}", file=sys.stderr)
            continue
        if v is not None and not v.empty:
            s = _haftalik(v, "son").iloc[:, 0].dropna()
            if len(s) and s.index[0] <= Y_BAS + pd.Timedelta(days=60):
                return s, k
    r = kapanis.pct_change(fill_method=None).clip(ALT, UST).mean(axis=1).fillna(0.0)
    return (1 + r).cumprod(), "evrenin eşit ağırlıklı ortalaması (endeks verisi yok)"


def ileri(toplam: pd.DataFrame, i: int, hafta: int, k: str) -> float | None:
    if i + 1 + hafta >= len(toplam):
        return None
    r = toplam.iloc[i + 2:i + 2 + hafta][k]
    return float((1 + r.fillna(0.0)).prod() - 1) if r.notna().sum() >= hafta * 0.6 else None


def piyasa(ad: str, p: dict) -> dict:
    liste = list(dict.fromkeys(p["kodlar"].split()))
    veri = indir([k + p["ek"] for k in liste])
    if "Close" not in veri:
        return {"ad": ad, "sinif": "VERİ YOK", "satir": f"{ad}: hisse verisi indirilemedi"}
    kapanis = _haftalik(veri["Close"], "son")
    kapanis = kapanis[kapanis.index <= BIT]
    duz = _haftalik(veri.get("Adj Close", veri["Close"]), "son").reindex(index=kapanis.index, columns=kapanis.columns)
    hacim = veri.get("Volume", pd.DataFrame()).reindex(index=veri["Close"].index, columns=veri["Close"].columns)
    tutar = _haftalik(veri["Close"] * hacim, "toplam").reindex(index=kapanis.index, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    toplam, n_hata = temizle(duz.pct_change(fill_method=None))
    R = toplam.fillna(0.0)
    oyn = kapanis.pct_change(fill_method=None).rolling(52, min_periods=26).std() * math.sqrt(52)
    endeks, kaynak = endeks_al(p["endeks"], kapanis)
    endeks = endeks.reindex(kapanis.index, method="ffill")
    idx = kapanis.index
    pos = {t: i for i, t in enumerate(idx)}
    don = dusus_donemleri(endeks[(endeks.index >= Y_BAS) & (endeks.index <= BIT)])
    ev, y_sec, l_sec, olay, boy = {}, {}, {}, [], []
    adaylar = [(d, at.likit_evren(tutar_ort, kapanis, d["sinyal"], LIKIT)) for d in don if d["sinyal"] in pos]
    gecerli = [(d, e) for d, e in adaylar if len(e) >= MIN_EVREN]
    atlanan = len(adaylar) - len(gecerli)
    for j, (d, e) in enumerate(gecerli):
        s = d["sinyal"]
        boy.append(len(e))
        dr = (kapanis.loc[d["dip"], e] / kapanis.loc[d["zirve"], e] - 1).replace([np.inf, -np.inf], np.nan).dropna()
        ust = list(dr.sort_values(ascending=False, kind="mergesort").index[:Y_HISSE])
        o = oyn.loc[s, e].dropna().sort_values(kind="mergesort")
        ev[s], y_sec[s], l_sec[s] = e, {k: 1 / Y_HISSE for k in ust}, {k: 1 / Y_HISSE for k in o.index[:Y_HISSE]}
        cik = pos[s] + Y_TUT
        sonraki = pos[gecerli[j + 1][0]["sinyal"]] if j + 1 < len(gecerli) else len(idx)
        if cik < sonraki and cik < len(idx):
            y_sec[idx[cik]], l_sec[idx[cik]], ev[idx[cik]] = {}, {}, e
        a_ = [x for x in (ileri(toplam, pos[s], Y_TUT, k) for k in ust) if x is not None]
        b_ = [x for x in (ileri(toplam, pos[s], Y_TUT, k) for k in e) if x is not None]
        d["fark"] = float(np.mean(a_) - np.mean(b_)) if a_ and b_ else None
        olay.append(d)
    nakit = pd.Series(0.0, index=idx)
    kapsam = f"{kapanis.shape[1]}/{len(liste)} hisse verisi, endeks: {kaynak}, veri hatası {n_hata} hafta-hisse"
    if not olay:
        return {"ad": ad, "sinif": "DEĞERLENDİRİLEMEDİ", "satir": f"{ad}: düşüş dönemi yok ({kapsam})"}
    calis = lambda sec: at.portfoy(R, sec, nakit)  # noqa: E731
    rng = np.random.default_rng(at.TOHUM)
    s_y, s_l = calis(y_sec), calis(l_sec)
    rs = [calis(at.rastgele_secimler(ev, y_sec, rng)) for _ in range(at.RASTGELE_ADET)]
    d0 = min((x["sinyal"] for x in olay if x["sinyal"] <= O1_BIT), default=None)
    sat, yzs, ust_ok, ns = [], [], [], []
    for bas, bit in ((d0, O1_BIT), (O2_BAS, BIT)):
        n = sum(1 for x in olay if bas is not None and bas <= x["sinyal"] <= bit)
        ns.append(n)
        if not n:
            sat.append(f"{'Ö1' if bit == O1_BIT else 'Ö2'}: sinyal yok")
            yzs.append(None)
            ust_ok.append(False)
            continue
        yy, yl = at.yillik(s_y, bas, bit), at.yillik(s_l, bas, bit)
        b = at.beceri(s_y, rs, bas, bit, esik=ADAY)
        yzd = b["yuzdelik"] if b else None
        yzs.append(yzd)
        ust_ok.append(yy is not None and yl is not None and yy > yl)
        sat.append(f"{bas.year}-{bit.year}: {n} sinyal, yıllık {at._y(yy)} vs düşük oynaklık {at._y(yl)}, "
                   f"rastgele {at._y(yzd, False)}")
    if 0 in ns:
        sinif = "DEĞERLENDİRİLEMEDİ"
    else:
        yz = None if None in yzs else min(yzs)
        sinif = sinif_y(yz, all(ust_ok), len(olay))
    gec = [x["fark"] for x in olay if x["fark"] is not None]
    satir = (f"{ad}: {sinif} ({len(olay)} dönem{f', {atlanan} atlandı' if atlanan else ''}). " + "; ".join(sat)
             + f". Olayların {sum(f > 0 for f in gec)}/{len(gec)}'inde 12 ayda evreni geçti; evren ort. "
             f"{np.mean(boy):.0f} hisse; {kapsam}.")
    tablo = at.tablo([{"Zirve": str(x["zirve"].date()), "Dip": str(x["dip"].date()), "Sinyal": str(x["sinyal"].date()),
                       "Derinlik": at._y(x["derinlik"]), "12 ay fark": at._y(x["fark"])} for x in olay])
    return {"ad": ad, "sinif": sinif, "satir": satir, "tablo": tablo}


def genel_okuma(sonuclar: list[dict]) -> str:
    deg = [r for r in sonuclar if r["sinif"] in ("CANLIYA ADAY", "İZLEMEDE", "ELENDİ")]
    calisan = [r["ad"] for r in deg if r["sinif"] != "ELENDİ"]
    if not deg:
        return "Genel: hiçbir piyasa değerlendirilemedi; karar yok."
    if len(calisan) * 2 > len(deg):
        k = "Y değerlendirilen piyasaların çoğunda çalıştı -> canlıya aday olarak Mustafa'ya sunulur"
    elif calisan == [YUKSEK_ENF]:
        k = "Y yalnız yüksek enflasyonlu Arjantin'de çalıştı -> yüksek enflasyon koşuluyla izlemeye önerilir"
    elif not calisan:
        k = "Y hiçbir piyasada çalışmadı -> BIST 2019-25 sonucu şans sayılır, Y elenmiş kalır"
    else:
        k = "karışık sonuç -> Y elenmiş kalır"
    return f"Genel: {len(calisan)}/{len(deg)} piyasada çalıştı ({', '.join(calisan) or '-'}); {k}."


def main() -> int:
    from src import dogruluk as dg

    if not dg.kayitli_mi(TEST_ADI):
        print(f"[hata] {TEST_ADI} için ön kayıt yok", flush=True)
        return 1
    sonuclar = []
    for ad, p in PIYASALAR.items():
        try:
            sonuclar.append(piyasa(ad, p))
        except Exception as e:  # noqa: BLE001 - bir piyasanın hatası diğerlerini durdurmasın
            sonuclar.append({"ad": ad, "sinif": "HATA", "satir": f"{ad}: HATA {type(e).__name__}: {e}"})
    ozet = [f"Y düşüşte dayananlar, BIST dışı sınama (ön kayıt {TEST_ADI}); kural ve ölçüt BIST testiyle aynı."]
    ozet += [r["satir"] for r in sonuclar]
    ozet.append(genel_okuma(sonuclar))
    ozet.append("Veri: yfinance haftalık, 2006-2025; hisse listesi bugünün büyük şirketleri (hayatta kalma yanlılığı); "
                "nakit getirisi 0; spekülatif filtresi yok.")
    ozet.append("Yatırım tavsiyesi değildir.")
    kok = KOK / "raporlar"
    kok.mkdir(exist_ok=True)
    gun = date.today().isoformat()
    (kok / f"dis_piyasa_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    (kok / f"dis_piyasa_{gun}.md").write_text(
        f"# Düşüşte dayananlar, BIST dışı ({gun})\n\nÖn kayıt: {TEST_ADI}.\n\n## Özet\n\n"
        + "\n".join(f"- {s}" for s in ozet) + "\n\n"
        + "\n\n".join(f"## {r['ad']}\n\n{r['tablo']}" for r in sonuclar if r.get("tablo"))
        + "\n\nBilgi amaçlıdır, yatırım tavsiyesi değildir.\n", encoding="utf-8")
    print("\n".join(ozet), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
