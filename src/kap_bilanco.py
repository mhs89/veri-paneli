"""KAP "Finansal Rapor" sayfasındaki mali tabloları okur (bilanço analistinin rakam kaynağı, 22.12.2026).

Neden İş Yatırım değil: (1) borsapy yeni çeyreği dönem bitiminden iki ay sonra ister (yıl sonu bilançosu Mart'a kadar
görünmez); KAP raporu yayımlandığı an okunur. (2) KAP raporu bu yılın ve geçen yılın aynı çeyreğini AYNI satın alma
gücüyle, şirketin kendi sunduğu haliyle yan yana verir; TÜFE çevrimi gerekmez. (3) Net parasal kazanç ayrı satırdır.
(4) İş Yatırım yıl sonu sütununu bütün sanayi şirketlerinde TÜFE ile büyütüyor; enflasyon muhasebesi uygulamayanlarda
(THYAO, EREGL...) bu yanlış.

Satırlar ekrandaki adla değil XBRL alan adıyla (kap-fr_…, ifrs-full_…) eşlenir. Sayfa değişmezse sonuç da değişmez:
aynı bildirim numarası için sonuç saklanabilir.

    from src import kap_bilanco as kb
    kb.topla(kap_sinyalleri.bildirimler("THYAO"))   -> {son, yil, dokuz, no, tarih}
"""
from __future__ import annotations

import html as _html
import re
from datetime import date

URL = "https://www.kap.org.tr/tr/Bildirim/{no}"
BASLIK = "finansal rapor"
_KACIS = (("\\u003c", "<"), ("\\u003e", ">"), ("\\u0026", "&"), ('\\"', '"'), ("\\n", " "), ("\\t", " "), ("\\r", " "))
_SATIR = re.compile(r'<tr class="(?:[\w-]+ )*?([\w-]+?)_role_(\d+)-row-\d+[^"]*data-input-row[^"]*">')
_ALAN = re.compile(r'taxonomy-field-name">([^<|]+)')
_HUCRE = re.compile(r'<td class="taxonomy-context-value[^"]*">(.*?)</td>', re.S)
_ETIKET = re.compile(r"<[^>]*>")
_TARIH = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")


def _sade(metin: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(_ETIKET.sub(" ", metin))).strip()


def sayi(metin: str) -> float | None:
    """'-1.234.567' / '1.234,5' / '(12)' -> sayı; boş hücre None (sıfır değil)."""
    t = _sade(metin)
    if not t:
        return None
    eksi = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("()-+ ").replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if eksi else v


def _gun(m: tuple[str, str, str]) -> date:
    return date(int(m[2]), int(m[1]), int(m[0]))


def _baslik_sutunlari(parca: str) -> list[tuple[date | None, date]]:
    """Tablo başlığındaki dönemler: bilanço için (None, gün sonu), akım tabloları için (başlangıç, bitiş)."""
    sutun = []
    for h in re.findall(r'class="context-header[^"]*"[^>]*>(.*?)</td>', parca, re.S):
        tr = re.search(r'content-tr"[^>]*>(.*?)</div>', h, re.S)
        g = [_gun(x) for x in _TARIH.findall(_sade(tr.group(1) if tr else h))]
        if g:
            sutun.append((g[0], g[1]) if len(g) >= 2 else (None, g[0]))
    return sutun


def ayristir(sayfa: str) -> dict:
    """Bildirim sayfası -> {nitelik, carpan, para, tablolar: {rol: {sutunlar, satirlar: {alan: [değer…]}}}}."""
    d = sayfa
    for a, b in _KACIS:
        d = d.replace(a, b)
    ust = _sade("".join(re.findall(r"Sunum Para Birimi.{0,3000}", d, re.S)[:1]))
    m = re.search(r"Sunum Para Birimi\s*([\d\.]*)\s*(TL|TRY|USD|EUR|[A-Z]{3})", ust)
    carpan = float((m.group(1) or "1").replace(".", "") or 1) if m else None
    n = re.search(r"Finansal Tablo Niteliği\s*(Konsolide Olmayan|Konsolide)", ust)
    tablolar: dict[str, dict] = {}
    yerler = [(x.start(), x.group(2)) for x in _SATIR.finditer(d)]
    ilk = _SATIR.search(d)
    onceki_son = 0
    for i, (bas, rol) in enumerate(yerler):
        son = yerler[i + 1][0] if i + 1 < len(yerler) else bas + 20000
        t = tablolar.get(rol)
        if t is None:
            t = tablolar[rol] = {"sutunlar": _son_baslik(d, onceki_son, bas), "satirlar": {}}
        onceki_son = bas
        satir = d[bas:min(son, bas + 20000)]
        alan = _ALAN.search(satir)
        if alan:
            degerler = _donem_degerleri([sayi(h) for h in _HUCRE.findall(satir)], len(t["sutunlar"]))
            if any(v is not None for v in degerler):
                t["satirlar"].setdefault(_html.unescape(alan.group(1)).strip(), degerler)
    return {"nitelik": n.group(1) if n else None, "carpan": carpan, "para": m.group(2) if m else None, "bicim": ilk.group(1) if ilk else None,
            "tablolar": tablolar}


