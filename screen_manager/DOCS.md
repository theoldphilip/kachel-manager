# Kachel Manager

## Installieren

1. Repository `https://github.com/theoldphilip/kachel-manager` unter **Einstellungen → Add-ons → Add-on Store → ⋮ →
   Repositories** hinzufügen.
2. **Kachel Manager** installieren und starten. Auf der Info-Seite **Watchdog** einschalten: Home Assistant startet
   das Add-on dann neu, falls es einmal stehen bleibt.
3. **Kachel** in der Seitenleiste öffnen. Das Add-on läuft über Home Assistant Ingress und braucht kein eigenes
   Login und kein Token.

## Kachel-Integration

Die Kachel-Geräte verbinden sich über die eigene Integration **Kachel** mit Home Assistant statt über ESPHome.
Der Kachel Manager bringt sie mit. Unter **Einstellungen → Kachel-Integration** tippst du auf **Installieren**, dann
schreibt er sie nach `/homeassistant/custom_components/kachel`. Vorher schreibt er nichts dorthin. Danach Home Assistant
neu starten (das macht der Kachel Manager nicht selbst) und das Gerät unter **Einstellungen → Geräte & Dienste**
aufnehmen. Bringt eine neue Version des Kachel Managers eine neuere Integration mit, steht dort **Aktualisieren**.

## Ein Tablet verbinden

Ist ein Kachel-Gerät über die Kachel-Integration in Home Assistant aufgenommen, erscheint es von selbst in der Seitenleiste
des Kachel Managers. Er erkennt es an seinem Postfach, dem Text „Kachel inbox“.

Geräte mit einem älteren Stand haben in Home Assistant noch die Auswahl **Managed by**. Dort muss **Kachel Manager** stehen,
bei **Tessera** gehört das Gerät dem Tessera-Add-on. Beim Umstellen bleibt das bisherige Layout auf dem Tablet stehen, bis
der Kachel Manager ein neues schickt.

Setzt du ein Kachel-Gerät auf Werkseinstellungen zurück (mit „Auch aus Home Assistant entfernen“), nimmt der Kachel Manager es
ganz aus Home Assistant: unter ESPHome, unter Kachel und einen alten Bluetooth-Eintrag desselben Geräts – auch eine
Spezialanzeige wie das Laufband.

Entfernst du ein Kachel-Gerät (im Editor oder bei den Werkseinstellungen des Tablets), hebt der Kachel Manager seine
Seiten auf. Kommt dasselbe Gerät wieder (erkannt an seiner MAC-Adresse), unter ESPHome oder unter der Kachel-Integration,
bekommt es seine Seiten zurück, sofern es noch keine eigenen hat.

Das **Protokoll** eines Geräts steht unter **Bildschirmeinstellungen → Protokoll**; unter **Einstellungen → Protokoll
eines Geräts** führt je ein Knopf dorthin.

## Layout

Im Tab **Layout** stehen die Seiten des Tablets mit ihren Kacheln. Eine Entität aus Home Assistant wird zur Kachel,
ein Tipp auf eine Kachel öffnet rechts ihre Einstellungen. Die Leiste oben auf jeder Seite ist die Kopfzeile: links
der Name, rechts Uhrzeit, Datum oder Entitäten.

## Einstellungen des Geräts

Unter **Bildschirmeinstellungen** stehen alle Einstellungen, die das Gerät selbst in seinem Menü hat, in denselben Gruppen
wie dort: Automatik (nur Echo), Bildschirm, Nacht, Bildschirmschoner, Seiten, Meldungen, Sprachassistent, Ton & Musik,
Netzwerk & Sicherheit, Gerät & Updates.

- **Suchen:** Tippe oben ein Wort ein, zum Beispiel „Helligkeit“ oder „Nacht“. Es erscheinen alle passenden Einstellungen
  mit ihrer Gruppe, du änderst sie gleich in der Trefferliste.
