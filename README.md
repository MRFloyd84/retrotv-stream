# RetroTV Stream 0.9.1 – Private Streaming Edition

Eigenständiger Video-on-Demand-Server und responsive Web-App für das bestehende RetroTV-Archiv. Das offizielle VHS-Logo ist enthalten. Kein Eingriff in `remote.py`, `retrotv_manager.py`, `retrotv.sh`, mpv, GStreamer oder den Wochenplan. Die bestehende Installation bleibt Referenzstand v0.8.3 (oder neuer, sofern die Medienstruktur und Cover-Schlüssel gleich bleiben).

## Lieferumfang

- Python-Standardbibliothek (keine pip-Abhängigkeiten für den Server).
- Separates Linux-Dienstkonto `retrotv-stream` und eigene SQLite-Datenbank. Passwort-Hash PBKDF2-SHA256 mit 600.000 Iterationen und individuellen Salts; Sitzungs-Token gehasht, Cookie Secure/HttpOnly/SameSite=Strict, CSRF-Prüfung, begrenzte Anmeldung und HTTP-Verbindungen.
- Authentifizierte Medienübertragung mit HTTP-Byte-Ranges, inklusive HEAD, Spulen und Fortsetzen; höchstens vier gleichzeitige Medien-HTTP-Anfragen. Kein Zugriff auf beliebige Pfade, Symlinks oder veränderte Dateien.
- Benutzerkonten mit eigenen Favoriten und Wiedergabefortschritten; Freigabe für Filme/Serien pro Konto. Konten werden lokal per SSH verwaltet. Bestehende persönliche RetroTV-Fortschritte werden bewusst nicht importiert oder verändert.
- Katalog: Filme, Serien/Staffeln, Sammlungen, Suche, Entdecken, Weiterschauen, Merkliste. Die Startseite verwendet echte Daten. Vorhandene TMDB-BGRA-Cover werden in PNG exportiert, vorhandene Beschreibungen übernommen. Keine zusätzliche TMDB-Abfrage, kein API-Schlüssel im Streamingdienst. Fehlende Bilder erscheinen als Platzhalter, bis RetroTV sie gecacht hat.
- Katalogexport als `pi` alle 30 Minuten, eigene App als separater systemd-Dienst, nur 127.0.0.1:8080. Fernbedienbare Browseroberfläche und Web-App-Manifest. Android-TV-WebView-Client als Android-Studio-Projekt (noch kein gebautes APK).

## Grenzen dieser Version

Direct Play: Gerät/Browser muss Container und Audio-/Videocodecs selbst unterstützen. MP4 mit H.264/AAC ist der erste Testfall. MKV, AVI, HEVC, AC3/DTS, HDR und eingebettete Untertitel sind geräteabhängig; keine Kompatibilitätsgarantie. Kein Remux, kein Server-Transcoding, keine automatische Bitratenanpassung. Die 25 Live-Sender werden noch nicht extern gestreamt. Kein öffentlicher Betrieb, keine direkte Portfreigabe. Tailscale ist separat einzurichten. Das Android-TV-Projekt wurde hier nicht kompiliert. Samsung Tizen, LG webOS und VIDAA haben keine fertige native RetroTV-App. Das Nutzerkonto bleibt maximal 30 Tage angemeldet (oder bis Widerruf). Browser und Android-WebView wurden auf dem konkreten Fernseher nicht getestet. Externe Freigaben nur für Inhalte, die rechtmäßig geteilt werden dürfen.

## GitHub-Updates

Siehe [UPDATE-GUIDE.md](UPDATE-GUIDE.md) für die einmalige Einrichtung, signierte Releases, automatische Aktualisierung und Rollback. Die übrigen Installationsschritte bleiben gleich.

## 1. Server installieren

Datei vom Laptop auf den Mini-PC übertragen (ZIP vorher herunterladen):

```bash
scp ~/Downloads/retrotv-stream-v0.9.1.zip retrotv-mini@retrotv-mini:/tmp/
```

