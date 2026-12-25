"""The app version is declared in several files; releases need them to agree.

desktop/scripts/version.py checks them (the release workflow runs it on the tag) and
rewrites them when a release is prepared.
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def load_version_tool(root: Path):
    tool_path = REPO / "desktop/scripts/version.py"
    spec = importlib.util.spec_from_file_location("uut_version", tool_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = root
    return module


def test_every_declared_version_agrees():
    tool = load_version_tool(REPO)
    assert tool.check(None) == [], "bump every declaration together: desktop/scripts/version.py set"


@pytest.fixture
def copy(tmp_path):
    tool = load_version_tool(tmp_path)
    for name in [*tool.TEXT_FILES, *tool.JSON_FILES]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, tmp_path / name)
    return tool, tmp_path


def test_set_changes_only_the_version_strings(copy):
    tool, root = copy
    before = {name: (root / name).read_text(encoding="utf-8") for name in tool.JSON_FILES}
    old = tool.declared()["desktop/src-tauri/tauri.conf.json:version"]
    tool.set_version("7.8.9")
    assert tool.check("v7.8.9") == []
    for name, text in before.items():
        after = (root / name).read_text(encoding="utf-8")
        assert after.replace('"version": "7.8.9"', f'"version": "{old}"') == text, name


def test_tag_must_match_and_be_a_release_version(copy):
    tool, _ = copy
    current = tool.declared()["frontend/package.json:version"]
    assert tool.check(f"v{current}") == []
    assert tool.check("v99.0.0")
    assert tool.check(current), "a tag without the v prefix does not match"
    with pytest.raises(SystemExit):
        tool.set_version("1.2.0-beta.1")


def test_a_partial_bump_is_reported(copy):
    tool, root = copy
    path = root / "frontend/package.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"version": "', '"version": "9', 1))
    problems = tool.check(None)
    assert problems and problems[0] == "versions differ:"
    assert any(p.startswith("frontend/package.json:version: 9") for p in problems)
