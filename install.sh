#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
check() {
  command -v python3 >/dev/null
  command -v systemctl >/dev/null
  id pi >/dev/null
  test -f /opt/retrotv-remote/remote.py
  python3 - <<'PY'
import ast, pathlib, socket
for p in ('server.py','export_catalog.py','media_layout.py'): ast.parse(pathlib.Path(p).read_text())
from media_layout import MEDIA_ROOTS
roots=[p for p in MEDIA_ROOTS if p.is_mount()]
print('Aktive RetroTV-Laufwerke:', ', '.join(map(str,roots)))
if not roots: raise SystemExit('Keine Medienlaufwerke gefunden.')
with socket.socket() as s:
    s.bind(('127.0.0.1',8080))
print('Port 8080 frei. Syntaxprüfung erfolgreich.')
PY
  for path in /opt/retrotv-stream /etc/retrotv-stream /etc/systemd/system/retrotv-stream.service /etc/systemd/system/retrotv-stream-export.service /etc/systemd/system/retrotv-stream-export.timer; do
    if [[ -e "$path" || -L "$path" ]]; then echo "Bereits vorhanden: $path. Keine automatische Überschreibung." >&2; return 1; fi
  done
}
check
if [[ ${1:-} == --check ]]; then echo 'Keine Änderungen vorgenommen.'; exit 0; fi
if [[ $# != 0 || $EUID != 0 ]]; then echo 'Installation mit sudo ./install.sh; Prüfung mit --check.' >&2; exit 1; fi
# The installer never rewrites existing RetroTV files and never changes network sharing.
if ! getent passwd retrotv-stream >/dev/null; then
  useradd --system --user-group --home-dir /var/lib/retrotv-stream --shell /usr/sbin/nologin retrotv-stream
fi
install -d -m 0755 /opt/retrotv-stream /opt/retrotv-stream/web /etc/retrotv-stream
install -m 0644 VERSION server.py export_catalog.py media_layout.py /opt/retrotv-stream/
install -m 0644 web/* /opt/retrotv-stream/web/
install -d -m 0700 -o retrotv-stream -g retrotv-stream /var/lib/retrotv-stream
install -d -m 2750 -o pi -g retrotv-stream /var/lib/retrotv-stream-export
# pi must be able to create files with the export directory's group.
# Group is inherited from the setgid parent, without changing pi's account or media permissions.
python3 - <<'PY'
import json, os
from pathlib import Path
from media_layout import MEDIA_ROOTS
p=Path('/etc/retrotv-stream/roots.json'); p.write_text(json.dumps(list(map(str,MEDIA_ROOTS)),indent=2)+'\n'); os.chmod(p,0o644)
PY
install -m 0644 systemd/* /etc/systemd/system/
systemctl daemon-reload
# Initial export can take time. Timer will update it thereafter.
systemctl start retrotv-stream-export.service
if ! sudo -u retrotv-stream nice -n 15 ionice -c 3 /usr/bin/python3 /opt/retrotv-stream/server.py check-media; then
  echo 'WARNUNG: Nicht alle Medien sind für das neue Lesekonto erreichbar. Keine Berechtigungen wurden automatisch geändert.' >&2
  echo 'Prüfe die freigegebenen Pfade und Dateirechte vor einer externen Freigabe.' >&2
fi
systemctl enable --now retrotv-stream.service retrotv-stream-export.timer
python3 - <<'PY'
import json,time,urllib.request
for _ in range(20):
    try:
        print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=2))); break
    except OSError: time.sleep(.5)
else: raise SystemExit('Stream-Dienst nicht erreichbar; journalctl -u retrotv-stream.service prüfen.')
PY
echo 'Server installiert. Noch keine Benutzer und keine externe Freigabe eingerichtet.'
echo 'Benutzer anlegen: sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py add-user papa'
