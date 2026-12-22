"""Telefon bildirimleri (Telegram): seçilen hisselerde sert fiyat hareketi ve yeni KAP bildirimi (22.12.2026).

Kişisel hiçbir şey açık repoda durmaz: hisse listesi ve eşik gizli repoda portfoy/bildirim.yaml (uygulama yazar),
gönderilenlerin kaydı portfoy/bildirim_durum.json, sohbet kimliği portfoy/bildirim_sohbet.json (bu iş yazar). Bot
anahtarı yalnız GitHub Secrets'ta (TELEGRAM_BOT_TOKEN). Repo açık olduğu için iş kayıtları da açıktır: ekrana hisse
kodu, sohbet kimliği ya da hata metni basılmaz, yalnız sayılar ve hata türü.

    python -m src.bildirim            seçilen hisseler: seans içinde 15 dk arayla (en çok 45 dk sürer); akşam tek özet
    python -m src.bildirim --bagla    uygulamadaki eşleşme kodunu Telegram'da arar, sohbeti bağlar, deneme mesajı atar
    python -m src.bildirim --tani     yalnız herkese açık veriyle kaynak denemesi (mesaj göndermez, gizli dosya okumaz)

Mesajlar al ya da sat sinyali değildir; puan, liste ve sepet değişmez.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
DURUM_YOL = "portfoy/bildirim_durum.json"
SOHBET_YOL = "portfoy/bildirim_sohbet.json"
SEANS = ((9, 55), (18, 30))        # sürekli işlem 10:00-18:00, kapanış seansı ve ~15 dk veri gecikmesi payı
AKSAM = SEANS[1]                   # akşam özeti bu saatten sonraki ilk koşuda
SESSIZ = ((23, 0), (8, 0))         # bu aralıkta mesaj gitmez; KAP bildirimleri sabaha kalır
ARALIK_DK = 15
SURE_DK = 45                       # bir koşu en çok bu kadar bekleyerek yineler; zamanlayıcı saat başı yenisini başlatır
KAP_SAKLA = 200                    # hisse başına hatırlanan bildirim adresi
KAP_GOSTER = 5
KAP_GUN = 7                        # bundan eski bildirim hiç gönderilmez
NOT = "Yalnız bilgi, al ya da sat sinyali değildir."
AZAMI_METIN = 3900                 # Telegram sınırı 4096


def _yaz(metin: str) -> None:
    """Açık iş kaydına yazılan tek yol. Diğer modüllerin çıktısı (uyarıda hisse kodu geçebilir) main'de susturulur."""
    print(metin, file=sys.__stdout__, flush=True)


# ------------------------------------------------------------------ saat
def _dk(s: tuple[int, int]) -> int:
    return s[0] * 60 + s[1]


def seans_mi(simdi: datetime) -> bool:
    return simdi.weekday() < 5 and _dk(SEANS[0]) <= simdi.hour * 60 + simdi.minute < _dk(SEANS[1])


def sessiz_mi(simdi: datetime) -> bool:
    d = simdi.hour * 60 + simdi.minute
    return d >= _dk(SESSIZ[0]) or d < _dk(SESSIZ[1])


def aksam_mi(simdi: datetime) -> bool:
    return simdi.weekday() < 5 and simdi.hour * 60 + simdi.minute >= _dk(AKSAM) and not sessiz_mi(simdi)


# ------------------------------------------------------------------ metin
def _yuzde(v: float) -> str:
    return f"%{v * 100:+.1f}".replace(".", ",")