- **Beide Seiten gleich:** Eine Änderung hier gilt sofort am Gerät. Eine Änderung am Gerät steht nach wenigen Sekunden
  hier, solange die Seite offen ist.
- **Nur am Gerät:** WLAN, Farben, Zeitzone und der Zweck des Geräts werden hier angezeigt und am Gerät geändert. Passwörter und
  PIN überträgt das Gerät nie.
- **Updates:** installierte Version, Update-Kanal, Suche nach Updates, automatische Updates, die Version im anderen Slot und
  wie das letzte Update ausging. Ein Update fragt vor dem Installieren, weil das Gerät danach neu startet.

Dafür braucht das Gerät eine Firmware, die ihre Einstellungen meldet. Bei einer älteren stehen hier wie bisher nur die
Einstellungen, die es in Home Assistant hat, und Nachtstunden sowie Bildschirmschoner liegen am Gerät noch unter
Einstellungen → Bildschirm. Was ein Gerät nicht hat, fehlt.

## Funktionen

Im Reiter **Funktionen** eines Geräts richtest du ein, was das Tablet können soll: **Präsenz** (Sensoren, die melden,
dass jemand da ist), **Blättern** (Wischen, Lautstärketasten, Fernbedienung), **Sprachassistent** und **Meldungen**
(Klingel, Post, Pakete, Müllabfuhr, Wetterwarnungen, verpasste Meldungen). Das Tablet zeigt eine Einstellung nur, wenn
ihre Funktion hier eingerichtet ist. Was nicht eingerichtet ist, ist aus.

### Radio-Seite

Ein kleines Display wie das Echo kann neben deinen Seiten eine eigene **Radio-Seite** zeigen (Echo: ab 0.1.1-b1). Sie steht
immer an zweiter Stelle. Das Thema erscheint nur bei einem Gerät, das die Seite kann.

1. Gerät öffnen → **Funktionen** → **Radio-Seite** einschalten.
2. **Lautsprecher:** der Player des Geräts in Music Assistant.
3. **Sender:** Namen eintippen und **Suchen**, mit **+** hinzufügen. Ohne Suchwort zeigt **Mediathek** die Sender, die du in
   Music Assistant gespeichert hast. Bis zu zwölf, mit ↑ und ↓ sortieren, Name und zweite Zeile frei wählbar.
4. **Aussehen:** Senderwand (große Tasten), Skala (wischen wie am Drehknopf, die ersten vier Sender als feste Tasten) oder
   Liste und Player (links blättern, rechts groß, was läuft).
5. Speichern. Die Seite erscheint nach wenigen Sekunden.

Am Gerät lässt sich unter Einstellungen → Seiten → Radio-Seite ein anderes Aussehen wählen oder die Seite ausschalten.
**Extras:** Titel und Interpret zeigen, Ausschalten nach 15, 30 oder 60 Minuten.

### Energie und Auto

Ein Gerät mit Karten auf dem Bildschirmschoner kann auch deine **Photovoltaik** und dein **Elektroauto** zeigen (Echo: ab
0.1.1-b3). Das Thema erscheint nur bei einem Gerät, das die Karten kann.

1. Gerät öffnen → **Funktionen** → **Energie und Auto**, die gewünschte Karte einschalten.
2. **Photovoltaik:** mindestens „Leistung jetzt“ wählen. Heute, Hausverbrauch und Hausakku sind freiwillig. Bei „Voller Ring
   bei“ trägst du die höchste Leistung deiner Anlage ein.
3. **Elektroauto:** mindestens „Ladestand“ wählen. Reichweite, Kabel und die Angaben zum Laden sind freiwillig.
4. Speichern. Am Gerät muss unter Einstellungen → Bildschirmschoner „Karten zeigen“ an sein.

Was du leer lässt oder was gerade keinen Wert hat, fehlt auf der Karte. Ohne Leistung oder Ladestand kommt die Karte nicht.

### Nachrichten auf dem Bildschirmschoner

