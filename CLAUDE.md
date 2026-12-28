# Kachel Manager – Hinweise für Claude (Agent `kachel-manager-addon`)

Dieses Repo ist der **Kachel Manager**, ein Home-Assistant-Add-on und Fork von Tessera
(`MaxGramser/homeassistant_espscreen`, AGPL-3.0, Stand 0.4.98). Er verwaltet die **Kachel-Geräte** (Alpine Linux +
echod auf Tablets: Wohnzimmer-Tablet, Laufband-Display, später Fire). **Echte ESP32-Bildschirme bleiben beim
Tessera-Add-on**, das daneben in derselben Home-Assistant-Instanz läuft.

Ziel: Die Kachel-Firmware ideal und ohne Kompromisse an Home Assistant anbinden. Was heute über KI-Agents im Code
geändert wird, soll über die Oberfläche des Kachel Managers gehen.

`AGENTS.md` ist die Anleitung des Originals. Ihre Regeln zum Code (Katalog, Einstellungen, Editor, Kompatibilität)
gelten weiter. **Wo sie dieser Datei widerspricht, gilt diese Datei**: Branches, Releases, Versionen, Bench/Tests am
Gerät, GitHub-Signatur, Owner's machine.

## Zusammenarbeit (Kachel-Zentrale)

Der gemeinsame Stand aller Kachel-Projekte liegt in der Kachel-Zentrale (`~/kachel-zentrale`, Repo
`theoldphilip/kachel-zentrale`). Dort gelten `README.md` und `REGELN.md`.

- **Sitzungsbeginn:** `cd ~/kachel-zentrale && tools/gitk pull`, `LAGE.md` und `projekte/kachel-manager-addon.md`
  lesen, in `postfach/` nach Nachrichten an `kachel-manager-addon` sehen.
- **Nach jedem fertigen Schritt:** `projekte/kachel-manager-addon.md` aktualisieren, committen (Text beginnt mit
  `kachel-manager-addon:`) und mit `tools/gitk push` hochladen. Betrifft es andere: Nachricht ins Postfach (REGELN §5).
- **Uhrzeiten** immer mit `date '+%Y-%m-%d %H:%M'` ablesen, nie schätzen.
- Freigaben gibt nur Philip. Fehlt eine Berechtigung: Philip sagen, wo und warum, keine Umwege.

## Grenzen

- **echod** gehört `wohnzimmer-app` (`kachel`/`echod`) bzw. `laufband-app` (`kachel-a12`/`app`). Lesen nur über
  eine Wegwerf-Kopie im eigenen Scratchpad
  (`~/kachel-zentrale/tools/gitk clone --depth 1 --branch echod https://github.com/theoldphilip/kachel.git <scratchpad>/echod`).
  Wünsche an echod gehen über das Postfach.
- **Home Assistant:** nichts installieren oder ändern (REGELN §4). Das Add-on bindet Philip selbst ein.
- **Geräte:** kein Zugriff (SSH/adb).
- **Git:** `origin` = unser Fork, `upstream` = Original (nur lesen, Push gesperrt). Für GitHub immer
  `~/kachel-zentrale/tools/gitk` (z. B. `~/kachel-zentrale/tools/gitk -C ~/kachel-manager fetch upstream`).
  Das Token steht nie in diesem Ordner.

## Branches, Versionen, Prüfung

- Nur **`main`**. Jede Änderung auf einem eigenen Hilfsbranch (`kachel-manager-<thema>-<datum>`). GitHub lässt den
  Token in diesem Fork keine PRs anlegen, darum gilt (REGELN §2, Ausnahme Kachel Manager): Hilfsbranch pushen
  (`tools/gitk`), „Kachel check“ läuft bei jedem Push, Ergebnis mit
  `~/kachel-zentrale/tools/ghk checks kachel-manager <branch>`. Erst bei ganz grün per Fast-Forward auf `main` pushen,
  danach den Hilfsbranch löschen. Ist sie rot: nicht mergen.
- **Schlanke Prüfung** (zentrale, 20.11.): Ein neuer Push bricht den alten Lauf desselben Branches ab (`concurrency`).
  Ändert ein Push nur `CLAUDE.md`, `screen_manager/DOCS.md`, `screen_manager/README.md` oder Icon/Logo des Stores, läuft
  keine Prüfung (`paths-ignore`); so ein Branch darf nach grünen lokalen Tests auf `main`. **Vor jedem Push von Code die
  Tests lokal laufen lassen** (REGELN §5), rot wird nicht gepusht.
- **Eigene Versionsreihe** ab 0.1.0 in `screen_manager/config.yaml`. Eine neue Nummer nur nach Philips Okay. Unsere
  Abschnitte stehen oben im CHANGELOG als `## Kachel Manager x.y.z` (ohne Firmware-Nummer, damit Tesseras Werkzeuge sie
  nicht als ihre lesen). **Ab 0.1.17 auf Deutsch und ohne Verweis auf Tessera** in der Überschrift (Philip, 25.11.); ältere
  Abschnitte bleiben, wie sie sind. Die Release-Werkzeuge (`tools/release.py` usw.) sind noch die von Tessera.
- **Prüfen:** Python-Tests (`python -m unittest discover -s tests`) und der Editor (`cd web && npm test && npm run
  build`, dann `screen_manager/app/static` mit committen). Die Firmware-Teile (`components/`, `packages/`, C++-Tests,
  Firmware-Builds) gehören zu Tessera und werden hier nicht gebaut.

## Kachel Manager und Tessera

Was dieser Fork anders macht, steht an einer Stelle: `screen_manager/app/kachel.py` (Test: `tests/test_kachel.py`).

- **Erkennung:** Ein Kachel-Gerät meldet sein Postfach als ESPHome-Text **„Kachel inbox“** (in echod: Auswahl
  „Managed by: Kachel Manager“). Der Kachel Manager sucht nur diesen Namen, Tessera nur „Tile settings“. So nimmt
  keiner das Gerät des anderen.
- **Eigene Namen:** Ereignisse für Automationen heißen `kachel_*` (z. B. `kachel_show_alert`), die Layout-Sensoren
  `sensor.kachel_<node>`. Der Schlüssel `esp_screens_layout` der Export-Datei bleibt, damit ein Export aus Tessera
  hier importiert werden kann. Der Editor speichert im Browser unter `kachel-manager.*` statt `esp-screens.*`, weil
  beide Editoren unter derselben Home-Assistant-Adresse laufen.
- **Ausgeschaltet (ESP32 bleibt bei Tessera):** Firmware bauen und flashen, „Neuer Bildschirm“, Kopplung neuer
  Bildschirme mit Home Assistant, Firmware-Updates, Build-Server, `tessera_video`, das Nachziehen der YAML-Profile im
  ESPHome-Ordner. Der Server lehnt diese Anfragen ab (`kachel.refuse_esp`), der Editor blendet sie aus
  (`editor_features.esp_screens`). Kein Port 8098, kein USB/UART.
- **Gerät** (Schritt 2a): Unter Bildschirm-Einstellungen zeigt der Kachel Manager Updates, Akku und Bildschirm des
  Tablets aus dessen eigenen Entitäten und ändert sie über Home Assistant (`screen_manager/app/kachel_device.py`,
  `web/src/kachel/DevicePanel.vue`, Tests `tests/test_kachel_device.py`, `web/tests/kachel-device.spec.ts`). Nur was
  `SECTIONS` als änderbar nennt, und nur auf den Geräten des Tablets. Gefunden wird jede Zeile über den **Namen** der
  Entität in echod (`original_name`, z. B. „Night hours“ zu ObjectID `screen_night_hours`) und ihre Domain. Neue
  Entitäten erscheinen, sobald ihr Name in `SECTIONS` steht; was ein Gerät nicht hat, fehlt (Fire: kein Auto-Update).
  Tesseras eigene Bildschirm-Einstellungen blendet der Editor aus (`SettingsTab.vue`, nur mit `esp_screens`).
