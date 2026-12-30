"""Discover, parse, per-field-validate, and resolve profiles into a Profile."""
from __future__ import annotations

import functools
import json
import os
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

import jsonschema
import yaml

from estimating_tools.profiles.merge import merge
from estimating_tools.profiles.model import Profile
from estimating_tools.setup import paths, record

SCHEMA_PATH = Path(__file__).parent / "schema" / "profile.schema.json"
# (section, field) references that name a file inside the profile directory.
_ASSET_FIELDS = [("letterhead", "template"), ("letterhead", "logo"),
                 ("folder_conventions", "tree"), ("estimating", "format"),
                 ("estimating", "heavycivil_style"),
                 ("brand", "logo"), ("brand", "icon_16"), ("brand", "icon_32"),
                 ("brand", "icon_64"), ("brand", "icon_80"), ("brand", "icon_128")]


class ProfileSelectionError(RuntimeError):
    """The org profile cannot be chosen safely; never guess between firms."""


class Selection(NamedTuple):
    dirs: list[Path]
    reason: str


_TAIL = "New here? Run /estimating-core:setup."


def _default_dirs() -> list[Path]:
    root = paths.profiles_root()
    if not root.is_dir():
        return []
    return sorted(c for c in root.iterdir() if c.is_dir() and (c / "profile.yaml").is_file())


def select(env: Mapping[str, str] | None = None) -> Selection:
    """Choose the profile directories and say why.

    Order: ESTIMATING_PROFILES (unchanged), the directory recorded by setup, the only
    profile under the default location, else none. Several candidates raise."""
    env = os.environ if env is None else env
    raw = env.get("ESTIMATING_PROFILES", "")
    parts = [p for p in raw.split(os.pathsep) if p]
    if parts:
        dirs: list[Path] = []
        for part in parts:
            path = Path(part)
            if path.is_dir():
                dirs.append(path)
            else:
                warnings.warn(f"ESTIMATING_PROFILES entry is not a directory, skipped: {part}")
        return Selection(dirs, "ESTIMATING_PROFILES")

    rec, problem, unreadable = record.read_record_checked()
    if unreadable:
        raise ProfileSelectionError(
            f"The setup record {paths.record_path()} cannot be used ({problem}), so the "
            f"profile cannot be chosen safely. Fix the file, run "
            f"`est-setup done profile --path <dir>` (the old file is kept as setup.yaml.bak), "
            f"or delete the record. {_TAIL}")
    recorded = record.recorded_profile_dir(rec)
    if recorded is not None:
        if not (recorded / "profile.yaml").is_file():
            raise ProfileSelectionError(
                f"The profile recorded in {paths.record_path()} is {recorded}, but it is "
                f"missing or has no profile.yaml. Point at another with "
                f"`est-setup done profile --path <dir>`, or forget it with "
                f"`est-setup reset profile`. {_TAIL}")
        return Selection([recorded], f"recorded in {paths.record_path()}")

    found = _default_dirs()
    if len(found) == 1:
        return Selection(found, f"the only profile under {paths.profiles_root()}")
    if found:
        names = "; ".join(str(d) for d in found)
        raise ProfileSelectionError(
            f"Several profiles are under {paths.profiles_root()} and none is chosen: {names}. "
            f"`est-setup done profile --path <dir>` picks one. {_TAIL}")
    return Selection([], "no profile")


def discover(env: Mapping[str, str] | None = None) -> list[Path]:
    """Ordered list of profile directories (see ``select``)."""
    return select(env).dirs


@functools.lru_cache(maxsize=None)
def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def _validate_fields(sections: dict, schema: dict) -> dict:
    """Validate each top-level field against its subschema; drop+warn on failure."""
    props = schema.get("properties", {})
    out: dict = {}
    for key, value in sections.items():
        sub = props.get(key)
        if sub is None:
            warnings.warn(f"profile: unknown field '{key}' dropped")
            continue
        try:
            jsonschema.validate(value, sub)
        except jsonschema.ValidationError as exc:
            warnings.warn(f"profile: field '{key}' invalid, dropped: {exc.message}")
            continue
        out[key] = value
    return out


def _resolve_assets(sections: dict, base: Path) -> dict:
    for sect, field in _ASSET_FIELDS:
        node = sections.get(sect)
        if isinstance(node, dict) and isinstance(node.get(field), str):
            ref = Path(node[field])
            if not ref.is_absolute():
                node[field] = str((base / ref).resolve())
    return sections


def load_one(directory: Path) -> dict:
    """Parse + validate + asset-resolve a single profile directory's profile.yaml.

    An empty or comment-only profile.yaml yields an empty section set (no error).
    """
    raw = yaml.safe_load((Path(directory) / "profile.yaml").read_text())
    if not isinstance(raw, dict):
        if raw is not None:
            warnings.warn(f"profile: {directory}/profile.yaml is not a mapping; ignored")
        return {}
    validated = _validate_fields(raw, _schema())
    return _resolve_assets(validated, Path(directory))


def _server_cache(directory: Path) -> dict:
    """The cached BidSheet.ai org profile beside ``profile.yaml`` (roadmap 2.2),
    validated like a profile, when it was fetched for the organization recorded
    in setup.yaml; otherwise nothing. A cache for any other organization, or
    with no id, is never merged."""
    from estimating_tools.setup import online
    rec, _, unreadable = record.read_record_checked()
    if unreadable:
        return {}
    cache = online.read_cache(directory, rec.get("organization_id"))
    if not cache:
        return {}
    return _validate_fields(dict(cache["profile"]), _schema())


def load(dirs: list[Path] | None = None) -> Profile:
    """Discover (or use given dirs), load each, cascade-merge, return a Profile.

    With no dirs (and ESTIMATING_PROFILES unset), returns an empty Profile so
    every consumer falls back to its agnostic default.
    """
    if dirs is None:
        dirs = discover()
    layers: list[dict] = []
    for d in dirs:
        cache = _server_cache(d)
        if cache:
            layers.append(cache)  # under profile.yaml: a local value is a deliberate pin
        layers.append(load_one(d))
    return Profile(data=merge(layers), sources=tuple(str(d) for d in dirs))
