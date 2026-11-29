import importlib.util
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
release_notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes)

SAMPLE = """# Changelog

## 0.10.0 (2026-12-01)
- Newest thing.

## 0.4.0 (2026-11-29)
- Grade calculator.
- New grades.

## 0.4 (old)
- Not this one.
"""


class Section(unittest.TestCase):
    def test_picks_only_that_versions_section(self):
        self.assertEqual(release_notes.section("0.4.0", SAMPLE), "- Grade calculator.\n- New grades.")
        self.assertEqual(release_notes.section("v0.10.0", SAMPLE), "- Newest thing.")

    def test_missing_version_is_empty(self):
        self.assertEqual(release_notes.section("0.1.0", SAMPLE), "")
        self.assertEqual(release_notes.section("0.10", SAMPLE), "")

    def test_notes_lead_with_whats_new_then_install(self):
        notes = release_notes.notes("v0.4.0", SAMPLE)
        self.assertTrue(notes.startswith("## What's new\n\n- Grade calculator."))
        self.assertIn("## Install", notes)
        self.assertLess(notes.index("What's new"), notes.index("## Install"))

    def test_wrapped_lines_are_joined_back_into_sentences(self):
        text = "## 1.0.0\n\n- First line of a bullet\n  that wraps.\n- Second.\n\nA paragraph\nthat wraps.\n"
        notes = release_notes.notes("1.0.0", text)
        self.assertIn("- First line of a bullet that wraps.\n- Second.", notes)
        self.assertIn("A paragraph that wraps.", notes)
        self.assertIn("open **Settings", notes)  # the install steps too

    def test_main_fails_without_a_section(self):
        with self.assertRaises(SystemExit) as ctx:
            release_notes.main(["release_notes.py", "v9.9.9"])
        self.assertIn("CHANGELOG.md has no section for 9.9.9", str(ctx.exception.code))


class RealChangelog(unittest.TestCase):
    def test_every_release_and_the_current_version_have_a_section(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        current = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        for version in ("0.2.0", "0.3.0", "0.4.0", current):
            with self.subTest(version):
                self.assertTrue(release_notes.section(version, text), f"CHANGELOG.md needs a section for {version}")
