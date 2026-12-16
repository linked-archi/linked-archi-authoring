"""One version in `apm.yml`, and its copies: find every one that disagrees, or rewrite them all.

`apm.yml` is not installed with a skill, so `metadata.version` in a `SKILL.md` is the only
version an installed skill carries, and a package's `__version__` is the one its command
reports and records in a model it edits (the agent's IRI names the release by it). The
README's install line pins a release by its tag. Nothing reads one from another, so they
are held together here:

* ``python3 tests/version_sync.py`` reports every copy that disagrees with `apm.yml`;
* ``python3 tests/version_sync.py --set X.Y.Z`` (``make bump TO=X.Y.Z``) writes them all.

The sites are found by their place, `skills/*/SKILL.md` and `skills/*/scripts/*/__init__.py`,
so a new skill is held to the version without a list to extend. A site whose pattern matches
nothing is a failure too: a check that has quietly stopped matching checks nothing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MANIFEST = "apm.yml"

#: The authority. Quoted in YAML, so the quotes are part of the match.
MANIFEST_VERSION = re.compile(r'^version: "([^"]+)"$', re.M)

#: `metadata.version` in a skill's frontmatter, two spaces in under `metadata:`.
FRONTMATTER = re.compile(r'^  version: "([^"]+)"$', re.M)

#: A skill's runtime package.
DUNDER = re.compile(r'^__version__ = "([^"]+)"$', re.M)

#: The install line readers copy: `apm install linked-archi/linked-archi-authoring#vX.Y.Z`.
INSTALL_PIN = re.compile(r"linked-archi-authoring#v(\d+\.\d+\.\d+)")


def sites(root: Path = ROOT) -> list[tuple[str, re.Pattern[str]]]:
    """Every file that repeats the version, with the pattern whose first group is it."""
    found = [(p, FRONTMATTER) for p in sorted(root.glob("skills/*/SKILL.md"))]
    found += [(p, DUNDER) for p in sorted(root.glob("skills/*/scripts/*/__init__.py"))]
    found.append((root / "README.md", INSTALL_PIN))
    return [(str(p.relative_to(root)), pattern) for p, pattern in found]


def manifest_version(root: Path = ROOT) -> str:
    """The one version that decides, read from `apm.yml`."""
    found = MANIFEST_VERSION.search((root / MANIFEST).read_text(encoding="utf-8"))
    if found is None:
        raise SystemExit(f"REFUSED: {MANIFEST} declares no quoted version")
    return found.group(1)


def disagreements(root: Path = ROOT, version: str | None = None) -> list[str]:
    """Every copy that differs from the manifest, and every site where nothing matches."""
    expected = version or manifest_version(root)
    problems: list[str] = []
    for relative, pattern in sites(root):
        text = (root / relative).read_text(encoding="utf-8")
        matches = list(pattern.finditer(text))
        if not matches:
            problems.append(f"{relative}: nothing matches {pattern.pattern!r}: the version is no longer "
                            "stated here, or its wording moved and this check has lapsed")
        for match in matches:
            if match.group(1) != expected:
                line = text.count("\n", 0, match.start()) + 1
                problems.append(f"{relative}:{line}: says {match.group(1)}, {MANIFEST} says {expected}")
    return problems


def rewrite(version: str, root: Path = ROOT) -> list[str]:
    """Write `version` into the manifest and every copy; returns the files changed."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"REFUSED: {version!r} is not X.Y.Z")
    changed: list[str] = []

    def swap(match: re.Match[str]) -> str:
        start, end = match.span(1)
        return match.group(0)[: start - match.start()] + version + match.group(0)[end - match.start():]

    for relative, pattern in [(MANIFEST, MANIFEST_VERSION)] + sites(root):
        path = root / relative
        text = path.read_text(encoding="utf-8")
        updated = pattern.sub(swap, text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed.append(relative)
    return changed


def main(argv: list[str]) -> int:
    if argv[:1] == ["--set"] and len(argv) == 2:
        for relative in rewrite(argv[1]):
            print(f"  {relative}")
        remaining = disagreements()
        for problem in remaining:
            print(f"  still disagrees: {problem}", file=sys.stderr)
        return 1 if remaining else 0
    if argv:
        print("usage: version_sync.py [--set X.Y.Z]", file=sys.stderr)
        return 2
    problems = disagreements()
    if problems:
        print(f"REFUSED: {len(problems)} place(s) disagree with {MANIFEST}:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(f"\nRewrite them all with: make bump TO={manifest_version()}", file=sys.stderr)
        return 1
    print(f"  version {manifest_version()} agrees across {len(sites())} site(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
