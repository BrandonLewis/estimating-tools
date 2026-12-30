"""Roadmap 2.2: the online setup record and org profile, on the client side.

This CLI holds no BidSheet.ai credentials. The ``setup`` skill calls the MCP
tools and hands their JSON to ``est-setup``, which checks it and answers with
exactly what the skill may send. So the tenancy rules live here, where they
can be tested, and the skill only carries out the calls:

- ``organization_id`` comes only from the caller's own ``list_my_organizations``,
  and is stored in ``setup.yaml``. Before every write the skill fetches that
  list again, and :func:`require_member` refuses if the stored organization is
  missing or inactive in it (or, for a profile write, if the caller's role
  can't write). Nothing ever falls back to another organization.
- ``server.yaml``, the cached org profile, is stamped with the organization
  it was fetched for, and is used only for that organization.
- The setup-record mirror sends only this machine's steps, to the caller's own
  record: its calls carry ``organization_id`` and never ``user_id``.

The server is the real boundary (BidSheet.ai checks membership and role on
every call); these checks keep the client from ever asking for the wrong org.
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import record

#: Roles that may write an organization's profile (``update_organization_profile``).
PROFILE_WRITERS = frozenset({"owner", "bid_manager", "estimator"})
CACHE_NAME = "server.yaml"
#: OrganizationProfile fields, and where each lives in a local profile.
PROFILE_FIELDS = ("name", "argot", "naming", "house_rules", "waste_factors", "format_pack_name")


class TenancyError(RuntimeError):
    """The named organization is not one the caller may act for. Never retried
    with another organization."""


# --- memberships -----------------------------------------------------------

def _orgs(memberships: dict) -> list[dict]:
    if not isinstance(memberships, dict) or not isinstance(memberships.get("organizations"), list):
        raise TenancyError("the memberships given are not list_my_organizations' answer "
                           "({\"user\": ..., \"organizations\": [...]}); fetch it again")
    return [o for o in memberships["organizations"] if isinstance(o, dict)]


def active(memberships: dict) -> list[dict]:
    """The caller's active memberships."""
    return [o for o in _orgs(memberships) if o.get("is_active") is True
            and isinstance(o.get("organization_id"), int)]


PLATFORM_REFUSAL = ("is BidSheet.ai's platform organization, not a firm: a firm's setup "
                    "and conventions don't belong there")


def choose(memberships: dict, org_id: int | None = None, *, allow_platform: bool = False) -> dict:
    """The membership to record. With ``org_id``, it must be one of the
    caller's active memberships, and not the platform organization unless
    ``allow_platform`` (#580). Without, the only active one that isn't the
    platform organization; several, or none, raise and name them."""
    mine = active(memberships)
    if org_id is not None:
        for org in mine:
            if org["organization_id"] == org_id:
                if org.get("is_platform") and not allow_platform:
                    raise TenancyError(f"{org.get('name')} ({org_id}) {PLATFORM_REFUSAL}. Its "
                                       "owner can still choose it with --allow-platform")
                return org
        raise TenancyError(f"organization {org_id} is not one of your active BidSheet.ai "
                           "organizations; choose one of: " + _names(mine))
    candidates = [o for o in mine if not o.get("is_platform")]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise TenancyError("you have no active BidSheet.ai organization to record setup for")
    raise TenancyError("you belong to several organizations; choose one with "
                       "`est-setup org --id <id>`: " + _names(candidates))


def _names(orgs: list[dict]) -> str:
    return ", ".join(f"{o.get('name')} ({o['organization_id']})" for o in orgs) or "none"


def require_member(stored: dict, memberships: dict, *, write_profile: bool = False) -> dict:
    """The stored organization's membership, checked against a fresh
    ``list_my_organizations``. Raises when no organization is stored, when it
    is missing or inactive in the list, or (``write_profile``) when the
    caller's role there can't write the profile. The platform organization
    is refused unless it was recorded with ``--allow-platform`` (#580); the
    fresh list says which organization that is."""
    org_id = stored.get("organization_id")
    if not isinstance(org_id, int):
        raise TenancyError("no BidSheet.ai organization is recorded yet; run `est-setup org` "
                           "with your list_my_organizations answer first")
    name = stored.get("organization_name") or org_id
    for org in _orgs(memberships):
        if org.get("organization_id") == org_id:
            if org.get("is_active") is not True:
                raise TenancyError(f"your membership in {name} ({org_id}) is not active, so "
                                   "nothing is sent; it is not switched to another organization")
            if org.get("is_platform") and stored.get("organization_allow_platform") is not True:
                raise TenancyError(f"{name} ({org_id}) {PLATFORM_REFUSAL}, so nothing is sent. "
                                   "Choose your firm with `est-setup org --id <id>`")
            if write_profile and org.get("role") not in PROFILE_WRITERS:
                raise TenancyError(f"your role in {name} ({org_id}) is {org.get('role')!r}; "
                                   "the organization's profile is edited by an owner, bid "
                                   "manager or estimator")
            return org
    raise TenancyError(f"{name} ({org_id}), the organization recorded in setup.yaml, is no "
                       "longer one of yours, so nothing is sent; it is not switched to another "
                       "organization. Choose again with `est-setup org --id <id>`")