- **Kachel, nicht Tessera** (Philip, 18.11.): Wo die App von sich spricht, sagt sie „Kachel Manager“. Die Texte stehen
  in `tools/kachel_texts.json` (Englisch, Deutsch; `keep` = wo Tessera gemeint ist: ESP32-Teile, Tesseras Website).
  `tools/kachel_names.py` schreibt sie in die Übersetzungen; ein neuer Text mit „Tessera“ in keiner Liste lässt
  `--check` scheitern, dann entscheiden. Automationen heißen „Kachel: …“ (IDs `kachel_…`). Seitenleiste: Kachel-Zeichen
  (`web/src/kachel/KachelMark.vue`), Handbuch und Spende (PayPal) in `web/src/kachel/links.ts`, Tesseras
  Finanzierungs-Karte aus. Store-Icon/-Logo schneidet `tools/kachel_logo.py` aus echods Startbild.
- **Nichts an Tesseras Website** (Philip, 19.11.): `kachel.TESSERA_SITE = False` – keine Berichte, kein Feedback,
  keine Plugin-Likes/-Bewertungen/-Zählung. Der Server lehnt die Routen ab (`kachel.site_only`), die Sender
  (`feedback.py`, `reports.py`, `plugin_likes.py`) rufen `kachel.site_closed()` vor jeder Verbindung. Probleme meldet
  man auf GitHub (`kachel.ISSUES`, `web/src/kachel/IssueCard.vue`). Tesseras Tests dazu laufen mit
  `site_on_module()` aus `tests/kachel_esp.py`.
- **Keine Tessera-Plugins** (28.11., Philip): Tesseras Plugins sind ESPHome-C++ und laufen auf keinem Kachel-Gerät.
  `kachel.TESSERA_PLUGINS = False` → `core.plugins_enabled()` falsch: keine Plugin-Seite/-Reiter/-Katalog/-Kacheln/-Tippaktionen/
  -Bildschirmschoner-Teile, keine Routen `/api/plugins…`, keine Plugin-Schleifen; der Editor folgt `editor_features.plugins`.
  Der Code bleibt für Merges; Tesseras Tests schalten sie mit `plugins_on_module()` (`tests/kachel_esp.py`) an. Eigenes Kachel-Format später.
- **Knotenname** (19.11.): Alle Aktionen eines Geräts heißen `esphome.<node>_…`, `<node>` aus dem Sensor „Device
  name“. Kennt Home Assistant für diesen Namen keine `…_screen_message`, nimmt `kachel.message_node` die eine Aktion,
  die auf die letzten 6 Stellen der MAC des Geräts endet (Sicherheitsnetz, Haken in `server.py`: `screens`, `screen`,
  `inventory`).
- **Aus HA entfernen** (19.11., mit `fire-app`): Schreibt ein Gerät bei den Werkseinstellungen `remove` (oder
  `{"status":"remove"}`) in seine Inbox, ruft die Sync-Schleife einmal `Manager.remove_screen` (ESPHome-Eintrag samt
  Gerät weg). `kachel.wants_removal`, Test `tests/test_kachel_remove.py`. Das Gerät wartet bis 20 s auf den Abbruch.
- **Unter ESPHome oder der Kachel-Integration** (19.11., mit `kachel-verbindung-plugin`): `kachel.PLATFORMS =
  ('esphome', 'kachel')`. Registry-Abfragen über `kachel.ours(item)` (die Regel `PLATFORM_RULES` in
  `tools/kachel_names.py` setzt sie nach jedem Merge wieder ein), Ereignisse `kachel.screen_*` liest `server.py` als
  `esphome.screen_*` (`kachel.as_esphome_event`, Abos aus `KACHEL_SCREEN_EVENTS`), Aktionen gehen an die Plattform der
  Inbox (`kachel.NODE_DOMAINS`, `core.alert_service`), Config-Entries und Repair-Issues beider Plattformen. Nur noch
  `kachel`: `esphome` aus `PLATFORMS` streichen (Philips Wort).
- **Protokoll holen** (19.11., mit `fire-app`): Kein SSH auf weitergegebenen Geräten. Das Gerät bietet die Aktion
  `<domain>.<node>_log` mit Antwort (Eingabe `source` `echod`|`boot`, `offset`, `max` ≤ 64 KB; Antwort `{text, next,
  size}`, Geheimnisse schwärzt das Gerät). `screen_manager/app/kachel_log.py` holt in Stücken, Karte „Protokoll“
  (`web/src/kachel/LogPanel.vue`): Ende anzeigen, beide als eine Datei herunterladen. Nichts geht ins Internet.
  Tests `tests/test_kachel_log.py`, `web/tests/kachel-log.spec.ts`.
- **Kachel-Integration installieren** (19.11., Wunsch `kachel-verbindung-plugin`, Philips Weg): Kopie von
  `custom_components/kachel` aus `kachel-verbindung` in `screen_manager/app/ha_integration/kachel` (Stand
  `kachel_integration.SOURCE_COMMIT`; neue Version mit `tools/kachel_integration_copy.sh <commit>`). Einstellungen →
  Kachel-Integration schreibt den Ordner auf Knopfdruck ganz neu nach `/homeassistant/custom_components/kachel`, nur wenn
  er anders ist; Neustart nur anzeigen, nie selbst; kein Config-Entry. Tests `tests/test_kachel_integration.py`,
  `web/tests/kachel-integration.spec.ts`.
- **Seiten bleiben** (20.11., Fire-Test): `Manager.remove_screen` hebt vor `forget_inbox` die Seiten eines Kachel-Geräts
  nach MAC auf (`kachel_keep.keep`, Datei `/data/kachel_kept_pages.json`, höchstens 20); die Sync-Schleife gibt sie einem
  Bildschirm ohne Seiten mit derselben MAC einmal zurück (`kachel_keep.restore`). Test `tests/test_kachel_keep.py`.
- **Kachel-Version und Gerät** (20.11., Philip): Statt Tesseras Firmware-Nummer und ESP32-Board zeigt der Editor
  (Seitenleiste, Übersicht) `screen['kachel']` = Kachel-Version und Gerät aus echods Sensoren „Kachel version“/„Kachel
  board“ (`kachel_board.py`, `DEVICES`: fire8, a12s, gta3xl). Tests `tests/test_kachel_board.py`,
  `web/tests/kachel-board.spec.ts`.
- **Redesign** (20.11., Philip „perfekt!“ zum Entwurf): Kachel-Aussehen nach `design/` der Zentrale in
  `web/src/kachel/kachel-theme.css` (nach `app.css` geladen, nur Farben/Ecken/Abstände; Türkis `#2BB3A3`, runde Tasten,
  Karten). Tesseras Dateien bleiben möglichst unverändert. Ohne `ESP_SCREENS` kein ESPHome-Update und keine wartenden
  Profile im Inventar (`server.py`). Weitere Schritte: Übersicht, Reiter je Gerät, Gerät als Kartenmenü, Suche über alles.
- **Funktionen** (20.11., mit `fire-app`, Protokoll `functions` v2): Reiter „Funktionen“ (`web/src/kachel/FunctionsPanel.vue`),
  gespeichert je Inbox in `/data/kachel_functions.json` (`kachel_functions.py`, `clean` prüft wie das Tablet). Die
  Sync-Schleife schickt `{"op":"functions",…}` in der Sitzung einmal je Hello und bei Änderung, nur bei Hello-Wort
  `functions` (kein Board entscheidet; W6 P0 14.12.: ein Kachel-Gerät mit `functions` ohne Seiten bekommt
  einmal leere Seiten, `kachel_sources.give_pages`, damit die Sitzung bestätigt ist; das hello sagt weiter `empty`); `{"op":"presence","present"}` nach dem Hello, bei Änderung und spätestens alle 60 s. Präsenz-Sensoren
  wecken die Schleife (`watched_entities`). Tests `tests/test_kachel_functions.py`, `web/tests/kachel-functions.spec.ts`.
- **Vor dem Schalten nachfragen** (20.11., Philip): je Kachel Tesseras `guard: "confirm"` (sonst nur Schloss) für
  `kachel.CONFIRM_DOMAINS` (Server `core.validate_layout`, Editor `web/src/kachel/confirm.ts`, Zeile im Kachel-Dialog).
