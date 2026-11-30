"""scripts/check_version_bump.py: a shipped change needs a version above the last release."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_version_bump as cvb  # noqa: E402

PLUGINS = {"plugins/calc-bim/.claude-plugin/plugin.json": "0.1.101",
           "plugins/estimating-core/.claude-plugin/plugin.json": "0.1.101"}


def test_the_latest_release_is_compared_numerically():
    assert cvb.latest_release(["v0.1.99", "v0.1.100", "v0.1.62", "not-a-tag", "v0.1.100-rc"]) == "0.1.100"
    assert cvb.latest_release([]) is None


def test_a_change_outside_plugins_needs_no_bump():
    assert cvb.check(["docs/ROADMAP.md", "tests/test_x.py"], "0.1.101", PLUGINS) == []


def test_a_wheel_rebuilt_under_the_released_version_is_refused():
    errs = cvb.check(["plugins/estimating-core/dist/estimating_tools-0.1.101-py3-none-any.whl"],
                     "0.1.101", PLUGINS)
    assert any("not above the last release v0.1.101" in e for e in errs)
    assert len([e for e in errs if "plugin.json" in e]) == 2


def test_a_skill_edit_counts_as_shipped():
    assert cvb.check(["plugins/calc-bim/skills/build-structure/SKILL.md"], "0.1.101", PLUGINS)


def test_a_version_above_the_release_passes():
    assert cvb.check(["plugins/calc-bim/dist/bimforge-0.1.133-py3-none-any.whl"], "0.1.100", PLUGINS) == []


def test_one_plugin_left_behind_is_named():
    mixed = {**PLUGINS, "plugins/calc-bim/.claude-plugin/plugin.json": "0.1.100"}
    errs = cvb.check(["plugins/calc-bim/agents/drafting-agent.md"], "0.1.100", mixed)
    assert errs[0].startswith("plugins/calc-bim/.claude-plugin/plugin.json: version 0.1.100")
    assert len([e for e in errs if "plugin.json" in e]) == 1


def test_the_committed_plugins_are_read():
    v = cvb.plugin_versions()
    assert set(v) == set(PLUGINS) and len(set(v.values())) == 1