def _donem_degerleri(h: list, n: int) -> list:
    """Hücreler -> dönem başına bir değer. Bankalarda bilanço dönem başına üç hücredir (TP, YP, toplam): toplam alınır.
    Son satırın ardından gelen başka tabloların hücreleri atılır."""
    if not n:
        return h
    if len(h) == 3 * n:
        return h[2::3]
    return h[:n]


def _son_baslik(d: str, bas: int, son: int) -> list:
    """Tablonun ilk satırından önceki başlıklardaki dönemler. Bankalarda başlık iki satırdır (dönem, altında TP/YP/toplam)."""
    return _baslik_sutunlari(d[bas:son])


# ---------------------------------------------------------------- kalemler

GENEL, BANKA, SIGORTA, FINANSMAN = "genel", "banka", "sigorta", "finansman"
_BICIM = {"general": GENEL, "holding": GENEL, "banks": BANKA, "par-banks": BANKA, "insurance": SIGORTA, "finance": FINANSMAN}

# kalem -> aday alanlar (ilk bulunan). "?" ile başlayan kalem raporda satır olarak yoksa 0 sayılır: KAP boş satırı
# yazmıyor (ör. TUPRS'ta yatırım geliri). Ötekiler yoksa None kalır ve cümle kurulmaz.
_ORTAK = {
    "net": ["ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_ProfitLoss"],
    "net_toplam": ["ifrs-full_ProfitLoss"],
    "vergi_oncesi": ["ifrs-full_ProfitLossBeforeTax"],
}
AKIM = {
    GENEL: _ORTAK | {
        "satis": ["kap-fr_HoldingRevenue", "ifrs-full_Revenue"],
        "brut": ["ifrs-full_GrossProfit"],
        "?finans_brut": ["kap-fr_GrossProfitLossFromFinanceSectorOperations"],
        "?pazarlama": ["kap-fr_MarketingExpense"], "?genel_yonetim": ["ifrs-full_AdministrativeExpense"],
        "?arge": ["ifrs-full_ResearchAndDevelopmentExpense"],
        "?diger_gelir": ["ifrs-full_OtherIncome"], "?diger_gider": ["ifrs-full_OtherExpenseByFunction"],
        "?yat_gelir": ["kap-fr_InvestmentActivityIncome"], "?yat_gider": ["kap-fr_InvestmentActivityExpenses"],
        "?istirak": ["ifrs-full_ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod"],
        "?fin_gelir": ["ifrs-full_FinanceIncome"], "?fin_gider": ["ifrs-full_FinanceCosts"],
        "?parasal": ["ifrs-full_GainsLossesOnNetMonetaryPosition"],
        "cfo": ["ifrs-full_CashFlowsFromUsedInOperatingActivities"],
        "amortisman": ["ifrs-full_AdjustmentsForDepreciationAndAmortisationExpense"],
    },
    BANKA: _ORTAK | {
        "net_faiz": ["kap-fr_InterestIncomeOrExpense", "kap-fr_ProfitShareIncomeOrExpense"],
        "komisyon": ["kap-fr_FeeAndCommissionIncomeOrExpenses"],
        "faaliyet_geliri": ["kap-fr_GrossProfitLossFromOperatingActivitiesForBankingSector"],
        "?karsilik": ["kap-fr_AllowanceExpensesForExpectedCreditLosses"],
    },
    SIGORTA: _ORTAK | {
        "teknik": ["kap-fr_TechnicalPartBalance"],
        "?yatirim_aktarilan": ["kap-fr_InvestmentIncomeTransferredFromNontechnicalPart"],
    },
    FINANSMAN: _ORTAK | {
        "esas_gelir": ["kap-fr_OperatingIncome"],
        "esas_kar": ["kap-fr_GrossOperatingProfitLoss"],
        "?spk_kar": ["kap-fr_GainsArisingFromCapitalMarketsTransactions"],
    },
}
BAKIYE = {
    "varlik": ["ifrs-full_Assets"],
    "ozkaynak": ["ifrs-full_EquityAttributableToOwnersOfParent", "ifrs-full_Equity"],
    "ozkaynak_toplam": ["ifrs-full_Equity"],
    "nakit": ["ifrs-full_CashAndCashEquivalents"],
    "?fin_yatirim": ["kap-fr_CurrentFinancialInvestments"],
    "?borc_kv": ["kap-fr_CurrentBorowings"], "?borc_uv_kv": ["kap-fr_CurrentPortionOfNoncurrentBorrowings"],
    "?borc_uv": ["ifrs-full_LongtermBorrowings"],
    "donen": ["ifrs-full_CurrentAssets"], "kvy": ["ifrs-full_CurrentLiabilities"],   # cari oran (kap_denetimi)
    "sermaye": ["ifrs-full_IssuedCapital"], "?azinlik": ["ifrs-full_NoncontrollingInterests"],
}

