import hashlib, json, os
from src import ileri_kayit as ik, prova
asil = ik.sektor_tamamla
def iz(k, bugun):
    for ad, v in {**k["listeler"], "evren": k["evren"]}.items():
        print("IZ", ad, len(v), hashlib.sha256((os.environ["TUZ"] + json.dumps(sorted(v))).encode()).hexdigest()[:12])
    return asil(k, bugun)
ik.sektor_tamamla = iz
raise SystemExit(prova.main())
