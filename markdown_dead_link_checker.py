"""markdown-dead-link-checker: find broken relative links, anchors, references and images in Markdown, offline."""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import unicodedata
from urllib.parse import unquote

__version__ = "0.1.0"

MD_EXT = (".md", ".markdown", ".mdown", ".mkd")
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif", ".bmp", ".ico")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "dist", "build", "site-packages"}

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
REF_DEF = re.compile(r"^ {0,3}\[((?:[^\]\\]|\\.)+)\]:[ \t]*(<[^>]*>|\S+)")
INLINE = re.compile(
    r"(!?)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*(<[^>]*>|(?:[^()\s]|\([^()\s]*\))*)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)"
)
REFERENCE = re.compile(r"(!?)\[((?:[^\[\]]|\[[^\]]*\])+)\]\[([^\]]*)\]")
AUTOLINK = re.compile(r"<((?:https?|mailto):[^>\s]+)>")
HTML_ATTR = re.compile(r"<(a|img|source)\b[^>]*?\s(href|src|srcset)\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
HTML_ID = re.compile(r"<[a-z][^>]*?\s(?:id|name)\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def slugify(heading: str) -> str:
    """GitHub-style heading slug (github-slugger): rendered text, lowercased, punctuation dropped, spaces to -."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", "", heading)           # images render no text
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)             # [text](url) -> text
    text = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", text)            # [text][ref] -> text
    text = re.sub(r"<[^>]+>", "", text)                               # inline HTML tags
    text = re.sub(r"(`+)(.+?)\1", r"\2", text)                        # code spans keep their text
    text = re.sub(r"(?<![\w\\])(__|_)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", text)  # _emphasis_ markers
    text = text.strip().lower()
    out = []
    for ch in text:
        if ch in " -_" or ch.isalnum() or unicodedata.category(ch).startswith(("L", "N", "M")):
            out.append(ch)
    return "".join(out).replace(" ", "-")


def _blank(match: re.Match) -> str:
    return " " * len(match.group(0))


def _norm_ref(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip()).lower()


class Doc:
    """One Markdown file: its anchors, reference definitions and every link with a line number."""

    def __init__(self, path: str, text: str):
        self.path = path
        self.anchors: set[str] = set()
        self.refs: dict[str, tuple[str, int]] = {}
        self.links: list[dict] = []   # {line, kind, dest, image}
        self.ref_uses: list[dict] = []
        self._parse(text)

    def _add_heading(self, raw: str, counts: dict[str, int]) -> None:
        base = slugify(raw)
        slug, n = base, counts.get(base, 0)
        while slug in self.anchors:                 # github-slugger: foo, foo-1, foo-2 ...
            n += 1
            slug = f"{base}-{n}"
        counts[base] = n
        self.anchors.add(slug)

    def _parse(self, text: str) -> None:
        fence: str | None = None
        in_comment = False
        in_list = False
        prev_blank = True
        prev_text: tuple[int, str] | None = None   # candidate paragraph line for a setext heading
        counts: dict[str, int] = {}
        lines = text.splitlines()
        front = 0
        if lines and lines[0].strip() == "---":                # YAML front matter is not Markdown
            front = next((i + 1 for i, ln in enumerate(lines[1:], 1) if ln.strip() in ("---", "...")), 0)
        for no, raw in enumerate(lines, 1):
            if no <= front:
                continue
            line = raw
            if fence:
                stripped = line.strip()
                if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                    fence = None
                continue
            m = FENCE.match(line)
            if m:
                fence, prev_text, prev_blank = m.group(1), None, False
                continue
            if in_comment:
                if "-->" in line:
                    in_comment = False
                    line = line.split("-->", 1)[1]
                else:
                    continue
            line = re.sub(r"<!--.*?-->", _blank, line)
            if "<!--" in line:
                line, in_comment = line.split("<!--", 1)[0], True
            blank = not line.strip()
            if not blank and re.match(r"^(?: {4}|\t)", line) and prev_blank and not in_list:
                continue                                         # indented code block
            if blank:
                prev_blank, prev_text = True, None
                continue
            if LIST_ITEM.match(line):
                in_list = True
            elif not line.startswith((" ", "\t")):
                in_list = False

            setext = SETEXT.match(line)
            if setext and prev_text and not (setext.group(1).startswith("-") and prev_blank):
                self._add_heading(prev_text[1], counts)
                prev_text, prev_blank = None, False
                continue
            heading = ATX.match(line)
            if heading:
                self._add_heading(heading.group(2) or "", counts)
            for idv in HTML_ID.findall(line):
                self.anchors.add(idv[1:-1])

            ref = REF_DEF.match(line)
            if ref and not ref.group(1).startswith("^"):          # [^1]: is a footnote, not a link
                dest = ref.group(2).strip("<>")
                self.refs.setdefault(_norm_ref(ref.group(1)), (dest, no))
                self.links.append({"line": no, "kind": "reference definition", "dest": dest, "image": False})
                prev_text, prev_blank = None, False
                continue

            scan = re.sub(r"\\[\[\]()<]", "  ", INLINE_CODE.sub(_blank, line))  # escaped \[ \] are text
            for m in INLINE.finditer(scan):
                dest = m.group(3).strip("<>")
                self.links.append({"line": no, "kind": "image" if m.group(1) else "link", "dest": dest,
                                   "image": bool(m.group(1))})
            scan = INLINE.sub(_blank, scan)
            for m in REFERENCE.finditer(scan):
                label = m.group(3) or m.group(2)               # [text][] uses the text as the label
                self.ref_uses.append({"line": no, "label": label, "image": bool(m.group(1))})
            for m in AUTOLINK.finditer(scan):
                self.links.append({"line": no, "kind": "autolink", "dest": m.group(1), "image": False})
            for tag, attr, val in HTML_ATTR.findall(scan):
                val = val[1:-1]
                if attr.lower() == "srcset":
                    val = val.split(",")[0].split()[0] if val.strip() else val
                is_img = tag.lower() in ("img", "source")
                self.links.append({"line": no, "kind": f"<{tag.lower()}>", "dest": val, "image": is_img})

            prev_text = (no, line) if not heading and not LIST_ITEM.match(line) and not line.startswith(">") else None
            prev_blank = False


def find_markdown(paths: list[str]) -> tuple[str, list[str]]:
    files: list[str] = []
    root = os.path.abspath(paths[0] if len(paths) == 1 and os.path.isdir(paths[0]) else os.getcwd())
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, names in os.walk(p):
                dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
                files += [os.path.join(d, n) for n in sorted(names) if n.lower().endswith(MD_EXT)]
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise FileNotFoundError(f"no such file or directory: {p}")
    return root, [os.path.abspath(f) for f in files]


def check(paths: list[str], unused_images: bool = False) -> dict:
    root, files = find_markdown(paths)
    docs: dict[str, Doc] = {}
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            docs[f] = Doc(f, fh.read())

    def anchors_of(path: str) -> set[str] | None:
        if path not in docs and path.lower().endswith(MD_EXT) and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                docs[path] = Doc(path, fh.read())
        return docs[path].anchors if path in docs else None

    rel = lambda p: os.path.relpath(p, root)  # noqa: E731
    broken: list[dict] = []
    external: list[dict] = []
    referenced: set[str] = set()
    total = 0

    def report(doc: Doc, line: int, kind: str, dest: str, reason: str, hint: str = "") -> None:
        broken.append({"file": rel(doc.path), "line": line, "kind": kind, "target": dest,
                       "reason": reason, "suggestion": hint})

    for doc in list(docs.values()):
        for use in doc.ref_uses:
            total += 1
            if _norm_ref(use["label"]) not in doc.refs:
                hint = difflib.get_close_matches(_norm_ref(use["label"]), list(doc.refs), 1)
                report(doc, use["line"], "reference", f"[{use['label']}]", "no matching [label]: definition",
                       f"[{hint[0]}]" if hint else "")
        for link in doc.links:
            dest = link["dest"].strip()
            if not dest:
                continue
            total += 1
            if SCHEME.match(dest) or dest.startswith("//"):
                if re.match(r"(?i)(https?|mailto):", dest):
                    external.append({"file": rel(doc.path), "line": link["line"], "url": dest})
                continue
            path_part, _, anchor = dest.partition("#")
            path_part = unquote(path_part.split("?", 1)[0])
            anchor = unquote(anchor)
            if path_part:
                base = root if path_part.startswith("/") else os.path.dirname(doc.path)
                target = os.path.normpath(os.path.join(base, path_part.lstrip("/")))
                if not os.path.exists(target):
                    kind = "image" if link["image"] else link["kind"]
                    sibling = os.path.dirname(target)
                    hint = []
                    if os.path.isdir(sibling):
                        hint = difflib.get_close_matches(os.path.basename(target), os.listdir(sibling), 1)
                    report(doc, link["line"], kind, dest, "missing image file" if link["image"] else "file not found",
                           hint[0] if hint else "")
                    continue
                referenced.add(target)
            else:
                target = doc.path
            if anchor and not os.path.isdir(target):
                found = anchors_of(target)
                if found is None:
                    continue                                   # e.g. #L10 on a source file: not checkable
                if anchor.lower() not in {a.lower() for a in found}:
                    hint = difflib.get_close_matches(anchor.lower(), sorted(found), 1)
                    where = "this file" if target == doc.path else rel(target)
                    report(doc, link["line"], "anchor", dest, f"no heading or id '{anchor}' in {where}",
                           "#" + hint[0] if hint else "")

    unused: list[str] = []
    if unused_images:
        for d, dirs, names in os.walk(root):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
            for n in sorted(names):
                full = os.path.join(d, n)
                if n.lower().endswith(IMG_EXT) and full not in referenced:
                    unused.append(rel(full))
    broken.sort(key=lambda b: (b["file"], b["line"]))
    return {"root": root, "files": len(docs), "links_checked": total, "broken": broken,
            "external": external, "unused_images": unused}


def render(rep: dict, list_external: bool, unused_flag: bool) -> str:
    out = [f"Scanned {rep['files']} Markdown files, {rep['links_checked']} links "
           f"({len(rep['external'])} external, not fetched)", ""]
    for b in rep["broken"]:
        tip = f"  (did you mean {b['suggestion']}?)" if b["suggestion"] else ""
        out.append(f"{b['file']}:{b['line']}: {b['kind']} {b['target']} -> {b['reason']}{tip}")
    files = len({b["file"] for b in rep["broken"]})
    out.append(("\n" if rep["broken"] else "") +
               (f"{len(rep['broken'])} broken links in {files} files" if rep["broken"] else "No broken links found"))
    if unused_flag:
        out += ["", f"Unused images: {len(rep['unused_images'])}"] + [f"  {p}" for p in rep["unused_images"]]
    if list_external:
        out += ["", f"External links (listed, not fetched): {len(rep['external'])}"]
        out += [f"  {e['file']}:{e['line']}: {e['url']}" for e in rep["external"]]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="markdown-dead-link-checker", description=__doc__)
    p.add_argument("paths", nargs="*", default=["."], help="folders or .md files to check (default: .)")
    p.add_argument("--unused-images", action="store_true", help="also list image files no Markdown file uses")
    p.add_argument("--list-external", action="store_true", help="list http(s) and mailto links (never fetched)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)
    try:
        rep = check(a.paths, a.unused_images)
    except OSError as exc:
        print(f"markdown-dead-link-checker: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print(render(rep, a.list_external, a.unused_images))
    return 1 if rep["broken"] or rep["unused_images"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