Auf dem Mini-PC:

```bash
mkdir -p ~/retrotv-stream-install
cd ~/retrotv-stream-install
unzip -n /tmp/retrotv-stream-v0.9.1.zip
cd retrotv-stream-v0.9.1
sudo bash install.sh --check
sudo bash install.sh
```

Voraussetzungen: Debian mit systemd, Python 3, sudo, util-linux (`nice`/`ionice`), unzip, vorhandene RetroTV-Installation unter `/opt/retrotv-remote/remote.py`, mindestens eines der bekannten gemounteten Medienlaufwerke, freier TCP-Port 8080 auf loopback. `--check` prüft die Voraussetzungen und schreibt keine Installationsdateien. Der Installer verwendet keine Internetdownloads. Er legt keine Routerfreigabe an und ändert kein bestehendes RetroTV-Script. Bei einer vorhandenen Stream-Installation bricht er ab statt sie zu überschreiben.

Die Konfiguration `/etc/retrotv-stream/roots.json` enthält standardmäßig die acht RetroTV-Laufwerke `/media/classic`, `/media/retro_hd`, `/media/retro_new`, `/media/retrotv`, `/media/serien`, `/media/retrotv_extra`, `/media/serien2`, `/media/retrotv_netac`. Nur tatsächlich gemountete Laufwerke werden exportiert. Vor einer externen Freigabe die Liste überprüfen und nicht gewünschte Wurzeln entfernen (`sudoedit /etc/retrotv-stream/roots.json`, gültiges JSON beibehalten). Der Export überspringt u.a. die vorhandenen RetroTV-Skip-Verzeichnisse. Die Konfigurationsprüfung beschränkt den Export auf diese bekannten Mountpoints. Anschließend den Export neu starten.

```bash
sudo systemctl start retrotv-stream-export.service
sudo systemctl status retrotv-stream.service --no-pager
curl http://127.0.0.1:8080/health
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py check-media
```

Die letzte Ausgabe soll alle Katalogdateien als lesbar ausweisen. Falls weniger Dateien lesbar sind, sind die Dateirechte auf deinen Laufwerken für das separate Lesekonto nicht ausreichend. Der Installer verändert sie absichtlich nicht. Vor der Freigabe die betroffenen Laufwerke und Verzeichnisrechte prüfen; keine pauschalen `chmod 777`-Befehle verwenden. Dem Stream-Konto ausschließlich erforderliche Leserechte gewähren, nie Schreibrechte. Das vorhandene TV-Programm bleibt unangetastet.

## 2. Konten anlegen

```bash
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py add-user papa
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py add-user rene
```

Passwörter werden verdeckt abgefragt, mindestens 12 Zeichen. Option `--movies-only` oder `--series-only` begrenzt ein neu erstelltes Konto. Standard: alle Filme und Serien auf den freigegebenen Laufwerken. Kein Konto erhält Zugriff auf das bestehende RetroTV-Dashboard oder Linux-Verwaltungsfunktionen über die App.

Verwaltung:

```bash
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py users
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py password papa
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py disable papa
sudo -u retrotv-stream python3 /opt/retrotv-stream/server.py enable papa
```

Passwortwechsel und Sperren widerrufen Sitzungen. Bei laufender Übertragung wird die Berechtigung regelmäßig erneut geprüft; bereits heruntergeladene/buffernde Daten können nicht zurückgerufen werden. App-Nutzer können keine Medien löschen oder das System bedienen.

## 3. Zuerst lokal testen, ohne Internetfreigabe

Auf dem Laptop:

```bash
ssh -N -L 8080:127.0.0.1:8080 retrotv-mini@retrotv-mini
```