Ein Gerät, das es kann (Echo ab 0.1.1-b4), zeigt zwischen den anderen Karten Schlagzeilen der Tagesschau aus Inland, Ausland und
Wirtschaft: bei jedem Auftritt eine andere von dreien, höchstens 24 Stunden alt, mit Quelle und Bildnachweis.

1. Am Gerät: Einstellungen → Bildschirmschoner → „Nachrichten“ einschalten. „Karten zeigen“ muss an sein.
2. Hier: Gerät öffnen → **Funktionen** → **Extras** → **Nachrichten**. Dort schaltest du sie ganz oder nur die Bilder aus.

Der Kachel Manager liest höchstens alle 30 Minuten, das Bild lädt das Gerät direkt bei der Tagesschau. Die Inhalte sind nur für den
privaten Gebrauch bestimmt.

### Müll, Unwetter, noch offen und Auto auf dem Bildschirmschoner

Ein Gerät, das es kann (Echo ab 0.1.1-b5), bekommt vier weitere Karten. Jede kommt nur, wenn es etwas zu sagen gibt.

| Karte | Wann sie kommt | Woher die Angaben kommen | Einstellbar |
|---|---|---|---|
| **Unwetter** | als erste Karte, solange eine Warnung gilt | Warnungen aus „Meldungen“ oder „Morgen und Raum“ | ab Warnstufe 1 bis 4, vorgegeben 2 |
| **Müll** | am Vorabend ab 17 Uhr und am Abholtag bis 10 Uhr | Abfallkalender aus „Meldungen“ oder „Morgen und Raum“ | Uhrzeit am Vorabend |
| **Noch offen** | abends ab 20 Uhr, wenn etwas länger als 10 Minuten offen ist | Fenster, Türen, Garage und Schlösser auf den Seiten des Geräts, im Gute-Nacht-Check und unter „Morgen und Raum“ | Uhrzeit und Minuten |
| **Auto am Morgen** | bis 12 Uhr, wenn heute noch Termine mit Adresse anstehen | Reichweite aus „Energie und Auto“, Termine aus den Kalendern | Reserve in km, vorgegeben 30 |

1. Gerät öffnen → **Funktionen** → **Extras**. Dort stehen die vier Karten einzeln, mit ihren Werten hinter **Einstellen**.
2. Am Gerät: Einstellungen → Bildschirmschoner. „Karten zeigen“ muss an sein; dort lässt sich jede Karte auch nur für
   dieses Gerät ausschalten.

**Kommt eine Karte nicht?** Meist fehlt ihre Quelle, also der Abfallkalender, eine Warnung oder die Reichweite des Autos. Beim Auto
zählen nur Termine von heute, die noch bevorstehen und bei denen ein Ort eingetragen ist. Gerechnet wird jeder Weg einzeln von zu
Hause hin und zurück; steht „mind.“ vor den Kilometern, war ein Ort nicht zu finden. Für die Wege gehen die Adressen an die
Wegsuche, wie bei der Abfahrtszeit. Ohne diese Karte wird dort nichts gefragt.

### Gute Nacht und „Bad belegt“ in der Kopfzeile

Das Küchen-Display (ab 4.1.0-b1) zeigt oben zwei Symbole, jedes nur, wenn es etwas zu sagen gibt.

| Symbol | Wann | Was es zeigt | Einrichten |
|---|---|---|---|
| **Gute Nacht** | von 22:30 bis 6 Uhr | Grün „Alles zu“ oder Orange „2 offen“. Ein Tipp öffnet die Gute-Nacht-Liste | Zeiten unter **Extras → Gute-Nacht-Symbol → Einstellen** |
| **Bad belegt** | solange der Sensor im Bad jemanden meldet, und 90 Sekunden danach | nur, dass jemand drin ist, nie wer | Sensor unter **Tasten → Bad belegt** wählen |

- „Gute Nacht“ zählt, was auch die Liste zeigt: Fenster und Türen, Haustür, Lichter, Rollläden, Fernseher, Auto und fertige Geräte. Lichter,
  Rollläden, Fernseher und Schloss lassen sich dort mit einem Tipp erledigen.
