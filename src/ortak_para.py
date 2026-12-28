"""Ortağına ne verdi, ondan ne istedi: hisse sayfası bölümü (28.12.2026). Yalnız bilgi: puana, listelere, sepete girmez.

Verdiği: nakit temettü (İş Yatırım'ın tarihli kaydı) + pay geri alımı (KAP bildirimlerindeki işlem satırları; nakit akış tablosu
çoğu şirkette bu satırı yazmıyor). İstediği: bedelli sermaye artırımı (nominal × kullandırma fiyatı, satılamayıp iptal edilen
düşülür). Bedelsiz para hareketi değildir, sayılmaz; tahsisli satış (belirli alıcıya) ayrı satırdır.

Bekleyen bedelli bir tahmin değil, şirketin kararıdır: KAP formu (src/bedelli.py) ve İş Yatırım'ın tarihsiz kaydı birlikte.
Bedelli işareti ise geçmişte sınanmış bir olasılıktır (config/on_kayit.yaml > ortak_para).

    python -m src.ortak_para   -> data/ortak_para.json (ortak_para.yml, hafta içi akşam); ilk kayıt config/ortak_para_ilk.json.gz
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src import bedelli as bd, bilanco_analisti as ba

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "ortak_para.json"                # gizli depo; ortak_para.yml yeniler
ILK = KOK / "config" / "ortak_para_ilk.json.gz"         # 28.12.2026 taraması (herkese açık kayıtlar)
BAS = "2022-01-01"      # geri alım kaydı buradan başlar
YIL = 5
TR = timezone(timedelta(hours=3))
AYNI = 0.02             # KAP ve İş Yatırım bedelli tutarı bu kadar yakınsa aynı artırım
YENI = 45               # gün: kararı bu kadar yeni olan bedelliyi İş Yatırım henüz yazmamış olabilir
ACIK = 450              # gün: bu süredir bildirimi olmayan artırım bekleyen sayılmaz
YAKIN = 1.25            # verdiği ile istediği arasında bu kattan az fark: "birbirine yakın"
KUCULME = 0.05          # tahsisli satışlar ortağın payını en az bu kadar küçülttüyse hükme girer
GRUPLU = ("KRDMA", "KRDMB", "KRDMD")                    # tek şirketin üç pay grubu: temettü kaydı grup başına, toplanır
FIYAT_KAT = 2.5
SAYFA = 70              # KAP bir adrese ~100 sayfa verip kesiyor; kalan bildirim ertesi güne
GERI_CEKME = re.compile(r"geri çek|vazgeç|yürürlükten kald|iptal(?:i\b| edil| etme| kararı)|olumsuz|reddedil|işlemden kald|sonlandır", re.I)
IPTAL_KONU = "Hak Kullanım Süreç İptal"      # KAP'ın ayrı bildirimi; İş Yatırım kaydı aylarca silinmeyebiliyor (HUBVC, HUNER)

# d["geri_belirsiz"]: nakit akış tablosundaki geri alımı KAP işlem satırlarının 1,4 katından ve 50 mn TL'den çok aşan hisseler
# (birleşmede ayrılan ortağın payı, bağlı ortaklığın alımı...); 28.12.2026'da elle değil hesapla çıkarıldı, 2023-2026/9.
# Sınama (28.12.2026): 2021-2024 yıllık raporları, sonraki 12 ay
ISARETLI, ISARETSIZ = 0.18, 0.05


# ---------------------------------------------------------------- kayıt

def isy_sadelestir(kayitlar: list[dict]) -> list[dict]:
    """İş Yatırım satırları -> [{g: gün|None, t: temettü TL, b: bedelli nominal, f: pay başına fiyat, h: tahsisli oranı, x: tür}]; yalnız 2019 sonrası
    (bedelli işareti 36 ay geriye bakar) ve tarihsiz (bekleyen) olanlar."""
    out = []
    for r in kayitlar:
        ms, tur = r.get("SHHE_TARIH") or 0, r.get("SHT_KODU")
        g = datetime.fromtimestamp(ms / 1000, TR).date().isoformat() if ms > 0 else None
        if g and g < "2019-01-01" and tur != "99":
            continue
        b, nom = r.get("SHHE_BDLI_TUTAR") or 0.0, r.get("SHHE_BDLI_NOM_TUTAR") or 0.0
        o = {"g": g, "x": tur, "t": r.get("SHHE_NAKIT_TM_TUTAR") or 0.0, "b": b if tur in ("01", "03", "06", "08") or (tur == "79" and nom > 0) else 0.0,
             "f": abs(nom) / 1000, "h": (r.get("SHHE_RHK_ORAN") or 0.0) if tur == "07" else 0.0}
        if o["t"] or o["b"] or o["h"] or tur == "99":
            out.append({a: v for a, v in o.items() if v or a in ("g", "x")})
    return sorted(out, key=lambda o: o["g"] or "9999")


def surec_ekle(sureler: list[dict], no: str, gun: str, ozet: str, form: dict) -> None:
    """Aynı yönetim kurulu kararının bildirimlerini tek satırda toplar; sonraki bildirim yalnız dolu alanı günceller."""
    b = form["bedelli"]
    s = next((x for x in sureler if x["karar"] == form["karar"]), None)
    if s is None:
        s = {"karar": form["karar"], "ilk": gun, "tutar": [], "oran": None, "fiyat": None, "bas": None, "bitis": None, "geri": None}
        sureler.append(s)
    s["ilk"], yeni = min(s["ilk"], gun), gun >= s.get("son", "")
    if yeni:
        s.update(son=gun, no=no)
        for a, v in (("oran", b["oran"]), ("fiyat", b["fiyat"][0] if len(b["fiyat"]) == 1 else None), ("bas", form["baslangic"]), ("bitis", form["bitis"])):
            s[a] = v if v is not None else s[a]
    if b["tutar"] and all(abs(b["tutar"] / x - 1) > 1e-6 for x in s["tutar"]):
        s["tutar"].append(b["tutar"])
    if GERI_CEKME.search(ozet or ""):
        s["geri"] = gun


def bildirim_turu(konu: str, ozet: str) -> str | None:
    """s: sermaye artırımı formu, i: bedelliden vazgeçildi, g: pay geri alımı."""
    m = (ozet or "").replace("İ", "i").replace("I", "ı").lower()
    if (konu or "").strip() == bd.KONU:
        return "s"
    if (konu or "").startswith(IPTAL_KONU):
        return None if ("tahsisli" in m or "bedelsiz" in m or "iç kaynak" in m) and "bedelli" not in m else "i"
    if konu == "Özel Durum Açıklaması" and "bedelli" in m and GERI_CEKME.search(m):
        return "i"
    return "g" if (konu or "").replace("İ", "i").replace("I", "ı").lower().startswith("payların geri alınmasına ilişkin") else None


def iptal_ekle(sureler: list[dict], gun: str) -> None:
    """Vazgeçme bildirimi, kararı ondan önce alınmış artırımları kapatır (aynı gün alınan yeni karar açık kalır: ALKA)."""
    for s in sureler:
        if s["karar"] < gun:
            s["geri"] = min(s["geri"] or gun, gun)


def geri_alim_gunluk(metin: str) -> dict[str, list[float]]:
    """Bildirimdeki alım satırları -> {gün: [nominal, TL]}. Program sınırını aşan ya da okunamayan bildirimden bir şey alınmaz;
    sermaye oranıyla nominali öteki satırlara uymayan (yazım hatası) satırın günü de alınmaz."""
    from src import geri_alim as ga
    p = ga.coz(metin)
    if not p["islem"] or p["alim_nominal"] is None:
        return {}
    islem = metin.partition(" Ek Açıklamalar ")[0].partition("Geri Alım İşlemlerinin Detayları")[2]
    islem = re.split(r" (?:Program Süresince Elden Çıkarılan|Geri Alım İşleminin (?:Sona Ermesi|Tamamlanması)) ", islem)[0]
    satir = [(ga._gun(m[1]), ga._sayi(m[2]), ga._sayi(m[3]), ga._sayi(m[4])) for m in
             re.finditer(rf"({ga._GUN}) ({ga._SAYI}) ({ga._SAYI}) ({ga._SAYI})(?: ({ga._SAYI}))?(?=\s|$)", islem)]
    olcek = sorted(n / o for _, n, o, _ in satir if n > 0 and o >= 0.001)
    orta = olcek[len(olcek) // 2] if len(olcek) >= 3 else None
    bozuk = {g for g, n, o, _ in satir if orta and o >= 0.001 and not 1 / 3 < n / o / orta < 3}
    out: dict[str, list[float]] = {}
    for g, n, _, f in satir:
        if g not in bozuk:
            x = out.setdefault(g, [0.0, 0.0])
            x[0], x[1] = x[0] + n, x[1] + n * f
    return out


def geri_ekle(gunler: dict[str, list[float]], yeni: dict[str, list[float]]) -> None:
    """Her bildirim eski alımları yeniden listeler: günün toplamı en yeni bildirimden alınır (şirket yazım hatasını orada düzeltir)."""
    for g, (n, tl) in yeni.items():
        if g >= BAS and n > 0:
            gunler[g] = [round(n), round(tl)]


def fiyat_ayikla(gunler: dict[str, list[float]], piyasa: dict[str, float], bolunme: dict[str, float]) -> list[str]:
    """Pay başına bedeli o haftanın piyasa fiyatından FIYAT_KAT kattan çok ayrılan günü siler (12,50 yerine 12.500 yazılmış satır);
    silinen günler döner. piyasa: {gün: kapanış}; bolunme: {gün: kat}. Yahoo eski fiyatı bazı bölünmelerde düzeltmiyor, şirket de
    bölünmeden sonra eski alımını yeni paya göre yazabiliyor: sonraki bölünmelerin her birleşimi denenir. O tarihin fiyatı yoksa
    aynı şirketin yakın günlerdeki alımlarıyla (en az üç gün) kıyaslanır; o da yoksa gün silinir."""
    fiyat, sil = {g: tl / n for g, (n, tl) in gunler.items()}, []
    for g, f in fiyat.items():
        gun = date.fromisoformat(g)
        fark, p = min(((abs((gun - date.fromisoformat(p)).days), p) for p in piyasa), default=(999, ""))
        if fark <= 10:
            aday = [piyasa[p]]
            for t, kat in bolunme.items():
                aday += [x * kat for x in aday] if t > g and kat else []
        else:
            yakin = sorted(v for t, v in fiyat.items() if t != g and abs((gun - date.fromisoformat(t)).days) <= 90)
            aday = [yakin[len(yakin) // 2]] if len(yakin) >= 3 else []
        if not any(1 / FIYAT_KAT < f / x < FIYAT_KAT for x in aday if x):
            sil.append(g)
    for g in sil:
        del gunler[g]
    return sil


def piyasa_fiyati(kod: str, bas: str) -> tuple[dict[str, float], dict[str, float]]:
    """Yahoo kapanışı ve bölünmeleri: ({gün: fiyat}, {gün: kat})."""
    import yfinance as yf
    h = yf.Ticker(f"{kod}.IS").history(start=(date.fromisoformat(bas) - timedelta(days=12)).isoformat(), auto_adjust=False, actions=True)
    return ({t.date().isoformat(): float(v) for t, v in h["Close"].items() if v == v},
            {t.date().isoformat(): float(v) for t, v in h["Stock Splits"].items() if v})


def oku(yol: Path | None = None) -> dict:
    """{tarih, isy: {kod: [...]}, surec: {kod: [...]}, geri: {kod: {gün: [nominal, TL]}}, kuyruk: [...]}; yoksa depodaki ilk kayıt, o da yoksa boş."""
    for y in (yol,) if yol else (DOSYA, ILK):
        try:
            ham = y.read_bytes()
            d = json.loads(gzip.decompress(ham) if y.suffix == ".gz" else ham)
            if isinstance(d.get("isy"), dict):
                return d
        except (OSError, ValueError, EOFError, AttributeError):
            continue
    return {}


def guncelle(d: dict, bugun: date, kodlar: list[str], isy, liste, form, geri, piyasa) -> dict:
    """isy(kod) -> ham kayıtlar; liste(bas, bit) -> KAP bildirimleri [{no, kodlar, gun, tur: s|i|g, ozet}]; form/geri(no) -> metin;
    piyasa(kod, gün) -> piyasa_fiyati() çıktısı: yeni geri alım satırları onunla sınanmadan yazılmaz.
    Okunamayan hissede ve bildirimde eski kayıt kalır; bildirim ertesi koşuda yeniden denenir."""
    d = {"isy": {}, "surec": {}, "geri": {}, "kuyruk": []} | json.loads(json.dumps(d))
    kap = d.get("kap_tarih") or d.get("tarih")
    bas = date.fromisoformat(kap) - timedelta(days=2) if kap else bugun - timedelta(days=10)
    kuyruk = {x["no"]: x for x in d["kuyruk"]}
    gorulen = set(d.get("okunan") or [])
    son_geri: dict[str, dict] = {}
    for x in sorted(liste(bas, bugun), key=lambda x: int(x["no"])):
        if x["no"] in gorulen:
            continue
        if x["tur"] == "i":
            for k in x["kodlar"]:
                iptal_ekle(d["surec"].get(k, []), x["gun"])
            gorulen.add(x["no"])
        elif x["tur"] == "g":        # programın son bildirimi öncekileri de içerir
            son_geri[",".join(x["kodlar"])] = x
            gorulen.add(x["no"])
        else:
            kuyruk[x["no"]] = x
    kuyruk = {no: x for no, x in kuyruk.items() if ",".join(x["kodlar"]) not in son_geri or x["tur"] != "g"} | {x["no"]: x for x in son_geri.values()}
    d["kuyruk"], kesik = [], 0
    for i, x in enumerate(sorted(kuyruk.values(), key=lambda x: (x["tur"] != "s", int(x["no"])))):
        try:
            if i >= SAYFA or kesik >= 5:
                raise RuntimeError("sıra sonraki koşuda")
            if x["tur"] == "s":
                o = bd.form_oku(form(x["no"]))
                if o is None:
                    raise ValueError("form yok")
                for k in x["kodlar"] if o["bedelli"] and o["karar"] else ():
                    surec_ekle(d["surec"].setdefault(k, []), x["no"], x["gun"], x["ozet"], o)
            else:
                g = geri_alim_gunluk(geri(x["no"]))
                for k in [k for k in x["kodlar"] if k in kodlar] if g else ():
                    eski, yeni = d["geri"].get(k, {}), {}
                    geri_ekle(yeni, g)
                    yeni = {t: v for t, v in yeni.items() if v != eski.get(t)}
                    if yeni:
                        fiyat_ayikla(yeni, *piyasa(k, min(yeni)))
                        d["geri"][k] = eski | yeni
            gorulen.add(x["no"])
            kesik = 0
        except Exception as e:
            kesik += 1
            if (bugun - date.fromisoformat(x["gun"])).days <= 60:
                d["kuyruk"].append(x)      # numarası "okunan"da olsa da kuyruktan okunur
            if i < SAYFA and kesik < 5:
                print(f"[uyari] KAP {x['no']}: {type(e).__name__}: {e}", file=sys.stderr)
    hata = tamam = 0
    for k in kodlar:
        try:
            d["isy"][k] = isy_sadelestir(isy(k)) or d["isy"].get(k, [])
            hata, tamam = 0, tamam + 1
        except Exception as e:
            hata += 1
            print(f"[uyari] temettü kaydı {k}: {type(e).__name__}", file=sys.stderr)
            if hata >= 8:
                break
    d["okunan"] = sorted(gorulen, key=int)[-1500:]
    # tarih: bütün kaydın yaşı. İş Yatırım okunamadıysa ilerlemez, veri sağlığı eskidiğini söyler; KAP kaldığı yerden sürer
    return d | {"kap_tarih": bugun.isoformat(), "tarih": bugun.isoformat() if tamam >= 0.9 * len(kodlar) else d.get("tarih")}


def _isy(bekle: float = 20.0):
    """İş Yatırım'ın temettü/sermaye kaydını okuyan fonksiyon. Şirket sayfası (~25 sn) yalnız oturum için açılır; oturum
    kurulamadıysa ya da koptuysa yeniden açılır."""
    from borsapy._providers.isyatirim import IsYatirimProvider
    durum: dict = {"p": None, "deneme": 0}

    def oturum() -> None:
        while durum["deneme"] < 6:
            durum["deneme"] += 1
            p = IsYatirimProvider()
            try:
                p._client.get("https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/sirket-karti.aspx?hisse=THYAO", timeout=60)
                p._get_session_for_stock = lambda _: None
                if p._parse_sermaye_response(p._fetch_sermaye_data("THYAO")):
                    durum["p"] = p
                    return
            except Exception as e:
                print(f"[uyari] İş Yatırım oturumu {durum['deneme']}: {type(e).__name__}: {str(e)[:150]}", file=sys.stderr)
            time.sleep(bekle)
        raise RuntimeError("İş Yatırım oturumu kurulamadı")

    def al(kod: str) -> list[dict]:
        time.sleep(0.3)
        for i in range(3):
            if durum["p"] is None:
                oturum()
            try:
                return durum["p"]._parse_sermaye_response(durum["p"]._fetch_sermaye_data(kod))
            except Exception:
                if i == 1:
                    durum["p"] = None
                if i == 2:
                    raise
                time.sleep(2 * (i + 1))
        return []
    return al


def _kap_liste(bas: date, bit: date) -> list[dict]:
    from src import kap_akisi
    out = []
    while bas <= bit:
        son = min(bas + timedelta(days=6), bit)
        for x in kap_akisi._sor(bas, son, "ODA", 5):
            t, kodlar = bildirim_turu(str(x.get("subject") or ""), str(x.get("summary") or "")), [
                k.strip() for k in str(x.get("stockCodes") or "").split(",") if k.strip()]
            if t and kodlar:
                out.append({"no": str(x["disclosureIndex"]), "kodlar": kodlar, "gun": bd.gun(str(x["publishDate"])[:10]), "tur": t,
                            "ozet": str(x.get("summary") or "").strip()[:200]})
        bas = son + timedelta(days=1)
        time.sleep(1)
    return out


def _kap_form(no: str) -> str:
    from src import kap_anlasma as ka
    import httpx

    def al() -> str:
        r = httpx.get(ka.KAP_URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True)
        r.raise_for_status()
        m = bd.form_metni(r.text)
        if not m:
            raise RuntimeError("form metni yok")
        return m
    time.sleep(0.5)
    return ka._yeniden(al, deneme=3, bekle=2)


def main() -> int:
    from src import geri_alim, kap_denetimi

    eski = oku()
    kodlar = sorted(set(kap_denetimi.depo_oku().get("rapor") or {}) | set(eski.get("isy") or {}))
    d = guncelle(eski, datetime.now(TR).date(), kodlar, _isy(), _kap_liste, _kap_form, geri_alim._indir, piyasa_fiyati)
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    bugun = date.fromisoformat(d["kap_tarih"])
    print(f"[ortak para] hisse {len(d['isy'])}, süren bedelli {sum(bool(bekleyen(d['isy'].get(k, []), s, bugun)) for k, s in d['surec'].items())}, "
          f"geri alım yapan {len(d['geri'])}, kuyrukta {len(d['kuyruk'])}, kayıt günü {d['tarih']}")
    return 0 if d["tarih"] == d["kap_tarih"] else 1


# ---------------------------------------------------------------- hesap

def endeks(gun: str, tufe: dict[str, float]) -> float | None:
    """Çeyrek sonu TÜFE endekslerinden günün endeksi (iki çeyrek arası sabit hızla). Son çeyrekten sonrası son çeyrek sayılır."""
    y, a, g = int(gun[:4]), int(gun[5:7]), int(gun[8:10])
    x = y * 4 + ((a - 1) + g / 30.5) / 3
    i = math.floor(x)

    def q(n: int) -> float | None:
        return tufe.get(f"{n // 4}Q{n % 4 + 1}")
    a0, a1 = q(i - 1), q(i)
    if a0 and a1:
        return a0 * (a1 / a0) ** (x - i)
    son = max(tufe) if tufe else None
    return tufe[son] if son and f"{i // 4}Q{i % 4 + 1}" > son else None


def _ayni(a: float, l: list[float]) -> bool:
    return any(abs(a / x - 1) <= AYNI for x in l if x)


def bekleyen(isy: list[dict], sureler: list[dict], bugun: date) -> dict | None:
    """Kararı alınmış, ortağın parasını henüz ödemediği (ya da ödeme süresi süren) bedelli: {karar, oran, fiyat, no, bas, bitis}."""
    if not sureler:
        return None
    s = max(sureler, key=lambda s: (s["karar"], s["son"]))
    b = bugun.isoformat()
    if s["geri"] or (bugun - date.fromisoformat(s["son"])).days > ACIK:
        return None
    tarihli = [r for r in isy if r["g"] and r["g"] >= s["karar"] and (r.get("b") or 0) > 0 and _ayni(r["b"], s["tutar"])]
    bas = s["bas"] or (tarihli[0]["g"] if tarihli else None)
    if bas and bas <= b:
        if not s["bitis"] or s["bitis"] < b:
            return None
    elif not bas and not any(not r["g"] and _ayni(r.get("b") or 0.0, s["tutar"]) for r in isy) and (bugun - date.fromisoformat(s["son"])).days > YENI:
        return None      # iki kaynaktan biri doğrulamıyor: bitmiş ya da vazgeçilmiş olabilir
    if s["oran"] is None or s["fiyat"] is None:
        return None
    return {a: s[a] for a in ("karar", "oran", "fiyat", "no", "bitis")} | {"bas": bas}


def _fiyat(r: dict, sureler: list[dict]) -> float:
    """Kullandırma fiyatı KAP formundan; form yoksa İş Yatırım'dan. İş Yatırım bazı primli artırımlarda 1 TL yazıyor (FENER 6 TL, GEDIK 2 TL)."""
    for s in sureler:
        if s["fiyat"] and s["karar"] <= r["g"] <= (date.fromisoformat(s["karar"]) + timedelta(days=700)).isoformat() and (_ayni(r["b"], s["tutar"]) or r["b"] < 0):
            return s["fiyat"]
    return r.get("f") or 1.0