Im Browser `http://localhost:8080` öffnen (Browser muss Secure-Cookies für localhost unterstützen, wie aktuelle Chromium-Browser). Das SSH-Terminal geöffnet lassen. Mit eigenem Benutzer anmelden, MP4-Film starten, spulen, stoppen und Weiterschauen prüfen. Am Fernseher parallel Senderwechsel testen. Falls localhost-Cookies nicht unterstützt werden, direkt über den privaten Tailscale-HTTPS-Zugang testen.

## 4. Internetzugriff für den Vater (privat, nicht öffentlich)

Tailscale nach offizieller Debian-Anleitung auf dem Mini-PC installieren: https://tailscale.com/download/linux . Falls bereits installiert, vorhandene Konfiguration nicht überschreiben. `sudo tailscale up` meldet das Gerät an. In einem bereits genutzten Tailnet zuerst prüfen, ob der Port 443 bereits von Serve/Funnel verwendet wird: `sudo tailscale serve status` und `sudo tailscale funnel status`. Keine vorhandene Freigabe überschreiben und **kein Funnel aktivieren**.

Wenn der HTTPS-Port frei ist und HTTPS/MagicDNS aktiviert sind:

```bash
sudo tailscale serve --bg 8080
sudo tailscale serve status
```

Die Ausgabe enthält die echte HTTPS-Adresse `https://…ts.net`. Das ist die App-Adresse. Kein Portforwarding auf dem Vodafone-Router. Serve bleibt auf das private Tailnet beschränkt. HTTPS kann die einmalige Bestätigung in der Tailscale-Verwaltung erfordern.

**Vor dem Teilen:** Vater soll ein eigenes Tailscale-Konto haben, nicht dein Admin-Konto. Teile ausschließlich den Mini-PC mit ihm (Tailscale Machines → Share). Passe zuvor die Zugriffsregeln an: sein externes Konto darf nur TCP 443 dieses Geräts erreichen. Keine globale `src:["*"]`-Freigabe behalten, die ihm auch 22, 5000 oder andere Ports öffnet. Regeln sind additiv, eine breite vorhandene Regel lässt sich nicht durch eine zusätzliche schmale Regel einschränken. Als Beispiel für den relevanten Grant (kein vollständiger Ersatz der bestehenden Policy):

```json
{"src":["autogroup:shared"],"dst":["100.x.y.z"],"ip":["tcp:443"]}
```

`100.x.y.z` durch die echte Tailscale-IP des Mini-PC ersetzen. Wenn weitere externe Nutzer existieren, stattdessen den konkreten Benutzer als Quelle wählen und die Regel entsprechend prüfen. Administrator-Zugriffe und andere vorhandene Regeln erhalten, breite Regeln bewusst auf eigene Benutzer beschränken. Die konkrete Policy muss an dein bestehendes Tailnet angepasst werden. Nach Freigabe aus dem Konto des Vaters überprüfen, dass HTTPS funktioniert und SSH/Port 5000 nicht erreichbar sind. Tailscale-Dokumentation: https://tailscale.com/docs/features/sharing und https://tailscale.com/docs/reference/tailscale-cli/serve .

Vater installiert Tailscale einmal auf einem kompatiblen Android-/Google-TV-Gerät, nimmt die Freigabe an, verbindet sich und öffnet die RetroTV-Web-App bzw. die spätere APK. Danach reichen im Alltag App öffnen und ggf. RetroTV-Anmeldung. Alternativ kann ein anderes Tailscale-fähiges Gerät mit Browser genutzt werden. Ob die vorhandene Smart-TV-Plattform das kann, hängt von Marke/Modell ab. Eine sichere Netzverbindung muss auch bei der App bestehen; das RetroTV-Passwort alleine baut keinen VPN-Tunnel auf.

## 5. Android-TV-App bauen (optional, nach Bekanntwerden des Modells)

