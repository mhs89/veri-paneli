#!/usr/bin/env bash
# İş akışlarındaki "run" adımlarının kabuğu (defaults.run.shell). Repo herkese açıkken Actions kayıtları da
# herkese açıktır: gizli repo ayarlıysa (KISISEL_REPO) adımın çıktısı kayda yazılmaz, yalnızca sonuç yazılır.
# Hata olursa son satırlar gösterilir ki sorun bulunabilsin.
set -o pipefail
if [ -z "${KISISEL_REPO:-}" ]; then
  exec bash --noprofile --norc -eo pipefail "$1"
fi
kayit=$(mktemp)
bash --noprofile --norc -eo pipefail "$1" >"$kayit" 2>&1
kod=$?
if [ "$kod" -ne 0 ]; then
  echo "Adım hata verdi (çıkış kodu $kod). Son satırlar:"
  tail -n 25 "$kayit"
else
  echo "Tamamlandı (çıktı gizli, $(wc -l <"$kayit") satır)."
fi
rm -f "$kayit"
exit "$kod"
