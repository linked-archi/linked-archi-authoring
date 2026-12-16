"""The package as a whole: what is stated in several places agrees."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import version_sync

ROOT = Path(__file__).resolve().parents[1]


class Versions(unittest.TestCase):
    def test_every_copy_of_the_version_agrees_with_the_manifest(self):
        self.assertEqual(version_sync.disagreements(), [])

    def test_finds_every_skill_and_the_install_line(self):
        found = [relative for relative, _ in version_sync.sites()]
        for skill in sorted(p.parent.name for p in ROOT.glob("skills/*/SKILL.md")):
            self.assertIn(f"skills/{skill}/SKILL.md", found)
        self.assertIn("README.md", found)

    def test_rewrites_every_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["cp", "-R", str(ROOT / "apm.yml"), str(ROOT / "README.md"), str(ROOT / "skills"), tmp],
                           check=True)
            changed = version_sync.rewrite("9.8.7", root)
            self.assertIn("apm.yml", changed)
            self.assertEqual(version_sync.disagreements(root), [])
            self.assertEqual(version_sync.manifest_version(root), "9.8.7")
            self.assertIn("linked-archi-authoring#v9.8.7", (root / "README.md").read_text(encoding="utf-8"))


class ReleaseNotes(unittest.TestCase):
    def test_the_released_version_has_its_changelog_section(self):
        version = version_sync.manifest_version()
        done = subprocess.run(["make", "-s", "release-notes"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.strip(), f"CHANGELOG.md has no text for {version}")
        self.assertNotIn("## [", done.stdout)


if __name__ == "__main__":
    unittest.main()
