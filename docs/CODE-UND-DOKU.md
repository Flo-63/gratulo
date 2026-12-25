# Code, Aufräumen und Dokumentation

Aus `dev-standard`, in fester Version. **Nicht hier ändern.** Gilt für alle Python-Projekte und ergänzt `REGELN.md`. Für FastAPI mit Jinja2 kommt `CODE-FASTAPI.md` dazu, wenn das Projekt sie eingebunden hat. Entschieden von Flo am 25.12.2026.

## 1. Geltung

- Neuer und geänderter Code folgt diesen Regeln sofort. Bestehender Code wird nur auf Auftrag aufgeräumt, nie nebenbei.

## 2. Struktur und Pakete

- Ab etwa 20 Modulen liegt der Code nicht mehr flach in einem Ordner, sondern nach Aufgabe in wenigen Paketen. Abhängigkeiten laufen nur in eine Richtung: von den Seiten über die Fachlogik zu den Grundlagen.
- Jedes Paket hat eine `__init__.py`, deren Docstring in ein, zwei Sätzen sagt, was hineingehört.
- Einstiege, die von außen aufgerufen werden, bleiben beim Umbau unter ihrem Namen erreichbar, zum Beispiel der Startbefehl im Container oder ein `python -m …` aus einer Betriebsanleitung. Sie bleiben oben im Paket liegen.
- Modulnamen sind über alle Pakete eindeutig. So ist ein Umbau ein reines Umbenennen der Importe, und jeder Import zeigt, woher etwas kommt. Ausgenommen ist `app/standard/`: Die gemeinsamen Bausteine sind die unterste Schicht und werden immer mit vollem Pfad importiert (`from app.standard import version`).

## 3. Einstellungen

Ergänzt „Technik“ und „Sicherheit und Daten“ in `REGELN.md`.

- Was vom Server oder Betreiber abhängt, kommt aus Umgebungsvariablen mit eigenem Präfix: Adresse, Mailserver, Geheimnisse, Pfade, Proxys, technische Grenzen. Die Vorlage ist `.env.example`.
- Pflicht-Geheimnisse werden beim Start geprüft. Fehlt eines oder ist es zu kurz, startet die Anwendung nicht, außer im Testmodus.
- Was Nutzer pflegen, steht in der Datenbank und wird in der Oberfläche geändert, etwa Branding, Rechtliches und Mailtexte.
- Fachlich entschiedene Werte wie Fristen und Grenzen stehen ebenfalls in der Datenbank. Im Code steht nur die Vorgabe für die Erstbefüllung, mit Verweis auf die Entscheidung.
- Eine Pflegeseite dafür muss es nicht sofort geben. Bis dahin nennt das Handbuch den Wert und den Weg, ihn zu ändern.
- Technische Größen, die niemand fachlich entscheidet, bleiben benannte Konstanten am Kopf ihres Moduls, zum Beispiel Wartezeit auf die Datenbank, Feldlängen oder Blockgrößen.
- Prüfung beim Aufräumen: im Code nach Hostnamen, Adressen, Ports und `http(s)://` suchen. Treffer sind nur in der Konfiguration erlaubt.

## 4. Toter und doppelter Code

- Vor dem Entfernen wird gesucht, wer etwas benutzt. Gesucht wird nach Funktionen, Konstanten und Klassen auf Modulebene, die weder im Code noch in Vorlagen oder Skripten vorkommen. Tests zählen nicht als Nutzer.
- Unbenutzte Parameter werden samt allen Aufrufstellen entfernt. Ausgenommen sind Parameter, die ein Framework vorgibt, etwa Abhängigkeiten für Rechte oder die Signatur eines Typs.
- Hüllen ohne eigene Logik werden aufgelöst, etwa eine Funktion, die nur ein Attribut zurückgibt.
- Zweige mit identischem Inhalt werden zusammengelegt.
- Doppelte Angaben werden an eine Quelle gebunden. Beispiel: erlaubte Dateitypen für Code und Vorlage aus einer Konstante, die die Vorlage als globale Variable bekommt.
- Ungenutzte CSS-Klassen werden entfernt. Zusammengesetzte Namen (`stand-{{ zustand }}`) findet eine einfache Suche nicht.
- Überholte Dokumente werden ersetzt oder gelöscht, etwa die Einrichtungsanleitung einer Projektvorlage.

