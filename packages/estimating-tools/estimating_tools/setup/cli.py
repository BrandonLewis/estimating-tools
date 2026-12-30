"""``est-setup``: show and record onboarding progress.

    est-setup status [--json]
    est-setup done|skip|defer <step> [--note ..] [--path ..] [--source ..]
                                     [--system-id ..] [--project-dir ..]
    est-setup reset <step>
    est-setup where

Roadmap 2.2 (the skill passes BidSheet.ai answers as JSON files, or - for stdin):

    est-setup org --memberships F [--id N]      record the organization
    est-setup check-org --memberships F [--profile-write]
    est-setup sync --memberships F --online F   push/pull plan for the setup record
    est-setup cache-profile --memberships F --row F
    est-setup profile-payload --memberships F --row F [--fields a,b] [--seed-org N]

Each re-checks the recorded organization against a fresh list_my_organizations
answer and refuses (exit 1) rather than act for any other organization.

Exit codes: 0 success; 1 a refused action; 2 an unknown step or bad usage."""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

from . import detect as detect_mod
from . import online, paths, record
from .record import STEPS, UnknownStepError

_VERBS = {"done": "done", "skip": "skipped", "defer": "deferred"}


def _snapshot() -> tuple[dict, str | None, dict, list[dict]]:
    rec, problem = record.read_record()
    detected = detect_mod.detect()
    return rec, problem, detected, detect_mod.status_rows(rec, detected)


def _online_view(rec: dict) -> dict:
    """The recorded organization, the steps taken from the online record, and
    the profile.yaml fields that pin over the cached server profile."""
    org_id = rec.get("organization_id")
    view = {"organization": ({"organization_id": org_id, "name": rec.get("organization_name")}
                             if isinstance(org_id, int) else None),
            "from_online": sorted(k for k, v in (rec.get("steps") or {}).items()
                                  if isinstance(v, dict) and v.get("origin") == "online"),
            "server_profile": None, "pinned": []}
    target = _active_profile_dir()
    if target is not None and isinstance(org_id, int):
        from estimating_tools.profiles.loader import load_one
        cache = online.read_cache(target, org_id)
        if cache:
            view["server_profile"] = {"revision": cache.get("revision"),
                                      "fetched_at": cache.get("fetched_at"),
                                      "format_pack_name": cache.get("format_pack_name")}
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                view["pinned"] = online.pinned(load_one(target), cache)
    return view


def _status(args) -> int:
    rec, problem, detected, rows = _snapshot()
    view = _online_view(rec)
    if args.json:
        print(json.dumps({"rows": rows, "detected": detected, "record_problem": problem,
                          **view}, indent=2))
        return 0
    print(f"setup record: {paths.record_path()}")
    org = view["organization"]
    print(f"organization: {org['name'] or ''} ({org['organization_id']})" if org
          else "organization: none recorded")
    if problem:
        print(f"record problem: {problem}")
    width = max(len(s) for s in STEPS)
    for row in rows:
        line = f"  {row['step']:<{width}}  {row['state']:<9}  {row['detail']}".rstrip()
        print(line)
        if row["mismatch"]:
            print(f"  {'':<{width}}  ! {row['mismatch']}")
    if view["from_online"]:
        print(f"taken from the online record: {', '.join(view['from_online'])}")
    sp = view["server_profile"]
    if sp:
        print(f"server profile: revision {sp['revision']}, fetched {sp['fetched_at']}")
        if view["pinned"]:
            print(f"  pinned in profile.yaml over the server's: {', '.join(view['pinned'])}")
    runtime = detected["runtime_version"] or "not found"
    print(f"runtime: {runtime}; shims: {'yes' if detected['shims'] else 'no'}")
    return 0


def _where(args) -> int:
    _, problem, detected, _ = _snapshot()
    print(f"home:    {paths.home()}")
    print(f"record:  {paths.record_path()}")
    print(f"profile: {detected['profile_dir'] or 'none'} ({detected['profile_reason']})")
    if detected["profile_error"]:
        print(f"profile problem: {detected['profile_error']}")
    if problem:
        print(f"record problem: {problem}")
    return 0


