# Smarte Heizungssteuerung (Entwurf)

Eine eigenständige Home-Assistant-Custom-Integration. Jede konfigurierte Raumsteuerung ist unabhängig und startet im Beobachtungsmodus; erst nach expliziter Aktivierung sendet sie Sollwerte an das ausgewählte Climate-Gerät. Für den Pilot ist das Büro vorgesehen, aber reale Entities müssen bei der Einrichtung ausgewählt werden.

## Stand

Dieses Repository enthält den Integrationskern und ein Lovelace-Kartenkonzept als Startpunkt. Unterstützte Klimageräte und deren Verhalten müssen vor dem Pilotbetrieb konkret geprüft werden. Keine Änderung an der vorhandenen HA-Instanz ist Teil dieses Projekts.

## Architektur

- Ein Config Entry pro Raum, Auswahl von Raumfühler, Climate-Gerät, optionalem Schedule-Helper und Wirkmodus über HA-Selektoren.
- Ein isolierter Regler pro Raum mit Hysterese, Begrenzungen, Sensor-Failsafe und lernabhängigem Vorheizen zum nächsten Schedule-Start sowie gelernter Nachwärme.
- Globale Profile (Normal, Nacht, Komfort, Eco, Abwesend) gelten raumübergreifend. Für „Normal“ kann optional ein über den Entity-Selector gewählter `input_number` eingebunden werden, etwa ein W100-Sollwert-Helfer. Jeder Raum hat einen eigenen Schedule-Helper; manuelle Overrides haben Quelle, Priorität und Ablaufzeit.
- Die globalen Profilwerte lassen sich in den Optionen eines Raums einstellen und werden zentral gespeichert.
- Die Raum-Profilwähler synchronisieren die Auswahl über alle geladenen Raum-Entries.
- Diagnoseentitäten machen Reglerentscheidung und Lernstatus nachvollziehbar.
- Die Lovelace-Karte ist nötig für die gewünschte zentrale Übersicht und das Raumdetail als Overlay; HA-eigene Entities allein bieten diese Bedienoberfläche nicht.

## Installation zur Entwicklung

Kopiere `custom_components/smart_heating` nach `config/custom_components/`. Nach Neustart erscheint die Integration in **Einstellungen → Geräte & Dienste**. Zunächst nur Beobachtungsmodus wählen. Der Produktivmodus erfordert Auswahl realer Entities und einen separaten Kompatibilitätstest.

## Lovelace-Karte

Die mitgelieferte Karte ist für die gewünschte zentrale Übersicht mit Raumdetail-Overlay vorgesehen. Sie wird unter `config/www/smart-heating-card.js` bereitgestellt und als JavaScript-Modul in den Dashboard-Ressourcen registriert. Die Entity-IDs werden pro HA-Installation aus den erstellten Entities entnommen; Beispiel:

```yaml
type: custom:smart-heating-card
title: Heizung
rooms:
  - name: Büro
    pilot: true
    climate: climate.<raumregelung>
    temperature: sensor.<raumtemperatur>
    demand: sensor.<heizbedarf>
    decision: sensor.<reglerentscheidung>
    profile: select.<heizprofil>
    warmup: sensor.<aufwaermrate>
    residual: sensor.<nachwaerme>
    room_id: <config-entry-id>
    clear_override: true
```

Die Platzhalter sind absichtlich keine geratenen Entity-IDs. Beim Tippen auf einen Raum öffnet sich die Detailansicht; die Zielwertänderung verwendet die Raum-Climate-Entität und läuft als befristetes manuelles Override.

Im Leerlauf bekommt das ausgewählte Thermostat den einstellbaren Ruhe-Sollwert. Die Raumregelungs-Climate-Entität behält den angeforderten Raumzielwert für die Anzeige. Ob das physische Thermostat selbst im Leerlauf weiterhin den Raumzielwert anzeigt, hängt vom Gerät ab und muss vor dem Pilotbetrieb geprüft werden.

## Offen vor Pilot

Prüfen, wie das ausgewählte Thermostat Idle/Heat, Zieltemperatur und externe Raumtemperatur verarbeitet; Zieltemperatur im Ruhemodus festlegen; Büro-Entities auswählen; Kartenressource registrieren; erst danach Pilot freigeben. Keine Badezimmersteuerung anbinden.

