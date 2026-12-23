"""Suite-wide: no test starts Excel or LibreOffice (#370).

The calculating pass is opt-in (``--recalc excel``; the default is off), but
a test may ask for it. ``ESTIMATING_RECALC=off`` switches every engine off
whatever was asked, so a build under test
writes exactly the bytes the writer produced -- the HeavyBook golden and
determinism tests depend on that -- and never shells out. Set at import time
so subprocesses a test starts inherit it too. Tests of the helper itself lift
it with ``monkeypatch.delenv``.

Lives beside the package, not inside it, so it never ships in the wheel.
"""
import os

os.environ["ESTIMATING_RECALC"] = "off"


import pytest  # noqa: E402
from pathlib import Path  # noqa: E402


_PACKAGE = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def _isolated_runtime_home(request, tmp_path_factory, monkeypatch):
    """No test reads or writes the developer's real ``~/.estimating``: the
    runtime home (setup record, default profiles) is a fresh temp directory,
    and ``ESTIMATING_PROFILES`` is unset so a test opts in to it.

    Only for this package's tests. When pytest's rootdir is this directory
    (CI passes ``packages/estimating-tools/estimating_tools`` first), this
    conftest also reaches the repo-root ``tests/``, which manage their own
    environment and test the default runtime home."""
    if _PACKAGE not in Path(str(request.node.path)).resolve().parents:
        return
    monkeypatch.setenv("ESTIMATING_RUNTIME_HOME",
                       str(tmp_path_factory.mktemp("rt-home")))
    monkeypatch.delenv("ESTIMATING_PROFILES", raising=False)