- Fehlt seit fünf Minuten eine Antwort von Home Assistant, verschwindet das Symbol. Es zeigt nie ein altes „Alles zu“.
- „Bad belegt“ braucht einen Bewegungs- oder Präsenzmelder. Meldet er länger als zwei Stunden ohne Pause, verschwindet das Symbol,
  weil dann eher der Sensor hängt.
- Ausschalten: unter **Extras** für das Gerät oder am Gerät unter Geräteeinstellungen → Extras.

### Morgen und Raum

Ein Gerät, das es kann (Echo Show 5 mit Kachel OS ab 0.1.0-b4), zeigt von selbst, was ansteht, wenn jemand im Raum ist.
Zuerst wählst du, **woran** das erkannt wird: an der Uhr einer Person (Sensor mit dem Bereich, dazu die Namen des Raums und
eine Verweildauer, damit Vorbeigehen nicht zählt), an einem Bewegungsmelder oder am Licht. Danach schaltest du ein, was du
möchtest:

- **Morgenübersicht:** im gewählten Zeitraum einmal am Tag je Person. Gibt es mehrere Personen, trägst du bei jeder die
  Wörter ein, an denen ihre Termine zu erkennen sind. Ein Termin ohne Namen gilt für alle. Schichten bekommen eigene
  Uhrzeiten für Beginn und Abfahrt. **Früher Dienst:** Wer dafür vor 8 Uhr los muss und an der Uhr erkannt wird, sieht
  Übersicht und Abfahrt ab 90 Minuten vorher auch in den Nachtstunden. Es bleibt ohne Ton, Radio und Lüftung starten
  nicht von selbst. Geht die Person, ist wieder Nacht. Abschaltbar. **Mit Namen begrüßen:** Wer an der Uhr erkannt wird,
  liest seinen Namen in der Begrüßung. Erkennt das Gerät niemanden, steht dort nur „Guten Morgen“. Abschaltbar.
- **Gleich losfahren:** Abfahrt aus dem Beginn des Termins, der Fahrzeit und einem Puffer. Nur wenn die Person zu Hause ist.
- **Hinweise, Lüften, Musik am Morgen, Zahnputz-Timer, Nachts Ruhe:** jede mit eigenem Schalter und eigenen Werten.
  Hat die Lüftung einen Sensor für die Restzeit in Minuten, trag ihn bei **Lüften** ein: Dann zeigt das Gerät sie genau
  so lange, wie sie läuft, egal wo sie gestartet wurde.
- **Lüftung von selbst starten:** Bleibt der Raum fünf Minuten nach einem Lauf feucht, startet sie noch einmal, höchstens dreimal
  hintereinander (ab 1.0.23). Schaltest du sie vorzeitig aus, startet sie erst beim nächsten Feuchtwerden wieder. Dafür braucht der
  Kachel Manager den Sensor für die Restzeit.
- **Gewicht** (ab 1.0.24, Echo ab 0.1.1-b9): Wähle je Person den Sensor für das Gewicht und, wenn du magst, den für das Ziel. Solange
  die Uhr der Person im Raum erkannt ist, steht oben „80,4 kg ↘ −0,6“: das Gewicht und die Veränderung seit dem letzten Wiegen (ab
  1.0.26, Echo ab 1.0.1-b2). Rot führt vom Ziel weg, Grün zum Ziel, Grau heißt ohne Ziel oder weniger als 0,2 Unterschied. Wer sich
  am selben Tag zweimal wiegt, sieht den Vergleich zum Tag davor. Ohne früheres Wiegen steht nur das Gewicht da. Sind mehrere
  Personen mit Gewicht da, zählt die erste in der Liste. Alle im Raum können es lesen.
  **Verlauf** (ab 1.1.0, Echo ab 1.1.0-b1): Ein Tipp auf das Gewicht zeigt die Messungen der letzten 30 Tage mit der Linie für das
  Ziel. Nach einer Minute oder einem Tipp ist er wieder weg. Er hat einen eigenen Schalter.