`android/` ist ein vollständiges Quellprojekt mit WebView-Client, Leanback-Launcher, Logo, Vollbildvideo, gespeichertem Server und Zurück-Taste. Es verwendet ausschließlich HTTPS-Server unter `.ts.net`, akzeptiert keine ungültigen TLS-Zertifikate und enthält keine Zugangsdaten. JDK 17, Android SDK 35, Gradle 8.9 und Netzwerkzugriff für den erstmaligen Gradle-Abhängigkeitsdownload erforderlich. Das Projekt in Android Studio öffnen oder mit installiertem Gradle ausführen:

```bash
cd android
gradle assembleDebug
```

Optional Serveradresse bereits einbetten, damit beim Vater keine Adresse eingegeben werden muss:

```bash
gradle assembleDebug -PserverUrl=https://DEIN-ECHTER-HOST.ts.net
```

APK: `app/build/outputs/apk/debug/app-debug.apk`. Das ist ein lokal signiertes Debug-Paket für privaten Test, kein Play-Store-Paket. Nach erfolgreichem Build auf kompatiblem Android TV installieren (z.B. über ADB, Entwickleroptionen nur für Installation aktivieren; danach wieder deaktivieren). Die App wird dann als RetroTV Stream im TV-Launcher angeboten. Bei nicht eingebetteter Adresse muss sie einmalig eingetragen werden. Die Menü-Taste kann die Serverkonfiguration erneut öffnen. Die Java-/Gradle-Quellen sind hier nicht mit einem Android-SDK gebaut oder auf Hardware getestet worden; das APK ist deshalb noch nicht Bestandteil des Archivs. Kein Samsung-/LG-Paket.

## 6. Betrieb, Sicherung und Stoppen

```bash
sudo journalctl -u retrotv-stream.service -n 50 --no-pager
sudo journalctl -u retrotv-stream-export.service -n 30 --no-pager
sudo systemctl start retrotv-stream-export.service
sudo systemctl stop retrotv-stream.service
sudo systemctl start retrotv-stream.service
```

Die neue Datenbank liegt unter `/var/lib/retrotv-stream/stream.sqlite3`. Sicherung bei gestopptem Stream-Dienst (das eigene Live-TV läuft dabei weiter), z.B. mit root-rechtegeschütztem Archiv dieses Verzeichnisses plus `/etc/retrotv-stream/roots.json`. Exportierte Cover und Katalog liegen unter `/var/lib/retrotv-stream-export` und können aus RetroTV wieder aufgebaut werden. Sie belegen zusätzlichen Platz. Der Export lädt nichts aus dem Internet. Wenn bei der Installation ein Fehler auftritt, die eigenen Stream-Dienste stoppen, Logs prüfen und nicht die bestehende RetroTV-Installation zurücksetzen.

Zum Stilllegen des Stream-Angebots `sudo systemctl disable --now retrotv-stream.service retrotv-stream-export.timer` und die **nur dafür eingerichtete** Serve-Freigabe in Tailscale deaktivieren. Das Benutzerkonto und die Daten bleiben erhalten. Keine unbeteiligten Tailscale-Freigaben zurücksetzen.

## 7. Teststand

`python3 test_stream.py`: 8 HTTP-Integrationstests bestanden (Auth, CSRF, Pfade, Freigabe, Suche, Cover, Byte-Ranges/HEAD, isolierte Fortschritte/Merkliste, Widerruf, Sperre und geänderte Dateien). `python3 test_video.py`: erzeugtes MP4 mit H.264/AAC über authentifizierten HTTP-Stream von FFmpeg gelesen und ab Sekunde 2 dekodiert. Python-, JS- und Shell-Syntax geprüft. `test_browser.py` liegt für einen optionalen Browser-End-to-End-Test bei; in der Erstellungsumgebung blockierte Chromium den lokalen Aufruf mit ERR_BLOCKED_BY_ADMINISTRATOR. Keine echte Browser-Wiedergabe, kein Android-Build, keine systemd-Installation auf dem Mini-PC, kein WAN-/Tailscale-Lasttest durchgeführt. Für die Heimnetz-/Internetfreigabe deshalb zuerst die Schritte oben ausführen.
