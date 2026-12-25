"""Tests nach Stufen oder nach Änderung; aufgerufen über scripts/tests.sh.

    scripts/tests.sh geaendert [--seit REF]   ruff, Unit, API, dazu die betroffenen E2E-Tests
    scripts/tests.sh stufe <name>             unit | api | e2e | container | slow
    scripts/tests.sh voll                     alles; ein grüner Lauf auf sauberem Stand wird für
                                              diesen Commit protokolliert

Die Zuordnung Datei → Tests steht in tests/testzuordnung.toml. Geprüft wird der Arbeitsstand gegen
HEAD (mit --seit gegen REF), inklusive neuer Dateien. Name und Hinweise des Projekts stehen in
standard.toml.

Datei aus dev-standard: nicht im Projekt ändern (tests/unit/test_standard.py prüft das).
"""

import argparse
import fnmatch
import os
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parents[1]
ZUORDNUNG = PROJEKT / "tests" / "testzuordnung.toml"
STANDARD = tomllib.loads((PROJEKT / "standard.toml").read_text(encoding="utf-8"))
NAME = STANDARD["projekt"]["name"]
PROTOKOLL = f"{NAME}-volllauf"  # im Git-Verzeichnis: gehört nicht ins Repo
ORDNER_VARIABLE = f"{NAME.upper().replace('-', '_')}_TESTLAUF_ORDNER"
STUFEN = ("unit", "api", "e2e", "container", "slow")
# Parallel: unit/api nach Kernen; E2E begrenzt (Browser und Server je Test, Zeitprüfungen)
E2E_WORKER = STANDARD.get("tests", {}).get("e2e_worker", 4)


@dataclass
class Auswahl:
    """Was eine Änderung an Tests braucht."""

    voll_grund: str | None = None  # gesetzt: Volllauf nötig
    code: bool = False  # Unit und API
    e2e: list[str] = field(default_factory=list)
    container: bool = False
    ohne_tests: list[str] = field(default_factory=list)


def _passt(pfad: str, muster: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(pfad, m) for m in muster)


def _e2e_ziele(angaben: list[str], gruppen: dict, wurzel: Path) -> list[str]:
    ziele: list[str] = []
    for angabe in angaben:
        for eintrag in gruppen[angabe[1:]] if angabe.startswith("@") else [angabe]:
            if any(z in eintrag for z in "*?["):
                ziele += [str(p.relative_to(wurzel)) for p in sorted(wurzel.glob(eintrag))]
            else:
                ziele.append(eintrag)
    return ziele


def auswaehlen(dateien: list[str], zuordnung: dict, wurzel: Path = PROJEKT) -> Auswahl:
    """Bildet geänderte Dateien auf Tests ab. Unbekannte Datei → Volllauf."""
    a = Auswahl()
    gruppen = zuordnung.get("gruppen", {})
    e2e: set[str] = set()
    for pfad in dateien:
        if _passt(pfad, zuordnung["voll"]):
            a.voll_grund = a.voll_grund or f"{pfad} verlangt den Volllauf"
            continue
        if _passt(pfad, zuordnung["keine"]):
            a.ohne_tests.append(pfad)
            continue
        regeln = [r for r in zuordnung["regel"] if _passt(pfad, r["dateien"])]
        if regeln:
            a.code = True
            for r in regeln:
                e2e.update(_e2e_ziele(r.get("e2e", []), gruppen, wurzel))
                a.container = a.container or r.get("container", False)
        elif fnmatch.fnmatchcase(pfad, "tests/e2e/test_*.py"):
            a.code = True
            e2e.add(pfad)
        else:
            a.voll_grund = a.voll_grund or f"{pfad} steht nicht in tests/testzuordnung.toml"
    # Ganzer Ordner enthält jede einzelne Datei; gelöschte Testdateien entfallen
    a.e2e = ["tests/e2e"] if "tests/e2e" in e2e else sorted(p for p in e2e if (wurzel / p).exists())
    return a


def git(*args: str, wurzel: Path = PROJEKT) -> str:
    """Führt einen Git-Befehl aus und gibt seine Ausgabe zurück."""
    return subprocess.run(["git", *args], cwd=wurzel, capture_output=True, text=True,  # noqa: S603, S607 – feste Argumente, git aus dem PATH
                          check=True).stdout  # fmt: skip


def geaenderte_dateien(seit: str = "HEAD", wurzel: Path = PROJEKT) -> list[str]:
    """Nennt geänderte und neue Dateien gegenüber `seit`."""
    geaendert = git("diff", "--name-only", "--no-renames", "-z", seit, wurzel=wurzel)
    neu = git("ls-files", "--others", "--exclude-standard", "-z", wurzel=wurzel)
    return sorted({p for p in (geaendert + neu).split("\0") if p})


@dataclass
class Schritt:
    """Ein Befehl des Testlaufs mit seinem Ergebnis."""

    name: str
    befehl: list[str]
    ok: bool = False
    text: str = ""
    sekunden: float = 0.0
    ausgabe: list[str] = field(default_factory=list)


