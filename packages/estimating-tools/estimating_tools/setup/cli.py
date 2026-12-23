"""``est-setup``: show and record onboarding progress.

    est-setup status [--json]
    est-setup done|skip|defer <step> [--note ..] [--path ..] [--source ..]
                                     [--system-id ..] [--project-dir ..]
    est-setup reset <step>
    est-setup where

Exit codes: 0 success; 1 a refused action; 2 an unknown step or bad usage."""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

from . import detect as detect_mod
from . import paths, record
from .record import STEPS, UnknownStepError

_VERBS = {"done": "done", "skip": "skipped", "defer": "deferred"}


def _snapshot() -> tuple[dict, str | None, dict, list[dict]]:
    rec, problem = record.read_record()
    detected = detect_mod.detect()
    return rec, problem, detected, detect_mod.status_rows(rec, detected)


def _status(args) -> int:
    rec, problem, detected, rows = _snapshot()
    if args.json:
        print(json.dumps({"rows": rows, "detected": detected, "record_problem": problem},
                         indent=2))
        return 0
    print(f"setup record: {paths.record_path()}")
    if problem:
        print(f"record problem: {problem}")
    width = max(len(s) for s in STEPS)
    for row in rows:
        line = f"  {row['step']:<{width}}  {row['state']:<9}  {row['detail']}".rstrip()
        print(line)
        if row["mismatch"]:
            print(f"  {'':<{width}}  ! {row['mismatch']}")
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
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.func(args)
    except UnknownStepError as exc:
        print(f"est-setup: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
