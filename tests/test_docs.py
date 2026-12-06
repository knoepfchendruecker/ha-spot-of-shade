"""The documentation is part of the contract, so it gets structural checks.

The root agent notes are loaded on every task; a size budget keeps them an
index instead of a manual. Relative links are checked because a split document
that nobody can reach is worse than no split. No Home Assistant needed.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
README = ROOT / "README.md"
TEST_AGENTS = ROOT / "tests" / "AGENTS.md"
AGENTS_MAX_LINES = 200
AGENTS_MAX_CHARS = 16_000
README_MAX_LINES = 350

LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def _markdown_files() -> list[Path]:
    files = [AGENTS, README, TEST_AGENTS]
    files.extend(sorted((ROOT / "docs").rglob("*.md")))
    return [path for path in files if path.is_file()]


def test_the_root_agent_notes_stay_an_index() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    assert text.count("\n") <= AGENTS_MAX_LINES
    assert len(text) <= AGENTS_MAX_CHARS


def test_the_readme_stays_a_user_entry_point() -> None:
    assert README.read_text(encoding="utf-8").count("\n") <= README_MAX_LINES


def test_markdown_code_fences_are_balanced() -> None:
    for path in _markdown_files():
        fences = sum(
            1
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.lstrip().startswith("```")
        )
        assert fences % 2 == 0, f"{path.relative_to(ROOT)} has an unclosed fence"


def test_relative_markdown_links_resolve() -> None:
    for path in _markdown_files():
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            target = target.strip().strip("<>").split(" ")[0]
            if target.startswith(("http://", "https://", "mailto:", "#", "/")):
                continue
            relative = target.split("#", 1)[0]
            if not relative:
                continue
            resolved = (path.parent / relative).resolve()
            assert resolved.exists(), (
                f"{path.relative_to(ROOT)} links to missing {target}"
            )


def test_no_renamed_local_paths_in_agent_notes() -> None:
    """The workspace folder is SpotOfShade/ha-spot-of-shade; old local paths confuse."""
    stale = ("WattMap/", "ha-wattmap")
    for path in _markdown_files():
        text = path.read_text(encoding="utf-8")
        for needle in stale:
            assert needle not in text, f"{path.relative_to(ROOT)} still names {needle}"
