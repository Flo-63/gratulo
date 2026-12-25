#!/usr/bin/env bash
# Sicherheitsprüfungen, lokal und in der CI (Workflow „Sicherheit“):
#   1. ruff mit den Bandit-Regeln (S) über das ganze Projekt.
#   2. gitleaks über die ganze Git-Historie: keine Geheimnisse im Repo (übersprungen, wenn nicht
#      installiert; die CI hat es immer).
#   3. pip-audit über alle Pakete aus uv.lock, sonst aus requirements.txt: keine bekannte Lücke.
#      Braucht Netz. Ausnahmen stehen begründet in standard.toml unter [sicherheit] ausnahmen.
# Datei aus dev-standard: nicht im Projekt ändern.
# Aufruf: scripts/sicherheit.sh; Rückgabewert 0 nur, wenn alles gelaufen und ohne Fund ist.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PIP_AUDIT=pip-audit@2.10.1
RUFF=ruff@0.17.6  # für Projekte ohne uv.lock; sonst gilt die Version aus uv.lock
fehler=0
melden() { printf '==> %s\n' "$*"; }

melden "ruff (Bandit-Regeln)"
if [ -f uv.lock ]; then
  uv run ruff check --select S . || fehler=1
else
  uvx --quiet "$RUFF" check --select S . || fehler=1
fi

# Prüfsummen in standard.lock sind keine Geheimnisse, sehen hinter einem Namen mit „API“ aber so aus.
# Ausgenommen ist nur diese Datei UND nur die Form "Datei.Endung": "64 Hex-Zeichen"; die Standardregeln
# bleiben. Eine .gitleaks.toml des Projekts hat Vorrang, .gitleaksignore gilt immer.
GITLEAKS_EINSTELLUNG=$(cat <<'TOML'
[extend]
useDefault = true

[[allowlists]]
description = "Prüfsummen gemeinsamer Dateien in standard.lock"
condition = "AND"
regexTarget = "line"
paths = ['''^standard\.lock$''']
regexes = ['''^\s*"[\w./-]+\.[A-Za-z0-9]+": "[0-9a-f]{64}",?\s*$''']
TOML
)

if command -v gitleaks >/dev/null; then
  melden "gitleaks (Git-Historie)"
  [ -f .gitleaks.toml ] || export GITLEAKS_CONFIG_TOML="$GITLEAKS_EINSTELLUNG"
  gitleaks git . --no-banner --redact || fehler=1
else
  melden "gitleaks nicht installiert – nur in der CI geprüft"
fi

# Begründete Ausnahmen: { "CVE-…" = "Grund" }
ausnahmen=()
while IFS=$'\t' read -r kennung grund; do
  [ -n "$kennung" ] || continue
  melden "Ausnahme $kennung: $grund"
  ausnahmen+=(--ignore-vuln "$kennung")
done < <(python3 -c '
import tomllib
for k, g in tomllib.load(open("standard.toml", "rb")).get("sicherheit", {}).get("ausnahmen", {}).items():
    print(k, g, sep="\t")
')

if [ -f uv.lock ]; then
  melden "pip-audit ($PIP_AUDIT, uv.lock)"
  liste=$(mktemp)
  trap 'rm -f "$liste"' EXIT
  uv export --frozen --no-emit-project --format requirements-txt >"$liste"
  uvx --quiet "$PIP_AUDIT" --strict --disable-pip --require-hashes "${ausnahmen[@]}" -r "$liste" || fehler=1
elif [ -f requirements.txt ]; then
  melden "pip-audit ($PIP_AUDIT, requirements.txt)"
  uvx --quiet "$PIP_AUDIT" --strict --disable-pip --no-deps "${ausnahmen[@]}" -r requirements.txt || fehler=1
else
  melden "FEHLER: weder uv.lock noch requirements.txt – Pakete nicht geprüft"
  fehler=1
fi

if [ "$fehler" = 0 ]; then melden "Sicherheitsprüfungen: ohne Fund"; else melden "Sicherheitsprüfungen: FUND (siehe oben)"; fi
exit "$fehler"