## 5. Länge und Komplexität

- Eine Funktion mit mehr als 10 Zweigen (ruff C901) oder mehr als 50 Anweisungen wird zerlegt, wenn sich ein Teil mit eigenem Namen herauslösen lässt, zum Beispiel: Person suchen, Anmeldungen anlegen, nach dem Anmelden melden.
- Beim Zerlegen bleiben die Reihenfolge der Schritte und alle Zwischenwerte gleich. Beispiel: derselbe Zeitstempel für alle Teilschritte statt einer neuen Uhrzeit im Helfer.
- Bei Sicherheit und Geld geht Sicherheit vor Eleganz: Sperren bei gleichzeitigem Zugriff, Warteliste, Bestätigung. Vor dem Zerlegen wird geprüft, ob Tests diese Abläufe abdecken. Fehlen sie, werden sie zuerst geschrieben.
- Knapp über der Grenze darf eine Funktion bleiben, wenn sie als ein Ablauf besser zu lesen ist. Der Grund wird festgehalten.

## 6. Docstrings

- Sie stehen in der Sprache des Projekts. Deutsch ist richtig, wenn Oberfläche, Dokumentation und Fachsprache deutsch sind. Englisch lohnt sich erst, wenn Mitwirkende ohne Deutschkenntnisse dazukommen.
- Es gilt der Google-Stil, geprüft von ruff (Abschnitt 7).
- **Modulkopf:** Die erste Zeile ist eine Zusammenfassung mit Punkt. Darunter stehen bei Bedarf Zweck, Zusammenspiel und Besonderheiten. Kein Kasten mit Projekt, Datei, Datum und Autor; das führt Git.
- **Funktionskopf:**
  - Die Zusammenfassung steht in einer Zeile, endet mit Punkt und sagt, was die Funktion tut („Prüft …“, „Legt … an“), nicht wie.
  - Bei Bedarf folgt eine Beschreibung: worauf zu achten ist und warum etwas so ist.
  - Dann kommen `Args:`, `Returns:` und `Raises:`. Leere Abschnitte entfallen, Typen stehen nur in der Signatur.
  - Diese Abschnitte werden aus dem Code abgeleitet, nicht geschätzt. Zu `Raises` gehören auch Ausnahmen aus privaten Helfern desselben Moduls, die die Funktion aufruft.
  - Kleine, selbsterklärende Helfer kommen mit einer Zeile aus.
- Docstrings von Kommandozeilen-Werkzeugen dienen auch als Hilfetext (`argparse(description=__doc__)`). Ihr Kopf bleibt deshalb ohne Rahmen.
- Für häufige Parameter gibt es im Projekt einheitliche Formulierungen, zum Beispiel `jetzt`: „Aktueller Zeitpunkt (UTC).“

Vorlage Modulkopf:

```python
"""Versand der Warteschlange.

Aus den Bausteinen entstehen Text, HTML und Kalenderdatei; verschickt wird über SMTP oder im
Testmodus in eine Datei. Fehler werden mit wachsendem Abstand wiederholt.
"""
```

Vorlage Funktionskopf:

```python
def anmelden(
    session: Session,
    u: Any,
    v: Veranstaltung,
    termin_ids: Sequence[int],
    angaben: Angaben,
    *,
    wer: str = TEILNEHMER,
    ueberbuchen: bool = False,
) -> Ergebnis:
    """Meldet an oder setzt auf die Warteliste und verschickt die passende Mail.

    Ob eine Adresse schon angemeldet ist, erfährt nur sie selbst per Mail: Geprüft wird erst die
    Belegung, dann die Person, und das Ergebnis sieht für den Aufrufer gleich aus.

    Args:
        session: Offene Datenbanksitzung für Änderungen.
        u: Umfeld der App mit Uhr, Einstellungen und Postbote.
        v: Die Veranstaltung.
        termin_ids: Nummern der gewählten Termine.
        angaben: Was die Person im Formular eingetragen hat.
        wer: Wer handelt; steht so im Protokoll.
        ueberbuchen: Auch ohne freien Platz anmelden (nur Veranstalter).

    Returns:
        Was angemeldet, vorgemerkt oder schon vorhanden war.

    Raises:
        BuchungsFehler: Wenn eine Eingabe nicht passt; betroffenes Feld: „termin“, „begleitung“,
            „mitbringen“, „sonstiges“.
    """
```

