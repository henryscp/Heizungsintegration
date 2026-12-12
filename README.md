# Smarte Heizungssteuerung

Eine eigenständige Home-Assistant-Custom-Integration mit einer grafischen Heizungsseite direkt in der linken Seitenleiste. Die Räume werden einzeln eingerichtet; Temperaturprofile, Wochenzeiten und Regelungsoptionen werden anschließend auf der Seite **Heizung** bedient. Es sind weder ein Dashboard noch ein Schedule-, Temperatur- oder Konfigurationshelfer erforderlich.

## Bedienung

Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** wählst du Raumname, externen Raumtemperaturfühler und Climate-Thermostat aus. Ein W100-Temperaturfühler kann hier ausgewählt werden, sofern Home Assistant ihn als Temperatur-Entity unter sensor.* bereitstellt. Für jeden weiteren Raum wird ein eigener Raum-Eintrag hinzugefügt; die Lovelace-Karte zeigt nur die tatsächlich eingerichteten Räume. Diese Geräteauswahl bleibt bewusst im Einrichtungsdialog, weil sie installationabhängig ist. Danach erscheint **Heizung** in der Home-Assistant-Seitenleiste. Die Integration zeigt ihre Version in der Oberfläche; HACS zeigt bei veröffentlichten Releases die Release-Version.

Die Heizungsseite bietet eine Raumübersicht mit Ist-/Zieltemperatur, Heizbedarf und Sicherheitsstatus, einen Raumdetaildialog für befristete manuelle Änderungen, fünf gemeinsame Temperaturprofile (Normal, Nacht, Komfort, Eco und Abwesend), einen Zeitplan-/Hausmodus sowie einen Wochenplan pro Raum mit Tagesauswahl, Profilstufen und grafischer Zeitachse. Die Zeitachse markiert den aktuellen Zeitpunkt am heutigen Wochentag. Einen Tagesplan kannst du auf einen anderen Wochentag kopieren. Unter **Lernen & Verlauf** zeigt die Raumansicht die aufgezeichnete Raumtemperatur, das berechnete Ziel, Heizphasen sowie den Verlauf der gelernten Aufwärmrate und Nachwärme. Die Kurven verwenden Home Assistants Recorder-Daten; ausgeschlossene oder noch nicht aufgezeichnete Entities können daher keinen Verlauf liefern. Profiltemperaturen, Regelungswerte, Fensterkontakte, Raumanwesenheit und die Personen für die automatische Abwesenheit lassen sich dort ohne Helfer bearbeiten. Profilwerte und Wochenpläne werden im eigenen Integrationsspeicher abgelegt, nicht in input_number-Helfern.

## Sicherheit und Regelung

- Jeder Raum besitzt einen separaten Config Entry. Der Büro-Pilot ist gekennzeichnet; aktive Sollwertsteuerung bleibt standardmäßig ausgeschaltet.
- Die globale Moduswahl „Zeitplan“ verwendet die im Integrationsspeicher abgelegten Wochenpläne. Ein fest gewähltes globales Profil übersteuert die Raumzeitpläne, bis wieder „Zeitplan“ aktiviert wird.
- Die Regelung nutzt den ausgewählten externen Raumfühler, Hysterese, gelernte Aufwärmrate und Nachwärme. Vorheizen erfolgt nur innerhalb der konfigurierten Grenze.
- Bei nicht verfügbaren Messwerten wird kein normaler Heizbedarf abgeleitet. Ist aktive Steuerung eingeschaltet, sendet der Regler den konfigurierten sicheren Leerlauf-Sollwert an das ausgewählte Climate-Gerät.
- Manuelle Raumänderungen laufen nach der eingestellten Dauer ab. Quellen haben eine Priorität; Sicherheitsentscheidungen können dadurch nicht von einer niedrigeren Quelle verdrängt werden.
- Ein ausgewählter Fensterkontakt sperrt die Heizung bei „offen“, „unknown“, „unavailable“ oder fehlender Entity. Ein Raum-Präsenzsensor senkt das Profil erst nach der konfigurierten Inaktivitätszeit; bei unbekanntem Zustand bleibt das normale Profil erhalten.
- Das globale Abwesenheitsprofil greift nur, wenn mindestens eine Person ausgewählt ist und alle ausgewählten Personen explizit `not_home` melden. Unbekannte Zustände gelten nicht als Abwesenheit.
- Diagnoseentitäten dokumentieren Raumtemperatur, Ziel, Heizbedarf, Entscheidung, Lernstatus und Präsenz-/Fenstersperren.

## Installation zur Entwicklung

Kopiere `custom_components/smart_heating` nach `config/custom_components/` und starte Home Assistant neu. Füge die Integration über **Einstellungen → Geräte & Dienste** hinzu. Die Integration registriert ihre Seitenleistenoberfläche automatisch; Dashboard-Ressourcen oder eine Lovelace-Karte müssen nicht angelegt werden.

## Optionale Dashboard-Karte

Wenn du die Übersicht und Profiltemperaturen zusätzlich im Dashboard bedienen möchtest, füge unter **Einstellungen → Dashboards → Ressourcen** die JavaScript-Modul-Ressource `/smart-heating/smart-heating-card.js` hinzu. Lege danach eine manuelle Karte mit `type: custom:smart-heating-card` an. Die Karte erkennt die Räume und das globale Heizprofil automatisch; du musst keine Entity-IDs in der Kartenkonfiguration eintragen. Im Raumdetail siehst du den aktiven Profilnamen, den ausgewählten Temperaturfühler und eine verständliche Reglerentscheidung. Im Kartenbereich **Profiltemperaturen** kannst du Normal, Nacht, Komfort, Eco und Abwesend bearbeiten und speichern. Die Seitenleistenseite **Heizung** bleibt weiterhin verfügbar.

## Noch geplante Regelungsfunktionen

Die Raumansicht zeigt jetzt Recorder-Verläufe und aktuelle Lernschätzungen. Als nächste Regelungserweiterungen stehen getrennte Lernproben-/Qualitätskennzahlen, Erkennung manueller Sollwertänderungen am Thermostat mit Quellenpriorität sowie eine konfigurierbare Master-Heizfreigabe und Außentemperatur-Sperre an. Danach können Sensorabgleich zum Thermostat und ein zentraler Ventilschutz geprüft werden. Dafür müssen die tatsächlichen Gerätefunktionen und vorhandenen Automationen je Raum berücksichtigt werden; die Integration soll keine bestehende Logik doppelt ausführen.

## Noch vor dem Büro-Pilot zu prüfen

Die aktuellen Raumfühler- und Thermostat-Entities müssen bei der Einrichtung ausgewählt werden. Vor Aktivierung ist mit dem konkret gewählten Climate-Gerät zu prüfen, wie es Sollwerte im Leerlauf annimmt und ob Idle-/Heat-Verhalten passt. Bis dahin bleibt aktive Steuerung aus. Badezimmer, bestehende Automationen, Helfer, SHC und Velair gehören nicht zum Projekt und werden nicht verändert.
