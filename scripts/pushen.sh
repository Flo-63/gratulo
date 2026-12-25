#!/usr/bin/env bash
# Stand nach GitHub pushen, mit Prüfungen davor:
#   1. Branch master, keine ungesicherten Änderungen, nicht hinter origin/master.
#   2. Volllauf der Tests (scripts/tests.sh voll); davor der Befehl [push] vorher aus standard.toml.
#   3. git push, danach Hinweis auf den Workflow „Tests“ auf GitHub.
#
# Aufruf: scripts/pushen.sh [--schnell]
#   --schnell  ohne Volllauf (nur wenn er für genau diesen Stand schon grün war)
#   --probe    nur prüfen und anzeigen, nichts testen und nichts pushen
# Eigene Fassung: Gratulos Hauptbranch heißt master, dev-standard kennt nur main. Sonst gleich.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
SCHNELL=0
PROBE=0
case "${1:-}" in
  --schnell) SCHNELL=1 ;;
  --probe) PROBE=1 ;;
  -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  "") ;;
  *) echo "Unbekannte Option: $1 (Hilfe: --help)" >&2; exit 2 ;;
esac

melden() { printf '==> %s\n' "$*"; }
abbrechen() { echo "Abbruch: $*" >&2; exit 1; }
# Werte des Projekts aus standard.toml, eine Zeile je Wert
standard_wert() {  # standard_wert <Abschnitt> <Schlüssel> – leer, wenn nicht gesetzt
  python3 -c '
import sys, tomllib
w = tomllib.load(open("standard.toml", "rb")).get(sys.argv[1], {}).get(sys.argv[2], "")
print("\n".join(map(str, w)) if isinstance(w, list) else w)
' "$1" "$2"
}

[ "$(git rev-parse --abbrev-ref HEAD)" = "master" ] || abbrechen "nicht auf Branch master."
[ -z "$(git status --porcelain)" ] || abbrechen "ungesicherte Änderungen (git status)."

melden "Stand von GitHub holen …"
git fetch --quiet origin master
hinter=$(git rev-list --count HEAD..origin/master)
[ "$hinter" = 0 ] || abbrechen "$hinter Commit(s) auf GitHub fehlen hier. Erst: git pull --rebase"
vor=$(git rev-list --count origin/master..HEAD)
if [ "$vor" = 0 ]; then
  melden "Nichts zu pushen, GitHub ist auf dem Stand."
  exit 0
fi
melden "$vor Commit(s) zum Pushen:"
git log --oneline origin/master..HEAD
if [ "$PROBE" = 1 ]; then
  melden "Probe beendet (--probe): nichts getestet, nichts gepusht."
  exit 0
fi

if [ "$SCHNELL" = 0 ]; then
  vorher=$(standard_wert push vorher)
  if [ -n "$vorher" ]; then
    melden "Vorbereitung: $vorher"
    bash -c "$vorher" || abbrechen "Vorbereitung gescheitert, nichts gepusht."
  fi
  melden "Volllauf der Tests …"
  scripts/tests.sh voll || abbrechen "Tests rot, nichts gepusht."
else
  melden "Ohne Volllauf (--schnell)."
fi

melden "Pushen …"
git push origin master
melden "Gepusht. Workflow auf GitHub ansehen: gh run watch  (oder im Browser unter Actions)"
