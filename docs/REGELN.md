# Gemeinsame Regeln für alle Projekte

Aus `dev-standard`, in fester Version. **Nicht hier ändern:** Ein Test prüft das, und die nächste Übernahme brächte den alten Stand zurück. Eingebunden wird die Datei über die `CLAUDE.md` des Projekts.

**Vorrang:** `ENTSCHEIDUNGEN.md` des Projekts, dann die Besonderheiten in seiner `CLAUDE.md`, dann diese Datei. „Arbeitsdokumente“ sind KONZEPT, PLAN, ENTSCHEIDUNGEN, FRAGEN und FEEDBACK; der Ordner ist `docs/`, wenn die `CLAUDE.md` nichts anderes nennt.

## Arbeit am Code
- Vor Änderungen am Code `CODE-UND-DOKU.md` lesen, dazu `CODE-FASTAPI.md`, soweit vorhanden. Beide liegen neben dieser Datei.
- Neuer und geänderter Code folgt ihnen sofort. Bestehender Code wird nur auf Auftrag aufgeräumt.

## Neue Regeln
- Nennt Flo eine Regel, wird sie im Projekt umgesetzt und in der `CLAUDE.md` unter „Besonderheiten“ festgehalten, immer mit Datum und Grund.
- Könnte sie auch für andere Projekte gelten, kommt sie zusätzlich unter „Vorschläge für den Standard“. Dort sammelt `dev-standard` sie ein, und Flo entscheidet.
- Ändert sich Oberfläche, Ablauf oder Betrieb durch Arbeit von außerhalb des Projekts, steht das im selben Commit in `ENTSCHEIDUNGEN.md`.

## Arbeitsweise
- Vor jedem Auftrag die Arbeitsdokumente lesen, FEEDBACK nur auf Auftrag (`/feedback`).
- Eine Phase bzw. ein Auftrag wird vollständig abgearbeitet: Code, Tests, Doku, Status in PLAN.
- **Keine Rückfragen im Dialog.** Ist eine vernünftige Annahme möglich: umsetzen und in FRAGEN unter „Getroffene Annahmen“ eintragen (Nummer A<n>, Phase, Datei, Grund). Blockiert die Unklarheit wirklich: unter „Blockierend“ eintragen und mit dem nächsten Schritt weitermachen.
- Fragen wie „Prüfe, ob …“ sind Analysen: berichten, nichts ändern.
- Vom Konzept wird nie stillschweigend abgewichen: umsetzen, KONZEPT anpassen, in FRAGEN begründen.
- Neue Abhängigkeiten nur mit Eintrag in FRAGEN.
- Zum Schluss eine Zusammenfassung in höchstens 15 Zeilen: was gebaut wurde, Teststand, neue Annahmen, offene Entscheidungen, Befehl zum Ausprobieren. Nicht Geprüftes wird genannt.

## Tests
- Testgetrieben: erst Tests für die Abnahmekriterien, dann der Code. Fertig ist nur, was als Test grün ist. Jeder behobene Fehler bekommt einen Regressionstest.
- Vor jedem Commit `scripts/tests.sh geaendert`. Der Volllauf `scripts/tests.sh voll` ist Pflicht vor Abschluss einer Phase, vor Version, Push und Deploy und bei Änderungen an Datenmodell, Anmeldung, Rechten oder Abhängigkeiten.
- Neue Dateien in `tests/testzuordnung.toml` eintragen.
- Seiten, die Fremde am eigenen Handy öffnen, laufen in den Browser-Tests zusätzlich mit WebKit im Handy-Profil, übrige Seiten nicht. Grund: Fehler nur auf dem iPhone fallen sonst nicht auf.
- Wackelige Tests werden repariert, nicht wiederholt. Der nächste Schritt beginnt erst, wenn die Prüfung des vorigen fertig ist.

## Git
- Auf dem Branch arbeiten, auf dem gestartet wurde. Ein neuer Branch nur auf ausdrücklichen Auftrag (`/branch-phase`). Ein Auftrag zum Aufräumen erlaubt einen eigenen Branch.
- Kein `push`, `reset --hard`, `rebase` und `checkout`, kein `commit --amend`. Korrekturen sind neue Commits.
- Je Phase bzw. Auftrag ein Commit mit sprechender deutscher Nachricht, beim Aufräumen einer je Schritt. Fremde, nicht versionierte Dateien nicht mitnehmen, sondern erwähnen.
- Pushen, Ausrollen und Veröffentlichen macht Flo. `kamal proxy reboot` und `kamal proxy remove` nie: Mehrere Apps teilen sich den Proxy.