- **Redesign Runde 2** (20.11.): Seiten einzeln mit Reitern, Bibliothek rechts (`.kachel-work`), dunkle Vorschau nach „Theme
  mode“ des Tablets (`kachel_board.info` → `theme`), Kachel-Zeichen statt Tessera-Logo (`TesseraMark.vue`), „Geräte“ statt
  „Bildschirme“ (`tools/kachel_texts.json`; doppelte Texte setzt `kachel_names.py` per Pfad).
- **Wer klingelt?** (22.12., Stufe 2): `kachel_faces.py` steht zwischen den Tablets und dem Gesichter-Dienst im Haus.
  Adresse und Schlüssel in `/data/kachel_faces.json` (0600, Karte `web/src/kachel/FacesCard.vue`), leer = aus. Fragen
  `faces` {age}, `face_name` {id, name}, `face_drop` {id}; nur Gesichter des letzten Klingelns, nur solche, die genau
  diesem Gerät angeboten wurden. Dienst weg = leere Antwort. Nie Namen, IDs, Bilder, Adresse oder Schlüssel ins Log; ein
  Name löst nichts aus. Tests `tests/test_kachel_faces.py`, `web/tests/kachel-faces.spec.ts` (Ersatz-Dienst).
  „Wer war das?“ (1.0.27, Wunsch 28.12.): Seite `#/faces` (`FacesView.vue`, `FacesLink.vue`, `faces.ts`) mit allen offenen Gesichtern,
  Routen `/api/kachel/faces/open`(`/{id}`, `/{id}.jpg`); Bilder nur durchgereicht, `no-store`, nichts gespeichert.
  Handy-Nachricht (1.0.28): Ereignis `kachel_faces_check` {seconds, request_id} → `kachel_faces_open` {ok, new, waiting, request_id};
  nur Zahlen, nur auf Frage.
  „Wer war da?“ (1.1.0, Wunsch 28.12.): `rings`/`keep_rings`, Route `/api/kachel/faces/rings` (GET, PUT {on}), `RingList.vue`; die Liste
  führt der Dienst (`/klingeln`), 404 = zu alt (`can: false`). Hier wird nichts davon gespeichert.
- **Sicherung** (1.1.0, Wunsch 28.12.): `kachel_backup.py`, Karte `BackupCard.vue`, Dateien in `/data/kachel_backups/`, Schalter in `kachel_backup.json`. Einspielen geht über
  dieselben Wege wie Speichern im Editor (`manager.save`, `clean`, `kachel_settings.change`); vorher immer Art `before`, ohne die wird nichts angefasst.
  `NEVER` (Zugänge, Mikrofon, Update-Kanal) stellt nie eine Sicherung um; `ONE_DEVICE` bleibt beim Ziel. Anderes Raster: `plan` → Seite rechnet mit `adaptGrid`.
  Neue Funktion mit eigener Datei je Gerät: in `of_device` und `HOW` nachtragen. Tests `tests/test_kachel_backup.py`, `web/tests/kachel-backup.spec.ts`.
- **Gerätewächter** (1.1.0, Wunsch 28.12.): `kachel_watch.py` (`Watch`, `look`, `loop`, `/data/kachel_watch.json` merkt sich, was gesagt wurde),
  Routen `/api/kachel/watch` (GET, PUT) und `/test`, Karte `WatchCard.vue`. Aus, bis ein Handy gewählt ist; ruft nur `notify.mobile_app_…`.
  Tests `tests/test_kachel_watch.py`, `web/tests/kachel-watch.spec.ts`.
- **Mehr Warmwasser** (23.12., mit `echo-app`): `kachel_hot_water.py`. Kachel auf Register 40698 von `nibe_heatpump`
  bekommt `x.hw` = `{"status","minutes"}` aus 31079 und 40226 derselben Pumpe, erkannt an der Registernummer. Nur lesen;
  `minutes` fehlt, wenn nicht lesbar. Test `tests/test_kachel_hot_water.py`.
- **Entfernen über Ereignis** (23.11., Laufband-Befund): `kachel_remove.py` – ein Gerät fragt per Inbox `remove` **oder** per
  Ereignis `esphome.screen_remove`/`kachel.screen_remove` (Daten: `device_id` von HA, `mac` vom Gerät); entfernt werden alle
  Einträge seiner MAC (ESPHome, Kachel, Bluetooth-Rest), Seiten vorher aufgehoben. `kachel_removing` vergisst die Inbox, sobald
  sie nicht mehr `remove` sagt. Test `tests/test_kachel_remove.py`.
- **Quellen der Spezialanzeige** (24.11., mit `fire-app`/`laufband-app`, SCHRITTE A1): `kachel_sources.py`. Das hello sagt
  `kind` (`special`/`tiles`), Wort `sources`, Liste `sources` [{key, name{de,en}, domains, device_class, required}]
  (`page_delivery.Sender.kachel`). Wahl je Inbox und nach MAC in `/data/kachel_sources.json`; die Sync-Schleife schickt
  `{"op":"sources","sources","names","room"}` (`room` immer, leer `""`, sonst Bereich des Geräts) und
  `{"op":"source_state","key","state","unit"}` (nach hello, bei Änderung, ≤60 s). Knöpfe: Ereignis `screen_source`
  {key, action} → `ACTIONS` je Domain. Editor: Reiter „Quellen“ (`web/src/kachel/SourcesPanel.vue`) statt Seiten/Plugins bei
  `screen.kachel_kind == 'special'`. `presence` trägt `battery_low` (Akku am Gerät des Präsenz-Sensors,
  `kachel_functions.battery_low`). Tests `tests/test_kachel_sources.py`, `web/tests/kachel-sources.spec.ts`.
  Alles in der Sitzung braucht eine bestätigte Seiten-Revision (`Sender.confirmed`): eine Spezialanzeige ohne Seiten bekommt darum
  einmal ein leeres Seiten-Dokument (`kachel_sources.give_pages`, 0.1.16, Laufband-Test 25.11.). Quellen ohne device_class
  (Puls, `heart_rate`) bekommen in der Auswahl die passenden zuerst (`kachel_sources.LIKELY`: Einheit/Wörter, 0.1.17). Ab 0.1.18
  sortiert `kachel_sources.score` jede Auswahl nach den Wörtern des Quellen-Namens, Grenze 1000, Gewähltes immer dabei;
  `view` meldet `online` (Editor: „gerade nicht verbunden“ statt „neuere Version“); `passing` drosselt vorübergehende Warnungen.
- **Begriffe** (Zentrale, 24.11.): **Kachel OS** = Firmware + **kacheld** (früher echod). Neue Texte nutzen sie; alte nebenbei.
  Protokoll-Quelle heißt `kacheld` (`kachel_log.SOURCES`); ein Gerät vor fire-app @16c8a61 wird mit `echod` gefragt (`OLD_NAMES`).
- **Feinschliff Redesign** (24.11., 0.1.13): Kachelform wie kacheld (Symbol oben links, Name/Zustand unten links, an = Schimmer),
  Kachel-Dialog unten in der rechten Spalte (`.body:has(> .work.kachel-work) > .drawer`), alles in `kachel-theme.css`. Weitere
  „Gerät“-Texte in `tools/kachel_texts.json`; Englisch bleibt, wo Tesseras Tests den Wortlaut prüfen.
- **Geräte ohne Inbox** (25.11., Laufband-Test, Philip): `kachel_bare.py` – jedes Kachel-Gerät (Plattform `kachel`, oder
  `esphome` mit Sensor „Kachel board“; nie ein ESP32) ohne Bildschirm dieser App erscheint als `kachel:<device_id>`
  (`kachel_kind` special, `kachel_bare`) im Inventar; `Manager.screen` findet es für Gerät/Protokoll/Funktionen/Quellen, die
  Sync-Schleife nie. Meldet es die Inbox, übernimmt `kachel_bare.adopt` Funktionen und Quellen. Test `tests/test_kachel_bare.py`.
  Der Eintrag braucht ein `source_grid` (ohne zeigt der Editor keine Reiter, 0.1.14); `web/tests/kachel-bare.spec.ts` öffnet genau
  den Eintrag aus `web/tests/kachel-bare-entry.json`, den `test_kachel_bare` gegen den Server prüft.