def _say_backed_up() -> None:
    bak = paths.record_path().with_name(paths.record_path().name + ".bak")
    print(f"The setup record could not be read; the old file is backed up at {bak}.")


def _refuse_unreadable(action: str) -> int:
    """A write to an unreadable record would drop the chosen profile, and the next run
    would fall through to whatever profile is alone under the root: never guess."""
    print(f"est-setup: the setup record {paths.record_path()} cannot be read, so {action} "
          "would lose the profile it records. Fix the file, delete it, or re-choose with "
          "est-setup done profile --path <dir> (the old file is backed up first).",
          file=sys.stderr)
    return 1


def _mark(args) -> int:
    state = _VERBS[args.verb]
    path = args.path
    if record.read_record_checked()[2] and not (
            args.step == "profile" and state == "done" and path is not None):
        return _refuse_unreadable(f"recording {args.step}")
    if args.step == "profile" and state == "done":
        if path is not None:
            if not (Path(path).expanduser() / "profile.yaml").is_file():
                print(f"est-setup: {path} holds no profile.yaml; nothing recorded.",
                      file=sys.stderr)
                return 1
        else:
            from estimating_tools.profiles.loader import ProfileSelectionError, select
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    sel = select()
            except ProfileSelectionError as exc:
                print(f"est-setup: {exc}", file=sys.stderr)
                return 1
            if not sel.dirs:
                print("est-setup: no active profile to record; pass --path <dir>.",
                      file=sys.stderr)
                return 1
            path = str(sel.dirs[0])
    unreadable = record.read_record_checked()[2]
    try:
        record.mark(args.step, state, note=args.note, path=path, source=args.source,
                    system_id=args.system_id, project_dir=args.project_dir)
    except OSError as exc:
        print(f"est-setup: could not save the setup record: {exc}", file=sys.stderr)
        return 1
    if unreadable:
        _say_backed_up()
    print(f"{args.step}: {state}")
    return 0


def _reset(args) -> int:
    if record.read_record_checked()[2]:
        return _refuse_unreadable(f"resetting {args.step}")
    record.reset(args.step)
    print(f"{args.step}: reset")
    return 0


def _load_json(arg: str):
    text = sys.stdin.read() if arg == "-" else Path(arg).read_text(encoding="utf-8")
    return json.loads(text)


def _refuse(exc: Exception) -> int:
    print(f"est-setup: {exc}", file=sys.stderr)
    return 1


def _org(args) -> int:
    try:
        org = online.choose(_load_json(args.memberships), args.id,
                            allow_platform=args.allow_platform)
    except online.TenancyError as exc:
        return _refuse(exc)
    if record.read_record_checked()[2]:
        return _refuse_unreadable("recording the organization")
    record.set_organization(org["organization_id"], org.get("name"),
                            allow_platform=bool(org.get("is_platform")))
    print(f"organization: {org.get('name')} ({org['organization_id']}), role {org.get('role')}")
    return 0


def _checked_org(args, *, write_profile=False) -> dict:
    rec, problem, unreadable = record.read_record_checked()
    if unreadable:
        raise online.TenancyError(f"the setup record cannot be read ({problem})")
    return online.require_member(rec, _load_json(args.memberships), write_profile=write_profile)


def _check_org(args) -> int:
    try:
        org = _checked_org(args, write_profile=args.profile_write)
    except online.TenancyError as exc:
        return _refuse(exc)
    print(json.dumps({"organization_id": org["organization_id"], "name": org.get("name"),
                      "role": org.get("role")}))
    return 0


def _sync(args) -> int:
    try:
        org = _checked_org(args)
        rec, _ = record.read_record()
        plan = online.plan_sync(rec, _load_json(args.online), org["organization_id"])
    except online.TenancyError as exc:
        return _refuse(exc)
    if plan["pull"]:
        online.apply_pull(plan["pull"])
    print(json.dumps({"organization_id": plan["organization_id"], "push": plan["push"],
                      "pulled": sorted(plan["pull"])}, indent=2))
    return 0