Kurzform für kleine Helfer:

```python
def _koeffizienten(bild: Image.Image) -> int:
    """Speicher, den libjpeg für ein progressives JPEG mindestens braucht."""
```

## 7. ruff

- Die gemeinsamen Einstellungen stehen in `ruff-standard.toml` und werden nur in `dev-standard` geändert. Das Projekt bindet sie mit `extend = "ruff-standard.toml"` ein und ergänzt eigene Ausnahmen mit Grund unter `extend-per-file-ignores`.
- Solange der Bestand eines Projekts nicht aufgeräumt ist, schaltet es die Docstring-Regeln mit `extend-ignore = ["D"]` ab. Der Grund steht in der `CLAUDE.md` unter „Besonderheiten“.
- Lange Funktionen sucht man beim Aufräumen mit `ruff check app --select C901,PLR0912,PLR0915,ARG`. Diese Regeln sind nicht dauerhaft eingeschaltet.

## 8. Aufräumen bei unverändertem Verhalten

1. Überblick verschaffen: Zahl und Größe der Module, Funktionen ohne Docstring, unbenutzte Namen, Komplexität, fest eingebaute Werte.
2. Getrennt vom ausrollbaren Stand arbeiten. Dafür gibt es einen eigenen Branch; der Auftrag zum Aufräumen erlaubt ihn.
3. In Schritten mit je eigenem Commit und vollem Testlauf: Totes und Doppeltes entfernen, Docstrings schreiben, in Pakete umbauen, lange Funktionen zerlegen, Doku anpassen.
4. Nach Suchen und Ersetzen nach falschen Treffern suchen: Ein Attribut wie `app.einstellungen` sieht aus wie ein Modulpfad und wird leicht mit umgeschrieben.
5. Was nur mit geändertem Verhalten oder einer Migration sauber würde, wird nicht geändert, sondern als Vorschlag gesammelt.
6. Erst übernehmen, wenn der vorige Stand ausgerollt ist, damit Fehlerkorrekturen davor auf dem Hauptstand landen können. Übernommen wird als einzelne Commits je Schritt.
7. Zum Schluss ein kurzer Bericht: was entfernt, was umgebaut, was offen ist.

## 9. Gliederung der README.md

1. **Titel und zwei, drei Sätze:** was die Anwendung tut, für wen, und wo sie läuft.
2. **Schnellstart:** Voraussetzungen, Umgebung, Abhängigkeiten, lokaler Start mit Beispieldaten, als Befehle zum Kopieren.
3. **Tests:** Befehle für geänderte Teile, Volllauf und Sicherheitsprüfung.
4. **Wo was steht:** zuerst die Architektur („hier anfangen“), dann Konzept, Entscheidungen, Annahmen, Plan, Betrieb, Ausrollen, Sicherheit, Hilfetexte, Arbeitsregeln und die übrigen Unterlagen in `docs/`.
5. **Mitarbeiten:** Sprache und Docstring-Stil; erst Tests, dann Code; neue Dateien in der Testzuordnung; Schemaänderungen nur mit Migration; Gestaltungswerte nur über Tokens; keine fest eingebauten Betriebswerte.
6. **Arbeiten mit Claude Code:** wie Rückmeldungen gesammelt und abgearbeitet werden, wo die Befehle liegen.

Nicht hinein gehören die Einrichtungsschritte einer Projektvorlage. In öffentlichen Repos entfallen Serverangaben und Abschnitt 6.

## 10. Gliederung der docs/ARCHITEKTUR.md

1. **Wozu das Dokument ist**, mit Verweisen auf Konzept, Entscheidungen und Annahmen.
2. **Grundsätze** des Aufbaus.
3. **Pakete und Module:** je Paket eine Tabelle Modul → Aufgabe, dazu die Richtung der Abhängigkeiten und was oben im Paket bleibt.
4. **Weg einer Anfrage.**
5. **Oberfläche.**
6. **Tests:** Stufen, Auswahl nach Änderung, Volllauf, Sicherheitsprüfung, Docstring-Prüfung mit kurzem Beispiel.
7. **Neue Funktion, kurz:** die Schritte von der Fachfunktion bis zur Doku.

Was bei FastAPI in die Abschnitte gehört, steht in `CODE-FASTAPI.md`. Das Dokument wird bei jeder Änderung am Aufbau mitgepflegt.
