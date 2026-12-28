import sys
from src import evren, oranlar, kap_denetimi as kd, tms29, fiyat_buyume as fb, bilanco_analisti as ba
tms29.yukle(); K = sys.argv[1]
ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
grup = [K] + [k for k in ev.index[ev["sektor"] == ev.at[K, "sektor"]] if k != K][:8]
d = oranlar.evren_hesapla(ev, grup, yahoo=False, kap=kd.depo_oku()["rapor"]); oranlar.kaydet(d)
print(d[["fk", "net_soy", "tek_seferlik_pay", "veri_durumu"]].head(1).to_string())