# --- the setup-record mirror -----------------------------------------------

_SENT_FIELDS = ("note", "source", "system_id", "project_id")  # never `path`: local only


def _when(entry: dict) -> str:
    return str(entry.get("at") or "")


def plan_sync(local: dict, online: dict, org_id: int) -> dict:
    """What to send, and what to take, so the two records agree.

    ``push``: ``update_setup_record`` arguments for every step this machine
    recorded later than the online record (or that it lacks). They name
    ``organization_id`` and never ``user_id``, and carry no local ``path``.
    ``pull``: online entries later than the local ones, for :func:`apply_pull`.
    A tie keeps both as they are."""
    if not isinstance(online, dict):
        raise TenancyError("the online record given is not get_setup_record's answer")
    mine = local.get("steps") or {}
    theirs = online.get("steps") if isinstance(online.get("steps"), dict) else {}
    push, pull = [], {}
    for step in record.STEPS:
        a, b = mine.get(step), theirs.get(step)
        a_ok = isinstance(a, dict) and a.get("state") in record.STATES
        b_ok = isinstance(b, dict) and b.get("state") in record.STATES
        if a_ok and a.get("origin") != "online" and (not b_ok or _when(a) > _when(b)):
            call = {"organization_id": org_id, "step": step, "state": a["state"],
                    "surface": "local"}
            if a.get("at"):
                call["at"] = a["at"]
            for key in _SENT_FIELDS:
                if a.get(key) is not None:
                    call[key] = a[key]
            push.append(call)
        elif b_ok and (not a_ok or _when(b) > _when(a)):
            pull[step] = {k: b[k] for k in ("state", "at", "note", "source", "system_id",
                                            "project_id") if b.get(k) is not None}
    return {"organization_id": org_id, "push": push, "pull": pull}


def apply_pull(pull: dict) -> dict:
    """Write pulled online entries into ``setup.yaml``, marked ``origin: online``.
    A pulled ``profile`` step never sets ``profile_dir``: a path from another
    machine means nothing here."""
    record.backup_unreadable()
    rec, _ = record.read_record()
    for step, entry in pull.items():
        if step in record.STEPS:
            rec["steps"][step] = {**entry, "origin": "online"}
    record.write_record(rec)
    return rec


# --- the org-profile cache -------------------------------------------------

