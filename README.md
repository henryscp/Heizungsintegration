# Smart Heating Control

Smart Heating Control ist eine Home-Assistant-Integration zur raumweisen Heizungsregelung. Sie bringt eine eigene Seite **Heizung** in die Seitenleiste. Profile, Wochenpläne und Regelungswerte werden grafisch in Home Assistant verwaltet; für die Grundfunktionen brauchst du keine Temperatur- oder Zeitplanhelfer.

## Funktionen

- Gemeinsame Profile für Normal, Nacht, Komfort, Eco und Abwesend sowie ein Wochenplan pro Raum
- Raumfühler, Thermostat, Fensterkontakte und Präsenzsensoren pro Raum
- Optionale Synchronisierung des Raumfühlers auf einen externen Temperatureingang des Thermostats
- Optionales externes Automationssignal mit zugehörigem Raumziel in °C
- Zeitlich begrenzte manuelle Raumziele und Aqara-W100-Sollwertsteuerung
- Hausweite Heizfreigabe und Außentemperatur-Sperre
- Wöchentlicher Ventilschutz pro Raum mit Wiederherstellung des vorherigen Sollwerts und Betriebsmodus
- Adaptive Aufwärm- und Nachwärmeschätzung, Lernverlauf und Diagnose
- Optionale Lovelace-Karte für ein Dashboard

Die Heizungsseite zeigt Ist- und Zieltemperatur, Profil, Heizbedarf und Schutzstatus. Im Wochenplan kannst du Zeitstufen bearbeiten, den heutigen Tag automatisch anzeigen lassen und einen Tagesplan auf andere Tage kopieren. Die Profilwerte und Zeitpläne liegen im Integrationsspeicher; du musst dafür keine Helfer anlegen.

## Installation und erste Einrichtung

Installiere die Integration über HACS und starte Home Assistant neu. Füge anschließend **Smart Heating Control** unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** hinzu. Der erste angelegte Raum wird als Pilot markiert; du kannst mit dem Raum beginnen, den du zuerst übernehmen möchtest.

Im Dialog **Raumgeräte** ordnest du die Entitäten dieses Raums zu:

1. Raumname und externen Raumtemperaturfühler
2. Thermostat und – falls unterstützt – dessen Temperatureingang für den Raumfühler
3. Fensterkontakte und Präsenzsensoren des Raums
4. Optional ein externes Automationssignal und die zugehörige Zieltemperatur
5. Optional den Aqara-W100-Sollwertausgang

Der Temperaturfühler des Raums muss die tatsächliche Raumtemperatur messen. Sobald du einen passenden Thermostateingang auswählst, synchronisiert die Integration den Raumfühler dorthin. Prüfe vor dem Einschalten der aktiven Steuerung, ob dein Thermostat den externen Fühler verwendet. Die Steuerung ist anfangs ausgeschaltet und kann zunächst im Beobachtungsmodus geprüft werden.

Die Personen für das hausweite Abwesenheitsprofil wählst du im Dialog des ersten Raums. Globale Einstellungen wie Heizung-Hauptschalter und Außentemperatursperre bearbeitest du auf der Seite **Heizung**, nicht bei den Raumgeräten.

### Externe Automationen

Eine Automation kann ein `input_boolean` oder einen `binary_sensor` als Heizsignal verwenden und den zugehörigen Celsius-Zielwert in einer `input_number`, `number` oder einem Temperatursensor bereitstellen. Wenn das Signal aktiv ist und der Zielwert zwischen 5 und 30 °C liegt, übernimmt Smart Heating diesen Wert für den Raum. Die Anforderung bleibt aktiv, bis die Automation das Signal ausschaltet. Danach kehrt die Regelung zum Zeitplan oder Profil zurück. Sicherheits-Sperren, Hausabwesenheit sowie manuelle und W100-Ziele haben Vorrang. Die Automation meldet nur Zustand und Zielwert; sie darf das Thermostat nicht selbst steuern.

## Regelung und Schutz

Der Wochenplan bestimmt das aktuelle Profil. Ein global fest gewähltes Profil übersteuert die Wochenpläne. Ein unbelegter Raum kann nach dem Präsenz-Timeout ein eigenes Profil verwenden. Fensterkontakte sperren bei offenem oder nicht verfügbarem Zustand. Sind die Hauspersonen ausgewählt, gilt das Abwesenheitsprofil nur dann, wenn alle eindeutig abwesend sind.

Der Heizung-Hauptschalter bedeutet **An = Heizung freigegeben**, **Aus = gesperrt**. Eine konfigurierte Außentemperatursperre greift ab ihrem Grenzwert. Fehlerhafte oder nicht verfügbare Sperrsensoren sperren vorsichtshalber.

