"""The setup record: ``<home>/setup.yaml``, one entry per onboarding step.

Reading never raises: an unreadable file is reported and treated as empty.
Writing preserves keys this module does not know (a hand-edited record)."""
from __future__ import annotations

import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import paths

STEPS: tuple[str, ...] = ("profile", "cost_codes", "rates", "directory",
                          "assemblies", "historicals", "format_pack", "first_bid")
STATES = ("done", "skipped", "deferred")


class UnknownStepError(ValueError):
    def __init__(self, step: str):
        super().__init__(f"unknown setup step {step!r}; steps are: {', '.join(STEPS)}")


def _empty() -> dict:
    return {"version": 1, "surface": "local", "steps": {}}


def read_record() -> tuple[dict, str | None]:
    """Return ``(record, problem)``. ``problem`` is a one-line reason, or None."""
    rec, problem, _ = read_record_checked()
    return rec, problem


def read_record_checked() -> tuple[dict, str | None, bool]:
    """``(record, problem, unreadable)``. Never raises. ``unreadable`` is True when the
    file exists but cannot be read, is not YAML, or is not a mapping at the top: nothing
    in it can be trusted, so callers must not guess from the empty record returned."""
    path = paths.record_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty(), None, False
    except OSError as exc:
        return _empty(), f"cannot read {path}: {exc.strerror or exc}", True
    except UnicodeDecodeError:
        return _empty(), f"{path} is not UTF-8 text; treating setup as not started", True
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return _empty(), f"{path} is not valid YAML; treating setup as not started", True
    if data is None:
        return _empty(), None, False
    if not isinstance(data, dict):
        return _empty(), f"{path} is not a mapping; treating setup as not started", True
    rec = dict(data)
    rec.setdefault("version", 1)
    rec.setdefault("surface", "local")
    if not isinstance(rec.get("steps"), dict):
        problem = None if rec.get("steps") is None else f"{path}: 'steps' is not a mapping"
        rec["steps"] = {}
        return rec, problem, False
    odd = [k for k, v in rec["steps"].items()
           if k not in STEPS or not isinstance(v, dict) or v.get("state") not in STATES]
    problem = (f"{path}: unrecognised step entries kept as written: "
               + ", ".join(str(k) for k in odd)) if odd else None
    return rec, problem, False


def backup_unreadable() -> Path | None:
    """If the record exists but is unreadable, copy it to ``setup.yaml.bak`` and return
    that path; else None. Called before any write so a corrupt record is never erased."""
    _, _, unreadable = read_record_checked()
    if not unreadable:
        return None
    src = paths.record_path()
    dest = src.with_name(src.name + ".bak")
    shutil.copy2(src, dest)  # an OSError propagates: never write over what we could not save
    return dest


def write_record(record: dict) -> None:
    """Atomic: a temp file beside the record, then ``os.replace``."""
    dest = paths.record_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = yaml.safe_dump(record, sort_keys=False).encode("utf-8")
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o644)  # mkstemp makes 0600
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def _check_step(step: str) -> None:
    if step not in STEPS:
        raise UnknownStepError(step)


def mark(step: str, state: str, *, note=None, path=None, source=None,
         system_id=None, project_dir=None) -> dict:
    _check_step(step)
    if state not in STATES:
        raise ValueError(f"unknown setup state {state!r}; states are: {', '.join(STATES)}")
    backup_unreadable()
    rec, _ = read_record()
    entry: dict = {"state": state,
                   "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if path is not None:
        entry["path"] = str(Path(path).expanduser().resolve())
    for key, value in (("note", note), ("source", source),
                       ("system_id", system_id), ("project_dir", project_dir)):
        if value is not None:
            entry[key] = value
    rec["steps"][step] = entry
    if step == "profile" and "path" in entry:
        rec["profile_dir"] = entry["path"]
    write_record(rec)
    return rec


def reset(step: str) -> dict:
    _check_step(step)
    backup_unreadable()
    rec, _ = read_record()
    rec["steps"].pop(step, None)
    if step == "profile":
        rec.pop("profile_dir", None)
    write_record(rec)
    return rec


def set_organization(org_id: int, name: str | None, *, allow_platform: bool = False) -> dict:
    """Record the BidSheet.ai organization setup works for. The caller has
    checked it against the user's own memberships (``online.choose``).
    ``allow_platform`` records that the platform organization was chosen on
    purpose; choosing any other organization clears it."""
    backup_unreadable()
    rec, _ = read_record()
    rec["organization_id"] = int(org_id)
    if allow_platform:
        rec["organization_allow_platform"] = True
    else:
        rec.pop("organization_allow_platform", None)
    if name:
        rec["organization_name"] = str(name)
    else:
        rec.pop("organization_name", None)
    write_record(rec)
    return rec


def recorded_profile_dir(record: dict) -> Path | None:
    value = record.get("profile_dir")
    return Path(str(value)).expanduser() if value else None
