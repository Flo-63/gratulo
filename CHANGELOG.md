# Änderungen

Was sich für Betreiber und Benutzer ändert, neueste zuerst.

Das Image `florianmoesch/gratulo:latest` ist immer die neueste Version mit Nummer. Jede Version gibt es auch einzeln, zum Beispiel `florianmoesch/gratulo:1.0.0`.

## Unveröffentlicht

**Vor dem Update:** Die Warteschlange auf der Seite der Aufträge sollte leer und gerade kein Auftrag fällig sein. Eine neue Tabelle (`mailer_job_runs`) entsteht beim Start von selbst, vorhandene Daten bleiben unverändert.

- Verpasste Aufträge werden am selben Tag nachgeholt, spätere Tage stehen als „Nicht gelaufen“ im Protokoll.
- Ist der Mailserver gestört, warten die Mails höchstens 24 Stunden. Nicht zustellbare Mails stehen mit Namen und Grund im Protokoll des Auftrags.
- Ein hängender Mailserver blockiert den Versand nicht mehr (Zeitlimit).
- Mehrere Prozesse und ein Neustart führen nicht mehr zu doppelten oder verlorenen Mails.
- `MAILER_RATE_LIMIT` und `MAILER_RATE_WINDOW` wirken jetzt. Bisher galten immer 40 Mails je Minute.
- Beim CSV-Abgleich werden Familienmitglieder mit gemeinsamer E-Mail-Adresse einzeln erkannt. Bisher fielen Ein- und Austritte dort nicht auf.
- Mit den mitgelieferten Compose-Dateien überstehen wartende Mails auch einen Absturz von Redis. Beim ersten Update beginnt Redis mit leerer Warteschlange.
- Neu einstellbar: `SMTP_TIMEOUT_SECONDS`, `MAIL_MAX_AGE_HOURS`.

## 25.12.2026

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