## Technik
- Neues mit Python 3.12, `uv`, FastAPI, SQLAlchemy 2, Jinja2, reinem JavaScript und eigenem CSS ohne Build-Schritt. Tests mit pytest und Playwright.
- Die venv liegt in `~/.venvs/<projekt>` und ist als `.venv` verlinkt. Den Link nie löschen oder ersetzen, keine zweite anlegen.
- Keine festen Einstellungen im Code: Betrieb über Umgebungsvariablen mit `.env.example`, Fachliches in der Datenbank, auch Fristen und Grenzen. Fehlt noch eine Pflegeseite, nennt das Handbuch den Wert und den Weg, ihn zu ändern.
- Hinweistexte, Spalten und Auswahlwerte aus derselben Definition erzeugen, die der Code nutzt.
- Fachliche Daten nur anfügen; Korrekturen sind neue, protokollierte Einträge.
- Schemaänderungen nur mit Migration und Test „Ergebnis vorher = nachher“. Echte Sicherungen nur als Kopie verwenden.

## Sicherheit und Daten
- Geheimnisse nur aus Umgebungsvariablen, nie in Repo, Chat, Log oder Befehlszeile. Ohne Pflicht-Geheimnisse startet die App nicht, außer im Testmodus.
- Nie ins Repo oder Image: Datenbanken, Dumps, Listen mit echten Personen, `.env`, Schlüssel. Gelöschte Zeilen bleiben in SQLite-Dateien lesbar.
- Weitergeleitete Header nur von vertrauten Proxys auswerten.
- Bekannte Lücken in Paketen werden behoben. Eine Ausnahme steht mit Grund, Datum und Prüfdatum in `standard.toml`: „Grund (TT.MM.JJJJ, prüfen bis TT.MM.JJJJ)“. Nach dem Prüfdatum wird ein Test rot, bis die Lücke neu bewertet ist.
- GitHub Actions stehen auf dem vollen Commit, die Version als Kommentar dahinter: `uses: name/action@<40 Zeichen> # v1.2.3`. Den Commit immer mit `git ls-remote` beim Original prüfen. Grund: Eine nachträglich verschobene Version kann so keinen fremden Code einschleusen.
- `/up` antwortet genau `{"status":"ok"}`, sonst nichts.
- Keine Skripte, Schriften oder Karten von fremden Servern.

## Oberfläche
Gilt für Neues und für beauftragte Umbauten. Bestehende Oberflächen werden nicht ungefragt geändert.
- **Die Regeln dienen der Bedienung (Flo 23.12.2026).** Führt eine Regel zu langem Scrollen oder unübersichtlichen Seiten, geht die Übersicht vor. Mehr Tippfläche entsteht möglichst unsichtbar, nicht durch höhere Felder oder mehr Abstand.
- Das Menü passt am Handy ohne Scrollen auf einen Bildschirm. Ein Umbau macht keine Seite länger als vorher; das wird gemessen.
- Handy zuerst, gut zu treffende Flächen, bei 390 px kein seitliches Scrollen. Bedienelemente behalten ihren Platz.
- PC: Seitenleiste mit Gruppen nach Ablauf oder Rolle. Handy: untere Leiste oder „Menü“.
- Höchstens eine Reiter-Ebene je Seite, jeder Reiter mit eigener Adresse. Keine langen Seiten zum Scrollen.
- Seiten sind Listen mit Hauptaktion oben rechts; Bearbeiten geschieht auf einer eigenen Seite. Je Eintrag Icons: Auge ansehen, Stift bearbeiten, Papierkorb löschen, „+“ hinzufügen, mit Tooltip und `aria-label`.
- Ja/Nein als Haken, wenige feste Werte als Optionsfelder, Dropdown nur für lange oder wechselnde Listen.
- Pflichtfelder tragen einen Stern, einmal je Formular erklärt („* Pflichtfeld“). Freiwillige Felder bekommen keinen Zusatz. Bildschirmleser erfahren es über `required` oder `aria-required`, der Stern wird nicht zusätzlich vorgelesen.
- Keine Textlinks für Aktionen. Je Bereich höchstens ein Hauptknopf.
- Kritisches bestätigen, Löschen doppelt. Gesperrtes nennt den Grund.
- Neuanlage als geführter Assistent. Leere Bereiche nennen den nächsten Schritt.
- Tabellen im eigenen Scrollbereich mit festem Kopf.
- Import ist ein eigener Schritt mit Vorschau: Fehler je Zelle, direkt korrigierbar, Übernahme erst ohne Fehler.

## Dokumente und Sprache
- Deutsch, ganze Sätze, Ergebnis zuerst. Annahmen und nicht Geprüftes sind gekennzeichnet, Entscheidungen haben Datum und Anlass, Befehle eine erwartete Ausgabe.
- Bei jeder Änderung an Oberfläche oder Ablauf mitpflegen, soweit vorhanden: Handbuch (je Rolle höchstens eine A4-Seite), Bilder, KONZEPT, BETRIEB, DEPLOY. Ändert sich der Aufbau des Codes, auch ARCHITEKTUR.
- Dieselben Begriffe in Oberfläche, Hinweisen und Doku.
