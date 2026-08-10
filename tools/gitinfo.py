#!/usr/bin/env python3
"""Generate data/gitinfo.json — the Hugo replacement for the Jekyll
last_modified_at plugin.

For every content file it merges the git history of:
  - the content file itself (content/...),
  - its Jekyll-era path (source_path front matter), so history survives
    the migration,
  - every file in its `dependencies:` front matter (old repo paths), plus each
    dependency's post-migration counterpart.

Emits, keyed by the path Hugo sees as .File.Path (relative to content/):
  { "count": <sum of per-path commit counts — same semantics as the old
              commit_count_with_deps>,
    "lastmod": "YYYY-MM-DD",
    "commits": [ {"sha", "date", "subject", "ts"}, ... newest first ] }

Fails the build if a declared dependency doesn't exist anywhere, matching the
old plugin's fail-fast hook.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTENT = REPO / "content"
OUT = REPO / "data" / "gitinfo.json"

# Jekyll-era repo path -> post-migration counterpart.
DEP_MAP = [
    (re.compile(r"^_includes/study-fragments/(.+)\.html$"), r"content/fragments/\1.md"),
    (re.compile(r"^_posts/(.+)$"), r"content/posts/\1"),
    (re.compile(r"^assets/(.+)$"), r"static/assets/\1"),
]

# Commits that created or moved the hugo tree wholesale. They are
# infrastructure, not content edits, and must not appear in every page's
# update history (or bump every Last Updated to the migration date).
SKIP_COMMITS = {
    "b3bf861d2a0ba87ba4c8d3a99bd42a3d410eebb1",  # Site: port to Hugo
    "18a720d9488bdd5632a27e505f936699c03136e4",  # Site: promote Hugo tree to root
}

_history_cache = {}


def git_history(path):
    """Commit list (newest first) for a repo-relative path, memoized."""
    if path in _history_cache:
        return _history_cache[path]
    result = subprocess.run(
        ["git", "log", "--format=%H%x1f%ad%x1f%s%x1f%at", "--date=short", "--", path],
        cwd=REPO, capture_output=True, text=True,
    )
    if result.returncode != 0:
        sys.exit(f"git log failed for {path}: {result.stderr}")
    entries = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        sha, date, subject, ts = line.split("\x1f", 3)
        if sha in SKIP_COMMITS:
            continue
        entries.append({"sha": sha, "date": date, "subject": subject, "ts": int(ts)})
    _history_cache[path] = entries
    return entries


def front_matter(path):
    text = path.read_text()
    if not text.startswith("---\n"):
        return {}
    end = text.index("\n---\n", 4)
    fm = text[4:end]
    data = {"dependencies": []}
    in_deps = False
    for line in fm.splitlines():
        if line.startswith("dependencies:"):
            in_deps = True
            continue
        if in_deps:
            m = re.match(r"^\s+-\s+(\S+)\s*$", line)
            if m:
                data["dependencies"].append(m.group(1))
                continue
            in_deps = False
        m = re.match(r"^source_path:\s*(\S+)\s*$", line)
        if m:
            data["source_path"] = m.group(1)
    return data


def new_counterpart(old_path):
    for pattern, repl in DEP_MAP:
        if pattern.match(old_path):
            return pattern.sub(repl, old_path)
    return None


def paths_for(content_file, fm):
    rel = content_file.relative_to(REPO).as_posix()
    paths = [rel]
    if "source_path" in fm:
        paths.append(fm["source_path"])
    for dep in fm["dependencies"]:
        new = new_counterpart(dep)
        if not (REPO / dep).exists() and not (new and (REPO / new).exists()):
            sys.exit(f"{rel}: dependency not found: {dep}")
        paths.append(dep)
        if new:
            paths.append(new)
    return paths


def main():
    data = {}
    for content_file in sorted(CONTENT.rglob("*.md")):
        fm = front_matter(content_file)
        merged = {}
        count = 0
        for path in paths_for(content_file, fm):
            entries = git_history(path)
            count += len(entries)
            for entry in entries:
                merged.setdefault(entry["sha"], entry)
        commits = sorted(merged.values(), key=lambda c: -c["ts"])
        key = content_file.relative_to(CONTENT).as_posix()
        data[key] = {
            "count": count,
            "lastmod": commits[0]["date"] if commits else None,
            "commits": commits,
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1))
    print(f"wrote {OUT.relative_to(REPO)} ({len(data)} pages)")


if __name__ == "__main__":
    main()