def waste_from_server(fractions) -> tuple[dict, list[str]]:
    """Server fractions (0.15) to local multipliers (1.15). A value outside
    0 <= x < 1 (a row written before BidManager #2058) is left out and named."""
    out, dropped = {}, []
    for key, value in (fractions or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1:
            out[key] = round(1 + float(value), 6)
        else:
            dropped.append(f"waste factor {key}={value!r} is not a fraction 0 <= x < 1")
    return out, dropped


def waste_to_server(multipliers) -> tuple[dict, list[str]]:
    """Local multipliers (1.15) to server fractions (0.15). A multiplier below
    1 or of 2 and above can't be sent (the server refuses x >= 1) and stays local."""
    out, kept = {}, []
    for key, value in (multipliers or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 1 <= value < 2:
            out[key] = round(float(value) - 1, 6)
        else:
            kept.append(f"waste factor {key}={value!r} stays local (BidSheet.ai takes 0-100%)")
    return out, kept


def rules_to_server(rules) -> list[str]:
    out = []
    for rule in rules or []:
        if isinstance(rule, dict) and rule.get("name") and rule.get("rule"):
            text = f"{rule['name']}: {rule['rule']}"
            if rule.get("exceptions"):
                text += f" Exceptions: {rule['exceptions']}"
            out.append(text)
    return out


def rules_from_server(lines) -> list[dict]:
    out = []
    for n, line in enumerate(lines or [], 1):
        if not isinstance(line, str) or not line.strip():
            continue
        body, exceptions = line, None
        if " Exceptions: " in body:
            body, exceptions = body.split(" Exceptions: ", 1)
        if ": " in body:
            name, rule = body.split(": ", 1)
        else:
            name, rule = f"rule {n}", body
        entry = {"name": name.strip(), "rule": rule.strip()}
        if exceptions:
            entry["exceptions"] = exceptions.strip()
        out.append(entry)
    return out


def sections_from_server(row: dict) -> tuple[dict, list[str]]:
    """An OrganizationProfile row as profile sections, with notes on anything
    left out."""
    sections: dict = {}
    notes: list[str] = []
    if row.get("name"):
        sections["name"] = row["name"]
    for key in ("argot", "naming"):
        if isinstance(row.get(key), dict) and row[key]:
            sections[key] = dict(row[key])
    rules = rules_from_server(row.get("house_rules"))
    if rules:
        sections["house_rules"] = rules
    waste, dropped = waste_from_server(row.get("waste_factors"))
    notes += dropped
    if waste:
        sections["estimating"] = {"waste_factors": waste}
    return sections, notes


def _write_yaml(dest: Path, data: dict) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            yaml.safe_dump(data, fh, sort_keys=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def read_cache(profile_dir: Path, org_id) -> dict | None:
    """The cache in ``profile_dir`` when it was fetched for ``org_id``; None
    for a missing or unreadable cache, one with no id, or another org's."""
    if not isinstance(org_id, int):
        return None
    try:
        data = yaml.safe_load((Path(profile_dir) / CACHE_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return None
    if not isinstance(data, dict) or data.get("organization_id") != org_id:
        return None
    if not isinstance(data.get("profile"), dict):
        return None
    return data


def write_cache(profile_dir: Path, row: dict, org_id: int) -> dict:
    """Cache ``row`` (get_organization_profile's answer for ``org_id``) as
    ``server.yaml``. Revision 0 (never saved) writes nothing; a row no newer
    than this org's cache changes nothing. Returns what happened."""
    revision = row.get("revision")
    if not isinstance(revision, int):
        raise TenancyError("the profile given is not get_organization_profile's answer "
                           "(no revision)")
    if revision == 0:
        return {"written": False, "reason": "the organization has not saved a profile yet"}
    held = read_cache(profile_dir, org_id)
    if held and isinstance(held.get("revision"), int) and held["revision"] >= revision:
        return {"written": False, "reason": f"the cache already holds revision {held['revision']}"}
    sections, notes = sections_from_server(row)
    data = {"organization_id": org_id, "revision": revision,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "format_pack_name": row.get("format_pack_name") or None,
            "profile": sections}
    _write_yaml(Path(profile_dir) / CACHE_NAME, data)
    return {"written": True, "revision": revision, "notes": notes}


def pinned(local_sections: dict, cache: dict | None) -> list[str]:
    """Fields set in ``profile.yaml`` that shadow a cached server value."""
    if not cache:
        return []
    server = cache["profile"]
    out = [k for k in ("name", "argot", "naming", "house_rules")
           if k in server and k in local_sections and local_sections[k] != server[k]]
    lw = (local_sections.get("estimating") or {}).get("waste_factors") or {}
    sw = (server.get("estimating") or {}).get("waste_factors") or {}
    out += [f"waste_factors.{k}" for k in sorted(set(lw) & set(sw)) if lw[k] != sw[k]]
    return out


# --- profile writes ----------------------------------------------------------

def _server_shape(sections: dict) -> tuple[dict, list[str]]:
    out: dict = {}
    notes: list[str] = []
    if sections.get("name"):
        out["name"] = sections["name"]
    for key in ("argot", "naming"):
        if isinstance(sections.get(key), dict):
            out[key] = dict(sections[key])
    if sections.get("house_rules"):
        out["house_rules"] = rules_to_server(sections["house_rules"])
    wf = (sections.get("estimating") or {}).get("waste_factors")
    if wf:
        out["waste_factors"], kept = waste_to_server(wf)
        notes += kept
    return out, notes


def profile_payload(local_sections: dict, server_row: dict, org: dict, *,
                    fields: list[str] | None = None, seed_org: int | None = None) -> dict:
    """``update_organization_profile`` arguments that send only the fields the
    local profile changes against ``server_row``, read just now for ``org``.

    ``fields`` limits it to the ones the user asked to change. A revision-0
    row (never saved) is seeded only with ``seed_org`` equal to ``org``'s id,
    which the skill passes after the user confirms naming the organization."""
    org_id = org["organization_id"]
    if not isinstance(server_row.get("revision"), int):
        raise TenancyError("the profile given is not get_organization_profile's answer")
    if server_row["revision"] == 0 and seed_org != org_id:
        raise TenancyError(f"{org.get('name')} ({org_id}) has no profile on BidSheet.ai yet; "
                           f"uploading this machine's conventions needs the user's confirmation "
                           f"naming it (--seed-org {org_id})")
    if seed_org is not None and seed_org != org_id:
        raise TenancyError(f"--seed-org {seed_org} is not the recorded organization ({org_id})")
    wanted, notes = _server_shape(local_sections)
    if fields:
        unknown = sorted(set(fields) - set(PROFILE_FIELDS))
        if unknown:
            raise ValueError(f"unknown profile field(s): {', '.join(unknown)}")
        wanted = {k: v for k, v in wanted.items() if k in fields}
    changed = {k: v for k, v in wanted.items() if server_row.get(k) != v}
    args = {"organization_id": org_id, **changed} if changed else {}
    return {"arguments": args, "based_on_revision": server_row["revision"], "notes": notes}
