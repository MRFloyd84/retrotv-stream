# RetroTV Stream 0.9.1 – GitHub-Updates

## Prinzip
Der Mini-PC lädt nur stabile GitHub-Releases aus einem konfigurierten öffentlichen Repository (Code, keine Medien oder persönlichen Daten). Der Updater prüft eine mit OpenSSL erstellte SHA-256/RSA-Signatur gegen einen fest hinterlegten öffentlichen Schlüssel, eine exakte Dateiliste, Versionsnummer und Python-Syntax. Er führt keine heruntergeladenen Installationsskripte aus. Das Paket enthält nur Server, Katalogexport, Web-Oberfläche und VERSION. Der installierte Updater selbst und Systemd-Konfiguration werden nicht per Release geändert. Für Änderungen an diesen Komponenten ist weiterhin ein bewusstes administratives Update nötig. Die serverseitige SQLite-Datenbank, Konfiguration, Medien und Caches sind außerhalb des ausgetauschten Verzeichnisses. Dieses Releaseformat unterstützt ausschließlich rückwärtskompatible Datenbank- und Konfigurationsänderungen; Migrationen mit neuem Schema brauchen ein separates Verfahren. Die App auf dem TV ist eine WebView, daher werden UI-Änderungen direkt vom Server geladen; beim erneuten Öffnen sofort, bei bereits geöffneter App wird nach spätestens rund einer Minute ein Knopf für die neue Version eingeblendet. Kein Neustart während laufender Wiedergabe durch diesen Knopf. Native APK-Änderungen (z.B. Android-Berechtigungen) müssen weiterhin als APK mit derselben Signatur installiert werden; Android kann eine Bestätigung verlangen. Dieses Paket enthält keine gebaute APK und kein natives APK-Selbstupdate. Tailscale bleibt unverändert.

## A. Einmalig auf dem Laptop
1. Ein leeres öffentliches GitHub-Repository für den **Quellcode** anlegen (z.B. `DEINNAME/retrotv-stream`). ZIP entpacken, im Verzeichnis `retrotv-stream-v0.9.1` arbeiten. Keine Medien, privaten Server-URLs, Passwörter, Datenbanken, persönlichen Kataloge, privaten Schlüssel hochladen. Für dieses Updateverfahren ist ein öffentliches Release-Repository erforderlich; private Repositories benötigen eine spätere Erweiterung. GitHub-CLI `gh` installieren und `gh auth login` ausführen, sofern man darüber veröffentlichen möchte.
2. Separates Signaturschlüsselpaar auf dem Laptop erstellen (nur einmal, Schlüssel unbedingt verschlüsselt sichern):

```bash
mkdir -m 700 -p ~/.config/retrotv-release
umask 077
# Nicht erneut ausführen, wenn die Schlüssel bereits existieren!
test ! -e ~/.config/retrotv-release/release-private.pem && \
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -aes-256-cbc \
  -out ~/.config/retrotv-release/release-private.pem
openssl pkey -in ~/.config/retrotv-release/release-private.pem -pubout \
  -out ~/.config/retrotv-release/release-public.pem
```

3. Quellcode veröffentlichen (Platzhalter durch echte Repo-Adresse ersetzen). Nur aus dem entpackten Paketverzeichnis:

```bash
git init -b main
git add .
git commit -m 'RetroTV Stream v0.9.1'
git remote add origin https://github.com/DEINNAME/retrotv-stream.git
git push -u origin main
git tag v0.9.1
git push origin v0.9.1
python3 updates/publish.py --key ~/.config/retrotv-release/release-private.pem --repo DEINNAME/retrotv-stream
```

Alternativ `publish.py` ohne `--repo` ausführen und die beiden Dateien aus `dist/` im GitHub-Release zum exakten Tag `v0.9.1` als Assets hochladen. Die Signatur darf öffentlich sein, der private Schlüssel nie. GitHub Actions führt die Tests aus, veröffentlicht aber nicht ungefragt. Keine Signaturschlüssel als GitHub Secrets nötig. Stable Release als latest markieren. Die erste Veröffentlichung dient der Updateprüfung; ein bereits installierter v0.9.1-Stand bleibt unverändert.

## B. Einmalig auf dem Mini-PC
Frische Installation gemäß README aus diesem Paket, danach den öffentlichen Schlüssel übertragen (nicht den privaten):

```bash
# Laptop
scp ~/.config/retrotv-release/release-public.pem retrotv-mini@retrotv-mini:/tmp/
# Mini-PC, im entpackten Installationsverzeichnis
sudo bash updates/setup-updates.sh DEINNAME/retrotv-stream /tmp/release-public.pem
sudo python3 /usr/local/lib/retrotv-stream/updater.py check
```

Bei bereits installiertem v0.9.0: Base-Installer nicht erneut ausführen. Stattdessen `setup-updates.sh` aus dem neuen Paket ausführen und bei ruhender Streamingwiedergabe einmal `sudo python3 /usr/local/lib/retrotv-stream/updater.py apply` ausführen. Die alte Version hat keine Idle-Erkennung; der automatische Abruf überspringt sie, der manuelle Erstwechsel ist ausdrücklich vom Admin auszulösen. Vor dem Erstwechsel Sicherung der Stream-Datenbank anlegen (SQLite-Backup). Der Installer setzt kein Repository und keine Schlüssel ohne deine Angaben.

