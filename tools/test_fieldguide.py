#!/usr/bin/env python3
"""Self-tests for tools/fieldguide.py using temporary fixture repositories.

Run: python3 -m unittest tools/test_fieldguide.py -v
"""
import contextlib
import datetime as dt
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldguide as fg  # noqa: E402

TODAY = dt.date(2026, 12, 22)

ARTICLE = """# F-001 · Sample question title {n}

> “Walk me through how a sample thing number {n} works, and what you would check first if it failed?”

**ID:** F-001 · **Band:** Foundations · **Technology:** Linux · **Style:** Concept · **Roles:** SRE · **Domains:** Reliability · **Verified:** 2026-12-20

[← Foundations](README.md)

## What I’m listening for

- The candidate explains the mechanism in order.
- The candidate names a safe first check.

## How I’d answer in the interview

<details>
<summary>Try first</summary>

{words60}

</details>

## How it works and why

{words160}

## Worked example

{words70}

## What changes if…

**Follow-up:** “What if it fails again?” A common mistake is to restart blindly. {words60}

## Practice and references

**Exercise:** try it. {words20}

- Official: [Linux man page](https://man7.org/linux/man-pages/man1/ls.1.html) — Reading goal: learn options.
- Study: [SRE book](https://sre.google/sre-book/table-of-contents/) — Reading goal: read the chapter.
"""


def filler(n):
    return " ".join(f"word{i}" for i in range(n))


def make_article(n=1, ident="F-001"):
    text = ARTICLE.format(n=n, words60=filler(60), words160=filler(160), words70=filler(70), words20=filler(20))
    return text.replace("F-001", ident)


