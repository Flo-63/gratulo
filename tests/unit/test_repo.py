"""Das Repo ist öffentlich: Zugangsdaten, Daten und Angaben zu Installationen gehören nicht hinein."""

import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

PROJEKT = Path(__file__).resolve().parents[2]


VERBOTEN = [
    "intern/*", ".kamal/*", "config/deploy*", ".env", ".env.*",
    "*.db", "*.sqlite*", "*.sql", "*.csv", "*.tar", "*.key", "*.pem", "*.log",
]  # fmt: skip


def test_keine_daten_und_keine_deploy_dateien_im_repo():
    befehl = ["git", "ls-files"]
    lauf = subprocess.run(befehl, cwd=PROJEKT, capture_output=True, text=True, check=True)
    assert "app/main.py" in (dateien := lauf.stdout.splitlines())
    funde = [
        d for d in dateien if any(fnmatchcase(n, m) for n in (d, Path(d).name) for m in VERBOTEN)
    ]
    assert funde == []
