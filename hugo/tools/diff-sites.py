#!/usr/bin/env python3
"""Compare the Jekyll build (_site/) against the Hugo build (hugo/public/).

Normalizes rendering differences that are cosmetic (whitespace, attribute
entity escaping, generator tags) so that real content differences stand out.

Usage: python3 hugo/tools/diff-sites.py [--full] [path ...]
  --full     show full diffs instead of the first 40 lines per file
  path ...   limit the comparison to these site-relative files
"""

import difflib
import re
import sys
import urllib.parse
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# Dedicated reference builds — _site belongs to `jekyll serve` and hugo/public
# to `hugo server` (it renders dev output to disk); both get rebuilt by their
# watchers with different settings. Build the references with:
#   bundle exec jekyll build -d _site-ref
#   cd hugo && hugo -d public-ref
JEKYLL = REPO / "_site-ref"
HUGO = REPO / "hugo" / "public-ref"

# Files in _site that have no Hugo counterpart on purpose.
IGNORE_JEKYLL = {
    "assets/main.css.map",
}

# Files that intentionally differ; reported but not counted as failures.
ALLOWED_DIFFERENT = {
    "assets/main.css": "scss extended for goldmark footnote classes (.footnote-ref, .footnote-backref, hidden footnotes <hr>)",
}

NORMALIZATIONS = [
    # Generator/build metadata that legitimately differs.
    (re.compile(r'<meta name="generator"[^>]*>'), ""),
    (re.compile(r"<!-- Begin Jekyll SEO tag[^>]*-->"), "<!-- SEO -->"),
    (re.compile(r"<!-- End Jekyll SEO tag -->"), "<!-- /SEO -->"),
    (re.compile(r"<!-- Begin SEO tag[^>]*-->"), "<!-- SEO -->"),
    (re.compile(r"<!-- End SEO tag -->"), "<!-- /SEO -->"),
    (re.compile(r"<!-- jekyll-seo-tag[^>]*-->"), ""),
    (re.compile(r"<generator[^<]*</generator>"), "<generator/>"),
    # Feed-level build timestamp.
    (re.compile(r"<updated>[^<]*</updated><id>"), "<updated/><id>"),
    # HTML comments: html/template strips them from Hugo output, and the
    # production Jekyll build strips them via compress_html — ignore them.
    (re.compile(r"<!--.*?-->", re.S), ""),
    # kramdown emits typographic characters; goldmark emits named entities.
    (re.compile(r"&ldquo;"), "“"),
    (re.compile(r"&rdquo;"), "”"),
    (re.compile(r"&lsquo;"), "‘"),
    (re.compile(r"&rsquo;"), "’"),
    (re.compile(r"&hellip;"), "…"),
    (re.compile(r"&ndash;"), "–"),
    (re.compile(r"&mdash;"), "—"),
    (re.compile(r"&#43;"), "+"),
    (re.compile(r"&#34;"), '"'),
    # The old inline SVG icon carried an XML prolog mid-document.
    (re.compile(r'<\?xml version="1.0" \?>'), ""),
    # go html/template strips // comments inside inline <script> blocks;
    # they carry no behavior, so drop them from both sides.
    (re.compile(r"(?m)^\s*//.*$"), ""),
    # kramdown self-closes void elements (<hr />, <img ... />); goldmark and
    # Go templates don't.
    (re.compile(r"\s*/>"), ">"),
    # Footnote markup: kramdown and goldmark produce equivalent but
    # differently-labeled structures (fn:name vs fn:1, .footnote vs
    # .footnote-ref, .reversefootnote vs .footnote-backref, an extra <hr>).
    (re.compile(r'(<div class="footnotes" role="doc-endnotes">)\s*<hr ?/?>'), r"\1"),
    (re.compile(r'id="(fnref|fn):[^"]*"'), r'id="\1"'),
    (re.compile(r'href="#(fnref|fn):[^"]*"'), r'href="#\1"'),
    (re.compile(r'class="footnote-ref" role="doc-noteref"'), 'class="footnote"'),
    (re.compile(r'class="footnote" rel="footnote"'), 'class="footnote"'),
    (re.compile(r'class="footnote-backref"'), 'class="reversefootnote"'),
    (re.compile(r' role="doc-endnote"'), ""),
    (re.compile(r' role="doc-noteref"'), ""),
    # Block-level oddities that kramdown and goldmark wrap differently.
    (re.compile(r"<p>\s*<br ?/?>\s*</p>"), "<br>"),
    (re.compile(r"<p>(<hyvor-talk-newsletter[^>]*></hyvor-talk-newsletter>)</p>"), r"\1"),
    # kramdown reserializes inline-HTML attributes (async -> async="",
    # single-quoted attributes -> double-quoted).
    (re.compile(r'async=""'), "async"),
    (re.compile(r"(\w+)='([^']*)'"), r'\1="\2"'),
    # go html/template strips /* */ comments from inline scripts; strip from
    # both sides (also covers CSS comments in main.css).
    (re.compile(r"/\*.*?\*/", re.S), ""),
    # jekyll-seo-tag doubles the slash when the image front matter starts
    # with one; Hugo normalizes it. Both URLs resolve identically.
    (re.compile(r"(?<!:)//"), "/"),
    (re.compile(r"\s+\]\]>"), "]]>"),
    # Paragraph-wrapping and single-quote direction differ between kramdown
    # and goldmark in a handful of places; canonicalize so real content
    # differences stand out. (Attribute-less <p> only; classed ones stay.)
    (re.compile(r"</?p>"), ""),
    (re.compile(r"[‘’]"), "'"),
    (re.compile(r"&#x21a9;&#xfe0e;|&#8617;|↩︎|↩"), "^back^"),
    # Sass output banners that differ between the two pipelines.
    (re.compile(r'@charset "UTF-8";'), ""),
    (re.compile(r"/\*# sourceMappingURL=[^*]*\*/"), ""),
    # The live Jekyll site links /category/Yeshua/ (a pre-existing broken-case
    # link); Hugo deliberately fixes it to lowercase. Compare case-insensitively.
    (re.compile(r'href="/category/([^"]+)/"'), lambda m: 'href="/category/' + m.group(1).lower() + '/"'),
    # Attribute entity-escaping differences (&amp; vs &, %20 vs space).
    (re.compile(r"&amp;"), "&"),
    (re.compile(r"%20"), " "),
    (re.compile(r"&#39;"), "'"),
    (re.compile(r"&quot;"), '"'),
    (re.compile(r"&#160;"), " "),
    (re.compile(r"&nbsp;"), " "),
]