class FixtureRepo:
    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="fg-test-"))
        (self.dir / "questions" / "01-foundations").mkdir(parents=True)
        (self.dir / "mock-interviews").mkdir()
        (self.dir / "mock-interviews" / "foundations-round-1.md").write_text(
            "# Mock\n\n[Home](../README.md)\n\n1. [F-001](../questions/01-foundations/F-001-sample.md)\n")
        (self.dir / "README.md").write_text(
            "# Fixture\n\n" + fg.README_BEGIN + "\n" + fg.README_END + "\n\n"
            "- [F](questions/01-foundations/README.md)\n- [P](questions/02-practitioner/README.md)\n"
            "- [S](questions/03-senior/README.md)\n- [L](questions/04-lead/README.md)\n"
            "- [Tech](indexes/by-technology.md)\n- [Domain](indexes/by-domain.md)\n"
            "- [Roles](indexes/by-role.md)\n- [Coverage](indexes/coverage-report.md)\n"
            "- [Mock](mock-interviews/foundations-round-1.md)\n")
        self.write("questions/01-foundations/F-001-sample.md", make_article())

    def write(self, rel, text):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            fg.cmd_build(self.dir)

    def check(self, mode="progress"):
        return fg.run_checks(self.dir, mode, TODAY)

    def close(self):
        shutil.rmtree(self.dir)


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.repo = FixtureRepo()
        self.repo.build()

    def tearDown(self):
        self.repo.close()

    def test_valid_fixture_passes_progress_mode(self):
        rep = self.repo.check()
        self.assertEqual(rep.errors, [], rep.errors)
        self.assertTrue(any("0/50" in w or "1/50" in w for w in rep.warnings))

    def test_release_mode_turns_gaps_into_errors(self):
        rep = self.repo.check("release")
        self.assertTrue(any("1/50 questions" in e for e in rep.errors))

    def test_missing_section_is_reported(self):
        art = make_article().replace("## Worked example", "## Example")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("missing section '## Worked example'" in e for e in rep.errors), rep.errors)

    def test_duplicate_id_is_reported(self):
        self.repo.write("questions/01-foundations/F-001-other.md", make_article(n=2))
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("duplicate ID F-001" in e for e in rep.errors), rep.errors)

    def test_duplicate_prompt_is_reported(self):
        self.repo.write("questions/01-foundations/F-002-copy.md", make_article(n=1, ident="F-002"))
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("duplicate spoken question" in e for e in rep.errors), rep.errors)

    def test_broken_link_is_reported(self):
        art = make_article() + "\nSee [missing](../02-practitioner/P-999-nothing.md).\n"
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("broken link" in e and "P-999" in e for e in rep.errors), rep.errors)

    def test_broken_anchor_is_reported(self):
        art = make_article() + "\nSee [here](#no-such-heading).\n"
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("broken anchor" in e for e in rep.errors), rep.errors)

    def test_stale_index_is_reported(self):
        self.repo.write("questions/01-foundations/F-002-new.md", make_article(n=3, ident="F-002"))
        rep = self.repo.check()  # no rebuild
        self.assertTrue(any("stale generated index" in e for e in rep.errors), rep.errors)

    def test_orphan_page_is_reported(self):
        self.repo.write("docs/lonely.md", "# Lonely\n")
        rep = self.repo.check()
        self.assertTrue(any("orphan page" in e for e in rep.errors), rep.errors)

    def test_architecture_requires_mermaid(self):
        art = make_article().replace("**Style:** Concept", "**Style:** Architecture")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("Mermaid" in e for e in rep.errors), rep.errors)

    def test_uncoloured_flowchart_is_reported(self):
        art = make_article().replace("## Worked example", "## Worked example\n\n```mermaid\nflowchart TD\n  A --> B\n```\n")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("classDef" in e for e in rep.errors), rep.errors)

    def test_bad_metadata_is_reported(self):
        art = make_article().replace("**Technology:** Linux", "**Technology:** Linx").replace(
            "**Verified:** 2026-12-20", "**Verified:** 2027-01-01")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("unknown Technology" in e for e in rep.errors), rep.errors)
        self.assertTrue(any("future" in e for e in rep.errors), rep.errors)

    def test_missing_reference_and_placeholder(self):
        art = make_article().replace(
            "- Official: [Linux man page](https://man7.org/linux/man-pages/man1/ls.1.html)",
            "- Official: [Fake](https://example.com/doc)")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("placeholder URL" in e for e in rep.errors), rep.errors)
        self.assertTrue(any("allow-listed" in e for e in rep.errors), rep.errors)

    def test_secret_like_text_is_reported(self):
        art = make_article() + "\naws_access_key_id = AKIA" + "ABCDEFGHIJKLMNOP\n"
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertTrue(any("secret" in e for e in rep.errors), rep.errors)

    def test_mock_round_with_unpublished_id_is_reported(self):
        self.repo.write("mock-interviews/foundations-round-1.md",
                        "# Mock\n\n[Home](../README.md)\n\n1. F-001 then F-099\n")
        rep = self.repo.check()
        self.assertTrue(any("unpublished question F-099" in e for e in rep.errors), rep.errors)

    def test_missing_mock_round_is_a_release_gap(self):
        rep = self.repo.check("release")
        self.assertTrue(any("Practitioner: no mock interview round" in e for e in rep.errors), rep.errors)
        self.assertFalse(any("Foundations: no mock interview round" in e for e in rep.errors), rep.errors)

    def test_band_readme_links_every_mock_round(self):
        self.repo.write("mock-interviews/foundations-round-2.md",
                        "# Mock 2\n\n[Home](../README.md)\n\n1. F-001\n")
        self.repo.build()
        readme = (self.repo.dir / "questions" / "01-foundations" / "README.md").read_text(encoding="utf-8")
        self.assertIn("foundations-round-1.md", readme)
        self.assertIn("foundations-round-2.md", readme)

    def test_docker_is_an_indexed_technology_with_a_minimum(self):
        art = make_article().replace("**Technology:** Linux", "**Technology:** Docker")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        self.assertEqual(self.repo.check().errors, [])
        index = (self.repo.dir / "indexes" / "by-technology.md").read_text(encoding="utf-8")
        self.assertIn("## Docker", index)
        gaps = self.repo.check("release").errors
        self.assertTrue(any("Foundations: Docker 1/5" in e for e in gaps), gaps)

    def test_monitoring_is_an_indexed_technology_with_a_minimum(self):
        art = make_article().replace("**Technology:** Linux", "**Technology:** Monitoring and Observability").replace(
            "**Domains:** Reliability", "**Domains:** Reliability · **Also:** Linux").replace(
            "https://man7.org/linux/man-pages/man1/ls.1.html", "https://www.elastic.co/docs/get-started/the-stack")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        self.assertEqual(self.repo.check().errors, [])
        index = (self.repo.dir / "indexes" / "by-technology.md").read_text(encoding="utf-8")
        self.assertIn("[Monitoring and Observability](#monitoring-and-observability)", index)
        gaps = self.repo.check("release").errors
        self.assertTrue(any("Foundations: Monitoring and Observability 1/5" in e for e in gaps), gaps)

    def test_vendor_marketing_page_is_not_an_official_reference(self):
        art = make_article().replace("https://man7.org/linux/man-pages/man1/ls.1.html",
                                     "https://www.elastic.co/subscriptions")
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        self.assertTrue(any("allow-listed" in e for e in self.repo.check().errors))

    def test_documented_example_key_is_allowed(self):
        art = make_article() + "\naws_access_key_id = AKIA" + "IOSFODNN7EXAMPLE\n"
        self.repo.write("questions/01-foundations/F-001-sample.md", art)
        self.repo.build()
        rep = self.repo.check()
        self.assertFalse(any("secret" in e for e in rep.errors), rep.errors)


if __name__ == "__main__":
    unittest.main()
