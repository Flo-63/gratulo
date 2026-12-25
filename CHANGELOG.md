# Änderungen

Was sich für Betreiber und Benutzer ändert, neueste zuerst.

## Unveröffentlicht

**Vor dem Update lesen: Versandzeiten können sich verschieben.**

- Uhrzeiten der Aufträge gelten jetzt immer in der Zeitzone `LOCAL_TZ` (Vorgabe `Europe/Berlin`). Bisher galt die Zone des Servers; im Container ist das meist UTC, dann kamen Mails ein bis zwei Stunden später.
- Wöchentliche Aufträge laufen am eingestellten Wochentag. Bisher liefen sie einen Tag später.
- Wer das bisher von Hand ausgeglichen hat, stellt seine Aufträge nach dem Update auf die gewünschten Werte.

Geändert:
- Am 29. Februar Geborene bekommen ihre Mail in Jahren ohne Schalttag am 1. März.
- Wird eine Gruppe gelöscht, kommen ihre Mitglieder in die Standardgruppe. Ihre Aufträge werden wie bisher gelöscht. Die Standardgruppe lässt sich nicht mehr löschen.
- Die Auftragsliste nennt Gruppen, die mangels eigenen Auftrags keine Mails bekommen.
- Bei Personen über 80 fragt das Formular einmal nach und speichert dann.
- API: Aktive Mitglieder werden nur mit `force=true` endgültig gelöscht.

Behoben:
- Gelöschte Aufträge laufen nicht mehr bis zum nächsten Neustart weiter.
- Wiederherstellen aus dem Papierkorb und Fehlermeldungen im Mitgliederformular funktionieren.
- Die Mitgliederliste lässt sich auch sortieren, wenn Angaben fehlen.
- Administratoren lassen sich löschen und können Großbuchstaben im Namen haben. Wird der zweite Faktor abgewählt, entsteht beim nächsten Einschalten ein neuer QR-Code.
- API: Suche, Liste aller Mitglieder und die Anleitung funktionieren.
