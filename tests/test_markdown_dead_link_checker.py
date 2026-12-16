import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import markdown_dead_link_checker as mdlc

EX = os.path.join(os.path.dirname(__file__), "..", "examples", "docs-site")


def tree(files):
    d = tempfile.TemporaryDirectory()
    for name, text in files.items():
        path = os.path.join(d.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return d


def broken(files, **kw):
    with tree(files) as d:
        rep = mdlc.check([d], **kw)
    return [(b["file"], b["line"], b["kind"]) for b in rep["broken"]], rep


class SlugTests(unittest.TestCase):
    def test_github_slug_rules(self):
        self.assertEqual(mdlc.slugify("Quick Start!"), "quick-start")
        self.assertEqual(mdlc.slugify("The `--json` flag"), "the---json-flag")
        self.assertEqual(mdlc.slugify("Using [Docker](https://docker.com) & Compose"), "using-docker--compose")
        self.assertEqual(mdlc.slugify("What's new in v2.0?"), "whats-new-in-v20")
        self.assertEqual(mdlc.slugify("snake_case _stays_"), "snake_case-stays")

    def test_duplicate_headings_get_suffixes(self):
        doc = mdlc.Doc("x.md", "# Notes\n\n## Notes\n\nSetext\n------\n\n## Notes\n")
        self.assertEqual(doc.anchors, {"notes", "notes-1", "notes-2", "setext"})


class CheckTests(unittest.TestCase):
    def test_files_anchors_and_images(self):
        found, _ = broken({
            "README.md": "# Top\n[ok](docs/a.md) [gone](docs/b.md) [in](#top) [bad](#nope)\n"
                         "![pic](img/x.png) [x](docs/a.md#part) [y](docs/a.md#missing) [dir](docs/)\n",
            "docs/a.md": "## Part\n",
        })
        self.assertEqual(found, [("README.md", 2, "link"), ("README.md", 2, "anchor"),
                                 ("README.md", 3, "image"), ("README.md", 3, "anchor")])

    def test_code_external_and_references(self):
        found, rep = broken({"a.md": "```\n[no](nope.md)\n```\n`[no](nope.md)`\n\n    [no](indented.md)\n\n"
                                     "[web](https://example.org) <mailto:a@example.org>\n"
                                     "[ok][good] [bad][missing] [Good][]\n\n[good]: a.md\n[^1]: footnote text\n"})
        self.assertEqual(found, [("a.md", 9, "reference")])
        self.assertEqual(len(rep["external"]), 2)

    def test_unused_images(self):
        found, rep = broken({"r.md": "![a](used.png)\n", "used.png": "x", "old.png": "x"}, unused_images=True)
        self.assertEqual((found, rep["unused_images"]), ([], ["old.png"]))

    def test_example_fixture(self):
        rep = mdlc.check([EX], unused_images=True)
        self.assertEqual(len(rep["broken"]), 8)
        self.assertEqual(rep["unused_images"], [os.path.join("docs", "img", "old-banner.png")])
        targets = {b["target"] for b in rep["broken"]}
        self.assertIn("#configuration", targets)
        self.assertNotIn("not-checked.md", targets)

    def test_exit_codes(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(mdlc.main([EX]), 1)
            with tree({"ok.md": "# Hi\n[self](#hi)\n"}) as d:
                self.assertEqual(mdlc.main([d]), 0)
            self.assertEqual(mdlc.main([os.path.join(EX, "no-such-dir")]), 2)


if __name__ == "__main__":
    unittest.main()