def ausfuehren(s: Schritt, wurzel: Path = PROJEKT) -> Schritt:
    """Führt den Schritt aus, zeigt die Ausgabe laufend und trägt das Ergebnis ein."""
    print(f"\n==> {s.name}: {' '.join(s.befehl)}", flush=True)
    beginn = time.monotonic()
    p = subprocess.Popen(s.befehl, cwd=wurzel, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,  # noqa: S603 – Befehle aus testlauf.py selbst
                         text=True)  # fmt: skip
    zeilen = []
    for zeile in p.stdout:
        print(zeile, end="", flush=True)
        zeilen.append(zeile.rstrip())
    # Exit 5 von pytest: nichts ausgewählt, kein Fehler
    s.ok = p.wait() in (0, 5) if "pytest" in s.befehl else p.wait() == 0
    s.sekunden = time.monotonic() - beginn
    s.text = next((z for z in reversed(zeilen) if z), "")
    s.ausgabe = zeilen
    return s


def ausgabe_ordner() -> Path:
    """Außerhalb des Repos: <NAME>_TESTLAUF_ORDNER, sonst ~/.cache/<name>-tests."""
    ordner = os.environ.get(ORDNER_VARIABLE, "").strip()
    return Path(ordner) if ordner else Path.home() / ".cache" / f"{NAME}-tests"


def ausgabe_sichern(schritte: list[Schritt]) -> Path | None:
    """Schreibt nach einem roten Lauf die vollständige Ausgabe aller Schritte in eine Datei.

    Sonst geht sie mit dem Terminal verloren, zum Beispiel bei einem Ausreißer.

    Returns:
        Pfad der Datei oder None, wenn sie nicht geschrieben werden konnte.
    """
    try:
        ordner = ausgabe_ordner()
        ordner.mkdir(parents=True, exist_ok=True)
        jetzt = datetime.now().astimezone()
        pfad = ordner / f"rot-{jetzt:%Y%m%d-%H%M%S}-{os.getpid()}.log"
        kopf = f"commit={git('rev-parse', 'HEAD').strip()}\nzeit={jetzt:%Y-%m-%d %H:%M:%S}\n"
        teile = [kopf] + [f"\n==> {s.name} ({'OK' if s.ok else 'FEHLER'}): {' '.join(s.befehl)}\n"
                          + "\n".join(s.ausgabe) for s in schritte]  # fmt: skip
        pfad.write_text("\n".join(teile) + "\n", encoding="utf-8")
        return pfad
    except OSError as e:
        print(f"Ausgabe nicht gesichert: {e}")
        return None


def _pytest(*args: str, worker: str | int | None = None) -> list[str]:
    parallel = ["-n", str(worker)] if worker else []
    return [sys.executable, "-m", "pytest", "-q", *parallel, *args]


def _unit_api() -> Schritt:
    return Schritt("unit und api", _pytest("tests/unit", "tests/api", worker="auto"))


def _pruefungen(mit_shellcheck: bool) -> list[Schritt]:
    schritte = [
        Schritt("ruff check", [sys.executable, "-m", "ruff", "check", "."]),
        Schritt("ruff format", [sys.executable, "-m", "ruff", "format", "--check", "."]),
    ]
    if mit_shellcheck and shutil.which("shellcheck"):
        skripte = sorted(str(p.relative_to(PROJEKT)) for p in (PROJEKT / "scripts").glob("*.sh"))
        schritte.append(Schritt("shellcheck", ["shellcheck", *skripte]))
    return schritte


def _vorhanden(stufe: str) -> bool:
    """E2E- und Container-Tests kommen später; fehlt der Ordner, entfällt die Stufe."""
    return (PROJEKT / "tests" / stufe).is_dir()


def _voll_schritte() -> list[Schritt]:
    schritte = [*_pruefungen(mit_shellcheck=True), _unit_api()]
    if _vorhanden("e2e"):
        schritte.append(Schritt("e2e", _pytest("tests/e2e", worker=E2E_WORKER)))
    if _vorhanden("container"):
        schritte.append(Schritt("container", _pytest("tests/container")))
    return schritte


def _stufe_schritte(name: str) -> list[Schritt]:
    if name == "slow":
        return [
            Schritt("slow", _pytest("tests", "-m", "slow and not container", worker=E2E_WORKER))
        ]
    if name == "container":
        return [Schritt("container", _pytest("tests/container"))]
    worker = E2E_WORKER if name == "e2e" else "auto"
    return [Schritt(name, _pytest(f"tests/{name}", "-m", "not slow", worker=worker))]


def _bericht(schritte: list[Schritt], nicht_gelaufen: list[str]) -> bool:
    print("\n=== Zusammenfassung ===")
    for s in schritte:
        print(f"  {'OK    ' if s.ok else 'FEHLER'} {s.name} ({s.sekunden:.0f} s): {s.text[:110]}")
    print("Nicht gelaufen:", "; ".join(nicht_gelaufen) if nicht_gelaufen else "nichts")
    for variable, text in STANDARD.get("tests", {}).get("hinweise", {}).items():
        if not os.environ.get(variable, "").strip():
            print(f"Hinweis: {variable} nicht gesetzt – {text}")
    ok = all(s.ok for s in schritte)
    print("Ergebnis:", "grün" if ok else "ROT")
    if not ok and (pfad := ausgabe_sichern(schritte)):
        print(f"Vollständige Ausgabe: {pfad}")
    return ok