- **Installer, Spur K** (27.11., Plan `kachel-installer-tool`, „los“ von `zentrale`): `kachel_installer.py` liest
  `install-profile.json` (+ `.sig`, Base64 Ed25519) aus dem Spiegel `/homeassistant/www/kachel/` (Kanäle `latest/download`, `download/dev`),
  prüft mit `KEYS` (fest im Code), `check` (Format v1, Erlaubt-/Nie-Liste `ALLOWED`/`NEVER`), Dateien erst nach size+sha256; `files.url` relativ zum Profil-Ordner, `..` erlaubt, nach realpath nur innerhalb des Spiegels, kein `/`-Anfang, `\`, NUL, `%`, leere Teile (`relative_url`, Klarstellung 27.11.)
  (`/api/kachel/installer`, `…/{channel}/file/{name}`). Editor: `#/install` (`web/src/kachel/InstallerView.vue`, `installer.ts`
  `comparePit`), Odin lesend in `odin-readonly.ts` über `@lineageos-infra/libmjolnir` 0.7.4 (PIT); ein Test verbietet dort
  jeden Schreibaufruf. Tests `tests/test_kachel_installer.py`, `web/tests/kachel-installer.spec.ts`.
  **Stufe 2 Schreiben** (02.12., nach W4-Probelauf am neuen T510): nur `odin-write.ts` schreibt – liest die PIT in derselben Verbindung neu,
  `installer.writePlan` erlaubt nur `ALLOWED`, nie `NEVER`/Profil-`never`, genau `ORDER` (gta3xl CACHE→VBMETA→BOOT, boot zuletzt), Dateien
  mit Größe+sha256 im Browser (`fileMatches`); seit 0.3.9 nur der Heimdall-Ablauf (unten), keine Schreibfunktion von libmjolnir; nie `flashPit`,
  `eraseUserdata`, rohe Sends (Test liest die Datei). Seite: erst nach passendem Probelauf + allen `confirm` + letzter Frage.
  Test `web/tests/kachel-installer-write.spec.ts`. Schreiben am Gerät nur auf Philips Wort.
  **Laden vorab** (0.3.7, T510-Abbruch 02.12.: boot.img über Nabu-Casa-Ingress „Connection lost“): eigener Schritt „Dateien laden und
  prüfen“ vor dem letzten Klick (`installer.downloadFile`: bis 3 Versuche, Fortsetzung mit HTTP-Range, sonst neu; Größe+sha256),
  „Installieren“ erst danach. Meldungen nach Phase: Ladefehler/Fehler vor der ersten Partition = „nichts geschrieben“; „Bootloader?“
  nur, wenn das Gerät beim Schreiben ablehnt (mit „schon geschrieben“). Datei-Route liefert Range (206, Test `FileRange`).
  **Ein Handshake je Download-Modus** (0.3.7, T510 02.12.: nach dem Probelauf „unable to receive packet“): `odin-link.ts` macht den
  Odin-Handshake nur beim ersten Kontakt mit einem USBDevice der Seite, danach `transport.connect` ohne Handshake (wie Heimdall
  `--resume`); libmjolnir `initialize()` macht ihn sonst immer. Seit 0.3.12 schreibt die Seite nie auf dem Gerät des Probelaufs, sondern
  nur nach neu betretenem Download-Modus mit frischem Handshake (siehe unten). Test `web/tests/kachel-odin-link.spec.ts`.
  **Diagnose** (0.3.8, T510 02.12.: CACHE brach am Ende von Sequenz 2 mit „response types differ“ ab): `odin-link` liest an der
  USB-Schicht mit (`wire.sent`, `wire.last`, nur lesend; libmjolnir loggt ein Paket vor dessen Bytes); `WriteFailed` trägt `partial`
  (> 64 KiB der Partition gesendet) und `answer` (`describeAnswer`: Typ + erste Bytes). Seite: „zum Teil geschrieben, BOOT unverändert“
  bzw. bei BOOT „im Download-Modus bleiben“; „Bootloader?“ nur bei Ablehnung gleich zu Beginn. Nach einem Abbruch zeigt ein Samsung
  „An error has occurred while updating the device software“ (Merker, weg nach einem vollständigen Flash) – die Meldung nennt den Weg zurück.
  **Heimdall-Ablauf** (0.3.9, T510 13.12.: Heimdall 2.0.2 schrieb `cache-sparse16.img`, libmjolnir bestätigte das Ende der letzten Sequenz und
  wartete dann 15 s vergeblich auf das Sitzungsende): `odin-heimdall.ts` baut Heimdalls Pakete byteweise nach (BridgeManager.cpp
  BeginSession/SendFile/EndSession, FlashAction.cpp) und schickt sie über libmjolnirs Transport. Eine Sitzung: Begin, TotalBytes einmal
  (Summe aller Dateien), PIT lesen (libmjolnir), alle Dateien, **ein** EndSession, dann Reboot. FlashPart kündigt die aufgefüllten Teile an,
  End nennt die echten Bytes; Wartezeit je Antwort wie Heimdall (`patience`: 6 × Zeitgrenze + Pausen), Sitzungsende nach dem Schreiben
  120 s. `odin-write.ts` ruft keine Schreibfunktion von libmjolnir mehr (Test liest die Dateien). Tests `web/tests/kachel-odin-heimdall.spec.ts`
  (mit Bootloader-Attrappe `web/tests/helpers/odin-fake.ts`).
  **Späte leere Transfers** (0.3.10, T510 13.12.: 0.3.9 schrieb alle drei Bereiche, EndSession blieb ohne Antwort): Heimdalls ZLP
  (100 ms) bricht libusb bei Zeitablauf ab; WebUSB kann einen Transfer nicht abbrechen, libmjolnirs `timeoutPromise` wartet nur nicht
  mehr – das ZLP kommt später an, nach dem letzten End also vor dem EndSession. `HeimdallSession.dropStray` nimmt ein noch wartendes
  „after“-ZLP vor dem nächsten Paket zurück (`odin-write` `takeBack`: releaseInterface+claimInterface, sonst transport close+connect),
  „before“-ZLPs bleiben (gleicher Platz wie bei Heimdall); Protokoll nennt jedes späte ZLP. Seite: `phase` `unconfirmed` (Text
  `write.unconfirmed`), wenn nur das Sitzungsende fehlt.
  **Nie Resume beim Schreiben** (0.3.12, T510 13.12.: mit 0.3.11 lief das Schreiben trotzdem per Resume – Abstecken nicht erkannt bzw. nicht
  abgewartet): `odin-write` öffnet mit `openLink(usb, log, true)`: Gerät mit Sitzung auf dieser Seite (`hadSession`) → `NeedsFreshMode`,
  nichts gesendet; Handshake ohne Antwort → `NeedsFreshMode` (der Bootloader nimmt im selben Download-Modus keinen zweiten Handshake an,
  T510 02.12. – frischer Handshake = frischer Download-Modus). Seite: `modeState` here/away/back aus `navigator.usb.getDevices()` (jede
  Sekunde) + connect/disconnect; „Installieren“ erst bei away/back, nimmt das neue Gerät aus der Liste oder den Browser-Dialog, nie
  `trialUsb`; Schritte aus `leave_mode` + `mode_entry`. Probelauf-Ergebnis bleibt; PIT wird in der Schreibsitzung neu geprüft. Protokoll
  „fresh handshake …“/„resume …“ (Resume nur noch beim Probelauf). **Am T510 bestätigt** (zentrale 14.12.): Probelauf → Download-Modus neu → Installieren mit
  frischem Handshake, Sitzungsende bestätigt, Tablet startete selbst neu. Ursache der 0.3.9–0.3.11-Fehler war also das Resume (Hypothese B).
- **Symbol in der Seitenleiste** (28.11., Philip: Entwurf A): `panel_icon: kachel:mark`. HA zeichnet nur `mdi:` oder ein per Frontend-Modul
  angemeldetes Icon-Set (`window.customIcons`); das Modul `kachel-icons.js` liefert die Kachel-Integration ab 0.7.0 (`icons.py`). Die Pfade
  macht `tools/kachel_sidebar_icon.py` (Entwürfe und Vorschau in `design/seitenleiste/`). Ohne geladene Integration bleibt das Symbol leer.
