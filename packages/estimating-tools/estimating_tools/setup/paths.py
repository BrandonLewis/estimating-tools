"""Where the setup record and default profiles live.

Same home as ``scripts/plugin_runtime.py`` (``HOME_ENV`` / ``~/.estimating``);
not the exchange client's ``ESTIMATING_HOME``."""
from __future__ import annotations

import os
from pathlib import Path

HOME_ENV = "ESTIMATING_RUNTIME_HOME"


def home() -> Path:
    override = os.environ.get(HOME_ENV)
    return Path(override).expanduser() if override else Path.home() / ".estimating"


def record_path() -> Path:
    return home() / "setup.yaml"


def profiles_root() -> Path:
    return home() / "profiles"