def _active_profile_dir() -> Path | None:
    from estimating_tools.profiles.loader import ProfileSelectionError, select
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sel = select()
    except ProfileSelectionError:
        return None
    return sel.dirs[0] if len(sel.dirs) == 1 else None


def _cache_profile(args) -> int:
    try:
        org = _checked_org(args)
        row = _load_json(args.row)
        if row.get("organization_id") not in (None, org["organization_id"]):
            raise online.TenancyError(
                f"the profile given is organization {row.get('organization_id')}'s, not the "
                f"recorded {org['organization_id']}; nothing cached")
        target = _active_profile_dir()
        if target is None:
            raise online.TenancyError("no single active profile directory to cache into; "
                                      "record one with `est-setup done profile --path <dir>`")
        result = online.write_cache(target, row, org["organization_id"])
    except online.TenancyError as exc:
        return _refuse(exc)
    print(json.dumps({**result, "path": str(target / online.CACHE_NAME)}))
    return 0


def _profile_payload(args) -> int:
    from estimating_tools.profiles.loader import load_one
    try:
        org = _checked_org(args, write_profile=True)
        row = _load_json(args.row)
        if row.get("organization_id") not in (None, org["organization_id"]):
            raise online.TenancyError(
                f"the profile given is organization {row.get('organization_id')}'s, not the "
                f"recorded {org['organization_id']}")
        target = _active_profile_dir()
        local = load_one(target) if target else {}
        fields = [f for f in (args.fields or "").split(",") if f] or None
        payload = online.profile_payload(local, row, org, fields=fields, seed_org=args.seed_org)
    except (online.TenancyError, ValueError) as exc:
        return _refuse(exc)
    print(json.dumps(payload, indent=2))
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="est-setup", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="verb", required=True)
    s = sub.add_parser("status", help="show every step")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=_status)
    for verb in _VERBS:
        v = sub.add_parser(verb, help=f"record a step as {_VERBS[verb]}")
        v.add_argument("step")
        for flag in ("--note", "--path", "--source", "--system-id", "--project-dir"):
            v.add_argument(flag)
        v.set_defaults(func=_mark)
    r = sub.add_parser("reset", help="forget a step's record")
    r.add_argument("step")
    r.set_defaults(func=_reset)
    w = sub.add_parser("where", help="show where setup looks")
    w.set_defaults(func=_where)
    o = sub.add_parser("org", help="record the BidSheet.ai organization")
    o.add_argument("--memberships", required=True)
    o.add_argument("--id", type=int)
    o.add_argument("--allow-platform", action="store_true",
                   help="the platform organization's owner choosing it on purpose")
    o.set_defaults(func=_org)
    c = sub.add_parser("check-org", help="re-check the recorded organization before a write")
    c.add_argument("--memberships", required=True)
    c.add_argument("--profile-write", action="store_true")
    c.set_defaults(func=_check_org)
    y = sub.add_parser("sync", help="plan the setup-record mirror; apply what to take")
    y.add_argument("--memberships", required=True)
    y.add_argument("--online", required=True)
    y.set_defaults(func=_sync)
    k = sub.add_parser("cache-profile", help="cache the org profile as server.yaml")
    k.add_argument("--memberships", required=True)
    k.add_argument("--row", required=True)
    k.set_defaults(func=_cache_profile)
    u = sub.add_parser("profile-payload", help="the fields to send to update_organization_profile")
    u.add_argument("--memberships", required=True)
    u.add_argument("--row", required=True)
    u.add_argument("--fields")
    u.add_argument("--seed-org", type=int)
    u.set_defaults(func=_profile_payload)
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.func(args)
    except UnknownStepError as exc:
        print(f"est-setup: {exc}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print(f"est-setup: cannot read the JSON given: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