- **Gesundheit und Dauertest** (28.11., F1/F2 von zentrale, Philip „baue alle features ein“): `kachel_health.py`, Karte „Gesundheit“
  unter den Geräte-Einstellungen (`web/src/kachel/HealthCard.vue`, `health.ts`). Läuft seit („Last boot“), Ausfälle/Neustarts der letzten
  7 Tage aus der HA-Historie (`state_changes` von „Last boot“, sonst der Inbox; nur lesend, je Gerät höchstens einmal pro Minute), Akku,
  WLAN, Version/Kanal. Testversion (Kanal `dev` oder `-b`): „seit X ohne Ausfall“, ab `READY_HOURS` (24) „bereit für stable“ – nur ein
  Hinweis. Route `/api/screens/{inbox}/kachel/health`. Tests `tests/test_kachel_health.py`, `web/tests/kachel-health.spec.ts`.
- **Hinweise an ausgewählte Geräte** (28.11., F4, Philip 22:34 „Ja, Auswahl im KM“): `kachel_notices.py`. Ereignis `kachel_notify`
  (kind/tag doorbell|mailbox|parcel, sonst other; title, message, icon, camera, seconds, chime) → je Kachel-Gerät (mit Inbox oder
  `kachel_bare`), dessen Auswahl die Art enthält, `<domain>.<node>_notify` bzw. mit Kamera `_notify_picture` und einer kurzlebigen
  Adresse von `kachel.camera_link` (Integration 0.8.0; ohne sie nur Text). Auswahl je Tablet-Gerät in `/data/kachel_notices.json`,
  anfangs leer. Karte „Hinweise“ (`web/src/kachel/NoticesCard.vue`). HA-Automationen bleiben (Umstellung mit G3). Tests
  `tests/test_kachel_notices.py`, `web/tests/kachel-notices.spec.ts`.
- **Kachel-Zeichen auf Kacheln** (28.11., F3, mit `fire-app`): `kachel.ICONS` (`kachel:mark|duo|tablet`) gelten als Icon-Namen
  (`tile_icons.known`) und gehen als Text statt Codepoint ans Gerät (`tile_icons.carried`). Angeboten nur, wenn das hello das Wort
  `kachel_icons` trägt (`screen['kachel_icons']`); Editor `web/src/kachel/marks.ts`, `MarkIcon.vue`, Gruppe in `IconChoices.vue`.
  Die Vorschau-Kachel (Tesseras Renderer) zeichnet das Zeichen nicht, sie zeigt das automatische Symbol. Test `web/tests/kachel-marks.spec.ts`.
- **Antwort immer anfragen** (29.11., Befund `fire-app`): `HomeAssistant.send` ruft `screen_message` auch ohne `respond` mit
  `return_response`, sobald die Aktion antworten kann (`self.responses`), und verwirft die Antwort. Ohne wartet aioesphomeapi 30 s
  („did not answer in time“), bei Kachel-Geräten wie bei Tessera-ESPs ab 0.2.49. Test `tests/test_kachel_answer.py`.
- **Kachel light** (30.11., Paket 3 von `zentrale`, Wünsche `fire-app`): Board `light` = kacheld als Android-App (SM-X130).
  `kachel_board.DEVICES['light']` = „Kachel light“, `APP_BOARDS`; `info()` trägt dann `app: True` (sonst kein Feld, Fire/Laufband/
  Wohnzimmer unverändert). `kachel_device.NOT_ON_APP` (Kanal, anderer Slot) fehlen, Abschnitt Updates `app` → Hinweis APK;
  Gesundheit `app` (Kanal leer, Hinweis Akku/WLAN); Protokoll nur `kacheld`; Entfernen-Hinweis „Tablet bleibt Android“. Texte
  `editor.kachel_light.*`. Tests in `test_kachel_board/_device/_health`, `web/tests/kachel-light.spec.ts`. Integration 0.8.2 @4d527ae.
- **Wohnzimmer als Basis-Board** (14.12., Spur W5, Basis N5 von `wohnzimmer-app`): Der T510 meldet sich mit echod 4.0.0-b1 als
  `_kachel._tcp`, Board `gta3xl`, „Screen layout“ `1920x1200 4x3 standard`. Was das Gerät meldet, gilt immer. Meldet es nichts (offline,
  vor dem ersten Verbinden), zeichnet der Editor es als sein Board statt als kleinsten Bildschirm: `kachel_board.SHAPES` (fire8, a12s,
  gta3xl), Board aus dem Sensor oder aus dem `model` der HA-Geräteregistrierung (`MODELS`, z. B. „(SM-T510)“; `core.kachel_shape`,
  `kachel_bare` statt fest 1600×720). Geräteeinstellungen: `kachel_device.SECTIONS` passt (gleiche Namen wie 2.6.1); die
  Wohnzimmer-Zeilen (Kalender, Auto, Haustür) sind am Gerät, keine HA-Entitäten. Annahme durch die Integration: 0.8.3 @af0d72a
  (`kachel-verbindung` Branch `gta3xl`, `gta3xl` in `SUPPORTED_BOARDS`, nur über `_kachel._tcp`) mit `tools/kachel_integration_copy.sh` kopiert. Installer: Kasten „Samsungs
  Wiederherstellung“ nach dem Schreiben (Samsung-USB 04e8 und CACHE im Plan, `installer.samsungRecovery`; Wunsch `wohnzimmer-firmware`),
  Kasten „wieder im Download-Modus“, wenn nach „Fertig“ ein neues Download-Gerät erscheint. Tests `tests/test_kachel_board.py`,
  `web/tests/kachel-installer(-write).spec.ts`.
- **Sitzung nach Update neu** (14.12., T510 b3 → b4 in 0,12 s: der KM hielt die b3-Sitzung, keine Seiten, keine Funktionen):
  Ein Gerät ohne Seiten, dessen Inbox „Ready for tile configuration“/„Resend needed“ sagt, nachdem sie die Sitzung zeigte, bekommt ein
  neues hello (`Manager.fresh_again`, `held`). „Kachel version“ gehört zur Gerätekennung (`core.NAME_KACHEL_VERSION`,
  `screen['kachel_version']`, `page_capabilities.identity`), weil „Screen firmware“ bei jedem Kachel-Release 0.60.0 bleibt.
  Test `tests/test_kachel_fresh_session.py`.
- **W6 P2 Pakete, Fragen** (15.12., mit `wohnzimmer-app`): `parcel_feed.py` – Kachel eines Sensors mit Attribut `parcels` trägt
  `x.parcels` (nur bei Hello-Wort `functions` oder Vorschau). `kachel_ask.py` – Ereignis `screen_ask` {id, what, args (Objekt oder JSON-Text)}
  → `{"op":"answer",id,what,ok,data|error}` in der Sitzung; `live` (MJPEG-Link, ohne entity: Kamera der letzten `kachel_notify`),
  `picture` (JPEG-Rezept-Link); nur Entitäten der eigenen Seiten oder `alert_cameras`. Ab 0.3.29 `todo` {source} → `{items:[{uid,summary}]}`:
  offene Einträge (needs_action) der To-do-Liste, die für eine angebotene Quelle gewählt ist, die letzten 31, ≤ 3400 Bytes; Fehler `source`/`entity`. Tests `tests/test_parcel_feed.py`, `tests/test_kachel_ask.py`.
- **Klingelbild** (16.12., 0.3.34, Fehler am T510 „picture refused (entity)“): `kachel_ask.may_show` lässt auch `own_cameras` durch –
  Kameras (camera/image) einer gewählten Quelle und die Kameras auf demselben HA-Gerät wie `functions.notices.doorbell`; `picture` nimmt wie `live` auch `source`. Ab 0.3.35 (404 am T510: der KM hat keinen LAN-Port, `link_base` zeigt auf Tesseras :8098)
  kommen Standbild/Livebild einer `camera.*` über `kachel.camera_link` (`ha_link`, 300 s/600 s), alter Weg nur ohne die Aktion. Tests `DoorbellCamera`,
  `HomeAssistantLinks`
  in `tests/test_kachel_ask.py`.
