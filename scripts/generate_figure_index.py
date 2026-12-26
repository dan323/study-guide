#!/usr/bin/env python3
"""Scans every chapter for code examples and diagrams and (re)generates
12-figure-index/README.md, a single page indexing all of them with
hyperlinks back to their exact location in the source chapter.

Every diagram and code example in the book is captioned in place with a
numbered label - `**Figure <chapter>.<subsection>.<n>: <description>**`
for diagrams, `**Example <chapter>.<subsection>.<n>: <description>**` for
code examples - immediately preceded by an `<a id="fig-...">` anchor. This
script reads those labels verbatim and uses the full label text
("Figure 1.1.3: ...") as the link text in the index, so the index entry
and the in-chapter caption always say exactly the same thing. See
scripts/renumber_diagrams.py to keep the Figure numbers themselves in
sync with document order after edits.

A figure without a recognized `Figure`/`Example` label (which shouldn't
happen for current content - every figure in the book has one) falls back
to a link at the nearest heading instead, labeled accordingly.

Usage:
    python3 scripts/generate_figure_index.py

Re-run this after adding, removing, or renumbering figures in any chapter
to keep the index in sync - it is not regenerated automatically as part
of the site build.
"""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = "12-figure-index"
OUTPUT_PATH = os.path.join(ROOT, OUTPUT_DIR, "README.md")

EXCLUDE_DIRS = {".git", ".idea", ".github", "site", ".site-src", OUTPUT_DIR}

SECTION_TITLES = {
    "01-distributed-systems": "01 - Distributed Systems",
    "02-messaging": "02 - Messaging",
    "03-databases": "03 - Databases",
    "04-networking": "04 - Networking",
    "05-system-design": "05 - System Design",
    "06-cloud": "06 - Cloud",
    "07-kubernetes": "07 - Kubernetes",
    "08-observability": "08 - Observability",
    "09-security": "09 - Security",
    "10-case-studies": "10 - Case Studies",
    "11-staff-interview": "11 - Staff Interview",
}

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
ANCHOR_TAG_RE = re.compile(r'^<a id="([^"]+)"></a>\s*$')
FIGURE_CAPTION_RE = re.compile(r"^\*\*(Figure \d+\.\d+\.\d+:\s*.+?)\*\*\s*$")
EXAMPLE_CAPTION_RE = re.compile(r"^\*\*(Example \d+\.\d+\.\d+:\s*.+?)\*\*\s*$")
FENCE_OPEN_RE = re.compile(r"^```([A-Za-z0-9_+-]*)\s*$")
FENCE_CLOSE_RE = re.compile(r"^```\s*$")


def slugify(text):
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-{2,}", "-", text)
    return text


def find_markdown_files():
    paths = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT)
        parts = [] if rel_dir == "." else rel_dir.split(os.sep)
        if parts and parts[0] in EXCLUDE_DIRS:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for fn in filenames:
            if fn.endswith(".md"):
                paths.append(os.path.join(dirpath, fn))
    return sorted(paths)


def page_title(lines):
    for line in lines:
        m = HEADING_RE.match(line)
        if m and len(m.group(1)) == 1:
            return m.group(2).strip()
    return "Untitled"


def merge_multiline_captions(lines):
    """Joins a `**Figure: ...**`/`**Example: ...**` caption that got
    line-wrapped across two or more lines back into one logical line, so
    it still matches the caption regexes. Defensive: authors should write
    these on one line."""
    merged = list(lines)
    i = 0
    while i < len(merged):
        stripped = merged[i].rstrip("\n").strip()
        starts_caption = stripped.startswith("**Figure ") or stripped.startswith("**Example ")
        already_closed = FIGURE_CAPTION_RE.match(stripped) or EXAMPLE_CAPTION_RE.match(stripped)
        if starts_caption and not already_closed:
            buf = stripped
            j = i
            while j + 1 < len(merged) and not buf.endswith("**"):
                j += 1
                buf += " " + merged[j].strip()
                merged[j] = "\n"
            merged[i] = buf + "\n"
            i = j + 1
        else:
            i += 1
    return merged


