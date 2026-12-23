"""What is already on this machine, and how it reads against the setup record.

Pure detection: nothing here prints. ``cli`` renders the result."""
from __future__ import annotations

import json
import warnings
from pathlib import Path

from . import paths, record
from .record import STEPS


def _runtime_version() -> str | None:
    try:
        data = json.loads((paths.home() / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return None if version is None else str(version)


def _shims() -> bool:
    bin_dir = paths.home() / "bin"
    return any((bin_dir / n).exists() for n in ("est-estimate", "est-estimate.cmd"))


def _profile() -> tuple[str | None, str, str | None]:
    from estimating_tools.profiles.loader import ProfileSelectionError, select

    try:
        with warnings.catch_warnings():  # the record problem is reported by the CLI
            warnings.simplefilter("ignore")
            sel = select()
    except ProfileSelectionError as exc:
        return None, "profile not selected", str(exc)
    return (str(sel.dirs[0]) if sel.dirs else None), sel.reason, None


def _format_pack(profile_error: str | None) -> tuple[str | None, str | None]:
    """``(named pack, error)``; the profile is loaded the way pack resolution does."""
    if profile_error:
        return None, None
    try:
        from estimating_tools.estimate_spec.format_pack import (
            FormatPackError, load_pack, profile_for_pack)
        from estimating_tools.profiles.loader import ProfileSelectionError
    except ImportError as exc:
        return None, f"cannot check the format pack: {exc}"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            named = profile_for_pack().section("estimating").get("format")
    except (FormatPackError, ProfileSelectionError) as exc:
        return None, str(exc)
    if not named:
        return None, None
    try:
        load_pack(named)
    except FormatPackError as exc:
        return str(named), str(exc)
    return str(named), None


def _projects_root_exists(rec: dict) -> bool | None:
    root = rec.get("projects_root")
    return Path(str(root)).expanduser().is_dir() if root else None


def detect() -> dict:
    rec, _ = record.read_record()
    profile_dir, reason, profile_error = _profile()
    pack, pack_error = _format_pack(profile_error)
    return {
        "shims": _shims(),
        "runtime_version": _runtime_version(),
        "profile_dir": profile_dir,
        "profile_reason": reason,
        "profile_error": profile_error,
        "format_pack": pack,
        "pack_error": pack_error,
        "projects_root_exists": _projects_root_exists(rec),
    }


def _entry(record_: dict, step: str) -> dict | None:
    entry = (record_.get("steps") or {}).get(step)
    if isinstance(entry, dict) and entry.get("state") in record.STATES:
        return entry
    return None


def _recorded_detail(entry: dict) -> str:
    parts = [f"{k}: {entry[k]}" for k in ("path", "source", "system_id", "project_dir")
             if entry.get(k)]
    if entry.get("note"):
        parts.append(str(entry["note"]))
    return "; ".join(parts)


def status_rows(record_: dict, detected: dict) -> list[dict]:
    rows = []
    for step in STEPS:
        entry = _entry(record_, step)
        state = entry["state"] if entry else "missing"
        detail = _recorded_detail(entry) if entry else ""
        mismatch = None

        if step == "profile":
            recorded_dir = record.recorded_profile_dir(record_)
            if entry and entry["state"] == "done" and recorded_dir is not None \
                    and not (recorded_dir / "profile.yaml").is_file():
                mismatch = f"recorded done, but {recorded_dir} is gone"
            if detected.get("profile_dir") and not (entry and entry["state"] == "done"):
                state = "detected"   # what detection finds wins, as for format_pack
                detail = f"{detected['profile_dir']} ({detected.get('profile_reason')})"
            elif detected.get("profile_error"):
                detail = detected["profile_error"]
        elif step == "format_pack":
            if detected.get("format_pack") and not (entry and entry["state"] == "done"):
                state = "detected"
                detail = str(detected["format_pack"])
            if detected.get("pack_error"):
                detail = detected["pack_error"]
                if entry and entry["state"] == "done":
                    mismatch = f"recorded done, but the pack does not load: {detected['pack_error']}"
            elif entry and entry["state"] == "done" and not detected.get("format_pack") \
                    and not detected.get("profile_error"):
                mismatch = ("recorded done, but the active profile names no format pack; "
                            "scaffold, apply-takeoff and scaffold-save will refuse")
        elif step == "first_bid":
            pdir = entry.get("project_dir") if entry else None
            if entry and entry["state"] == "done" and pdir \
                    and not Path(str(pdir)).expanduser().is_dir():
                mismatch = f"recorded done, but {pdir} is gone"

        rows.append({"step": step, "state": state, "detail": detail, "mismatch": mismatch})
    return rows