- **Bildlinks über HA** (16.12., 0.3.36, Philip „B“, Format von `kachel-verbindung-plugin`, Postfach `…-picture-link.md`): `kachel_proxy.py` –
  Links des Bild-Ports eines Kachel-Geräts (`is_kachel`) gehen mit der eigenen Adresse `http://<Hostname>:8098/camera/<token>.<suffix>` an
  `kachel.picture_link` {urls ≤ 64, seconds 5–3600} (Integration 0.8.4 @66a9833, Talk ab 0.8.5 @93758d4, KM 0.3.38) und kommen als `<HA>/api/kachel/picture/<zufall>.<suffix>` zurück;
  eine eigene Abfrage (`?fit=contain`) wird hinten wieder angehängt. Wege: Fotos (`kachel_ideas.photos`), Cover/Rückweg in `kachel_ask`, Kamera-
  Kacheln und Streams (`picture_service.answer`), Livebild (`kachel_ask.live`: eigener Livestream statt `camera_link`-Strom – HAs Standbild-Strom
  bringt bei der Doorbird ~1 Bild/23 s, Kopf `boundary=--frameboundary`, Teile an `--frameboundary`; T510 hing bei „Verbinde mit Haustür…“). Ab 0.3.37 auch Alarm-Kamerabild (`alert_images`), Klingel-Stream (`doorbell_link`), Talk (`doorbell_talk`, POST `…/camera/<token>/talk`, Integration 0.8.5 → `<HA>/api/kachel/picture/<zufall>.talk`) und Anruf-Links `l`/`tk` (Test `Doorbell`). `is_kachel` (0.3.39): `Manager.screen` trägt kein `kachel`/`kachel_kind` (nur die Editor-Kopie), daher auch Inbox-ID `…_kachel_inbox` oder `kachel_version`. Ohne die Aktion: alter Weg. Tests `tests/test_kachel_proxy.py`, `test_pictures` (Kachel-Gerät).
- **W6 P3 Kalender** (15.12., 0.3.24): `x.cal.c` trägt für Kachel-Tablets (`functions`) je Kalender `[Farbe, Name, Entität]`
  (`calendar_feed.card(entities=…)`), ESP-Bildschirme weiter `[Farbe, Name]`.
- **W6 P4 Quellen** (15.12.): `kachel_sources.VERBS` (turn_on/off, open/close/stop, lock/unlock, select mit `value` aus `options`, ab 0.3.23 `temperature` für climate mit
  `value` als Zahl in min_temp…max_temp; `loop` arbeitet die Tasten der Reihe nach ab),
  `STATE_ATTRS` → `source_state.a`, To-do-Quelle → `source_state.x.todo` (`extras_of`; `sync_todos` abonniert Quellen-Listen). Lock hat kein
  `toggle`. Reiter „Quellen“ auch bei `kind: tiles`, sobald angeboten (`screen['kachel_sources']`, `ScreenView.vue`).
- **Funktionen-Layout v2a** (15.12., 0.3.25, Philip wählte Entwurf v2a aus `~/Bilder/km-entwurf/`): `FunctionsPanel.vue` = Themen links
  (presence, controls, notices, warnings, night, keys) mit Status in Klartext (rot „Nicht eingerichtet“), rechts nur das gewählte;
  Klarnamen, Entität klein grau; ein Balken speichert Funktionen, `kachel_notices` (Schalter „Hinweis“ je Art, vorher Karte unter
  Gerät – `NoticesCard.vue` wird nicht mehr eingebunden) und Quellen (`SourcesPanel.vue` `embedded`, nur Tablets mit Seiten; Spezialanzeige
  behält den Reiter „Quellen“). Datenformate unverändert; Test „keeps every stored setting“ in `web/tests/kachel-functions.spec.ts`.
- **Wegzeit über OSM, Tablet-Einstellungen in Funktionen** (15.12., 0.3.27, Philips Entscheidung): `kachel_geocode.py` – Adresse → Koordinaten
  über Photon (`photon.komoot.io`, ≤ 1 Anfrage/s, User-Agent `kachel-manager/<version>` aus dem CHANGELOG, nur die Adresse, kein Standort),
  Treffer dauerhaft in `/data/kachel_geocode.json` (höchstens 500), Fehlschläge 1 Tag im Speicher; `travel`: `to` schon „lat,lon“ (T510 geokodiert selbst über
  Nominatim) → direkt Waze, dann Google; sonst Waze mit den Photon-Koordinaten, dann den Text-Weg, dann Google. `FunctionsPanel` zeigt `turn_pages_with` (Bedienung), `off_when_the_room_is_empty` und
  `screen_off_when_nobody_is_near` (Anwesenheit; in echod eine Zahl 0–60 min, `SECTIONS` sagt jetzt `number`) und speichert sie per POST
  `…/kachel/device` mit dem Balken; `DevicePanel` blendet sie aus (`IN_FUNCTIONS`).
- **Extras** (15.12., 0.3.28, Philip: jede neue Idee einzeln abschaltbar; Format mit `wohnzimmer-app`): `kachel_extras.IDEAS` (Idee,
  Unterpunkte) + `EXTRAS` in `FunctionsPanel.vue` + Texte `editor.kachel_functions.extras.<idee>.*` – eine neue Idee ist je ein Eintrag.
  Gespeichert in `functions.extras` nur, was aus ist; ans Gerät (`kachel_functions.going`) nur bei hello-Wort `extras` und nur die Ideen der
  hello-Liste `extras` (`kachel_sources.hello` → `offered[inbox]['extras']`, Editor `screen.kachel_extras`), ausgeschrieben
  `{idee: {on, unterpunkt…}}`; Idee aus → Unterpunkte aus. Test `tests/test_kachel_extras.py`.
