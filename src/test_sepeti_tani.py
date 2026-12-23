"""Yalnız test dalı: test sepetinin bugünkü seçimi ile uygulamanın listesi ve sepeti; çıktı şifreli yazılır."""
import json
from datetime import date

from src import birlesik_strateji as bs
from src import canli_takip as ct
from src import evren
from src import ileri_kayit as ik
from src import kagit_test_sepeti as kts

# yalnız en likit 320 hisse indirilir (seçim en likit 250'yi kullanır): kaynak yavaşken bir saati aşıyordu
from src import toplam_getiri as tg
import sys, time
from src import oranlar
for _ in range(6):
    ev_ = evren.evren_verisi(tanilama=False)
    print("sütun", len(ev_.columns), sorted(c for c in ev_.columns if "_isy" not in c)[:40], file=sys.stderr)
    if "hacim_3a_mn_usd" in ev_ and "temettu_verimi" in ev_:
        break
    time.sleep(60)
if "hacim_3a_mn_usd" in ev_:
    ust = set(ev_["hacim_3a_mn_usd"].fillna(0).nlargest(320).index)
else:
    ust = set(oranlar.oku()["piyasa_degeri"].nlargest(350).index) | set(ik.kayitlar()[-1]["evren"])
tg.isy_verisi = lambda k: ({}, {})      # temettü katkısı seçimde kullanılmaz; kaynak bu akşam çok yavaş
asil = tg.uzun_veri_toplam
tg.uzun_veri_toplam = lambda e, b: asil([k for k in e if k in ust], b)
bugun = date.today()
kapanis, endeks, _, _, tutar = ik.veri_al()
s = kts.secim(bugun, kapanis, endeks, tutar)
tarih, kalan, cikan = ct.takip_secimi(ct.etiket_bulucu()[0])
harita, b30 = bs.sektor_haritasi_guvenli(), evren.endeks_uyeleri("XU030")
canli, _ = bs.sepet_sec(kalan, b30, harita, bs.sektor_siniri())
b100 = evren.endeks_uyeleri("XU100")
tum = sorted(set(canli) | set(s["hisseler"]) | set(kalan["kod"]))
havuz = s["havuz"]["likit30"] + s["havuz"]["diger"]
# neden farklı: test kurgusundaki puan ve havuz durumu
tn = kts.tanim()
from src import adil_test as at, model_testi as mt, sektor_durumu as sd
t = ik.hafta(kapanis.index, bugun)
kapanis, tutar = kts.fiyat_tamamla(evren.evren_verisi(tanilama=False), kapanis, tutar, t)
sira = at.likit_evren(tutar, kapanis, t, 250)
k = kts.kesit(evren.evren_verisi(tanilama=False), sira, mt.fiyat_olculeri(kapanis[sira], endeks), tutar.loc[t] / 5, t, lambda x: sd.sektor_puani(x)[1], tn)
on = list(k["on_skor"].sort_values(ascending=False).head(40).index)
print(json.dumps({"hafta": s["hafta"], "test": s["hisseler"], "fonda": s["fonda"], "skor": s["skor"], "puanlanan": len(havuz), "liste_tarihi": str(tarih),
                  "liste": {str(a): float(b) for a, b in zip(kalan["kod"], kalan["skor"])}, "liste_bicak": list(cikan["kod"]), "canli_sepet": canli,
                  "kayitli_sepet": ik.sepet_son(bugun),
                  "neden": {a: {"likit_sira": sira.index(a) + 1 if a in sira else None, "b100": a in b100, "b30": a in b30, "sektor": harita.get(a),
                                "test_skor": None if a not in k.index else float(k.at[a, "skor"]), "on40": a in on,
                                "bicak": None if a not in k.index else bool(k.at[a, "bicak"])} for a in sorted(set(tum) | {"TCELL"})}, "ust": k.loc[on].sort_values("skor", ascending=False)["skor"].head(18).to_dict()}, ensure_ascii=False))
# deneme 3