def isaretler(k: dict | None, c: float | None, isy: list[dict], bugun: date) -> list[str] | None:
    """Bedelli işaretleri (ön kayıtlı tanım, son 12 ay ve son bilanço): vade | nakit | ozkaynak | gecmis. Ölçülemeyen ikiden çoksa None."""
    from src import borc_kaynagi as bk, borc_ozeti as bo
    son = (k or {}).get("son")
    if not son or son.get("bicim") != "genel" or not son.get("bil"):
        return None
    b = son["bil"]

    def akim(kalemler: tuple[str, ...], is_mi: bool = False):
        def oku_(o, donem):
            a = ((o or {}).get("nakit_akis") or {}).get(donem)
            if not a or a.get("cfo") is None or (is_mi and a.get("sermaye_ihtiyaci") is None):
                return None
            return a["cfo"] - a["sermaye_ihtiyaci"] - bk._t(a, "faiz_o", "faiz_gelir_o") if is_mi else a["cfo"] + bk._t(a, *kalemler)
        return bk._on_iki_ay(k, c, oku_)
    kasa, kisa = None if b.get("nakit") is None else b["nakit"] + b["fin_yatirim"], b["borc_kv"] + b["borc_uv_kv"]
    is12, serbest = akim((), True), akim(("yatirim", "yatirim_satis", "gayrimenkul", "gayrimenkul_satis", "faiz_f", "faiz_gelir_f", "faiz_gelir_i"))
    oz = b.get("ozkaynak_toplam") if b.get("ozkaynak_toplam") is not None else b.get("ozkaynak")
    esik = (bugun - timedelta(days=1096)).isoformat()
    o = {"vade": None if kasa is None else False if kisa <= 0 or kasa >= kisa else None if is12 is None else (kasa + is12) / kisa < bo.VADE_KOTU,
         "nakit": None if kasa is None or serbest is None else serbest < 0 and kasa < -serbest,
         "ozkaynak": None if oz is None or not b.get("varlik") else oz / b["varlik"] < 0.20,
         "gecmis": any(r["g"] and esik < r["g"] <= bugun.isoformat() and (r.get("b") or 0) > 0 for r in isy)}
    return None if sum(v is None for v in o.values()) > 2 else [a for a, v in o.items() if v]