- **Ideen-Build** (15.12., 0.3.30, Philip 20:14 „alle Ideen in einem Build“; Formate mit `wohnzimmer-app` für 4.0.1-b13, Postfach
  `…-ideen-formate.md`/`…-ideen-formate-antwort.md`):
  - `kachel_extras.IDEAS` hat 14 Ideen, `VALUES` die Zahlen-/Zeitwerte (`functions.extra_values`, nur gesetzt und ≠ Standard; ans Gerät nur für angebotene Ideen).
  - `functions.photo_folder` (media-source, bleibt im KM).
  - Quellen-Verben: `add_item`/`complete` (todo); `plan` „YYYY-MM-DDTHH:MM|soc“/`plan_clear` an einem `select` von `evcc_intg` → `evcc_intg.set/del_vehicle_plan`.
  - `source_state.x.plan` aus `<ladepunkt>_effective_plan_time/_soc`; fehlt, solange der Zeit-Sensor aus ist.
  - `MAX_SOURCES` 32, `sources`-Nachricht ≤ 3600 Bytes (Namen gekürzt, sonst weg).
  - `kachel_football.py` (1.0.7, Philip 23.12.): Ask `football` {} → {match: {state soon|live|over, home, away, kickoff (UTC), score|null, league}|null,
    seconds}; Fehler `no_source` ohne Verein (`functions.football_team` {id, name}, bleibt hier) oder mit ausgeschaltetem Extra `football`. Quelle
    OpenLigaDB ohne Schlüssel, nur die Vereinsnummer geht hinaus. Vereine: `/api/kachel/football/teams`. Tests `tests/test_kachel_football.py`.
  - `kachel_settings.py` (1.0.25, Wunsch 28.12.): alle Einstellungen des Geräts. Hello-Merkmal `settings`, Aktionen `<knoten>_settings`(`_set`), Ereignis
    `esphome.screen_settings`. Das Gerät ist die Quelle, hier wird nichts gespeichert. Web: `allSettings.ts`, `AllSettings.vue`, `SettingLine.vue`, Suche in `SettingsTab.vue`.
  - `kachel_moments.py` (1.0.8, Philip 24.12.): „Morgen und Raum“ (`functions.moments`, Einstellungen bleiben hier). Nur an Geräte mit hello-Merkmal
    `moments`: Nachricht `{"op":"moments",…}` bei Änderung und alle 60 s (Gerät vergisst sie nach 150 s; Aufbau im Kopf von `tessera/moments_kachel.go`).
    Der Kachel Manager entscheidet (Anwesenheit, Termine, Feuchte, Musik), das Gerät zeichnet. Asks `moments` {do: music_stop|air_start}. Gemerkt in
    `/data/kachel_moments.json` (heute gezeigt, normale Feuchte). Lüften von selbst (1.0.23, Wunsch 28.12.): je Feuchtephase bis `AIR_RUNS` Läufe,
    `AIR_AGAIN` Pause, Schluss bei Fehler oder vorzeitigem Aus (`Air.due`).
    `weight` (1.0.24, Wunsch 28.12.): je Person `weight`/`goal`, ab 1.0.26 die Veränderung seit dem letzten Wiegen (`change`) aus den Stundenwerten der Langzeitstatistik (`last_time`, `weight_view`); Anzeige ab Echo 0.1.1-b9. Auch über das Ereignis `kachel_config` (Feld `moments`). Tests `tests/test_kachel_moments.py`.
    1.1.0: Verlauf (`weight.curve`, Frage `moments` {do: "weight"} → `weight_curve`, nur neue Werte zählen als Wiegen) und Hinweis `power` (`night_power`, 0–5 Uhr gegen
    den Median der 14 Nächte davor, Stundenstatistik), nur an Geräte mit Merkmal `moments_power`.
    Früher Dienst (1.0.9): `early_shift` schickt `"early":true`, das Gerät hebt seine Nacht auf (Töne bleiben aus); Radio und Lüftung bleiben gesperrt.
    Restzeit (1.0.10): `air.remaining` (Sensor, Minuten) bestimmt den Lauf (`Air.follow`); `key`/`until` bleiben je Lauf fest, weil das Gerät die Karte danach wegräumt.
    Nächster Termin (1.0.11): `next` {title,start,end,all_day} geht immer mit, auch wenn niemand da ist (`next_up`, 7 Tage); der Bildschirmschoner des Geräts zeigt ihn.
    Nachts ganzer Bildschirm (1.0.12): `quiet.show` = `tiles`; das Gerät ist dann hell wie am Tag (`dark_after` ab der letzten Berührung), `tiles`/`level` gelten nicht.
    Einstellungen am Gerät (1.0.17, ersetzt `air_auto` aus 1.0.16): `set` {"air.auto": true, …} nennt, was das Gerät selbst schalten darf (`offered`, nur
    Eingerichtetes); Ask `moments` {do: set, key, value} (`set_by_device`) speichert es über dasselbe `clean`.
    Sicher da (1.0.18): Übersicht und Radio erst nach zusammen 45 s in 120 s (`Presence.sure`), `here`/`who` weiter nach `dwell`. Feuchte: auch ein Anstieg um `rise`
    in 30 Minuten zählt, ab `rise`/2 über normal (`Air.look`).
    Bewegung dazu (1.0.20): mit funktionierendem Bewegungsmelder braucht `sure` eine Bewegung in den letzten 120 s (`MOTION_HOLD`); neben Uhren wartet die Übersicht
    ohne Namen 90 s (`NAME_WAIT`) und verbraucht nur `morning`, nicht die der Personen. Sensor ohne Wert → wie nur mit Uhren.
    Begrüßung (1.0.13): `morning.greet` = Namen der Erkannten (`greeted`), fehlt bei „niemand erkannt“ oder abgeschaltet; das Gerät zeichnet nur.
  - `kachel_energy.py` (1.0.19, Wunsch 27.12.): „Energie und Auto“ (`functions.energy`: solar {on, now, today, house, battery, peak kW}, car {on, soc, range,
    plugged, charging, power, limit, remaining}), nur an Geräte mit Merkmal `energy`: `{"op":"energy",…}` in W, kWh, %, km bei Änderung (höchstens alle 10 s) und
    alle 60 s, das Gerät vergisst sie nach 150 s. Auch über `kachel_config` (Feld `energy`). Oberfläche `EnergyPanel.vue`. Tests `tests/test_kachel_energy.py`, `web/tests/kachel-energy.spec.ts`.
  - `kachel_news.py` (1.0.20, Wunsch 27.12.): Ask `news` {width} → {source, news: [{id, title, text, topic, at, picture, credit}] ≤ 3, seconds}; Fehler `no_source`
    bei ausgeschaltetem Extra `news` (Teil `pictures`). Quelle RSS der Tagesschau, nur Inland, Ausland, Wirtschaft, ≤ 24 h, ein Abruf je 30 min für alle
    Geräte; Bilder nur von `images.tagesschau.de`, das Gerät lädt sie selbst. Nur privater Gebrauch. Tests `tests/test_kachel_news.py`.
  - `kachel_cards.py` (1.0.21, Wunsch 27.12.): Ask `cards` {} → nur, was es zu zeigen gibt: bins, warning, house, trip, seconds (Aufbau im Kopf der Datei). Extras
    `card_bins`, `card_warning`, `card_house`, `card_trip` mit Werten (`kachel_extras.VALUES`); alle aus → `no_source`. Quellen sind die schon gewählten
    (notices, moments, energy, Gute-Nacht-Check), nichts wird doppelt eingerichtet. Tests `tests/test_kachel_cards.py`.
  - Extras `good_night` (Werte `from`, `to`) und `bath_busy` (1.0.22, Wunsch 27.12.): zwei Symbole in der Kopfzeile des Küchen-Displays, das sie im hello anbietet.
    Hier nur Schalter und Zeiten; gezählt wird am Gerät mit dem Ask `check`, der Sensor kommt über die Quelle `bath_busy` des Geräts.
  - `kachel_radio.py` (1.0.14, Wunsch 25.12.): „Radio-Seite“ (`functions.radio`: on, look tiles|dial|list, player, stations [{uri, name, sub}] ≤ 12, titles,
    sleep). Nur an Geräte mit hello-Merkmal `radio`: Nachricht `{"op":"radio",…}` nach jedem hello und bei Änderung (Aufbau im Kopf der Datei); die Adressen
    der Sender bleiben hier, das Gerät kennt nur `station_id`. Ask `radio` {do: play, id} → `music_assistant.play_media`; Lautstärke, Stopp und
    Ausschalten macht das Gerät. Routen `/api/kachel/radio/players` und `/stations` (Suche, leer = Mediathek). Auch über `kachel_config` (Feld `radio`).
    Oberfläche `RadioPanel.vue`. Tests `tests/test_kachel_radio.py`, `web/tests/kachel-radio.spec.ts`.
  - `kachel_ideas.py`: Asks `events`, `guest_wifi` (hausweit `/data/kachel_guest_wifi.json`, nie im Log, Editor-API ohne Passwort, Route `/api/kachel/guest_wifi`), `month_review` und `photos` (Links mit eigenem Rezept, `picture_links` nimmt aufrufbare Rezepte + `lifetime`). `live` nimmt `source`.
  - Kacheln `screen.pv_light`/`screen.guest_wifi` (Bibliothek nur bei passender hello-Idee, `IDEA_TILES`).
  - Editor: Werte, Ordner (`PhotoFolderPicker.vue`), WLAN im Thema Extras.
  - Tests `tests/test_kachel_ideas.py`, `web/tests/kachel-functions.spec.ts`, `library.spec.ts`.
- **Einstellungen gruppieren** (16.12., 0.3.31, Philip „genau so“ zum Vorschlag im Postfach): nur Darstellung, Daten unverändert.
  `web/src/kachel/groups.ts` (Tasten-Gruppen `keyGroup` nach Schlüssel, sonst Domain; `EXTRA_GROUPS`, `IDEA_KEYS`, `SCREEN_GROUPS`,
  `UPDATE_MAIN`, `BATTERY_READINGS`), `KachelGroup.vue` (aufklappbar, v-show, Status, rot bei Fehlendem). Funktionen: Themen unter drei
  Überschriften, Extras-Unterseiten „Einstellen ›“, „Taste fehlt ›“ → `SourcesPanel.showKey`; Meldungen in zwei Teilen. Einstellungen eines
  Kachel-Tablets (`!esp_screens`): Themenliste links (`SettingsTab.vue`), `DevicePanel` mit `only` und Ereignis `sections`. Test
  `web/tests/kachel-groups.spec.ts`.