- **Viel Strom in der Nacht** (bei Hinweise, ab 1.1.0, Echo ab 1.1.0-b1): Wähle den Sensor für den Verbrauch des Hauses, in kWh oder
  Watt. Lädt nachts ein Auto, nimm einen Sensor ohne die Ladung. Der Kachel Manager vergleicht 0 bis 5 Uhr mit den 14 Nächten davor.
  Es müssen mindestens fünf davon bekannt sein. Die Zeile kommt nur, wenn es mindestens 30 Prozent mehr war und mehr als der Wert, den
  du einstellst (0,5 kWh). Trägst du einzelne Geräte ein, steht das dabei, das den größten Teil davon verbraucht hat.
- **Auch am Gerät schaltbar** (Echo ab 0.1.1-b2, Einstellungen → Automatik): Lüftung von selbst starten, Morgenübersicht, Begrüßung,
  Abfahrt, Zahnputz-Timer und Musik am Morgen; „Nachts Ruhe“ steht dort bei Bildschirm. Es sind dieselben Einstellungen wie hier.

Zeigt das Gerät einen **Bildschirmschoner mit Karten** (Echo ab 0.1.0-b7), bekommt es auch den nächsten Termin der nächsten
sieben Tage aus den hier gewählten Kalendern, egal wer da ist. Gezeigt wird er nur, wenn am Gerät „Nächster Termin“ an ist.

In den Nachtstunden des Geräts bleibt alles davon still. Wecker und Timer klingeln trotzdem. Was der Bildschirm nachts zeigt, wenn
jemand kommt, wählst du bei **Nachts Ruhe**: die schwache rote Uhr, nichts oder **Kacheln, normal hell** (Echo ab 0.1.0-b8). Bei der letzten
Wahl reicht auch ein Tipp. „Wieder dunkel nach“ zählt dann ab der letzten Berührung.

**Uhr und Bewegungsmelder zusammen:** Die Uhr sagt, wer da ist, der Bewegungsmelder, dass wirklich jemand im Raum ist. Übersicht,
Begrüßung und Musik kommen erst, wenn beides passt. Nach der letzten Bewegung gilt der Raum noch zwei Minuten als belegt. Wird 90 Sekunden
lang keine Uhr erkannt, kommt die Übersicht ohne Namen. Hat der Bewegungsmelder keinen Wert, zählen die Uhren allein.

## Geräte ohne Postfach

Meldet ein Kachel-Gerät Home Assistant noch keine „Kachel inbox“, zeigt der Kachel Manager es trotzdem, als Spezialanzeige
ohne Seiten. **Gerät** und **Protokoll** gehen sofort. **Funktionen** und **Quellen** kannst du schon einrichten; sie
erreichen das Gerät, sobald es seine Inbox meldet.

## Quellen einer Spezialanzeige

Eine **Spezialanzeige** ist ein Gerät mit eigener Anzeige für eine feste Aufgabe, etwa das Laufband-Display. Sie hat keine
Seiten, sondern den Reiter **Quellen**: Das Gerät sagt selbst, was es aus Home Assistant braucht (zum Beispiel
Raumtemperatur, Licht, Notfall, Leistungsmesser), und du wählst für jede Quelle eine passende Entität. Der **Raum** in der
Kopfzeile ist der Bereich des Geräts in Home Assistant, außer du trägst einen Namen ein. Eine Quelle ohne Entität ist aus,
ihr Knopf fehlt dann am Gerät. Der Kachel Manager schickt dem Gerät die Werte und schaltet, wenn du dort einen Knopf
drückst. Meldet der Akku eines Präsenz-Sensors (Reiter Funktionen) „leer“, sagt er das dem Gerät mit.

## Wer klingelt?

Ein eigener kleiner Dienst im Haus kann Gesichter an der Haustür erkennen. Unter Einstellungen → **Wer klingelt?** trägst
du seine Adresse und seinen Schlüssel ein; **Verbindung prüfen** sagt, ob beides passt. Leere Adresse = aus.