ISARET_ADI = {"vade": "bir yılda ödeyeceği borcu kasası ve kazancı karşılamıyor", "nakit": "kasası bir yıllık nakit açığından az",
              "ozkaynak": "özkaynağı varlıklarının beşte birinden az", "gecmis": "son 3 yılda zaten bedelli yaptı"}


def hesapla(kod: str, d: dict, k: dict | None = None, c: float | None = None, tufe: dict[str, float] | None = None, bugun: date | None = None) -> dict:
    """{durum: tamam|yok, verdi, istedi, temettu: {tl, kez}, geri: {tl, belirsiz}, bedelli: {tl, kez, son}, tahsisli: {kez, pay}, halka, bekleyen,
    isaret: [ad]|None, reel: bool}. Tutarlar son çeyreğin parasıyla; endeks yoksa kendi gününün parasıyla (reel False)."""
    bugun = bugun or date.today()
    gruplar = GRUPLU if kod in GRUPLU else (kod,)
    if not d or not all(g in d.get("isy", {}) for g in gruplar):
        return {"durum": "yok"}
    b, basla = bugun.isoformat(), max(BAS, (bugun - timedelta(days=365 * YIL + 1)).isoformat())
    hepsi = [r for g in gruplar for r in d["isy"][g]]
    halka = max((r["g"] for r in hepsi if r["x"] == "99" and r["g"]), default=None)
    if halka and halka > basla:
        basla = halka
    else:
        halka = None
    sureler = [x for g in gruplar for x in d["surec"].get(g, [])]
    tufe = tufe or {}
    son = tufe[max(tufe)] if tufe else None

    def bugunku(g: str, v: float) -> float:
        e = endeks(g, tufe) if son else None
        return v * son / e if e else v
    pencere = [r for r in hepsi if r["g"] and basla <= r["g"] <= b]
    tem = [r for r in pencere if r.get("t")]
    bed = [r for r in pencere if r.get("b")]
    geri = {g: v[1] for ad in gruplar for g, v in (d["geri"].get(ad) or {}).items() if basla <= g <= b}
    tah = [r["h"] for r in pencere if r.get("h")]
    out = {"durum": "tamam", "temettu": {"tl": sum(bugunku(r["g"], r["t"]) for r in tem), "kez": len({r["g"] for r in tem})},
           "geri": {"tl": sum(bugunku(g, v) for g, v in geri.items()), "belirsiz": kod in (d.get("geri_belirsiz") or ())},
           "bedelli": {"tl": sum(bugunku(r["g"], r["b"] * _fiyat(r, sureler)) for r in bed), "kez": len({r["g"] for r in bed if r["b"] > 0}),
                       "son": max((r["g"] for r in bed if r["b"] > 0), default=None)},
           "tahsisli": {"kez": len(tah), "pay": 1 - 1 / math.prod(1 + h / 100 for h in tah)},
           "halka": halka, "reel": son is not None, "basla": basla}
    out["verdi"], out["istedi"] = out["temettu"]["tl"] + out["geri"]["tl"], out["bedelli"]["tl"]
    out["bekleyen"] = bekleyen(d["isy"][gruplar[0]], sureler, bugun)
    out["isaret"] = None if out["bekleyen"] else isaretler(k, c, hepsi, bugun)
    return out


