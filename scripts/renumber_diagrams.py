#!/usr/bin/env python3
"""Rewrites every `**Diagram: <description>**` caption in the book into
`**Figure <chapter>.<subsection>.<n>: <description>**`, where:

  chapter    = the section directory's leading number (01-distributed-systems -> 1),
               0 for root-level files (README.md etc.)
  subsection = the chapter file's own leading number (03-failure-models.md -> 3),
               0 for root-level files
  n          = 1-based sequential count of diagrams within that file, in the
               order they appear (independent from any Example numbering)

Idempotent: re-running it after adding new diagrams renumbers everything
fresh from current file order, so figure numbers always reflect current
document order rather than accumulating drift.

Usage: python3 scripts/renumber_diagrams.py
"""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUDE_DIRS = {".git", ".idea", ".github", "site", ".site-src", "12-figure-index"}

SECTION_CHAPTER = {
    "01-distributed-systems": 1,
    "02-messaging": 2,
    "03-databases": 3,
    "04-networking": 4,
    "05-system-design": 5,
    "06-cloud": 6,
    "07-kubernetes": 7,
    "08-observability": 8,
    "09-security": 9,
    "10-case-studies": 10,
    "11-staff-interview": 11,
}

DIAGRAM_OLD_RE = re.compile(r"^\*\*Diagram:\s*(.+?)\*\*\s*$")
DIAGRAM_NEW_RE = re.compile(r"^\*\*Figure \d+\.\d+\.\d+:\s*(.+?)\*\*\s*$")
FILENAME_NUM_RE = re.compile(r"^(\d+)-")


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


def chapter_subsection(rel_path):
    parts = rel_path.split(os.sep)
    if len(parts) == 1:
        return 0, 0
    top = parts[0]
    chapter = SECTION_CHAPTER.get(top, 0)
    fname = parts[-1]
    m = FILENAME_NUM_RE.match(fname)
    subsection = int(m.group(1)) if m else 0
    return chapter, subsection


def main():
    files = find_markdown_files()
    total = 0
    touched_files = 0

    for path in files:
        rel_path = os.path.relpath(path, ROOT)
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        chapter, subsection = chapter_subsection(rel_path)
        counter = 0
        changed = False
        new_lines = []

        for line in lines:
            stripped = line.rstrip("\n")
            m = DIAGRAM_OLD_RE.match(stripped) or DIAGRAM_NEW_RE.match(stripped)
            if m:
                counter += 1
                desc = m.group(1)
                new_lines.append(f"**Figure {chapter}.{subsection}.{counter}: {desc}**\n")
                changed = True
            else:
                new_lines.append(line)

        if changed:
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(new_lines)
            touched_files += 1
            total += counter
            print(f"{rel_path}: {counter} figure(s) numbered {chapter}.{subsection}.1-{counter}")

    print(f"\nDone: {total} diagrams renumbered across {touched_files} files.")


if __name__ == "__main__":
    main()
