"""Tek seferlik: KAP listesinden kaç şirketin süzüleceğini sayar (Actions'ta koşar, kısa özet yazar)."""
import borsapy as bp
from src import evren, hazir_veri as hv

ciftler = [(str(r["ticker"]).strip().upper(), str(r.get("name") or "").strip()) for _, r in bp.companies().iterrows()]
ev = evren.evren_verisi(tanilama=False, hesap_oranlar=False)
kume = {str(k).upper() for k in ev.index}
for e in hv.ENDEKSLER:
    kume |= {str(x).upper() for x in evren.endeks_uyeleri(e)}
xutum = {c["symbol"].upper() for c in bp.Index("XUTUM").components}
kalan, cikan = hv.islem_gorenleri_suz(ciftler, kume)
adlar = dict(ciftler)
print(f"KAP: {len(ciftler)} | islem goren kume: {len(kume)} | kalan: {len(kalan)} | cikan: {len(cikan)}")
print("ADBNK cikti mi:", "ADBNK" in cikan)
print("XUTUM uyesi olup cikan (olmamali):", sorted(set(cikan) & xutum)[:20], len(set(cikan) & xutum))
print("Ornek cikanlar:", "; ".join(f"{k} {adlar[k][:30]}" for k in cikan[:25]))
