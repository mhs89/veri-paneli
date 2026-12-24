"""4 Ocak zincirinin provası (22.12.2026): dengelemeyi ve aylık kaydı bellekte kurar, HİÇBİR kayda yazmaz.

Kısa özet prova_ozet.txt'ye (iş akışında herkese açık kayda basılır): yalnız sayılar, tarih ve faiz/TÜFE; hisse kodu yok.
    python -m src.prova        (GitHub: "Aylik ileri kayit" işi, prova = evet)
    python -m src.prova --mali (prova = mali): yalnız mali tablo kaynağının hızlı kontrolü
"""
from __future__ import annotations

import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from src import dengeleme_kosulu as dk

OZET = Path(__file__).resolve().parent.parent / "prova_ozet.txt"


def sonraki_kayit(bugun: date) -> date:
    """Provası yapılan gün: sıradaki ayın 4'ü."""
    if bugun.day <= dk.KAYIT_GUNU:
        return bugun.replace(day=dk.KAYIT_GUNU)
    return (bugun.replace(day=28) + timedelta(days=7)).replace(day=dk.KAYIT_GUNU)


def _y(v: float | None) -> str:
    return "alınamadı" if v is None else f"%{v * 100:.2f}".replace(".", ",")


def veri_satirlari(bugun: date, hedef_gun: date, vr: dict, yedek_faiz: float | None,
                   yedek_tufe: tuple | None) -> tuple[list[str], list[str]]:
    """(özet satırları, eksikler): kullanılan faiz ve TÜFE, yedek kaynağın aynı sayıları verip vermediği."""
    from src.birlesik_test import DAGILIM, rejim

    ay = dk.beklenen_ay(hedef_gun)
    elde = dk.ay_yaz(vr["tufe_ay"]) if vr["tufe_ay"] else "yok"
    sat = [f"Enflasyon ayı: {hedef_gun:%d.%m.%Y} dengelemesi {dk.ay_yaz(ay)} TÜFE'sini bekler (açıklama günü "
           f"{dk.aciklama_gunu(ay):%d.%m.%Y}); bugün eldeki {elde}.",
           f"Politika faizi {_y(vr['faiz'])}, yıllık TÜFE {_y(vr['tufe'])}, reel {_y(vr['reel'])} ({vr['kaynak']})."]
    if vr["reel"] is not None:
        sat.append(f"Bugünkü veriyle hisse hedefi {_y(DAGILIM[rejim(vr['reel'])]['hisse'])}.")
    yt = f"{_y(yedek_tufe[1])} ({dk.ay_yaz(str(pd.Timestamp(yedek_tufe[0]).to_period('M')))})" if yedek_tufe else "alınamadı"
    sat.append(f"Yedek kaynak EVDS: faiz {_y(yedek_faiz)}, TÜFE {yt}.")
    eksik = [ad for ad, yok in (("politika faizi", vr["faiz"] is None), ("TÜFE", vr["tufe"] is None),
                                ("EVDS yedek faiz", yedek_faiz is None), ("EVDS yedek TÜFE", yedek_tufe is None)) if yok]
    if vr["tufe_ay"] and vr["tufe_ay"] < dk.beklenen_ay(bugun):
        eksik.append(f"{dk.ay_yaz(dk.beklenen_ay(bugun))} TÜFE'si")
    if yedek_faiz is not None and vr["faiz"] is not None and abs(yedek_faiz - vr["faiz"]) > 0.0005:
        eksik.append("EVDS faizi borsapy ile aynı değil")
    return sat, eksik


def tufe_kiyas_satiri(k: dict | None, sinir: float) -> tuple[str, list[str]]:
    """İki enflasyon kaynağı aynı aylarda aynı sayıyı veriyor mu (config/ileri_kayit_2027_tufe.yaml)."""
    if k is None:
        return "TÜFE iki kaynakta karşılaştırılamadı (biri yanıt vermedi).", []
    return (f"TÜFE iki kaynakta: {k['ay']} ay, en büyük fark {k['fark']:.2f} puan; son ay {dk.ay_yaz(k['son'][0])}, "
            f"EVDS {dk.ay_yaz(k['son'][1])}."), ["TÜFE iki kaynakta farklı"] if k["fark"] > sinir else []