def extract_figures(path, lines):
    lines = merge_multiline_captions(lines)
    entries = []
    current_heading = page_title(lines)
    slug_counts = {}
    current_slug = ""
    pending_anchor = None
    pending_figure_label = None
    pending_example_label = None
    in_fence = False

    for raw in lines:
        line = raw.rstrip("\n")

        if in_fence:
            if FENCE_CLOSE_RE.match(line):
                in_fence = False
            continue

        m = HEADING_RE.match(line)
        if m:
            current_heading = m.group(2).strip()
            slug = slugify(current_heading)
            count = slug_counts.get(slug, 0)
            slug_counts[slug] = count + 1
            current_slug = slug if count == 0 else f"{slug}-{count}"
            pending_anchor = None
            pending_figure_label = None
            pending_example_label = None
            continue

        m = ANCHOR_TAG_RE.match(line.strip())
        if m:
            pending_anchor = m.group(1)
            continue

        m = FIGURE_CAPTION_RE.match(line.strip())
        if m:
            pending_figure_label = m.group(1).strip()
            continue

        m = EXAMPLE_CAPTION_RE.match(line.strip())
        if m:
            pending_example_label = m.group(1).strip()
            continue

        m = FENCE_OPEN_RE.match(line)
        if m:
            lang = m.group(1)
            anchor = pending_anchor or current_slug
            figure_label = pending_figure_label
            example_label = pending_example_label
            in_fence = True
            pending_anchor = None
            pending_figure_label = None
            pending_example_label = None

            if lang == "mermaid":
                text = figure_label or f"(unlabeled) {current_heading}"
                entries.append(
                    {
                        "kind": "diagram",
                        "lang": "mermaid",
                        "anchor": anchor,
                        "text": text,
                        "heading": current_heading,
                    }
                )
            elif lang:
                text = example_label or f"(unlabeled, {lang}) {current_heading}"
                entries.append(
                    {
                        "kind": "code",
                        "lang": lang,
                        "anchor": anchor,
                        "text": text,
                        "heading": current_heading,
                    }
                )
            elif example_label:
                entries.append(
                    {
                        "kind": "code",
                        "lang": "pseudocode",
                        "anchor": anchor,
                        "text": example_label,
                        "heading": current_heading,
                    }
                )
            continue

        if line.strip() != "":
            pending_anchor = None
            pending_figure_label = None
            pending_example_label = None

    return entries


def section_title(rel_path):
    top = rel_path.split(os.sep)[0]
    return SECTION_TITLES.get(top, "Root")


def lang_display(lang):
    overrides = {
        "go": "Go",
        "java": "Java",
        "python": "Python",
        "protobuf": "Protobuf",
        "http": "HTTP",
        "json": "JSON",
        "promql": "PromQL",
        "yaml": "YAML",
        "sql": "SQL",
        "lua": "Lua",
        "pseudocode": "Pseudocode",
        "typescript": "TypeScript",
        "javascript": "JavaScript",
    }
    return overrides.get(lang.lower(), lang.capitalize())


def main():
    files = find_markdown_files()
    code_by_lang = {}
    diagrams_by_section = {}
    total_code = 0
    total_diagrams = 0

    for path in files:
        rel_path = os.path.relpath(path, ROOT)
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        title = page_title(lines)
        figures = extract_figures(path, lines)

        index_dir = os.path.join(ROOT, OUTPUT_DIR)
        link_target = os.path.relpath(path, index_dir)

        for fig in figures:
            href = f"{link_target}#{fig['anchor']}"
            entry_line = f"[{fig['text']}]({href}) — *{title}*"

            # Case studies show working schemas and payloads inline without
            # captions; only captioned examples belong in the index.
            if (
                rel_path.startswith("10-case-studies")
                and fig["kind"] == "code"
                and fig["text"].startswith("(unlabeled")
            ):
                continue

            if fig["kind"] == "code":
                total_code += 1
                lang_key = lang_display(fig["lang"])
                code_by_lang.setdefault(lang_key, []).append(entry_line)
            else:
                total_diagrams += 1
                sec = section_title(rel_path)
                diagrams_by_section.setdefault(sec, []).append(entry_line)

    out = []
    out.append("# Figure Index\n")
    out.append(
        "Every code example and diagram in the handbook, indexed and linked "
        "back to where it appears (in the case studies, only captioned code "
        "examples are listed). Each entry's link text is exactly the "
        "numbered `Figure <chapter>.<subsection>.<n>` or "
        "`Example <chapter>.<subsection>.<n>` caption printed directly "
        "beneath that figure in its chapter - click through and you land on "
        "that exact figure, captioned identically. Generated by "
        "`scripts/generate_figure_index.py`; figure numbers are kept in "
        "document order by `scripts/renumber_diagrams.py`. Re-run both "
        "after adding, removing, or reordering figures - neither runs "
        "automatically as part of the site build.\n"
    )
    out.append(
        f"**{total_code} code examples** across **{len(code_by_lang)} "
        f"languages**, and **{total_diagrams} diagrams**.\n"
    )

    out.append("## Code Examples\n")
    for lang in sorted(code_by_lang.keys()):
        out.append(f"### {lang}\n")
        for line in code_by_lang[lang]:
            out.append(f"- {line}")
        out.append("")

    out.append("## Diagrams\n")
    section_order = list(SECTION_TITLES.values()) + ["Root"]
    for sec in section_order:
        if sec not in diagrams_by_section:
            continue
        out.append(f"### {sec}\n")
        for line in diagrams_by_section[sec]:
            out.append(f"- {line}")
        out.append("")

    os.makedirs(os.path.join(ROOT, OUTPUT_DIR), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(out).rstrip() + "\n")

    print(f"Wrote {OUTPUT_PATH}")
    print(f"  {total_code} code examples, {total_diagrams} diagrams")


if __name__ == "__main__":
    main()