# Borcun kaynağı ve yatırım bölümü (src/borc_kaynagi.py, 28.12.2026): yalnız sanayi biçiminde, eksik satır None kalır.
_I, _F, _O = "ClassifiedAsInvestingActivities", "ClassifiedAsFinancingActivities", "ClassifiedAsOperatingActivities"
NAKIT = {   # kalem: XBRL alan adı (ön ek kap-fr_ ya da ifrs-full_ fark etmez)
    "cfo": "CashFlowsFromUsedInOperatingActivities", "cfi": "CashFlowsFromUsedInInvestingActivities",
    "cff": "CashFlowsFromUsedInFinancingActivities", "sermaye_ihtiyaci": "IncreaseDecreaseInWorkingCapital",
    "alacak": "AdjustmentsForDecreaseIncreaseInTradeAccountReceivable", "sozlesme": "AdjustmentsForDecreaseIncreaseInContractAssets",
    "stok": "AdjustmentsForDecreaseIncreaseInInventories", "satici": "AdjustmentsForIncreaseDecreaseInTradeAccountPayable",
    "yatirim": "PurchaseOfPropertyPlantEquipmentAndIntangibleAssets" + _I,
    "yatirim_satis": "ProceedsFromSalesOfPropertyPlantEquipmentAndIntangibleAssets" + _I,
    "gayrimenkul": "CashOutflowsFromAcquitionOfInvestmentsProperty" + _I,
    "gayrimenkul_satis": "CashInflowsFromSaleOfInvestmentProperty" + _I,
    "faiz_f": "InterestPaid" + _F, "faiz_o": "InterestPaid" + _O,
    "faiz_gelir_f": "InterestReceived" + _F, "faiz_gelir_i": "InterestReceived" + _I, "faiz_gelir_o": "InterestReceived" + _O,
    "temettu": "DividendsPaid" + _F, "temettu_gelir": "DividendsReceived" + _I,
    "sermaye": "ProceedsFromIssuingSharesOtherEquityInstruments", "avans": "ProceedsFromCapitalAdvances",
    "geri_alim": "PaymentsToAcquireEntitysSharesOrOtherEqutiyInstruments",
    "geri_satis": "CashInflowsFromSaleOfAcquiredEntitysSharesOrOtherEqutiyInstruments",
}
EK_BAKIYE = {"alacak": "CurrentTradeReceivables", "sozlesme": "CurrentContractAssets", "stok": "Inventories",
             "satici": "CurrentTradePayables", "satici_grup": "CurrentTradePayablesToRelatedParties",
             "duran": "PropertyPlantAndEquipment", "kullanim": "RightOfUseAssets"}


def _adla(tablolar: list[dict], ad: str, i: int | None, carpan: float) -> float | None:
    if i is None:
        return None
    return _al(tablolar, [f"kap-fr_{ad}", f"ifrs-full_{ad}"], i, carpan)


def _ay_farki(a: date, b: date) -> int:
    return round((b - a).days / 30.4)