def mali_kontrol() -> int:
    """Hızlı kontrol (birkaç dk): son kaydın evreninde son çeyrek neden var ya da yok; yalnız sayılar."""
    import json

    from src import ileri_kayit as ik
    from src import temel_test as tt

    bugun = date.today()
    son = tt.aciklanmis_son_ceyrek(bugun)
    q = tt.anahtar(*son)
    evren = ik.kayitlar()[-1]["evren"]

    def say(ad):
        dosya = denendi = var = 0
        for k in evren:
            y = tt.ARSIV / f"{k}.json"
            if y.exists():
                v = json.loads(y.read_text(encoding="utf-8"))
                dosya, denendi = dosya + 1, denendi + (q in v.get("_ceyrekler", []))
                var += (v.get("net") or {}).get(q) is not None
        return f"{ad}: {len(evren)} hisse, arşiv dosyası {dosya}, {q} 'alındı' işaretli {denendi}, {q} net kârı dolu {var}."
    sat = [f"Mali veri kontrolü {bugun:%d.%m.%Y}, son çeyrek {q}. Hiçbir kayıt yazılmadı.", say("Önce")]
    from borsapy._providers.isyatirim import get_isyatirim_provider
    p = get_isyatirim_provider()
    for kod, grup in (("THYAO", "XI_29"), ("BIMAS", "XI_29"), ("GARAN", "UFRS_K")):
        for parca in [[son, *[tt.onceki(*son, i) for i in range(1, n)]] for n in (1, 3, 4)]:
            t = time.monotonic()
            try:
                df = p._fetch_financial_table(symbol=kod, table_name="GELIR_TABLOSU", financial_group=grup,
                                              periods=[(y, c * 3) for y, c in parca])
                net = {a: len(v) for a, v in tt.kalemleri_ayikla(df).items() if a in ("net", "satis")}
                r = f"{len(df)} satır, sütun {list(df.columns)}, dolu {int(df.notna().any(axis=1).sum()) if len(df) else 0}, kalem {net}"
            except Exception as e:
                r = f"{type(e).__name__}: {str(e)[:90]}"
            sat.append(f"{kod} {len(parca)} dönem: {r}; {time.monotonic() - t:.1f} sn.")
    t = time.monotonic()
    for k in evren[:25]:
        try:
            tt.mali_veri(k, ik._ceyrekler(son, 12))
        except Exception as e:
            sat.append(f"hata: {type(e).__name__}")
    sat += [f"İlk 25 hisse yeniden istendi: {time.monotonic() - t:.0f} sn.", say("Sonra")]
    OZET.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))
    return 0


