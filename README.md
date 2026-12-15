# Smarte Heizungssteuerung

Eine eigenständige Home-Assistant-Custom-Integration mit einer grafischen Heizungsseite direkt in der linken Seitenleiste. Die Räume werden einzeln eingerichtet; Temperaturprofile, Wochenzeiten und Regelungsoptionen werden anschließend auf der Seite **Heizung** bedient. Es sind weder ein Dashboard noch ein Schedule-, Temperatur- oder Konfigurationshelfer erforderlich.

## Bedienung

Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** wählst du Raumfühler, Thermostat sowie optional dessen Temperatureingang, Fensterkontakte, Präsenzsensoren und den W100-Sollwert für genau diesen Raum. Der ausgewählte Raumfühler wird regelmäßig auf den Thermostateingang synchronisiert; eine zusätzliche Auswahl eines zweiten Thermostatfühlers ist nicht erforderlich. Die Personen für die hausweite Abwesenheit wählst du im selben „Raumgeräte“-Dialog des automatisch markierten ersten Pilotraums. Als Raumfühler darfst du den W100-Messsensor nur auswählen, wenn er tatsächlich die Temperatur dieses Raums repräsentiert. Für jeden weiteren Raum wird ein eigener Raum-Eintrag hinzugefügt; die Lovelace-Karte zeigt nur die tatsächlich eingerichteten Räume. Danach erscheint **Heizung** in der Home-Assistant-Seitenleiste. Der sichtbare Knopf **Zur Startseite** führt zurück zur HA-Startseite.

## Änderungen in v0.5.0

- Das Thermostat zeigt im normalen Betrieb stets das berechnete Raumziel, auch wenn gerade kein Heizbedarf anliegt. Manuelle Thermostat- und W100-Ziele bleiben dadurch als aktuelles Raumziel sichtbar.
- Ein ausgeschaltetes Thermostat wird von Sollwertschreibungen nicht wieder aktiviert.
- Der Heizung-Hauptschalter hat fest die Semantik „An = Heizung freigegeben, Aus = gesperrt“. Bei „Aus“ schreibt Smart Heating keine Raum-Sollwerte und lässt den bestehenden Ventilschutz unberührt.
- W100-Änderungen steuern die zugeordneten Räume unabhängig von der aktuellen Zeitplanstufe. Das Ziel endet beim früheren Zeitpunkt aus einstellbarer Höchstdauer und täglicher Reset-Uhrzeit (Standard: 2 Stunden bzw. 03:30 Uhr); ein Zeitplanwechsel beendet es nicht. Beide Ablaufwerte lassen sich in den W100-Einstellungen ändern.

## Änderungen in v0.4.8

- Der Zeitplan kann den ausgewählten Tagesplan mit einem Klick auf alle sieben Wochentage kopieren. Änderungen bleiben ein Entwurf, bis „Änderungen speichern“ gedrückt wird.
- Das Raumziel in der Dashboard-Karte und im Detailfenster kommt aus dem berechneten Ziel der Integration, nicht aus dem möglicherweise abweichenden Thermostat-Sollwert.
- Eine Zieländerung im Raumdetail stellt bei zugeordnetem Aqara W100 dessen Sollwert ein und wird als aktuelles Raumziel bis zur eingestellten Höchstdauer oder zum täglichen Reset verwendet. Ohne W100 bleibt der befristete Raum-Override verfügbar.
- Dieselbe W100-Sollwertquelle kann mehreren Räumen zugeordnet werden. Diese Räume erhalten denselben temporären W100-Zielwert.
- Zentrale Heizsperren lassen sich mit der nativen Entity-Auswahl im „Raumgeräte“-Dialog des Pilotraums konfigurieren; die Heizungsseite zeigt die aktuelle Auswahl.
- Der Startseitenknopf in der Seitenleistenansicht ist immer sichtbar.

## Änderungen in v0.4.7

- Optionale Entity-Auswahlen können leer bleiben, ohne eine ungültige `None`-Entity-ID zu erzeugen.
- Eine optionale Thermostat-Quellenauswahl wird passend zum zugeordneten Thermostat automatisch erkannt; man muss keinen zweiten Fühler auswählen.
- W100-Sollwerte werden je Raum zugeordnet. Unterschiedliche Räume können unterschiedliche W100 verwenden; vorhandene globale Zuordnungen werden einmalig auf ihre bisherigen Räume übertragen.
- Auf der mobilen Heizungsseite gibt es einen sichtbaren Rückweg zur Home-Assistant-Startseite; die Seitenreiter bleiben horizontal erreichbar.
- Die Entity-Auswahl in den globalen Heizsperren verwendet breitere, einheitliche Felder und kürzere, lesbare Gerätenamen.

## Änderungen in v0.4.6