def _sutun_sec(sutunlar: list) -> dict[str, int]:
    """Akım tablosu sütunları -> {kum, kum0, ceyrek, ceyrek0} sıra numaraları (tarihlerden, konumdan değil)."""
    akim = [(i, a, b) for i, (a, b) in enumerate(sutunlar) if a is not None]
    if not akim:
        return {}
    son = max(b for _, _, b in akim)
    cari = sorted((x for x in akim if x[2] == son), key=lambda x: x[1])
    once = sorted((x for x in akim if 360 <= (son - x[2]).days <= 372), key=lambda x: x[1])
    yer = {"kum": cari[0][0]}
    if once:
        yer["kum0"] = once[0][0]
    if _ay_farki(cari[-1][1], son) == 3:
        yer["ceyrek"] = cari[-1][0]
        if once and _ay_farki(once[-1][1], once[-1][2]) == 3:
            yer["ceyrek0"] = once[-1][0]
    return yer


def _al(tablolar: list[dict], adaylar: list[str], i: int | None, carpan: float):
    if i is None:
        return None
    for alan in adaylar:
        for t in tablolar:
            v = t["satirlar"].get(alan)
            if v is not None and i < len(v) and v[i] is not None:
                return v[i] * carpan
    return None


def tam_mi(k: dict | None) -> bool:
    """Saklanan topla() çıktısında nakit akış satırları (28.12.2026'da eklendi) var mı? Yoksa rapor yeniden okunur."""
    s = (k or {}).get("son")
    return bool(s) and (s["bicim"] != GENEL or all("nakit_akis" in o for o in (s, k.get("yil")) if o))


def ozetle(r: dict) -> dict | None:
    """ayristir() çıktısı -> analistin kullandığı küçük sözlük (TL). Tablolar okunamadıysa None.

    {bicim, nitelik, bitis, baslangic, ay, kum, kum0, ceyrek, ceyrek0, bil, bil0, bil0_tarih}
    kum: yıl başından bu yana, kum0: geçen yılın aynı dönemi; ceyrek: yalnız son üç ay; bil0: önceki yıl sonu bakiyesi."""
    bicim = _BICIM.get(r.get("bicim") or "")
    if not bicim or not r.get("carpan") or r.get("para") not in ("TL", "TRY"):
        return None
    gelir = [t for rol, t in r["tablolar"].items() if rol.startswith("31")]
    nakit = [t for rol, t in r["tablolar"].items() if rol.startswith(("51", "52"))]
    bil = [t for rol, t in r["tablolar"].items() if rol.startswith("210") and not rol.startswith("2105")]
    yer = _sutun_sec(gelir[0]["sutunlar"]) if gelir else {}
    if not yer or not bil or len(bil[0]["sutunlar"]) < 1:
        return None
    yer_n = _sutun_sec(nakit[0]["sutunlar"]) if nakit else {}
    bas, son = gelir[0]["sutunlar"][yer["kum"]]
    o = {"bicim": bicim, "nitelik": r["nitelik"], "baslangic": bas.isoformat(), "bitis": son.isoformat(),
         "ay": _ay_farki(bas, son)}
    c = r["carpan"]
    for donem in ("kum", "kum0", "ceyrek", "ceyrek0"):
        d = {}
        for ad, adaylar in AKIM[bicim].items():
            v = _al(gelir, adaylar, yer.get(donem), c)
            if v is None and ad in ("cfo", "amortisman"):   # nakit akış tablosu yalnız birikimlidir
                v = _al(nakit, adaylar, yer_n.get(donem) if donem in ("kum", "kum0") else None, c)
            d[ad.lstrip("?")] = 0.0 if v is None and ad.startswith("?") else v
        o[donem] = d if yer.get(donem) is not None and d.get("net") is not None else None
    tarihler = [b for _, b in bil[0]["sutunlar"]]
    for ad, i in (("bil", 0), ("bil0", 1)):
        d = {}
        for k, adaylar in BAKIYE.items():
            v = _al(bil, adaylar, i if i < len(tarihler) else None, c)
            d[k.lstrip("?")] = 0.0 if v is None and k.startswith("?") else v
        o[ad] = d if d.get("ozkaynak") is not None else None
    o["bil0_tarih"] = tarihler[1].isoformat() if len(tarihler) > 1 else None
    if bicim == GENEL:
        o["nakit_akis"] = {d: {k: _adla(nakit, a, yer_n.get(d), c) for k, a in NAKIT.items()} if yer_n.get(d) is not None else None
                           for d in ("kum", "kum0")}
        o["ek"] = {ad: {k: _adla(bil, a, i if i < len(tarihler) else None, c) for k, a in EK_BAKIYE.items()}
                   for ad, i in (("bil", 0), ("bil0", 1))}
    return o


