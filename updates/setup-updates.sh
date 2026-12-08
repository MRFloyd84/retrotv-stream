#!/bin/bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
if [[ $EUID != 0 || $# != 2 ]]; then echo 'Aufruf: sudo bash updates/setup-updates.sh OWNER/REPO /pfad/release-public.pem' >&2; exit 1; fi
repo=$1; key=$2
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || exit 1
command -v openssl >/dev/null
[[ -d /opt/retrotv-stream && -f /etc/systemd/system/retrotv-stream.service ]] || { echo 'Stream zuerst installieren.'; exit 1; }
openssl pkey -pubin -in "$key" -noout
install -d -m 0755 /usr/local/lib/retrotv-stream /etc/retrotv-stream
install -d -m 0700 /var/lib/retrotv-stream-updater
# Avoid silently replacing a previously trusted signing key or repository.
if [[ -f /etc/retrotv-stream/release-public.pem ]] && ! cmp -s "$key" /etc/retrotv-stream/release-public.pem; then echo 'Anderer Signaturschlüssel: manuelle Schlüsselrotation erforderlich.' >&2; exit 1; fi
python3 - "$repo" <<'PY'
import json,sys
from pathlib import Path
p=Path('/etc/retrotv-stream/updates.json'); data={'repository':sys.argv[1]}
if p.exists() and json.loads(p.read_text())!=data: raise SystemExit('Anderes Repository: manuelle Umstellung erforderlich.')
p.write_text(json.dumps(data)+'\n');p.chmod(0o600)
PY
if [[ ! -f /etc/retrotv-stream/release-public.pem ]]; then install -m 0644 "$key" /etc/retrotv-stream/release-public.pem; fi
install -m 0755 updater.py /usr/local/lib/retrotv-stream/updater.py
install -m 0644 retrotv-stream-update.service retrotv-stream-update.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now retrotv-stream-update.timer
echo 'Updates eingerichtet. Täglicher Abruf um 04:30. Sofort prüfen: sudo python3 /usr/local/lib/retrotv-stream/updater.py check'