Kennt der Dienst jemanden nicht sicher, zeigt die Klingelkarte am Tablet die Taste „Wer ist das?“. Dort wählst du einen
Namen, gibst einen neuen ein oder tippst auf „Nicht merken“. Am Tablet geht es immer nur um das letzte Klingeln.

**Später oder am Handy zuordnen** (ab 1.0.27): Im Kachel Manager steht links **Wer war das?**, auch in der Home-Assistant-App
(Seitenleiste → Kachel). Dort stehen alle Gesichter ohne Namen aus den letzten sieben Tagen, auch wenn du die Meldung am Tablet
geschlossen hast. Tippe auf einen Namen oder gib einen neuen ein. „Nicht merken“ löscht das Bild nach einem zweiten Tippen. Ein
Hinweis in der Übersicht zeigt, wie viele noch warten. Zu sehen ist die Seite nur für Administratoren, wie der ganze Kachel Manager.

**Nachricht aufs Handy** (ab 1.0.28): Eine Automation fragt mit dem Ereignis `kachel_faces_check`, ob ein Gesicht wartet. Die
Antwort ist das Ereignis `kachel_faces_open` mit `new` (Gesichter aus den letzten `seconds` Sekunden), `waiting` (alle, die warten)
und `ok` (der Dienst hat geantwortet). Namen und Bilder stehen nie darin. Ein Beispiel; Klingel, Handy und die Adresse der Seite
trägst du selbst ein. Die Adresse siehst du im Browser, wenn der Kachel Manager offen ist:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.klingel
    from: "off"
    to: "on"
    id: klingel
  - trigger: event
    event_type: kachel_faces_open
    event_data:
      request_id: klingel
    id: antwort
actions:
  - if:
      - condition: trigger
        id: klingel
    then:
      - delay: "00:00:40"
      - event: kachel_faces_check
        event_data:
          seconds: 60
          request_id: klingel
    else:
      - condition: template
        value_template: "{{ trigger.event.data.new > 0 }}"
      - action: notify.mobile_app_mein_handy
        data:
          title: Unbekanntes Gesicht
          message: Wer war das an der Haustür?
          data:
            url: /app/<Adresse des Kachel Managers>#/faces
