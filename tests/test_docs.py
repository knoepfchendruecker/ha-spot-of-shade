"""The documentation is part of the contract, so it gets structural checks.

The root agent notes are loaded on every task; a size budget keeps them an
index instead of a manual. Relative links are checked because a split document
that nobody can reach is worse than no split. No Home Assistant needed.
"""

from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
README = ROOT / "README.md"
TEST_AGENTS = ROOT / "tests" / "AGENTS.md"
CHANGELOG = ROOT / "CHANGELOG.md"
AGENTS_MAX_LINES = 200
AGENTS_MAX_CHARS = 16_000
README_MAX_LINES = 350

LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.*)$")


def _markdown_files() -> list[Path]:
    files = [AGENTS, README, TEST_AGENTS, CHANGELOG]
    files.extend(sorted((ROOT / "docs").rglob("*.md")))
    return [path for path in files if path.is_file()]


def _without_fences(text: str) -> str:
    """Drop fenced blocks: example links inside them are not real links."""
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return "\n".join(kept)


def _slugs(text: str) -> set[str]:
    """The anchors GitHub derives from a document's headings (enough for ours)."""
    anchors: set[str] = set()
    for line in _without_fences(text).splitlines():
        match = HEADING.match(line)
        if not match:
            continue
        heading = match.group(1).replace("`", "")
        heading = re.sub(r"[^\w\s-]", "", heading.strip().lower())
        anchors.add(re.sub(r"\s+", "-", heading))
    return anchors


MARKETPLACE_MARKER = re.compile(
    r"^\s*<!--\s*ha-marketplace:exclude-(start|end)\s*-->\s*$"
)


def _marketplace_readme(text: str) -> str:
    """Apply the Marketplace exclusion markers, ignoring markers in fences."""
    kept: list[str] = []
    in_fence = False
    excluded = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif not in_fence:
            match = MARKETPLACE_MARKER.match(line)
            if match:
                excluded = match.group(1) == "start"
                continue
        if not excluded:
            kept.append(line)
    return "\n".join(kept)


def test_the_root_agent_notes_stay_an_index() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    assert text.count("\n") <= AGENTS_MAX_LINES
    assert len(text) <= AGENTS_MAX_CHARS


def test_the_readme_stays_a_user_entry_point() -> None:
    assert README.read_text(encoding="utf-8").count("\n") <= README_MAX_LINES


