---
name: branch-phase
description: Eine Erweiterung auf eigenem Branch umsetzen (z. B. /branch-phase 14 "Segmente")
argument-hint: <Phasennummer> "<Titel>"
---
Lies CLAUDE.md, REGELN.md und die Arbeitsdokumente des Projekts.

1. Ausnahme zur Git-Regel: Erstelle vom aktuellen Stand aus genau einmal `git switch -c phase-<Nummer>` (Nummer aus "$ARGUMENTS"). Danach nur dort arbeiten, den Hauptbranch nicht anfassen, nichts ausrollen.
2. Ist die Phase in PLAN.md noch nicht beschrieben: aus FEEDBACK.md („Offen“) bzw. dem Text in "$ARGUMENTS" eine Phase mit Abnahmekriterien anlegen.
3. Umsetzen wie im Skill `phase`, bei Schemaänderungen mit Migration und Test „Ergebnis vorher = nachher“, auch gegen Kopien vorhandener Sicherungen.
4. Commit auf dem Branch, Zusammenfassung mit Befehl für einen lokalen Test mit Testdaten.
