"""Workspace confinement and deliberately narrow local command allowlist."""
from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any


class Workspace:
    ALLOWED = {
        ("python", "--version"), ("python3", "--version"),
        ("pip", "--version"), ("pip3", "--version"), ("git", "status"),
    }

    def __init__(self, config: dict[str, Any]):
        self.config = config

    @property
    def root(self) -> Path:
        root = Path(self.config["project_root"]).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def path(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("Chemin en dehors du dossier projet autorisé.")
        return candidate

    def run_allowed(self, command: str) -> subprocess.CompletedProcess[str]:
        args = tuple(shlex.split(command))
        if args not in self.ALLOWED:
            raise ValueError("Commande refusée par la liste blanche GWDOX AI.")
        return subprocess.run(args, cwd=self.root, capture_output=True, text=True,
                              timeout=20, check=False, shell=False)

# gwdox ai