def main() -> int:
    from src import birlesik_strateji as bs
    from src import canli_takip, esit_agirlik, evds, resmi_veri, tms29
    from src import ileri_kayit as ik
    from src import kagit_test_sepeti as kts

    bugun = date.today()
    hedef_gun = sonraki_kayit(bugun)
    sure: list[str] = []
    sat, eksik = [f"Prova {bugun:%d.%m.%Y} ({hedef_gun:%d.%m.%Y} kaydı için). Hiçbir kayıt yazılmadı."], []

    def bolum(ad, fn):
        """Bir bölümün hatası diğerlerini gizlemesin; hata eksik sayılır."""
        bas = time.monotonic()
        try:
            return fn()
        except Exception as e:
            print(f"[hata] {ad}: {type(e).__name__}: {e}", file=sys.stderr)
            eksik.append(f"{ad} ({type(e).__name__})")
            return None
        finally:
            sure.append(f"{ad} {(time.monotonic() - bas) / 60:.0f} dk")

    def veri():
        vr = bs.dengeleme_verisi(bugun)
        s, e = veri_satirlari(bugun, hedef_gun, vr, evds.politika_faizi_yedek(), evds.tufe_yillik_yedek())
        sat.extend(s)
        eksik.extend(e)
        s, e = tufe_kiyas_satiri(resmi_veri.kiyasla(), resmi_veri.KIYAS_SINIRI)
        sat.append(s)
        eksik.extend(e)
        return vr

    def sepet():
        tms29.yukle()
        kapanis, endeks, bist30, altin, fon, _, temettu = bs.veri_topla()
        secim, puan, *_ = bs.hedef_olustur(kapanis, endeks, bist30, temettu, (vr or {}).get("reel"), bugun)
        harita, ls = bs.sektor_haritasi_guvenli(), canli_takip.listeler()
        sat.append(f"Tarama listesi: {max(ls):%d.%m.%Y}, {len(ls[max(ls)])} hisse, bu haftanın listesi "
                   f"{'var' if dk.liste_bu_hafta(ls, bugun) else 'yok'}; eşik ve düşen bıçak sonrası {len(puan)}." if ls
                   else "Tarama listesi yok.")
        sat.append(f"Sepet: {len(secim)} hisse ({len([k for k in secim if k in bist30])} BIST 30), BIST 30 üyesi "
                   f"{len(bist30)}, sektör haritası {len(harita)} hisse, sepette sektörü bilinmeyen "
                   f"{len([k for k in secim if not harita.get(k)])}."
                   + (" Eşiği geçen hisse az olduğu için 10'dan küçük (kural böyle)." if 0 < len(secim) < 10 else ""))
        eksik.extend(ad for ad, yok in (("tarama listesi", not ls), ("sepet", not secim), ("BIST 30 üyeleri", len(bist30) < 30),
                                        ("sektör haritası", not harita), ("altın fiyatı", altin is None), ("fon fiyatı", fon is None)) if yok)
        return secim

    def kayit():
        tms29.yukle()      # asıl işteki gibi, seçimden önce
        kapanis, endeks, _, _, tutar_ort = ik.veri_al()
        tb = kapanis.attrs.get("tufe")
        sat.append(f"Kaydın enflasyonu: {tb['kaynak']}, son ay {dk.ay_yaz(tb['son_ay'])}; kâr düzeltmesi "
                   f"{'yüklü' if tms29.yuklu_mu() else 'YOK'}." if tb else "Kaydın enflasyonu alınamadı.")
        if not tb or not resmi_veri.duzeltme_hazir() or not tms29.yuklu_mu():
            eksik.append("enflasyon düzeltmesi")
        inmeyen, onemli = ik.inmeyen_fiyat(kapanis, ik.kayitlar())
        sat.append(f"Fiyatı inmeyen hisse: {len(inmeyen)}, çok işlem görenlerden {len(onemli)}"
                   + (" (kayıt günü olsaydı ertesi güne kalırdı)." if onemli else "."))
        if onemli:
            eksik.append("çok işlem gören hissenin fiyatı")
        k = ik.kayit_kur(bugun, kapanis, tutar_ort)
        if secim is not None:
            k["listeler"][ik.LISTELER[1]] = secim
        ik.izlemeyi_ekle(k, bugun, kapanis, tutar_ort)
        ik.sektor_tamamla(k, bugun)
        bolum("puansız havuz", lambda: esit_agirlik.havuz_ekle(k, bugun))
        bolum("test sepeti", lambda: kts.ekle(k, [], bugun, kapanis, endeks, tutar_ort, prova=True))
        sat.append("Listeler: " + ", ".join(f"{ad} {len(v)}" for ad, v in k["listeler"].items()) + ".")
        kodlar = {x for v in k["listeler"].values() for x in v} | set(k["evren"])
        h = k.get("esit_havuz") or {}
        sat.append(f"Evren {len(k['evren'])} hisse, giriş haftası {k['hafta']}; sektörü yazılan {len(k.get('sektor') or {})}/"
                   f"{len(kodlar)}; puansız havuz {len(h.get('bist30', []))} BIST 30 + {len(h.get('diger', []))} diğer.")
        ts = k.get(kts.ALAN)
        sat.append(f"Test sepeti (kâğıtta): {len(ts['hisseler'])} hisse, puanlanan {sum(map(len, ts['havuz'].values()))}/100, "
                   f"boş kalan %{ts['fonda'] * 100:.0f}." if ts else "Test sepeti kurulamadı.")
        if ts is None or not ts["hisseler"]:
            eksik.append("test sepeti")
        eksik.extend(dk.kayit_eksikleri(k))
        n = ik.mali_kapsama(k["evren"], bugun)
        bos = [ad for ad, v in k["listeler"].items() if not v]
        sat.append(f"Mali veri: evrendeki {len(k['evren'])} hisseden {n} tanesinde son çeyrek kârı var."
                   + (f" Boş liste: {', '.join(bos)}" + (" (veri tam, kural bu ay hisse seçmedi)." if n >= ik.MALI_ALT * len(k["evren"])
                                                       else ".") if bos else ""))
        if n < ik.MALI_ALT * len(k["evren"]):
            eksik.append("mali veri")

    vr = bolum("faiz ve TÜFE", veri)
    secim = bolum("sepet", sepet)
    bolum("aylık kayıt", kayit)
    sat.append(f"Süre: {', '.join(sure)}.")
    sat.append(f"SONUÇ: {'EKSİK: ' + ', '.join(dict.fromkeys(eksik)) if eksik else 'hepsi dolu'}.")
    OZET.write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))
    return 1 if eksik else 0


if __name__ == "__main__":
    raise SystemExit(mali_kontrol() if "--mali" in sys.argv else main())