def protokoll_pfad(wurzel: Path = PROJEKT) -> Path:
    """Ort des Protokolls im Git-Verzeichnis."""
    return wurzel / git("rev-parse", "--git-path", PROTOKOLL, wurzel=wurzel).strip()


def _sauber(wurzel: Path) -> bool:
    return not git("status", "--porcelain", wurzel=wurzel).strip()


def voll_protokollieren(commit: str, schritte: list[Schritt], wurzel: Path = PROJEKT) -> str:
    """Hält einen grünen Volllauf fest, wenn er genau diesen Commit sauber geprüft hat."""
    if git("rev-parse", "HEAD", wurzel=wurzel).strip() != commit or not _sauber(wurzel):
        return "Nicht protokolliert: Der Arbeitsstand ist nicht sauber oder hat sich geändert."
    zeilen = [f"commit={commit}", f"zeit={datetime.now().astimezone():%Y-%m-%d %H:%M:%S}"]
    zeilen += [f"{s.name}={s.text}" for s in schritte]
    protokoll_pfad(wurzel).write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return f"Protokolliert: grüner Volllauf für {commit[:7]}."


def geaendert(seit: str) -> int:
    """Prüft, was die Änderungen gegenüber `seit` brauchen; Rückgabewert für die Shell."""
    dateien = geaenderte_dateien(seit)
    if not dateien:
        print(f"Keine Änderung gegenüber {seit}: nichts gelaufen.")
        print("Hinweis: einen schon gemachten Commit prüft „geaendert --seit HEAD~1“.")
        return 0
    print(f"Geändert gegenüber {seit} ({len(dateien)}):", *(f"  {p}" for p in dateien), sep="\n")
    a = auswaehlen(dateien, tomllib.loads(ZUORDNUNG.read_text(encoding="utf-8")))
    if a.voll_grund:
        print(f"\nVolllauf, weil: {a.voll_grund}.")
        return voll()
    schritte, nicht = [], []
    if a.code:
        skript = any(p.endswith(".sh") for p in dateien)
        schritte = [*_pruefungen(mit_shellcheck=skript), _unit_api()]
        if a.e2e:
            schritte.append(Schritt("e2e (betroffen)", _pytest(*a.e2e, worker=E2E_WORKER)))
            if a.e2e != ["tests/e2e"]:
                nicht.append(f"übrige E2E-Tests ({len(a.e2e)} Dateien gelaufen)")
        else:
            nicht.append("e2e (Oberfläche nicht betroffen)")
    else:
        nicht += ["unit, api, e2e (nur Arbeitsdokumente geändert)"]
    if a.container:
        schritte.append(Schritt("container", _pytest("tests/container")))
    else:
        nicht.append("container")
    for s in schritte:
        ausfuehren(s)
    return 0 if _bericht(schritte, nicht) else 1


def voll() -> int:
    """Lässt alles laufen und protokolliert einen grünen Lauf; Rückgabewert für die Shell."""
    commit = git("rev-parse", "HEAD").strip()
    sauber = _sauber(PROJEKT)
    schritte = [ausfuehren(s) for s in _voll_schritte()]
    fehlend = [f"{s} (Ordner tests/{s} gibt es noch nicht)" for s in ("e2e", "container")]
    ok = _bericht(schritte, [f for s, f in zip(("e2e", "container"), fehlend, strict=True)
                             if not _vorhanden(s)])  # fmt: skip
    if not ok:
        return 1
    print(voll_protokollieren(commit, schritte) if sauber else
          "Nicht protokolliert: Der Arbeitsstand war beim Start nicht sauber.")  # fmt: skip
    return 0


def stufe(name: str) -> int:
    """Lässt eine Stufe laufen; Rückgabewert für die Shell."""
    schritte = [ausfuehren(s) for s in _stufe_schritte(name)]
    nicht = [f"Stufe {n}" for n in STUFEN if n != name]
    if name in ("unit", "api", "e2e"):
        nicht.append(f"als „slow“ markierte Tests in {name}")
    return 0 if _bericht(schritte, nicht) else 1


def main(argv: list[str] | None = None) -> int:
    """Liest die Befehlszeile und startet den Lauf."""
    p = argparse.ArgumentParser(prog="scripts/tests.sh", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    sub = p.add_subparsers(dest="befehl", required=True)
    g = sub.add_parser("geaendert", help="betroffene Tests")
    g.add_argument("--seit", default="HEAD", help="Vergleichsstand (Standard HEAD)")
    sub.add_parser("stufe", help="eine Stufe").add_argument("name", choices=STUFEN)
    sub.add_parser("voll", help="alles, grüner Lauf wird protokolliert")
    args = p.parse_args(argv)
    os.chdir(PROJEKT)
    if args.befehl == "geaendert":
        return geaendert(args.seit)
    return stufe(args.name) if args.befehl == "stufe" else voll()


if __name__ == "__main__":
    raise SystemExit(main())