Der Ventilschutz wird pro Raum eingeschaltet. Er läuft montags um 12 Uhr, wenn die Heizfreigabe ausgeschaltet ist oder die Außentemperatur über dem Grenzwert liegt. Das Thermostat wird für zwei Minuten auf 23 °C und für eine Minute auf 12 °C gestellt. Danach stellt Smart Heating den zuvor geltenden Sollwert und Betriebsmodus wieder her. Währenddessen pausieren die normale Sollwertausgabe und das Lernen für diesen Raum.

Manuelle Änderungen und W100-Ziele gelten befristet. Ein W100 kann pro Raum zugeordnet werden; dieselbe Quelle kann mehreren Räumen zugewiesen sein. Sein Ziel gilt unabhängig von der aktuellen Zeitplanstufe bis zum früheren Zeitpunkt aus der eingestellten Höchstdauer und der täglichen Reset-Uhrzeit. Der Zeitplanwechsel beendet es nicht.

Die adaptive Funktion sammelt getrennte Beobachtungen zur Aufwärmrate und Nachwärme. Vorheizen beginnt erst nach genügend gültigen Lernproben. Verlaufskurven benötigen Recorder-Daten für die betreffenden Entitäten.

## Badezimmer- und Duschfunktionen

Eine bestehende Dusch-Erkennungsautomation kann über ein externes Heizsignal und den zugehörigen Celsius-Zielwert eingebunden werden. Sie kann weiter Feuchte erkennen und etwa das Badlicht steuern; die Automation soll keine Thermostat-Sollwerte senden. Smart Heating übernimmt das Raumziel und den Raum-Ventilschutz.

Eine separate Home-Assistant-Automation kann die Dusche künftig erkennen und einen Zustand an Smart Heating melden. Damit beide Systeme sich nicht widersprechen, soll die Automation selbst keine Thermostat-Sollwerte schreiben; die Integration soll allein das Raumziel und den Thermostat steuern. Die vorhandene Bad- und Duschsteuerung bleibt bis zur vollständigen Umsetzung und Prüfung unverändert.

## Optionale Dashboard-Karte

Die Seitenleistenseite funktioniert ohne Lovelace-Karte. Wenn du zusätzlich eine Karte im Dashboard möchtest, füge unter **Einstellungen → Dashboards → Ressourcen** die JavaScript-Modul-Ressource `/smart-heating/smart-heating-card.js` hinzu. Erstelle dann eine manuelle Karte vom Typ `custom:smart-heating-card`. Die Karte erkennt konfigurierte Räume und Profilwerte automatisch.

## Änderungen

### v0.5.0

- Das Thermostat zeigt im normalen Betrieb das berechnete Raumziel; ein ausgeschaltetes Thermostat wird nicht durch Sollwertschreibungen wieder aktiviert.
- Der Heizung-Hauptschalter sperrt bei **Aus** die Sollwertschreibungen und lässt den separaten Ventilschutz unberührt.
- W100-Ziele steuern zugeordnete Räume unabhängig von der Zeitplanstufe und laufen nach der Höchstdauer oder zum täglichen Reset ab – je nachdem, was zuerst eintritt.

### v0.6.0 – in Vorbereitung

- Globale Heizfreigabe und Außentemperatursperre lassen sich zentral auf der Heizungsseite einstellen.
- Für den Außentemperaturfühler werden nur Celsius-Temperatursensoren angeboten.
- Der Raumgeräte-Dialog enthält keine globalen Heizsperren mehr.
- Ein externes Signal-/Zielwertpaar kann ein vorübergehendes Raumziel auslösen. Smart Heating bleibt allein für die Thermostatsteuerung zuständig.
- Die Raumgerätefelder sind nach Raumfühler, Thermostat, Raumsensoren und Steuereingängen angeordnet.
- Der native wöchentliche Ventilschutz kann für jeden Raum einzeln aktiviert werden. Er läuft nur bei Heizfreigabe-Aus oder über der Außentemperaturgrenze und stellt anschließend den vorherigen Thermostatmodus und Sollwert wieder her.

## Noch offene Funktionen

- Verknüpfung der Bad- und Fensterbenachrichtigungen mit dem bestehenden Benachrichtigungsskript
- Prüfung der konkreten Raumgeräte und des externen Thermostateingangs vor dem Wechsel eines bestehenden Raums

Vor einem Wechsel des Badezimmers müssen die offenen Funktionen mit den bestehenden Geräten und Automationen abgeglichen und getestet sein. Die Integration schaltet oder löscht bestehende Automationen und Helfer nicht automatisch.