def _tl(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fiyat_mesaji(kod: str, r: dict, esik: float, simdi: datetime) -> str:
    yon = "yükseldi" if r["degisim"] > 0 else "düştü"
    return (f"{'📈' if r['degisim'] > 0 else '📉'} {kod} bugün {_yuzde(r['degisim'])} {yon}\n"
            f"Fiyat {_tl(r['fiyat'])} TL ({simdi:%H:%M}, veri 15 dk gecikmeli olabilir). Sınırın %{esik:g}.\n{NOT}")


def kap_mesaji(kod: str, yeni: list[dict]) -> str:
    satir = [f"• {b['tarih']} {b['saat']} {b['baslik']}\n  {b['url']}" for b in yeni[:KAP_GOSTER]]
    if len(yeni) > KAP_GOSTER:
        satir.append(f"• ve {len(yeni) - KAP_GOSTER} bildirim daha")
    return f"📄 {kod}: {len(yeni)} yeni KAP bildirimi\n" + "\n".join(satir) + f"\n{NOT}"


def ozet_mesaji(gun: date, satirlar: list[str], izlenen: int, esik: float) -> str:
    bas = f"🌙 {gun:%d.%m.%Y} akşam özeti: diğer listelerimizdeki {izlenen} hisse"
    if not satirlar:
        return f"{bas}\n%{esik:g} üstü hareket ya da bugün yeni KAP bildirimi yok.\n{NOT}"
    metin, atilan = bas, 0
    for s in satirlar:
        if len(metin) + len(s) > AZAMI_METIN - len(NOT) - 40:
            atilan += 1
            continue
        metin += "\n" + s
    return metin + (f"\nve {atilan} hisse daha" if atilan else "") + f"\n{NOT}"


# ------------------------------------------------------------------ hesap (ağ yok; testler bunları sınar)
def fiyat_olaylari(secilen: list[str], fiyat: dict[str, dict], esik: float, durum: dict, bugun: date) -> list[str]:
    """Eşiği bugün ilk kez aşan hisseler. Hisse başına günde her yön için bir mesaj; gönderilince fiyat_isle çağrılır."""
    onceki = (durum.get("fiyat") or {}).get(bugun.isoformat()) or {}
    out = []
    for k in secilen:
        r = fiyat.get(k)
        if not r or r.get("gun") != bugun or abs(r["degisim"]) * 100 < esik:
            continue
        if ("+" if r["degisim"] > 0 else "-") not in onceki.get(k, ""):
            out.append(k)
    return out


def fiyat_isle(durum: dict, kod: str, degisim: float, bugun: date) -> None:
    gunler = durum.setdefault("fiyat", {})
    for g in [g for g in gunler if g != bugun.isoformat()]:
        del gunler[g]
    g = gunler.setdefault(bugun.isoformat(), {})
    g[kod] = g.get(kod, "") + ("+" if degisim > 0 else "-")


def yeni_kap(kod: str, bildirimler: list[dict], durum: dict) -> list[dict] | None:
    """Daha önce görülmemiş bildirimler (eskiden yeniye). Hisse ilk kez izleniyorsa None: eskiler gönderilmez, görüldü sayılır."""
    gorulen = (durum.get("kap") or {}).get(kod)
    if gorulen is None:
        return None
    return [b for b in reversed(bildirimler) if b.get("url") and b["url"] not in gorulen]


def kap_isle(durum: dict, kod: str, bildirimler: list[dict]) -> None:
    kap = durum.setdefault("kap", {})
    yeni = [b["url"] for b in bildirimler if b.get("url")]
    kap[kod] = list(dict.fromkeys(yeni + (kap.get(kod) or [])))[:KAP_SAKLA]


def ozet_satirlari(listeler: dict[str, list[str]], secilen: list[str], fiyat: dict[str, dict], kap: dict[str, list[dict] | None],
                   esik: float, bugun: date) -> tuple[list[str], int]:
    """Kendi seçtikleri dışındaki listelerden, eşiği aşan ya da bugün KAP bildirimi olan hisseler. (satırlar, izlenen)."""
    nerede: dict[str, list[str]] = {}
    for ad, kodlar in listeler.items():
        for k in kodlar:
            if k not in secilen and ad not in nerede.setdefault(k, []):
                nerede[k].append(ad)
    satir = []
    for k, adlar in nerede.items():
        r = fiyat.get(k)
        deg = r["degisim"] if r and r.get("gun") == bugun else None
        bugunku = [b for b in kap.get(k) or [] if b["tarih"] == f"{bugun:%d.%m.%Y}"]
        if not bugunku and (deg is None or abs(deg) * 100 < esik):
            continue
        parca = [_yuzde(deg)] if deg is not None else []
        if bugunku:
            tur = list(dict.fromkeys(b["baslik"] for b in bugunku))
            parca.append(f"{len(bugunku)} KAP: {tur[0][:70]}" + (" ve diğerleri" if len(tur) > 1 else ""))
        satir.append((-abs(deg or 0), f"• {k} ({', '.join(adlar)}): " + " · ".join(parca)))
    return [s for _, s in sorted(satir)], len(nerede)


def kod_bul(guncellemeler: list[dict], kod: str) -> int | None:
    """Telegram güncellemelerinde eşleşme kodunu yazan özel sohbetin kimliği (en yenisi)."""
    for g in reversed(guncellemeler):
        m = g.get("message") or {}
        s = m.get("chat") or {}
        if s.get("type") == "private" and kod and re.search(rf"\b{re.escape(kod)}\b", str(m.get("text") or "").upper()):
            return s.get("id")
    return None


# ------------------------------------------------------------------ dış dünya
class Telegram:
    def __init__(self, anahtar: str):
        self._taban = f"https://api.telegram.org/bot{anahtar}/"

    def _cagir(self, yontem: str, veri: dict) -> dict | list:
        import httpx

        for deneme in range(3):
            try:
                y = httpx.post(self._taban + yontem, json=veri, timeout=20)
            except httpx.HTTPError as e:     # hata metni adresi (anahtarı) taşır: yalnız türü geçir
                hata = RuntimeError(f"Telegram bağlantı hatası ({type(e).__name__})")
                time.sleep(2)
                continue
            if y.status_code == 429 and deneme < 2:
                time.sleep(min(int((y.json().get("parameters") or {}).get("retry_after") or 5), 30))
                hata = RuntimeError("Telegram 429")
                continue
            if y.status_code != 200:
                raise RuntimeError(f"Telegram {y.status_code}")
            return y.json()["result"]
        raise hata

    def gonder(self, sohbet: int, metin: str, sessiz: bool = False) -> None:
        self._cagir("sendMessage", {"chat_id": sohbet, "text": metin[:4096], "disable_notification": sessiz,
                                    "link_preview_options": {"is_disabled": True}})

    def guncellemeler(self) -> list[dict]:
        return self._cagir("getUpdates", {"timeout": 0, "allowed_updates": ["message"]})


class Dosyalar:
    """Gizli repodaki üç dosya (portfoy_kayit.GitHubDeposu ile; her turda yeniden okunur)."""

    def __init__(self, token: str):
        from src import portfoy_kayit as pk
        from src import sirket_raporu as sr

        repo, dal = pk.kisisel_repo(sr.ayarlari_oku()["github"])
        if not sr.ayarlari_oku()["github"].get("kisisel_repo"):
            raise RuntimeError("gizli repo ayarlı değil")   # açık repoya kişisel dosya yazılmasın
        self._depo = lambda yol: pk.GitHubDeposu(token, repo, dal, yol=yol)
        self._pk = pk

    def ayar(self) -> dict:
        return self._pk.bildirim_ayristir(self._depo(self._pk.BILDIRIM_YOL).ham_oku()[0])

    def json_oku(self, yol: str) -> tuple[dict, str | None]:
        metin, sha = self._depo(yol).ham_oku()
        return (json.loads(metin) if metin else {}), sha

    def json_yaz(self, yol: str, veri: dict, sha: str | None) -> str:
        metin, depo = json.dumps(veri, ensure_ascii=False, indent=0), self._depo(yol)
        try:
            return depo.ham_yaz(metin, sha, "Bildirim durumu")
        except Exception:      # dal o anda başka işçe değişti: sha tazelenip bir kez daha (yazılmazsa mesaj yinelenir)
            time.sleep(3)
            return depo.ham_yaz(metin, depo.ham_oku()[1], "Bildirim durumu")


def fiyatlar() -> dict[str, dict]:
    from src import gun_hareketleri as gh

    return gh.cek().to_dict("index")


def kap_listesi(kod: str) -> list[dict] | None:
    """Hissenin son KAP_GUN gündeki KAP bildirimleri, yeniden eskiye; alınamazsa None."""
    from src import kap_akisi

    sinir = datetime.now(TR).replace(tzinfo=None) - timedelta(days=KAP_GUN)
    ham = kap_akisi._hisse(kod)
    if not ham:     # hata da boş liste döner; şirketlerin hepsinin geçmiş bildirimi vardır
        return None
    b = [x for x in (kap_akisi._bicimle(k, sinir) for k in ham) if x]
    return sorted(b, key=lambda x: x["_t"], reverse=True)


def kap_toplu(kodlar: list[str]) -> dict[str, list[dict] | None]:
    with ThreadPoolExecutor(max_workers=6) as h:
        return dict(zip(kodlar, h.map(kap_listesi, kodlar)))


def diger_listeler() -> dict[str, list[str]]:
    """Takip listesi, sepet, Düşüşte dayananlar ve izlemedeki kurallar: hepsi gizli repodan inen son kayıtlardan."""
    from src import birlesik_strateji as bs
    from src import canli_takip as ct
    from src import dusus_dayanim as dd
    from src import ileri_kayit as ik

    def takip():
        try:
            return list(ct.takip_secimi(ct.etiket_bulucu()[0])[1]["kod"])
        except Exception as e:      # etiket verisi alınamazsa düşen bıçaklar ayrılmadan
            _yaz(f"[uyari] takip listesi etiketleri: {type(e).__name__}")
            return list(ct.takip_secimi()[1]["kod"])

    def izleme():
        ks = ik.kayitlar()
        return [k for ad in ik.IZLEME for k in (ks[-1].get("listeler") or {}).get(ad) or []] if ks else []

    out = {}
    for ad, fn in (("Takip listesi", takip), ("Sepet", lambda: [h["kod"] for h in bs.kayitlar()[-1]["hisseler"]]),
                   ("Düşüşte dayananlar", lambda: dd.kayitlar(ik.KLASOR)[-1]["hisseler"]), ("İzlemedeki kurallar", izleme)):
        try:
            out[ad] = [str(k).upper() for k in fn()]
        except Exception as e:
            _yaz(f"[uyari] {ad}: {type(e).__name__}")
            out[ad] = []
    return out


# ------------------------------------------------------------------ koşu
def tur(simdi: datetime, ayar: dict, durum: dict, gonder, fiyat_al=fiyatlar, kap_al=kap_toplu, liste_al=diger_listeler) -> dict:
    """Bir kontrol turu. durum yerinde güncellenir; dönüş sayılar. Mesaj gitmezse durum işlenmez, sonraki tur yeniden dener."""
    say = {"fiyat": 0, "kap": 0, "ozet": 0, "veri_hatasi": 0, "mesaj_hatasi": 0}
    if sessiz_mi(simdi) or not ayar.get("acik", True):
        return say
    secilen, esik, bugun = ayar["hisseler"], ayar["esik"], simdi.date()

    def dene(metin, sessiz=False) -> bool:
        try:
            gonder(metin, sessiz)
            return True
        except Exception as e:
            say["mesaj_hatasi"] += 1
            _yaz(f"[uyari] mesaj gönderilemedi: {type(e).__name__}")
            return False

    aksam = aksam_mi(simdi) and durum.get("aksam") != bugun.isoformat()
    fiyat: dict[str, dict] = {}
    if (secilen and seans_mi(simdi)) or aksam:
        try:
            fiyat = fiyat_al()
        except Exception as e:
            say["veri_hatasi"] += 1
            _yaz(f"[uyari] fiyatlar alınamadı: {type(e).__name__}")
    for k in fiyat_olaylari(secilen, fiyat, esik, durum, bugun):
        if dene(fiyat_mesaji(k, fiyat[k], esik, simdi)):
            fiyat_isle(durum, k, fiyat[k]["degisim"], bugun)
            say["fiyat"] += 1
    kap = kap_al(secilen) if secilen else {}
    for k in secilen:
        if kap.get(k) is None:       # KAP alınamadı: sonraki tur dener
            continue
        yeni = yeni_kap(k, kap[k], durum)
        if not yeni or dene(kap_mesaji(k, yeni)):
            kap_isle(durum, k, kap[k])
            say["kap"] += len(yeni or [])
    durum["kap"] = {k: v for k, v in (durum.get("kap") or {}).items() if k in secilen}   # çıkarılan hisse unutulur
    if aksam and fiyat:
        islem_gunu = any(r.get("gun") == bugun for r in fiyat.values())
        if not islem_gunu:                      # resmî tatil: özet yok
            durum["aksam"] = bugun.isoformat()
        else:
            listeler = liste_al()
            diger = sorted({k for v in listeler.values() for k in v} - set(secilen))
            satirlar, izlenen = ozet_satirlari(listeler, secilen, fiyat, kap_al(diger) if diger else {}, esik, bugun)
            if dene(ozet_mesaji(bugun, satirlar, izlenen, esik), not satirlar):
                durum["aksam"] = bugun.isoformat()
                say["ozet"] = 1
    return say


def bagla(dosya: Dosyalar, tg: Telegram) -> int:
    kod = dosya.ayar().get("kod")
    if not kod:
        _yaz("Eşleşme kodu yok: uygulamada Bildirimler sayfasını aç.")
        return 1
    sohbet = kod_bul(tg.guncellemeler(), kod)
    if sohbet is None:
        _yaz("Eşleşme kodu Telegram'da bulunamadı: kodu bota yazıp yeniden dene (Telegram mesajı 24 saat saklar).")
        return 1
    _, sha = dosya.json_oku(SOHBET_YOL)
    dosya.json_yaz(SOHBET_YOL, {"sohbet": sohbet, "kod": kod, "zaman": datetime.now(TR).isoformat(timespec="minutes")}, sha)
    tg.gonder(sohbet, "✅ Borsa Takip bağlandı. Seçtiğin hisselerde sert hareket ya da yeni KAP bildirimi olunca buraya "
                      f"yazacağım; diğer listeler akşam tek mesajda gelir. {NOT}")
    _yaz("Bağlandı, deneme mesajı gönderildi.")
    return 0


def calis(dosya: Dosyalar, tg: Telegram, sure_dk: int = SURE_DK) -> int:
    bas, hata = time.monotonic(), 0
    while True:
        sohbet = dosya.json_oku(SOHBET_YOL)[0].get("sohbet")
        if not sohbet:
            _yaz("Telegram henüz bağlı değil, çıkılıyor.")
            return 0
        ayar = dosya.ayar()
        durum, sha = dosya.json_oku(DURUM_YOL)
        once = json.dumps(durum, sort_keys=True)
        simdi = datetime.now(TR)
        say = tur(simdi, ayar, durum, lambda m, s=False: tg.gonder(sohbet, m, s))
        hata = say["mesaj_hatasi"]   # yalnız mesaj gidemezse iş kırmızı olur (GitHub e-posta atar); veri kesintisi sonraki tura kalır
        if json.dumps(durum, sort_keys=True) != once:
            dosya.json_yaz(DURUM_YOL, durum, sha)
        _yaz(f"{simdi:%H:%M} seçilen hisse sayısı {len(ayar['hisseler'])}; gönderilen: fiyat {say['fiyat']}, "
              f"KAP {say['kap']}, özet {say['ozet']}; mesaj hatası {say['mesaj_hatasi']}, veri hatası {say['veri_hatasi']}")
        gecen = (time.monotonic() - bas) / 60
        if not seans_mi(simdi) or gecen + ARALIK_DK > sure_dk:
            return 1 if hata else 0
        time.sleep(ARALIK_DK * 60)


def tani() -> int:
    """Kaynak denemesi: yalnız herkese açık veri; örnek hisse sabit (kişisel liste okunmaz)."""
    from src import gun_hareketleri as gh

    gh.main()
    b = kap_listesi("GARAN")
    _yaz(f"KAP (örnek GARAN, son {KAP_GUN} gün): {len(b)} bildirim, adresi olan {sum(bool(x.get('url')) for x in b)}")
    for x in b[:3]:
        _yaz(f"  {x['tarih']} {x['saat']} {x['baslik']} {x['url']}")
    return 0


def main(argv: list[str]) -> int:
    if "--tani" in argv:
        return tani()
    anahtar, token = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("KISISEL_TOKEN")
    if not anahtar:
        _yaz("TELEGRAM_BOT_TOKEN tanımlı değil: bildirimler kurulmamış.")
        return 1 if "--bagla" in argv else 0
    if not token:
        _yaz("KISISEL_TOKEN tanımlı değil.")
        return 1
    try:
        with open(os.devnull, "w") as bos, contextlib.redirect_stdout(bos), contextlib.redirect_stderr(bos):
            dosya, tg = Dosyalar(token), Telegram(anahtar)
            return bagla(dosya, tg) if "--bagla" in argv else calis(dosya, tg)
    except Exception as e:   # iz ve hata metni açık kayda düşmesin
        _yaz(f"[hata] bildirim işi durdu: {type(e).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
