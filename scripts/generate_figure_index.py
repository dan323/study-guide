#!/usr/bin/env python3
"""Scans every chapter for code examples and diagrams and (re)generates
12-figure-index/README.md, a single page indexing all of them with
hyperlinks back to their exact location in the source chapter.

Each entry links to a specific figure, not just its section, when the
chapter explicitly marks the figure with an `<a id="...">` anchor
(as 01-distributed-systems/01 and /02 do). Chapters that don't yet have
per-figure anchors fall back to a link at the nearest heading instead -
still useful, just section-level rather than figure-level granularity.

Usage:
    python3 scripts/generate_figure_index.py

Re-run this after adding or moving examples/diagrams in any chapter to
keep the index in sync - it is not regenerated automatically as part of
the site build.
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
}

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
ANCHOR_TAG_RE = re.compile(r'^<a id="([^"]+)"></a>\s*$')
DIAGRAM_CAPTION_RE = re.compile(r"^\*\*Diagram:\s*(.+?)\*\*\s*$")
LABEL_CAPTION_RE = re.compile(r"^\*([^*]+):\*\s*$")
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
    """Joins a `**Diagram: ...**` caption that got line-wrapped across two
    or more lines back into one logical line, so it still matches
    DIAGRAM_CAPTION_RE. Defensive: authors should write these on one line."""
    merged = list(lines)
    i = 0
    while i < len(merged):
        stripped = merged[i].rstrip("\n").strip()
        if stripped.startswith("**Diagram:") and not DIAGRAM_CAPTION_RE.match(stripped):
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
    pending_diagram_caption = None
    pending_label = None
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
            pending_diagram_caption = None
            pending_label = None
            continue

        m = ANCHOR_TAG_RE.match(line.strip())
        if m:
            pending_anchor = m.group(1)
            continue

        m = DIAGRAM_CAPTION_RE.match(line.strip())
        if m:
            pending_diagram_caption = m.group(1).strip()
            continue

        m = LABEL_CAPTION_RE.match(line.strip())
        if m:
            pending_label = m.group(1).strip()
            continue

        m = FENCE_OPEN_RE.match(line)
        if m:
            lang = m.group(1)
            anchor = pending_anchor or current_slug
            diagram_caption = pending_diagram_caption
            label = pending_label
            in_fence = True
            pending_anchor = None
            pending_diagram_caption = None
            pending_label = None

            if lang == "mermaid":
                desc = diagram_caption or current_heading
                entries.append(
                    {
                        "kind": "diagram",
                        "lang": "mermaid",
                        "anchor": anchor,
                        "description": desc,
                        "heading": current_heading,
                    }
                )
            elif lang:
                desc = current_heading
                if label and label.lower() != lang.lower():
                    desc = f"{current_heading} — {label}"
                entries.append(
                    {
                        "kind": "code",
                        "lang": lang,
                        "anchor": anchor,
                        "description": desc,
                        "heading": current_heading,
                    }
                )
            elif label and label.lower().startswith("pseudocode"):
                desc = current_heading
                if label.lower() != "pseudocode":
                    desc = f"{current_heading} — {label}"
                entries.append(
                    {
                        "kind": "code",
                        "lang": "pseudocode",
                        "anchor": anchor,
                        "description": desc,
                        "heading": current_heading,
                    }
                )
            continue

        if line.strip() != "":
            pending_anchor = None
            pending_diagram_caption = None
            pending_label = None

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
            entry_line = f"[{fig['description']}]({href}) — *{title}*"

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
        "back to where it appears. Generated by "
        "`scripts/generate_figure_index.py` from the current content - "
        "re-run that script after adding or moving figures to refresh this "
        "page; it is not regenerated automatically as part of the site "
        "build.\n"
    )
    out.append(
        f"**{total_code} code examples** across **{len(code_by_lang)} "
        f"languages**, and **{total_diagrams} diagrams**.\n"
    )
    out.append(
        "Chapters that mark figures individually (currently "
        "[Processes, Threads, and Synchronization]"
        "(../01-distributed-systems/01-processes-threads-synchronization.md) "
        "and [Networking, Latency, and Bandwidth]"
        "(../01-distributed-systems/02-networking-latency-bandwidth.md)) "
        "link straight to that exact example or diagram. Other chapters "
        "link to the nearest section heading instead, since they don't yet "
        "have per-figure anchors.\n"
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