## C. Spätere Releases
Quellcode bearbeiten, `VERSION` auf z.B. `0.9.2` erhöhen, Tests ausführen, committen und Tag pushen. `updates/publish.py` erstellt/signet die beiden Assets und kann sie per `gh` veröffentlichen. Keine Vor-Ort-Installation mehr für Änderungen im Server/Web-Releaseformat. Täglich um 04:30 Serverzeit (+ bis zu 5 Minuten) wird geprüft und bei neuerer Version automatisch installiert, wenn in den letzten zwei Minuten kein Medien-HTTP-Abruf lief. Das ist eine Heuristik, keine Garantie für das Ende eines gepufferten Films. Bei Aktivität wird die Installation auf den nächsten Prüftermin verschoben. Aktive Streams können bei einem Rennen bzw. gepufferten Wiedergaben trotzdem kurz unterbrochen werden. Updates starten nur den separaten Streamingserver und seinen Exporttimer neu; das klassische RetroTV bleibt unberührt.

```bash
sudo python3 /usr/local/lib/retrotv-stream/updater.py check     # nur Version prüfen
sudo python3 /usr/local/lib/retrotv-stream/updater.py apply     # jetzt installieren, falls idle
sudo python3 /usr/local/lib/retrotv-stream/updater.py status    # Stand / Rollback
sudo journalctl -u retrotv-stream-update.service -n 50 --no-pager
systemctl list-timers retrotv-stream-update.timer
```

Manuelle Befehle auch per SSH möglich, sofern dein Admin-Zugriff bereits sicher eingerichtet ist. Keine neue SSH-/Router-Freigabe durch den Installer.

## D. Rückfall und Wartung
Der Updater tauscht die beiden Codeverzeichnisse auf demselben Linux-Dateisystem atomar per renameat2 aus. Er prüft nach Start die lokale HTTP-Gesundheitsseite (inkl. Benutzer-DB-Lesetest ab 0.9.1), Version und HTML. Bei einem Fehler wird die vorherige Codeversion wiederhergestellt und die problematische Version für den automatischen Abruf gesperrt. Eine unterbrochene Transaktion wird beim nächsten apply/auto/rollback erkannt; der nächste reguläre Timertermin kann erst am Folgetag sein. Kein vollständiger Stromausfall- oder Hardwaretest. Datenbankinhalte werden nicht zurückgesetzt. Nur eine vorherige Codeversion wird gespeichert. Der Rollback kann Streaming kurz unterbrechen; vorher Wiedergabe beenden.

```bash
sudo python3 /usr/local/lib/retrotv-stream/updater.py rollback
# Automatische Installation aussetzen
sudo systemctl disable --now retrotv-stream-update.timer
# Wieder aktivieren
sudo systemctl enable --now retrotv-stream-update.timer
```

Nach einem Rollback wird dieselbe fehlerhafte Version nicht automatisch erneut installiert. Ein neuerer Release oder ein bewusstes `apply` kann die Sperre umgehen. Privaten Schlüssel nie auf den Mini-PC kopieren. Änderungen am Quellcode/Release sind nur für vertrauenswürdige Personen. Keine externe Administrations-API. Bei Schlüsselverlust oder -kompromittierung Timer deaktivieren und Schlüssel kontrolliert vor Ort/über SSH wechseln. Die Signatur schützt gegen manipulierte Release-Dateien, nicht gegen absichtlich signierten fehlerhaften oder bösartigen Code. Der Serverprozess läuft weiterhin unter dem separaten Dienstkonto.

## E. Native Android-TV-App
Für die endgültige Erstinstallation eine eigene dauerhafte Android-Signatur verwenden (separat vom RSA-Release-Schlüssel). Debug-APK nur für Tests. Für später gebaute APKs dieselbe Keystore-Datei und denselben Alias behalten und die native `versionCode` in `android/app/build.gradle` erhöhen. Der Web-Server-Release-Tag allein erfordert keine neue APK. Beispiel für ein lokal signiertes Release (JDK/SDK/Gradle laut README):

```bash
# Nur einmal; Keystore außerhalb des Repositories anlegen und sichern.
keytool -genkeypair -v -keystore "$HOME/.config/retrotv-release/android.jks" \
  -alias retrotv -keyalg RSA -keysize 3072 -validity 10000
export RTV_ANDROID_KEYSTORE="$HOME/.config/retrotv-release/android.jks"
export RTV_ANDROID_KEY_ALIAS=retrotv
read -rs -p 'Keystore-Passwort: ' RTV_ANDROID_STORE_PASSWORD; echo
export RTV_ANDROID_STORE_PASSWORD
read -rs -p 'Key-Passwort: ' RTV_ANDROID_KEY_PASSWORD; echo
export RTV_ANDROID_KEY_PASSWORD
(cd android && gradle assembleRelease)
unset RTV_ANDROID_STORE_PASSWORD RTV_ANDROID_KEY_PASSWORD
```

Das signierte APK liegt dann üblicherweise unter `android/app/build/outputs/apk/release/`. Vor der Installation Signatur mit Android SDK `apksigner verify --print-certs` prüfen. Ein späterer nativer APK-Updateweg (Store oder APK-Installer mit Nutzerbestätigung) ist nicht enthalten. Die Android-Buildkonfiguration wurde nicht kompiliert. Ein vorhandenes Debug-Paket lässt sich nicht ohne Neuinstallation durch ein anders signiertes Release ersetzen; deshalb vor dem ersten dauerhaften Einsatz den endgültigen Schlüssel festlegen.