# ---------------------------------------------------------------- yazı

def _tarih(g: str) -> str:
    return f"{g[8:10]}.{g[5:7]}.{g[:4]}"


def _yuzde(v: float) -> str:
    return f"%{v:.0f}" if abs(v - round(v)) < 0.05 or v >= 100 else f"%{v:.1f}".replace(".", ",")


def _para(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") if v >= 10 else f"{v:.1f}".replace(".", ",")


def bekleyen_metni(b: dict) -> str:
    """'her 100 pay için 300 TL'"""
    return f"her 100 pay için {_para(b['oran'] * b['fiyat'])} TL"


def bekleyen_gerekcesi(b: dict | None) -> str | None:
    """Neden alınmaz maddesi: tahmin değil, şirketin KAP'taki kararı."""
    return None if not b else (f"bedelli {'için para topluyor' if b['bitis'] and b['bas'] else 'sermaye artırımına hazırlanıyor'}: {bekleyen_metni(b)}")


def yazi(s: dict, piyasa_tl: float | None = None) -> dict:
    """{yargi, renk, ek, tablo: [[ad, tutar, pay]], isaret: (kalın, cümle)|None, notlar}. Kısa: ayrıntı açıklamada."""
    b, notlar = s["bekleyen"], []
    if b:
        yargi, renk = ("Ortağından şu an para topluyor." if b["bas"] and b["bitis"] else "Ortağından para istemeye hazırlanıyor."), "dusus"
        ek = f"Sermayesini %{_para(b['oran'])} bedelli artırma kararı aldı ({_tarih(b['karar'])}). "
        ek += (f"Son ödeme günü {_tarih(b['bitis'])}. " if b["bas"] and b["bitis"] else f"Ödeme {_tarih(b['bas'])} günü başlıyor. " if b["bas"] else "Ödeme tarihi henüz belli değil. ")
        ek += f"Hissen olursa {bekleyen_metni(b)} koyman ya da hakkını satman gerekir."
    else:
        v, i = s["verdi"], s["istedi"]
        ek = ""
        yargi, renk = (("Ortağına para vermedi, ortağından da istemedi.", "") if not v and not i else
                       ("Ortağına para verdi, hiç istemedi.", "artis") if not i else
                       ("Ortağına para vermedi, ortağından para istedi.", "uyarirenk") if not v else
                       ("Ortağına verdiği, istediğinden fazla.", "artis") if v > i * YAKIN else
                       ("Ortağından istediği, verdiğinden fazla.", "uyarirenk") if i > v * YAKIN else
                       ("Ortağına verdiği ile istediği birbirine yakın.", ""))
        if s["geri"]["belirsiz"] and v <= i * YAKIN:
            yargi, renk = "Verdiği tam okunamadı, istediğiyle kıyaslanmadı.", ""
        elif s["tahsisli"]["pay"] >= KUCULME and not i:      # para senden istenmedi ama yeni ortak geldi: yeşil hüküm yanıltır
            yargi, renk = ("Ortağına para verdi" if v else "Ortağından para istemedi") + " ama yeni pay çıkarıp payını küçülttü.", "uyarirenk"

    def satir(ad: str, tl: float, kez: int | None, renk: str) -> list:
        tutar = "yok" if tl <= 0 else (f"{kez} kez, " if kez else "") + ba.tl_kisa(tl)
        pay = "" if tl <= 0 or not piyasa_tl else "%1'den az" if tl / piyasa_tl < 0.01 else ba.yuzde(tl / piyasa_tl)
        return [ad, tutar, pay, renk if tl > 0 else "sonuk"]
    tablo = [satir("Temettü verdi", s["temettu"]["tl"], s["temettu"]["kez"], "artis"),
             satir("Payını geri aldı", s["geri"]["tl"], None, "artis"),      # belirsizse aşağıda düzeltilir
             satir("Bedelli istedi", s["istedi"], s["bedelli"]["kez"], "uyarirenk")]
    if s["geri"]["belirsiz"]:
        tablo[1][1:] = [f"en az {tablo[1][1]}", tablo[1][2], "artis"] if s["geri"]["tl"] > 0 else ["okunamadı", "", "sonuk"]
        notlar.append("Geri alım: nakit akış tablosu, KAP bildirimlerindeki işlemlerden daha büyük bir tutar gösteriyor.")
    t = s["tahsisli"]
    if t["pay"] >= 0.01:
        tablo.append(["Tahsisli pay sattı", f"{t['kez']} kez", f"payın {ba.yuzde(t['pay'])} küçüldü", "uyarirenk" if t["pay"] >= KUCULME else ""])
    if not s["verdi"] and not s["istedi"] and len(tablo) == 3 and not s["geri"]["belirsiz"]:
        tablo = []      # üç "yok" satırı yerine tek cümle
        ek += " 5 yılda temettü, geri alım ve bedelli yok." if b else ""
    isaret = None
    l = s["isaret"]
    if l is not None and len(l) >= 2:
        adlar = [ISARET_ADI[a] for a in l]
        isaret = ("Bedelli ihtimali ortalamadan yüksek:", f"{', '.join(adlar[:-1])} ve {adlar[-1]}. Geçmişte böyle 100 şirketin {ISARETLI * 100:.0f}'i "
                  f"bir yıl içinde bedelli kararı aldı, ötekilerin {ISARETSIZ * 100:.0f}'i.")
    elif l is not None:
        notlar.append("Yeni bir bedelli için belirgin işaret yok.")
    if s["halka"]:
        notlar.append(f"{_tarih(s['halka'])} günü halka açıldı, kayıt o günden beri; halka arzda toplanan para sayılmadı.")
    if tablo:
        notlar.append("Tutarlar enflasyonla bugüne taşındı." if s["reel"] else "Tutarlar ödendiği günün parasıyla.")
    return {"yargi": yargi, "renk": renk, "ek": ek, "tablo": tablo, "isaret": isaret, "notlar": notlar}


ACIKLAMA = (
    "**Verdiği:** nakit temettü (brüt) ve şirketin borsadan geri aldığı kendi payları. **İstediği:** bedelli sermaye artırımında ortağın "
    "ödediği para. Bedelsizde para el değiştirmez, sayılmaz. Tahsisli satışta parayı belirli bir alıcı koyar; senden istenmez ama payın küçülür.",
    "**Kaynak:** temettü ve sermaye artırımı İş Yatırım'ın tarihli kaydından, geri alım ve bedelli kararı KAP bildirimlerinden. "
    "Fiyatı piyasa fiyatıyla uyuşmayan geri alım satırı sayılmaz.",
    "**Süren bedelli** tahmin değil, şirketin KAP'ta açıkladığı karardır. SPK onaylamayabilir ya da şirket vazgeçebilir.",
    f"**Bedelli işareti** dört ölçüdür: {'; '.join(ISARET_ADI.values())}. En az ikisi varsa yazılır. 2021-2024 yıl sonu raporlarında sınandı: "
    "işaret taşıyan 281 raporun 51'inden, taşımayan 1.525 raporun 69'undan sonra bir yıl içinde bedelli kararı geldi. Yani işaret "
    "varken bile çoğu şirket bedelli yapmadı; bedellilerin yarıdan fazlası da işaret yokken geldi. Hissenin yükselip düşeceğini söylemez.",
)


if __name__ == "__main__":
    raise SystemExit(main())