- Raumfühler, Thermostat, Fensterkontakte, Präsenzsensoren, externer Temperatureingang und optionale Thermostat-Quellenauswahl werden gemeinsam im Dialog „Raumgeräte“ eingerichtet. Die externe Temperatur wird automatisch synchronisiert, sobald ein Temperatureingang ausgewählt ist.
- Frühere Gerätezuordnungen für Fenster, Präsenz und externe Temperatursynchronisierung werden beim ersten Laden in die Raumgeräte-Konfiguration übernommen.
- Der Wochenplan öffnet standardmäßig am aktuellen Wochentag und folgt beim Tageswechsel automatisch weiter.

## Änderungen in v0.4.5

- Aqara W100: Den Sollwertausgang mit allen oder ausgewählten Räumen verbinden. Änderungen setzen deren aktuelles Ziel zeitweise, ohne den gespeicherten Profil-Grundwert zu überschreiben; Höchstdauer und tägliche Reset-Uhrzeit sind in den Einstellungen anpassbar.
- Lernkurve: Aufwärm- und Nachwärmeproben werden getrennt gezählt und bewertet. Lernen findet nur bei aktiver Raumsteuerung statt; Vorheizen wartet auf mindestens drei gültige Aufwärmproben.
- Globale Heizsperren: Master-Aus und eine konfigurierbare Außentemperaturgrenze sperren den Heizbedarf. Fehlerhafte oder nicht verfügbare konfigurierte Sperrsensoren führen ebenfalls zur Sperre.
- Externer Thermostatfühler: Raumfühler pro Raum einem Celsius-Temperatureingang zuordnen und den Abgleich ausdrücklich aktivieren. Optional kann ein passender Thermostat-Quellenwähler zwischen externem und lokalem Fühler umgestellt werden.
- Raumdiagnose: Thermostat-Eigenmessung und Abweichung zum externen Raumfühler werden angezeigt, sofern die Einheiten vergleichbar sind.

Die Heizungsseite bietet eine Raumübersicht mit Ist-/Zieltemperatur, Heizbedarf und Sicherheitsstatus, einen Raumdetaildialog für befristete manuelle Änderungen, fünf gemeinsame Temperaturprofile (Normal, Nacht, Komfort, Eco und Abwesend), einen Zeitplan-/Hausmodus sowie einen Wochenplan pro Raum mit Tagesauswahl, Profilstufen und grafischer Zeitachse. Der Wochenplan öffnet am heutigen Wochentag und folgt beim Tageswechsel automatisch weiter; einen Tagesplan kannst du auf andere Tage oder auf alle sieben Tage kopieren. Unter **Lernen & Verlauf** zeigt die Raumansicht die aufgezeichnete Raumtemperatur, das berechnete Ziel, Heizphasen sowie den Verlauf der gelernten Aufwärmrate und Nachwärme. Die Kurven verwenden Home Assistants Recorder-Daten; ausgeschlossene oder noch nicht aufgezeichnete Entities können daher keinen Verlauf liefern. Profiltemperaturen, Regelungswerte und globale Heizsperren lassen sich dort ohne Helfer bearbeiten. Raumbezogene Geräte und Sensoren werden im „Raumgeräte“-Dialog zugeordnet. Profilwerte und Wochenpläne werden im eigenen Integrationsspeicher abgelegt, nicht in input_number-Helfern. Ein Aqara W100 wird im „Raumgeräte“-Dialog einem oder mehreren Räumen zugeordnet. Sein geänderter Sollwert setzt das aktuelle Ziel der zugeordneten Räume, unabhängig vom Zeitplanprofil und bis zum früheren Zeitpunkt aus konfigurierbarer Höchstdauer und täglicher Reset-Uhrzeit (Standard: 2 Stunden bzw. 03:30 Uhr). Ein Zeitplanwechsel beendet das W100-Ziel nicht. Sobald ein externer Thermostat-Temperatureingang im Raumgeräte-Dialog ausgewählt ist, synchronisiert die Integration den Raumfühler automatisch; der Status wird auf der Heizungsseite angezeigt.

## Sicherheit und Regelung