mode: parallel
```

Auf Android heißt `url` stattdessen `clickAction`. Schaltest du die Automation aus, kommt keine Nachricht mehr.

Merke nur Personen, die einverstanden sind. Ein Name öffnet nie eine Tür und löst nichts aus. Der Schlüssel wird nie wieder angezeigt.

**Wer war da?** (ab 1.1.0) Auf derselben Seite steht darunter, wer in den letzten sieben Tagen geklingelt hat: Tag, Uhrzeit und Name,
wenn der Dienst die Person kennt. „Vielleicht“ heißt, er ist nicht sicher. Gibst du einem Gesicht später einen Namen, steht er auch in
der Liste. Am Anfang ist sie aus. Der Schalter daneben stellt sie an, und beim Ausschalten wird sie gelöscht. Die Liste liegt nur beim
Dienst in deinem Haus. Ein älterer Dienst kennt sie nicht, dann fehlt sie hier.

## Sicherung

Ab 1.1.0 unter **Einstellungen → Sicherung**. Gesichert werden je Gerät: die Seiten, die Funktionen, Quellen und Raum, die Auswahl der Meldungen,
der hier gewählte Bildschirmschoner und die Einstellungen des Geräts selbst (bei Geräten, die sie melden). Ist ein Gerät aus, kommen seine
Einstellungen aus der letzten Sicherung.

- **Jede Nacht sichern** (ab 3 Uhr, von Anfang an eingeschaltet): nur wenn sich etwas geändert hat, die letzten 14 bleiben. **Jetzt sichern** geht jederzeit.
- **Herunterladen** und **Datei einlesen:** So hast du eine Sicherung auch außerhalb. In der Datei stehen Namen von Geräten, Räumen und Personen, die
  du eingetragen hast. Gib sie nicht weiter. Die Sicherungen liegen im Kachel Manager und sind damit auch in der Sicherung von Home Assistant.
- **Einspielen:** Gerät in der Sicherung und Zielgerät wählen, dann die Teile. Vorher wird der jetzige Stand des Ziels gesichert („Vor dem
  Einspielen“). Damit kannst du es zurücknehmen. Am Ende steht je Teil, was geklappt hat und was ausgelassen wurde, zum Beispiel eine Entität, die es nicht mehr gibt.
- **Auf ein anderes Gerät:** Ein anderes Raster ist kein Problem, die Seiten werden umgelegt und können mehr werden. Raum, Netzwerk und
  Geräte-Einstellungen des Ziels bleiben. Eine Einstellung, die das Ziel nicht kennt, wird ausgelassen. Prüfe danach Lautsprecher und Anwesenheit.
- **Nicht dabei:** Passwörter, PIN, WLAN, der Schlüssel für „Wer klingelt?“, das Gäste-WLAN und die Einstellungen des Kachel Managers selbst.
  Mikrofon, „Bitte nicht stören“, Demo-Modus, SSH und andere Zugänge und der Update-Kanal werden nie umgestellt. Weichen sie ab, nennt sie das Ergebnis.

## Gerätewächter

Ab 1.1.0 unter **Einstellungen → Gerätewächter**. Wähle ein Handy mit der Home-Assistant-App. Dann kommt eine Nachricht, wenn

- eine Anzeige länger nicht erreichbar ist (30 Minuten, einstellbar) und wenn sie wieder da ist,
- ihr Akku unter 20 Prozent fällt (einstellbar), also wohl nicht lädt,
- ein Update nicht geklappt hat.

Jedes davon ist einzeln schaltbar, und jedes Gerät kannst du ausnehmen. Jede Meldung kommt nur einmal. Mit **Nachts still** kommt
zwischen 22 und 7 Uhr keine; was dann noch gilt, kommt am Morgen. **Testnachricht senden** zeigt, ob das Handy sie bekommt. In der Nachricht stehen
nur der Name des Geräts und eine Zahl. Läuft Home Assistant oder der Kachel Manager selbst nicht, kommt keine.

## Vor dem Schalten nachfragen

Bei Kacheln für Rollläden, Schalter, Licht, Lüfter oder Ventile kannst du in den Einstellungen der Kachel **Vor dem Schalten
nachfragen** einschalten: Ein Tippen fragt zuerst, ein zweites schaltet.

## Automationen

Die Ereignisse des Kachel Managers beginnen mit `kachel_` (etwa `kachel_show_alert`), damit sie sich nicht mit
Tesseras mischen. Ob ein Tablet ein Ereignis schon anzeigt, hängt von seiner Kachel-OS-Version ab. Das Layout jedes Tablets steht im Sensor `sensor.kachel_<gerät>`. Tesseras Ereignisse
(`esp_screens_*`) bleiben bei Tessera.

## Was nicht dabei ist

Alles für ESP32-Bildschirme bleibt beim Tessera-Add-on: Firmware bauen und flashen, neue Bildschirme über USB,
Firmware-Updates, Build-Server und Video. Der Kachel Manager öffnet keinen Port im Netz und braucht kein USB.

## Herkunft

Fork von [Tessera](https://github.com/MaxGramser/homeassistant_espscreen) von Max Gramser, Lizenz AGPL-3.0. Quelle
und Änderungen: [theoldphilip/kachel-manager](https://github.com/theoldphilip/kachel-manager), Änderungen im
CHANGELOG unter „Kachel Manager“.

## Unterstützen

Der Kachel Manager ist kostenlos. Wenn er dir nützt, freue ich mich über eine
[Spende per PayPal](https://www.paypal.com/donate/?hosted_button_id=SLNW2MCC268SG).
