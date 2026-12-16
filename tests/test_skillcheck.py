import json
import shutil
import tempfile
import unittest
from pathlib import Path

from skillcheck.cli import main
from skillcheck.core import FrontmatterError, check_paths, parse_frontmatter

FIX = Path(__file__).parent / "fixtures"


def rules(findings):
    return {f.rule for f in findings}


class FrontmatterTests(unittest.TestCase):
    def test_folded_and_lists(self):
        fm, start, _ = parse_frontmatter("---\nname: a\ndescription: >\n  one\n  two\nallowed-tools:\n  - Read\n  - Bash\nmetadata:\n  author: x\n---\nbody\n")
        self.assertEqual(fm["description"], "one two")
        self.assertEqual(fm["allowed-tools"], ["Read", "Bash"])
        self.assertEqual(fm["metadata"], {"author": "x"})
        self.assertEqual(start, 11)  # 0-based index of first body line

    def test_quoted(self):
        fm, _, _ = parse_frontmatter('---\nname: "x"\ndescription: \'it\'\'s\'\n---\n')
        self.assertEqual(fm, {"name": "x", "description": "it's"})

    def test_missing(self):
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("# no frontmatter")
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: x\n")
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: x\nname: y\n---\n")


class CheckTests(unittest.TestCase):
    def test_good_skill_is_clean(self):
        skills, findings = check_paths([FIX / "good-skill"])
        self.assertEqual(len(skills), 1)
        self.assertEqual(findings, [])

    def test_bad_skill(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(FIX / "bad", Path(d, "bad"))
            # built at runtime so the repo itself never contains a token-shaped string
            Path(d, "bad", "BadSkill", "notes.txt").write_text("TOKEN=" + "gh" + "p_" + "a1B2" * 9 + "\n")
            _, findings = check_paths([Path(d, "bad")])
        got = rules(findings)
        for r in ["name-format", "name-dir-mismatch", "description-short", "description-xml",
                  "description-trigger", "description-person", "unknown-key", "broken-reference", "secret"]:
            self.assertIn(r, got)
        broken = [f.message for f in findings if f.rule == "broken-reference"]
        self.assertEqual(len(broken), 2)

    def test_duplicate_names(self):
        with tempfile.TemporaryDirectory() as d:
            for sub in ("a", "b"):
                p = Path(d, sub, "x")
                p.mkdir(parents=True)
                (p / "SKILL.md").write_text("---\nname: x\ndescription: Does a thing well enough. Use when asked to do the thing.\n---\nhi\n")
            _, findings = check_paths([Path(d)])
            self.assertIn("name-duplicate", rules(findings))

    def test_links_in_code_blocks_still_checked_but_bare_paths_not(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "s")
            p.mkdir()
            (p / "SKILL.md").write_text("---\nname: s\ndescription: Does a thing well enough. Use when asked to do the thing.\n---\n```\ncat scripts/example.py\n```\n")
            _, findings = check_paths([p])
            self.assertNotIn("broken-reference", rules(findings))


class CliTests(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(main([str(FIX / "good-skill"), "--format", "json"]), 0)
        self.assertEqual(main([str(FIX / "bad"), "--format", "json"]), 1)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main([d, "--format", "json"]), 2)

    def test_ignore(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main([str(FIX / "bad"), "--format", "json", "--ignore", "secret"])
        data = json.loads(buf.getvalue())
        self.assertNotIn("secret", {f["rule"] for f in data["findings"]})


if __name__ == "__main__":
    unittest.main()