- Jeder Raum besitzt einen separaten Config Entry. Der erste angelegte Raum wird automatisch als Pilotraum gekennzeichnet; diese Markierung aktiviert keine eigene Schutzfunktion. Aktive Sollwertsteuerung bleibt standardmäßig ausgeschaltet.
- Die globale Moduswahl „Zeitplan“ verwendet die im Integrationsspeicher abgelegten Wochenpläne. Ein fest gewähltes globales Profil übersteuert die Raumzeitpläne, bis wieder „Zeitplan“ aktiviert wird.
- Die Regelung nutzt den ausgewählten externen Raumfühler, Hysterese, gelernte Aufwärmrate und Nachwärme. Vorheizen erfolgt nur innerhalb der konfigurierten Grenze.
- Im normalen Betrieb entspricht der Sollwert am Thermostat stets dem berechneten Raumziel, auch wenn gerade kein Heizbedarf anliegt. Bei ungültigem Fühler oder einer Fenster-/Außentemperatursperre wird stattdessen der konfigurierte Sicherheits-Sollwert verwendet. Das Abwesenheitsprofil bleibt ein normales Raumziel. Ein ausgeschaltetes Thermostat bleibt unangetastet.
- Manuelle Raumänderungen laufen nach der eingestellten Dauer ab. Quellen haben eine Priorität; Sicherheitsentscheidungen können dadurch nicht von einer niedrigeren Quelle verdrängt werden.
- Ein ausgewählter Fensterkontakt sperrt die Heizung bei „offen“, „unknown“, „unavailable“ oder fehlender Entity. Ein Raum-Präsenzsensor senkt das Profil erst nach der konfigurierten Inaktivitätszeit; bei unbekanntem Zustand bleibt das normale Profil erhalten.
- Das globale Abwesenheitsprofil greift nur, wenn mindestens eine Person ausgewählt ist und alle ausgewählten Personen explizit `not_home` melden. Unbekannte Zustände gelten nicht als Abwesenheit.
- Diagnoseentitäten dokumentieren Raumtemperatur, Ziel, Heizbedarf, Entscheidung, Lernqualität, Sensorabweichung sowie Präsenz-, Fenster- und globale Heizsperren.
- Die adaptive Lernfunktion sammelt getrennte Aufwärm- und Nachwärmeproben nur bei aktiver Raumsteuerung. Vorheizen beginnt erst nach mindestens drei gültigen Aufwärmproben; bis dahin gilt die Grundregelung.
- Der Heizung-Hauptschalter hat fest die Semantik „An = Heizung freigegeben, Aus = gesperrt“. Bei „Aus“ schreibt Smart Heating keine Raum-Sollwerte und verändert den separaten Ventilschutz nicht. Die konfigurierte Außentemperaturgrenze sperrt ebenfalls; bei nicht verfügbarem Sperrsensor oder falscher Einheit wird fail-safe gesperrt.
- Der externe Temperaturabgleich schreibt nur auf ausdrücklich ausgewählte Temperatureingänge. Bei einem konfigurierten Quellenwähler kann die Integration den Thermostat auf den externen Fühler schalten; beim Abschalten wird – falls angeboten – auf den lokalen Fühler zurückgestellt.

## Installation zur Entwicklung

Kopiere `custom_components/smart_heating` nach `config/custom_components/` und starte Home Assistant neu. Füge die Integration über **Einstellungen → Geräte & Dienste** hinzu. Die Integration registriert ihre Seitenleistenoberfläche automatisch; Dashboard-Ressourcen oder eine Lovelace-Karte müssen nicht angelegt werden.

## Optionale Dashboard-Karte

Wenn du die Übersicht und Profiltemperaturen zusätzlich im Dashboard bedienen möchtest, füge unter **Einstellungen → Dashboards → Ressourcen** die JavaScript-Modul-Ressource `/smart-heating/smart-heating-card.js` hinzu. Lege danach eine manuelle Karte mit `type: custom:smart-heating-card` an. Die Karte erkennt die Räume und das globale Heizprofil automatisch; du musst keine Entity-IDs in der Kartenkonfiguration eintragen. Im Raumdetail siehst du den aktiven Profilnamen, den ausgewählten Temperaturfühler und eine verständliche Reglerentscheidung. Im Kartenbereich **Profiltemperaturen** kannst du Normal, Nacht, Komfort, Eco und Abwesend bearbeiten und speichern. Die Seitenleistenseite **Heizung** bleibt weiterhin verfügbar.

## Noch geplante Regelungsfunktionen

Ein zentraler Ventilschutz und die Übernahme der Badezimmer-/Benachrichtigungslogik als optionale Raumfunktionen bleiben offen. Vor ihrer Umsetzung müssen Gerätefunktionen und bestehende Automationen je Raum geprüft werden; aktive Bestandsautomationen werden nicht automatisch verändert. W100 und externe Thermostat-Temperatursynchronisierung müssen nach der Installation für die tatsächlich vorhandenen Entities pro Raum zugeordnet und im Beobachtungsmodus kontrolliert werden.

## Noch vor dem Büro-Pilot zu prüfen

Die aktuellen Raumfühler- und Thermostat-Entities müssen bei der Einrichtung ausgewählt werden. Vor Aktivierung ist mit dem konkret gewählten Climate-Gerät zu prüfen, wie es Sollwerte im Leerlauf annimmt und ob Idle-/Heat-Verhalten passt. Bis dahin bleibt aktive Steuerung aus. Badezimmer, bestehende Automationen, Helfer, SHC und Velair gehören nicht zum Projekt und werden nicht verändert.


