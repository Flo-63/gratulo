---
name: phase
description: Eine Phase aus PLAN.md vollständig umsetzen (z. B. /phase 5)
argument-hint: <Phasennummer>
---
Lies CLAUDE.md, REGELN.md und die Arbeitsdokumente des Projekts (Ordner laut CLAUDE.md, sonst docs/).

Setze Phase $ARGUMENTS aus PLAN.md vollständig um:
1. Status der Phase in PLAN.md auf 🔄.
2. Erst Tests für alle Abnahmekriterien, dann Implementierung.
3. ruff und die komplette Testsuite grün; Fehler selbst beheben.
4. Annahmen und Blockaden in FRAGEN.md. Keine Rückfragen im Dialog.
5. Handbuch, Kurzanleitungen und Bilder anpassen, wenn Oberfläche oder Ablauf betroffen sind und es sie gibt.
6. Status auf ✅ (oder ⛔ mit Verweis auf FRAGEN.md), ein Commit.
7. Zusammenfassung in höchstens 15 Zeilen.