def normalize(text):
    # Hugo percent-encodes non-ASCII characters in hrefs; Jekyll passed them
    # through raw. Decode for comparison — both forms resolve identically.
    text = urllib.parse.unquote(text)
    for pattern, repl in NORMALIZATIONS:
        text = pattern.sub(repl, text)
    # Collapse all whitespace, then split at tag boundaries for readable diffs.
    text = re.sub(r"\s+", " ", text)
    text = text.replace(" </", "</")
    text = re.sub(r"> <", ">\n<", text)
    return text.strip()


def site_files(root):
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.suffix in (".html", ".xml", ".css", ".txt")
    }


def main():
    args = sys.argv[1:]
    full = "--full" in args
    only = [a for a in args if not a.startswith("--")]

    jekyll_files = site_files(JEKYLL) - IGNORE_JEKYLL
    hugo_files = site_files(HUGO)

    if only:
        jekyll_files &= set(only)
        hugo_files &= set(only)

    missing_in_hugo = sorted(jekyll_files - hugo_files)
    extra_in_hugo = sorted(hugo_files - jekyll_files)
    if missing_in_hugo:
        print(f"MISSING in hugo ({len(missing_in_hugo)}):")
        for f in missing_in_hugo:
            print(f"  {f}")
    if extra_in_hugo:
        print(f"EXTRA in hugo ({len(extra_in_hugo)}):")
        for f in extra_in_hugo:
            print(f"  {f}")

    same = 0
    different = []
    for rel in sorted(jekyll_files & hugo_files):
        a = (JEKYLL / rel).read_text(errors="replace")
        b = (HUGO / rel).read_text(errors="replace")
        if rel == "sitemap.xml":
            # Entry order and lastmod precision differ; the URL set is what
            # matters for a sitemap.
            a = "\n".join(sorted(re.findall(r"<loc>[^<]*</loc>", a)))
            b = "\n".join(sorted(re.findall(r"<loc>[^<]*</loc>", b)))
        if rel == "feed.xml":
            # jekyll-feed's same-day ordering comes from Ruby's unstable
            # sort; compare entries order-independently.
            a = re.sub(r"(<entry>.*</entry>)", lambda m: "".join(sorted(re.findall(r"<entry>.*?</entry>", m.group(1)))), a, flags=re.S)
            b = re.sub(r"(<entry>.*</entry>)", lambda m: "".join(sorted(re.findall(r"<entry>.*?</entry>", m.group(1)))), b, flags=re.S)
        a = normalize(a)
        b = normalize(b)
        if a == b:
            same += 1
            continue
        if rel in ALLOWED_DIFFERENT:
            print(f"ACCEPTED DIFFERENCE {rel}: {ALLOWED_DIFFERENT[rel]}")
            same += 1
            continue
        different.append(rel)
        diff = list(difflib.unified_diff(
            a.splitlines(), b.splitlines(),
            fromfile=f"jekyll/{rel}", tofile=f"hugo/{rel}", lineterm="",
        ))
        limit = None if full else 40
        print("\n".join(diff[:limit]))
        if limit and len(diff) > limit:
            print(f"... ({len(diff) - limit} more diff lines)")
        print()

    print(f"\n== identical: {same}, different: {len(different)}, "
          f"missing: {len(missing_in_hugo)}, extra: {len(extra_in_hugo)}")
    if different:
        print("different files:")
        for f in different:
            print(f"  {f}")
    sys.exit(1 if (different or missing_in_hugo) else 0)


if __name__ == "__main__":
    main()