# ---------------------------------------------------------------- KAP'tan alma

def finansal_raporlar(bildirimler: list[dict]) -> list[dict]:
    """kap_sinyalleri.bildirimler() çıktısından yalnız 'Finansal Rapor' başlıklılar, en yeni önce: [{no, tarih}]."""
    out = []
    for b in bildirimler or []:
        m = re.search(r"/(\d{5,})/?$", str(b.get("url") or ""))
        if m and str(b.get("baslik") or "").strip().lower() == BASLIK:
            out.append({"no": m.group(1), "tarih": b["tarih"]})
    return sorted(out, key=lambda x: x["tarih"], reverse=True)


def indir(no: str) -> dict | None:
    """Tek raporun özeti. Ağ hatası yükselir; sayfa okunup tablo tanınmazsa None."""
    import httpx
    from src import kap_anlasma as ka

    def al():
        y = httpx.get(URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True)
        y.raise_for_status()
        return y.text
    return ozetle(ayristir(ka._yeniden(al, deneme=3, bekle=1.5)))   # KAP arada bağlantıyı kapatıyor


ES_GUN = 10      # konsolide ve konsolide olmayan rapor bu kadar gün arayla yayımlanabilir
EN_COK = 3       # bir dönem için açılacak en çok sayfa


def _donem_raporu(adaylar: list[dict], oku) -> tuple[dict, dict] | None:
    """Aynı döneme ait bildirimlerden konsolide olanı (yoksa en yenisini) seçer: (bildirim, özet)."""
    ilk = None
    for a in adaylar[:EN_COK]:
        o = oku(a["no"])
        if o is None or (ilk and o["bitis"] != ilk[1]["bitis"]):
            continue
        if o["nitelik"] == "Konsolide":
            return a, o
        ilk = ilk or (a, o)
    return ilk


def topla(bildirimler: list[dict], oku=indir) -> dict | None:
    """Son rapor, önceki yıl sonu raporu ve (yıl sonu raporu ise) dokuz aylık rapor.

    {son: özet, yil: özet|None, dokuz: özet|None, no, tarih}. Rapor yoksa None. `oku(no)` önbellekli olabilir."""
    fr = finansal_raporlar(bildirimler)
    if not fr:
        return None
    sec = _donem_raporu([x for x in fr if (fr[0]["tarih"] - x["tarih"]).days <= ES_GUN], oku)
    if sec is None:
        return {"no": fr[0]["no"], "tarih": fr[0]["tarih"], "son": None, "yil": None, "dokuz": None}
    b, son = sec
    out = {"no": b["no"], "tarih": b["tarih"], "son": son, "yil": None, "dokuz": None}

    def bul(bitis: date) -> dict | None:
        """bitis tarihli dönemin raporu: o tarihten 10-130 gün sonra yayımlanan, aynı nitelikte."""
        aday = [x for x in fr if 10 <= (x["tarih"].date() - bitis).days <= 130 and x["no"] != b["no"]][::-1]
        uyan = []
        for x in aday[:EN_COK + 1]:
            o = oku(x["no"])
            if o and o["bitis"] == bitis.isoformat():
                if o["nitelik"] == son["nitelik"]:
                    return o
                uyan.append(o)
        return None   # başka nitelikteki rapor karıştırılmaz

    try:
        if son["bil0_tarih"]:
            out["yil"] = bul(date.fromisoformat(son["bil0_tarih"]))
    except Exception as e:
        print(f"[uyari] KAP önceki yıl raporu: {type(e).__name__}: {e}")
    if son["ay"] == 12:
        bitis = date.fromisoformat(son["bitis"])
        try:
            out["dokuz"] = bul(date(bitis.year, 9, 30)) if bitis.month == 12 else None
        except Exception as e:
            print(f"[uyari] KAP dokuz aylık rapor: {type(e).__name__}: {e}")
    return out

