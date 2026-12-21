---
name: phasen
description: Mehrere Phasen nacheinander umsetzen (z. B. /phasen 1 5)
argument-hint: <von> <bis>
---
Führe für jede Phase von der ersten bis zur zweiten Zahl in "$ARGUMENTS" nacheinander den Ablauf aus dem Skill `phase` aus.
Halte an, sobald eine Phase ⛔ wird oder ein Gate aus PLAN.md erreicht ist.
Am Ende eine gemeinsame Zusammenfassung in höchstens 15 Zeilen.