def test_readme_marketplace_markers_are_paired() -> None:
    text = _without_fences(README.read_text(encoding="utf-8"))
    lines = text.splitlines()
    tags = [
        match.group(1)
        for line in lines
        if (match := MARKETPLACE_MARKER.match(line))
    ]
    marker_lines = [line for line in lines if "ha-marketplace:" in line]
    assert len(marker_lines) == len(tags)
    assert tags
    assert tags == ["start", "end"] * (len(tags) // 2)


def test_marketplace_readme_hides_installation_and_keeps_anchors() -> None:
    visible = _marketplace_readme(README.read_text(encoding="utf-8"))
    assert "## Installation and removal" not in visible
    assert "### Manual" not in visible
    for heading in (
        "# Spot of Shade",
        "## Choosing a sensor",
        "## Quick start",
        "## Configuration reference",
        "## Options",
        "## Actions",
        "## Entities",
        "## Card",
        "## Documentation",
        "## Licence",
    ):
        assert heading in visible
    anchors = _slugs(visible)
    for target in LINK.findall(_without_fences(visible)):
        target = target.strip().strip("<>").split(" ")[0]
        if target.startswith("#"):
            assert target[1:] in anchors, (
                f"README links to missing Marketplace anchor {target}"
            )


def test_markdown_code_fences_are_balanced() -> None:
    for path in _markdown_files():
        fences = sum(
            1
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.lstrip().startswith("```")
        )
        assert fences % 2 == 0, f"{path.relative_to(ROOT)} has an unclosed fence"


def test_relative_markdown_links_and_anchors_resolve() -> None:
    for path in _markdown_files():
        text = _without_fences(path.read_text(encoding="utf-8"))
        for target in LINK.findall(text):
            target = target.strip().strip("<>").split(" ")[0]
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if target.startswith("#"):
                relative, fragment = "", target[1:]
            else:
                relative, _, fragment = target.partition("#")
                if not relative or relative.startswith("/"):
                    continue
            resolved = (
                (path.parent / relative).resolve() if relative else path.resolve()
            )
            assert resolved.exists(), (
                f"{path.relative_to(ROOT)} links to missing {target}"
            )
            if fragment:
                assert fragment in _slugs(resolved.read_text(encoding="utf-8")), (
                    f"{path.relative_to(ROOT)} links to missing anchor {target}"
                )


def test_no_renamed_local_paths_in_agent_notes() -> None:
    """The workspace folder is SpotOfShade/ha-spot-of-shade; old local paths confuse."""
    stale = ("WattMap/", "ha-wattmap")
    for path in _markdown_files():
        if path is CHANGELOG:
            continue  # release history keeps the old product and domain names
        text = path.read_text(encoding="utf-8")
        for needle in stale:
            assert needle not in text, f"{path.relative_to(ROOT)} still names {needle}"


_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
RETIRED_GRID_TERMS = re.compile(
    r"(?<![a-z])(?:bin(?:s|ned|ning)?|bucket(?:s|ed|ing)?)(?![a-z])",
    re.IGNORECASE,
)


def _has_retired_grid_term(text: str) -> bool:
    return bool(RETIRED_GRID_TERMS.search(_CAMEL_BOUNDARY.sub(" ", text)))


def test_user_docs_avoid_retired_grid_terms() -> None:
    """User-facing docs use cell/grid/section, not retired bin/bucket forms."""
    files = [README, *sorted((ROOT / "docs").glob("*.md"))]
    problems: list[str] = []
    for path in files:
        for number, line in enumerate(
            _without_fences(path.read_text(encoding="utf-8")).splitlines(), 1
        ):
            if _has_retired_grid_term(line):
                problems.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not problems, "\n".join(problems)


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_ALLOWED_CHUNKS = {"IHDR", "sRGB", "IDAT", "IEND"}


def _png_chunks(path: Path) -> list[tuple[str, bytes]]:
    data = path.read_bytes()
    assert data.startswith(PNG_SIGNATURE), f"{path.name} is not a PNG"
    chunks: list[tuple[str, bytes]] = []
    offset = 8
    while offset < len(data):
        assert offset + 12 <= len(data), f"{path.name} has a truncated chunk"
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        assert end <= len(data), f"{path.name} chunk exceeds file size"
        payload = data[offset + 8 : offset + 8 + length]
        stored_crc = struct.unpack(">I", data[offset + 8 + length : end])[0]
        assert zlib.crc32(kind + payload) == stored_crc, f"{path.name} has a bad CRC"
        chunks.append((kind.decode("ascii"), payload))
        offset = end
    assert chunks and chunks[-1][0] == "IEND", f"{path.name} has no IEND"
    return chunks


def test_documentation_images_are_srgb_rgb_pngs() -> None:
    """Docs pictures are plain 8-bit RGB PNGs in sRGB without metadata."""
    images = sorted((ROOT / "docs" / "images").glob("*.png"))
    assert images, "no documentation images found"
    for path in images:
        name = path.relative_to(ROOT)
        chunks = _png_chunks(path)
        kinds = [kind for kind, _ in chunks]
        assert kinds[0] == "IHDR", f"{name} does not start with IHDR"
        assert set(kinds) <= PNG_ALLOWED_CHUNKS, f"{name} carries metadata chunks"
        assert "sRGB" in kinds, f"{name} lacks an sRGB chunk"
        ihdr = dict(chunks)["IHDR"]
        assert len(ihdr) == 13, f"{name} has a malformed IHDR"
        width, height, depth, color, compression, filtering, interlace = struct.unpack(
            ">IIBBBBB", ihdr
        )
        assert width > 0 and height > 0, f"{name} has empty dimensions"
        assert (depth, color, compression, filtering, interlace) == (
            8,
            2,
            0,
            0,
            0,
        ), f"{name} is not an 8-bit RGB non-interlaced PNG"
        idat = b"".join(payload for kind, payload in chunks if kind == "IDAT")
        rows = zlib.decompress(idat)
        assert len(rows) == height * (1 + width * 3), f"{name} has unexpected pixels"
