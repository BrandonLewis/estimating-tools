"""The OpenWorker installer puts the bundled wheels in with the same extras as
the Claude Code plugin runtime (#530): without bimforge's `bim`, `draw` and
`ids`, PDF measurement, sheets and `est-bim validate` fail or never reach a
verdict."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "openworker"))
sys.path.insert(0, str(ROOT / "scripts"))
import install  # noqa: E402
import plugin_runtime  # noqa: E402


def test_the_extras_are_the_plugin_runtimes():
    assert install.WHEEL_EXTRAS == {d: tuple(e) for d, e in plugin_runtime.BASE_EXTRAS.items()}


def test_the_dry_run_installs_each_wheel_with_its_extras(tmp_path, monkeypatch):
    dist = tmp_path / "_dist"
    dist.mkdir()
    for name in ("bimforge-0.1.138-py3-none-any.whl", "estimating_tools-0.1.104-py3-none-any.whl"):
        (dist / name).write_bytes(b"")
    monkeypatch.setattr(install, "SKILLS_SRC", tmp_path)
    said = install.install_wheel(dry_run=True)
    assert f"{dist / 'bimforge-0.1.138-py3-none-any.whl'}[bim,draw,ids]" in said
    assert f"{dist / 'estimating_tools-0.1.104-py3-none-any.whl'}[plugin-core]" in said
    assert "solids" not in said and "terrain" not in said
