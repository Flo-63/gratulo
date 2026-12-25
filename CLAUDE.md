# CLAUDE.md – Gratulo

Web-App für persönliche Glückwunsch-E-Mails zu Geburtstagen, Jubiläen und Terminen. Mehrere Installationen sind produktiv im Einsatz. **Dieses Repo ist öffentlich.**

@docs/REGELN.md

Die gemeinsamen Regeln oben kommen aus `~/Projects/dev-standard` und werden nur dort geändert, ebenso alle Dateien aus `standard.toml`. Hier steht nur, was Gratulo besonders macht.

## Besonderheiten
Jede mit Grund; [Annahme] heißt: Grund erschlossen, von Flo noch nicht bestätigt. Widerspricht eine dem gemeinsamen Standard, gilt sie.

- **Die Oberfläche bleibt, wie sie ist** (Flo 21.12.2026): HTMX, Alpine und Tailwind; Umbauten nur auf Auftrag. Grund: Die App läuft und wird benutzt.
- **Öffentliches Repo, Hauptbranch `master`.** Keine Zugangsdaten, keine echten Personen, keine Angaben zu Installationen und keine offenen Schwachstellen, auch nicht in Tests und Commit-Nachrichten. Offene Punkte zur Sicherheit stehen nur lokal in `BACKLOG.md` (nicht versioniert).
- **`requirements.in` statt `uv.lock`.** `requirements.txt` wird daraus erzeugt (Befehl im Kopf der Datei). Grund: Bestand; die Umstellung hat keinen Nutzen für die Anwender [Annahme].
- **Tests:** `scripts/tests.sh geaendert` vor jedem Commit, `voll` vor Push und Deploy; braucht `.venv` (Verweis auf `~/.venvs/gratulo`) mit `requirements-dev.txt`. Unit und API laufen mit SQLite, die Stufe `container` wiederholt sie mit PostgreSQL und startet das Image. `.env`, Logs und Bilder der Installation fassen sie nicht an.
- **ruff:** Die Listen in `ruff.toml` halten den Bestand fest und werden nur kürzer. Neue Dateien kommen nicht hinein.
- **`scripts/pushen.sh` ist eine eigene Fassung.** Grund: Die aus dem Standard kennt nur den Hauptbranch `main`.
- **Deploy liegt in `intern/`**, einem eigenen, privaten Repo (hier in `.gitignore`), mit eigener `README.md`. Grund: Servernamen gehören nicht in ein öffentliches Repo. Deploy und Veröffentlichung führt nur Flo aus.
- **Das Image bleibt auf Docker Hub** (Flo 25.12.2026), Ausnahme vom Standard. Grund: Andere Installationen beziehen es von dort. `latest` wechselt nur bei einer Veröffentlichung mit Versionsnummer und Eintrag im `CHANGELOG.md`; ein einfaches `kamal deploy` würde es jedes Mal setzen.
- **Kein Alembic im Einsatz:** Tabellen entstehen beim Start mit `create_all`. Schemaänderungen brauchen deshalb zuerst einen Migrationsweg.
- **SQLite oder PostgreSQL** über `DB_URL`. Beides muss weiter gehen.
- **Jeder Lauf und jede Mail genau einmal:** Ob ein Auftrag fällig ist, entscheidet nur `run_due()` in `app/services/job_runs.py` anhand der Datenbank; gesendet wird nur über `app/services/mail_queue.py`. Grund: Mehrere Prozesse, Neustarts und Ausfälle dürfen Mails weder verdoppeln noch verlieren. Geprüft in `tests/api/test_faelligkeit.py` und `tests/api/test_warteschlange.py`.
- **E-Mail-Adressen dürfen mehrfach vorkommen** (Flo 25.12.2026). Grund: Familien teilen sich ein Postfach.
- **Rate-Limit lässt bei Redis-Ausfall durch.** Grund: Anmelden soll möglich bleiben.
- **Rate-Limits nur über `rate_limit()` aus `app/core/rate_limit.py`**, nie direkt über `RateLimiter`. Grund: ein einheitlicher, getesteter Zählweg. `tests/api/test_begrenzung.py` prüft jede begrenzte Adresse; neue kommen dort dazu.
- **Der Import „ersetzen“ speichert alles oder nichts:** `commit_members()` läuft in einer Transaktion, ein Import ohne Mitglieder wird abgelehnt, geprüft in `tests/api/test_import.py`. Grund: Der Bestand soll nie unvollständig sein.
- **Jede neue öffentliche Adresse** gehört in `OEFFENTLICH` in `tests/api/test_zugriff.py`. Alles andere muss ohne Anmeldung gesperrt sein.

## Bekannte Punkte
- Die Adressen der REST-API sind doppelt, zum Beispiel `/api/members/api/members/`, weil das Präfix im Router und beim Einbinden steht. Die API ist abschaltbar. Gefunden am 21.12.2026, nicht geändert, weil andere Installationen die Adressen nutzen könnten.

## Vorschläge für den Standard
Regeln von hier, die auch anderswo gelten könnten. `dev-standard` sammelt sie ein, Flo entscheidet.

- **Zugriffs-Matrix als Test:** Jede Adresse ist ohne Anmeldung gesperrt, außer sie steht in einer Liste. Grund: Eine vergessene Prüfung fällt sofort auf.
- **Hauptbranch in `standard.toml`:** `pushen.sh` und `deployen.sh` lesen ihn von dort statt fest `main`. Grund: Projekte mit anderem Hauptbranch brauchen sonst eigene Fassungen.
- **`latest` nicht beim Deploy setzen:** Kamal schiebt es bei jedem `kamal deploy` mit. Bei veröffentlichten Images baut das Skript selbst und ruft `kamal deploy --skip-push`. Grund: Fremde Installationen bekommen sonst jeden Zwischenstand.
