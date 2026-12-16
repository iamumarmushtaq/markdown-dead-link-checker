# markdown-dead-link-checker

[![CI](https://github.com/iamumarmushtaq/markdown-dead-link-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/iamumarmushtaq/markdown-dead-link-checker/actions/workflows/ci.yml) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/iamumarmushtaq/markdown-dead-link-checker/badge)](https://scorecard.dev/viewer/?uri=github.com/iamumarmushtaq/markdown-dead-link-checker) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white) ![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Find broken relative links, anchors, references and images in Markdown, offline.**

Walks a folder of Markdown files and checks every link that points inside the repo: relative file and folder links, `#anchors` in the same file or another one, reference-style links, inline and HTML images. Anchors follow GitHub's heading slug rules, so `## The --json flag` is `#the---json-flag` and a second `## Example` is `#example-1`. Each problem is printed as `file:line`, with a "did you mean" hint when a close match exists.

## Run

No install and no third-party packages. Python 3.10 or newer:

```bash
python3 markdown_dead_link_checker.py examples/docs-site --unused-images
```

More ways to use it:

```bash
python3 markdown_dead_link_checker.py                           # check every .md under the current folder
python3 markdown_dead_link_checker.py docs README.md            # only some folders or files
python3 markdown_dead_link_checker.py . --unused-images         # also list images nothing links to
python3 markdown_dead_link_checker.py . --list-external --json  # list web links too, never fetched
```

Or install it as a command with `pip install git+https://github.com/iamumarmushtaq/markdown-dead-link-checker` and run `markdown-dead-link-checker`.

## Sample output

```console
$ python3 markdown_dead_link_checker.py examples/docs-site --unused-images
Scanned 3 Markdown files, 23 links (3 external, not fetched)

README.md:9: link docs/install.md -> file not found
README.md:10: anchor #configuration -> no heading or id 'configuration' in this file  (did you mean #configuring?)
README.md:12: image docs/img/screenshot.png -> missing image file
README.md:17: reference [lic] -> no matching [label]: definition  (did you mean [licence]?)
README.md:30: reference definition LICENSE -> file not found
docs/guide.md:7: anchor ../README.md#usage -> no heading or id 'usage' in README.md
docs/guide.md:23: anchor #example-2 -> no heading or id 'example-2' in this file  (did you mean #example-1?)
docs/guide.md:23: link setup.md -> file not found

8 broken links in 2 files

Unused images: 1
  docs/img/old-banner.png
```

## What it checks

- Relative links to files and folders that do not exist, including `/root-relative` paths and `%20`-encoded names
- `#anchors` checked against GitHub-style heading slugs (ATX and setext headings, duplicate `-1`/`-2` suffixes, links and code inside headings) and HTML `id`/`name` attributes
- `[text][label]` and `[text][]` with no matching `[label]: url` definition
- Images (`![]()`, `<img src>`, reference definitions) whose file is missing
- `--unused-images`: image files in the folder that no Markdown file links to
- Skips fenced and indented code blocks, inline code, HTML comments, YAML front matter and footnotes
- `http(s)` and `mailto` links are never fetched; `--list-external` prints them with their location

## Exit codes

| Code | Meaning |
| :--- | :--- |
| `0` | No broken links (and no unused images when `--unused-images` is set) |
| `1` | At least one broken link or unused image |
| `2` | A path given on the command line does not exist |

## Scope

Fully offline: it reads files on disk and never opens a network connection, so external URLs are listed but not checked.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

CI runs the tests on Python 3.10 to 3.13, and an OpenSSF Scorecard workflow checks the repo's supply-chain hygiene every week.

## License

[MIT](LICENSE) © 2026 Umar Mushtaq