- **Felder über HA, Entity-IDs** (16.12., 0.3.32, Philip über zentrale): `kachel_config.py` – Ereignis `kachel_config` {action get|set,
  device (Inbox, Name oder Node), key, value, request_id} → Antwort als Zustand `sensor.kachel_manager_config` (Attribute) und Ereignis
  `kachel_config_result`. Schlüssel: `source.<key>`, `room`, `presence.*`, `page_turn.ways`, `assist.*`, `notices.*`, `check.extra`,
  `extras.<idee>[.<unterpunkt>]`, `extra_values.<idee>.<name>`, `photo_folder`, `football_team` ({id, name}, ab 1.0.15), `sent.<art>`. Prüfung über dieselben `clean` wie der Editor, Entität
  muss in HA existieren; Gäste-WLAN nie. Log „gesetzt über HA-Aktion“. Kein Integrations-Dienst (die Integration gehört `kachel-verbindung`).
  Editor: `web/src/kachel/EntitySelect.vue` (Name + Entity-ID grau, Suche auch per ID, ID kopieren) statt `UiSelect` in allen Entitäts-Auswahlen.
  Tests `tests/test_kachel_config.py`, `web/tests/kachel-entity-select.spec.ts`.
- **B7 Paket-Briefing** (16.12., 0.3.33, Format mit `wohnzimmer-app`, Postfach `…-b7-paket-formate.md`): Idee `parcel_brief` (Unterpunkte
  `doorbell`, `evening`; Wert `at` 18:00, 12:00–22:00), Quellen `parcel_cal`, `parcel_cal_2`, `parcel_cal_3` (Gruppe Haus & Türen). Ask `events` nimmt
  `source` auch als Liste; jede Zeile trägt `source` und `status` (aus „Status: …“ der description, klein, sonst ""). Test `tests/test_kachel_ideas.py`.
- **W6 P5 Fragen** (15.12.): `kachel_check.py` – `screen_ask` `check` (Lichter/Rollläden/Schloss/Öffnungen der eigenen Seiten +
  `functions.check.extra` Fernseher/Geräte; `{items:[{entity,name,state,kind,ok,changed?}], actions}`; `action` je Art oder `all`)
  und `travel` (`waze_travel_time.get_travel_times` ab den Koordinaten von `zone.home`, 10 min je Ziel; ab 0.3.26 bei Fehlschlag
  `plain` (Straße + Ort, ohne Land/„D“), dann `spelled` (ohne ß/Umlaute), dann `google_travel_time.get_travel_times`, wenn eingerichtet;
  sonst Fehler `no_route` + Warnung im Log). Editor: Karte „Gute-Nacht-Check“ im Reiter Funktionen.
  Test `tests/test_kachel_check.py`.
- **W6 P6 Energie** (15.12.): `energy_day.py` – `x.energy_day` an `screen.energy` für Kachel-Tablets (`functions`): kWh seit
  Mitternacht je Quelle der Energie-Einstellungen (`recorder/statistics_during_period`, `day`, `change`, kWh) + `home` + Solarprognose
  heute/morgen (`energy/solar_forecast`), 300 s im Zwischenspeicher. `core.extras(gone_before=…)`: Kachel-Tablets ohne vergangene
  Vorhersage-Tage. Test `tests/test_energy_day.py`.
- **Kachel light einrichten** (30.11., Plan von `zentrale`, Philip P1–P5): Seite im KM spricht adb über WebUSB (ersetzt `kiosk.sh`).
  **L1** (Server, `kachel_light.py`): holt `version.json` + APK von `kachel-light-releases`/latest (nur `HOSTS`, https, Weiterleitungen
  einzeln geprüft), gibt das APK (`/api/kachel/light/apk`) nur heraus, wenn sha256 passt **und** jeder Signer der v2/v3/v3.1-Blöcke das
  Zertifikat `SIGNER` (fest im Code) trägt. Paketlisten aus `assets/kiosk.json` im geprüften APK, ohne `NEVER`. Zwischenspeicher
  `/data/kachel_light/` (nur das neueste). Test `tests/test_kachel_light.py`. **L2** (nur lesen): `#/kachel-light` (`web/src/kachel/LightSetupView.vue`, Knopf auf der Übersicht). `adb.ts` = Sperrschicht: nur feste
  Verben (`READ`), Argumente geprüft, keine freie Shell; `adb-webusb.ts` (Tango 2.x, dynamisch geladen) verbindet und führt nur aus, was
  `adb.ts` baut; Schlüssel im Browser (IndexedDB, P1). Liest wie `kiosk.sh status`, `verdict` sagt setup/update/none. Test
  `web/tests/kachel-light-setup.spec.ts` verbietet Schreibbefehle in diesen Dateien. L3/L4 (Einrichten, Rückweg) folgen; Fire nutzt dieselbe Schicht.
- **Eine PIN, Android-Modus** (30.11., Philip „eine PIN für beides“, F1–F4; fire-app `basis-light-android`): Zeile „PIN“ unter der
  Einstellungssperre (`kachel_device.pin_row`, nur wenn HA `<node>_settings_lock_pin` anbietet), POST `…/kachel/device/pin` → `set_pin`:
  4–8 Ziffern oder leer, geht nur in diesen einen Aufruf (mit Antwort `{pin_set}`, wenn die Aktion antwortet = light), nie gespeichert/geloggt,
  Fehlertext ohne PIN. Light: Zustand aus „PIN set“; sonst ist die Sperre die PIN (`locks`: Setzen sperrt). Abschnitt `android` (light):
  `android_mode` nur aus (`ONLY_OFF`, „Zurück zu Kachel“), „Android return“ (0 = nie), „Kiosk“. Tests `tests/test_kachel_android_pin.py`,
  `web/tests/kachel-android-pin.spec.ts`.
- **Kopplung:** `ha_pairing` (nur `handler == 'esphome'`) läuft nur mit `ESP_SCREENS`; Kachel-Geräte nimmt HA selbst auf,
  darum braucht `_kachel._tcp` hier nichts. „Aktionen erlauben“ geht unter beiden Plattformen (gleiches Feld, gleiche Repair-ID).
- Eigene Änderungen möglichst in eigenen Dateien (`kachel*.py`, später `web/src/kachel/`) und kleinen, mit
  „Kachel Manager:“ kommentierten Haken in Tessera-Dateien, damit Merges vom Original leicht bleiben.

## Aufteilung und Basisdesign (Philip, 19.11.)

- **Entwickelt wird mit dem Fire** (`kachel-fire`/`app`, Board `fire8`): Es ist die Werkbank und Quelle der Basis.
  Das **Wohnzimmer** bleibt bei Tessera und arbeitet für sich; später ist es der **Prüfstein**: Ziel sind alle
  Funktionen des Wohnzimmers über den Kachel Manager (Liste `wohnzimmer-funktionen.md` von `wohnzimmer-app`). Das
  **Laufband** nutzt Kachel Manager und Verbindung, zeigt aber seine eigene Anzeige (keine frei belegbaren Seiten).
- **Erinnerungspflicht (REGELN §2):** Wünscht Philip hier eine Änderung am **Basisdesign** (Einstellungsmenü,
  Ersteinrichtung, Werkseinstellungen, Tastatur, Design des Geräts), erst fragen: „Das Basisdesign macht `fire-app` am
  Fire – soll ich es als Wunsch an `fire-app` geben?“ und nicht selbst bauen. Sagt Philip ausdrücklich, ich soll es
  selbst machen, gilt sein Wort. Ausgenommen: Wohnzimmer und Laufband-Anzeige.

## Neues vom Original übernehmen

1. `~/kachel-zentrale/tools/gitk -C ~/kachel-manager fetch upstream --tags`
2. Eigener Branch von `main`, `git merge <Tessera-Tag oder upstream/main>`, Konflikte lösen.
3. `python3 tools/kachel_names.py` schreibt unsere Namen über die neuen von Tessera und entfernt Tesseras Workflows
   wieder (`--check` zeigt nur, was fehlt). Geprüft wird nur mit `.github/workflows/kachel-check.yml`.
4. Prüfen (siehe oben), Editor neu bauen, Hilfsbranch pushen, nach grün Fast-Forward auf `main`.
