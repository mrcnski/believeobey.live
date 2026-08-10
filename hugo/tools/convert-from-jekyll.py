#!/usr/bin/env python3
"""Convert the Jekyll content of believeobey.live into Hugo content.

Reads _posts/, _includes/study-fragments/, about.md, index.md, more.md,
archive.md, categories.md and writes hugo/content/. Idempotent: generated
files are fully rewritten on each run.

Transformations:
  {% include verse.html ... %}        -> {{< verse ... />}} (caption becomes
                                         nested inner content; capture
                                         variables are inlined)
  {% include inline-verse.html ... %} -> {{< inline-verse ... >}}
  study-link / image / concordance-*  -> same-name shortcodes
  {% include study-fragments/X.html %}-> {{% include "/fragments/X" %}}
  {% capture n %}...{% endcapture %}  -> removed (inlined at use site)
  {% comment %}...{% endcomment %}    -> removed
  {: .class}                          -> {.class}   (kramdown IAL -> goldmark)
  categories: a b                     -> categories: [a, b]
  (posts) + date/slug from filename, layout: post, source_path
"""

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HUGO = REPO / "hugo"
CONTENT = HUGO / "content"

# Categories and their descriptions, from _config.yml category_descriptions.
CATEGORY_DESCRIPTIONS = {
    "apocrypha": "Studies on books outside the traditional canon, tested against Scripture.",
    "canon": "Which books belong in Scripture, with thorough and honest testing.",
    "language": "Investigating the original languages of Scripture, and what got lost in translation.",
    "prophecy": "Examining the prophecies in Scripture and what they can tell us about our place in history.",
    "torah": "Studies on the Law of Moses and its various aspects such as the feasts and the Sabbath",
    "topic": "Studies that trace a single theme through Scripture.",
    "Yeshua": "Studies on Messiah: who He is, His life, and His teachings.",
}

INCLUDE_RE = re.compile(r"\{%-?\s*include\s+(\S+?)\s+(.*?)\s*-?%\}|\{%-?\s*include\s+(\S+?)\s*-?%\}", re.DOTALL)
PARAM_RE = re.compile(r'([\w-]+)=("(?:[^"\\]|\\.)*"|\S+)')
CAPTURE_RE = re.compile(r"\{%\s*capture\s+(\w+)\s*%\}\n?(.*?)\{%\s*endcapture\s*%\}\n?", re.DOTALL)
COMMENT_RE = re.compile(r"\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}\n?", re.DOTALL)
IAL_RE = re.compile(r"^\{:\s*\.([\w-]+)\s*\}\s*$", re.MULTILINE)
POSTS_LOOP_RE = re.compile(r"\{%\s*for page in site\.posts\s*%\}.*?\{%\s*endfor\s*%\}", re.DOTALL)

SIMPLE_INCLUDES = {
    "inline-verse.html": "inline-verse",
    "study-link.html": "study-link",
    "image.html": "image",
    "concordance-hebrew.html": "concordance-hebrew",
    "concordance-greek.html": "concordance-greek",
}


def parse_params(raw):
    """Parse Liquid include params into an ordered list of (key, rawvalue)."""
    return [(m.group(1), m.group(2)) for m in PARAM_RE.finditer(raw)]


def unquote(value):
    """Turn a quoted Liquid param value into its literal text."""
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1].replace('\\"', '"')
    return value


def convert_includes(body, captures, path):
    """Replace every {% include %} in body with the matching Hugo shortcode."""

    def replace(match):
        name = match.group(1) or match.group(3)
        params = parse_params(match.group(2) or "")

        if name in ("verse.html", "simple-verse.html"):
            shortcode = "verse" if name == "verse.html" else "simple-verse"
            caption = None
            kept = []
            for key, value in params:
                if key == "caption":
                    if value.startswith('"'):
                        caption = unquote(value)
                    else:
                        if value not in captures:
                            sys.exit(f"{path}: caption references unknown capture '{value}'")
                        caption = captures[value].strip()
                        captures.setdefault("__used__", set()).add(value)
                else:
                    kept.append((key, value))
            lines = [f"{{{{< {shortcode}"]
            lines += [f"{k}={v}" for k, v in kept]
            if caption is None:
                lines.append("/>}}")
                return "\n".join(lines)
            lines.append(">}}")
            lines.append(caption)
            lines.append(f"{{{{< /{shortcode} >}}}}")
            return "\n".join(lines)

        if name in SIMPLE_INCLUDES:
            args = " ".join(f"{k}={v}" for k, v in params)
            sc = SIMPLE_INCLUDES[name]
            return f"{{{{< {sc} {args} >}}}}" if args else f"{{{{< {sc} >}}}}"

        if name.startswith("study-fragments/"):
            frag = name[len("study-fragments/"):].removesuffix(".html")
            return f'{{{{% include "/fragments/{frag}" %}}}}'

        sys.exit(f"{path}: unhandled include '{name}'")

    return INCLUDE_RE.sub(replace, body)


def convert_body(body, path):
    body = COMMENT_RE.sub("", body)

    captures = {}
    for m in CAPTURE_RE.finditer(body):
        captures[m.group(1)] = m.group(2)
    body = CAPTURE_RE.sub("", body)

    # Convert includes inside capture text first (inline-verse links etc.).
    for name in list(captures):
        captures[name] = convert_includes(captures[name], captures, path)

    body = convert_includes(body, captures, path)
    body = IAL_RE.sub(r"{.\1}", body)

    # goldmark treats lines indented 4+ spaces after a blank line as code
    # blocks; kramdown didn't. Dedent everything below that threshold — this
    # content has no intentional code blocks, only decoratively indented HTML
    # and prose inside tables.
    body = re.sub(r"(?m)^[ \t]{4,}(?=\S)", "  ", body)

    # Liquid site variables that appeared in content (Hugo doesn't run
    # templates over content files).
    body = body.replace("{{ site.updates }}", "https://github.com/mrcnski/believeobey.live/commits/master/")

    used = captures.pop("__used__", set())
    unused = set(captures) - used
    if unused:
        print(f"WARNING {path}: unused captures {sorted(unused)}")

    leftover = [l for l in body.splitlines() if re.search(r"(?<!\{)\{%", l)]
    if leftover:
        sys.exit(f"{path}: unconverted Liquid remains:\n" + "\n".join(leftover))
    return body


def parse_front_matter(text, path):
    if not text.startswith("---\n"):
        sys.exit(f"{path}: no front matter")
    end = text.index("\n---\n", 4)
    return text[4:end], text[end + 5:]


def transform_post_front_matter(fm, src, date, slug):
    """Rewrite categories as a list; add layout/date/slug/source_path."""
    out = []
    has_layout = False
    has_title = any(re.match(r"^title:", l) for l in fm.splitlines())
    for line in fm.splitlines():
        m = re.match(r"^categories:\s*(\S.*?)\s*$", line)
        if m and not m.group(1).startswith("["):
            cats = ", ".join(m.group(1).split())
            out.append(f"categories: [{cats}]")
            continue
        if re.match(r"^date:", line):
            # about.md carries date: 11-09-2024 (DD-MM-YYYY, per Ruby's parse).
            dm = re.match(r"^date:\s*(\d{2})-(\d{2})-(\d{4})\s*$", line)
            if dm:
                out.append(f"date: {dm.group(3)}-{dm.group(2)}-{dm.group(1)}")
                date = None
                continue
        if re.match(r"^layout:", line):
            has_layout = True
        out.append(line)
    if not has_layout:
        out.append("layout: post")
    if not has_title and slug:
        # Jekyll derives a missing post title from the slug (titleize_slug).
        titleized = " ".join(w.capitalize() for w in slug.split("-"))
        out.append(f'title: "{titleized}"')
    if date:
        out.append(f"date: {date}")
    if slug:
        out.append(f"slug: {slug}")
    out.append(f"source_path: {src}")
    return "\n".join(out)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(f"wrote {path.relative_to(REPO)}")


def convert_posts():
    for post in sorted((REPO / "_posts").glob("*.md")):
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)\.md$", post.name)
        if not m:
            sys.exit(f"unexpected post filename: {post.name}")
        date, slug = m.group(1), m.group(2)
        fm, body = parse_front_matter(post.read_text(), post)
        fm = transform_post_front_matter(fm, f"_posts/{post.name}", date, slug)
        body = convert_body(body, post)
        write(CONTENT / "posts" / post.name, f"---\n{fm}\n---\n{body}")


def convert_about():
    src = REPO / "about.md"
    fm, body = parse_front_matter(src.read_text(), src)
    # No slug on purpose: Jekyll pages render an empty Hyvor page-id.
    fm = transform_post_front_matter(fm, "about.md", None, None)
    body = convert_body(body, src)
    write(CONTENT / "about.md", f"---\n{fm}\n---\n{body}")


def convert_fragments():
    for frag in sorted((REPO / "_includes" / "study-fragments").glob("*.html")):
        body = convert_body(frag.read_text(), frag)
        name = frag.stem
        fm = "\n".join([
            "build:",
            "  render: never",
            "  list: never",
            f"source_path: _includes/study-fragments/{frag.name}",
        ])
        write(CONTENT / "fragments" / f"{name}.md", f"---\n{fm}\n---\n{body}")


def convert_listing_page(src_name, dest, studies_filter):
    src = REPO / src_name
    fm, body = parse_front_matter(src.read_text(), src)
    # "home" is a reserved template name in Hugo's layout system; the shared
    # wrapper lives at _default/plain.html instead.
    fm = re.sub(r"(?m)^layout: home$", "layout: plain", fm)
    fm += f"\nsource_path: {src_name}"
    body = POSTS_LOOP_RE.sub(f'{{{{< studies filter="{studies_filter}" >}}}}', body)
    body = convert_body(body, src)
    write(dest, f"---\n{fm}\n---\n{body}")


def convert_plain_page(src_name, dest, url=None):
    src = REPO / src_name
    fm, body = parse_front_matter(src.read_text(), src)
    fm += f"\nsource_path: {src_name}"
    if url:
        fm += f"\nurl: {url}"
    body = convert_body(body, src)
    write(dest, f"---\n{fm}\n---\n{body}")


def write_term_pages():
    for name, description in CATEGORY_DESCRIPTIONS.items():
        slug = name.lower()
        fm = "\n".join([
            f"title: \"Category: {name}\"",
            f"slug: \"{slug}\"",
            f"display_name: \"{name}\"",
            f"description: \"{description}\"",
        ])
        write(CONTENT / "categories" / slug / "_index.md", f"---\n{fm}\n---\n")


def main():
    convert_posts()
    convert_about()
    convert_fragments()
    convert_listing_page("index.md", CONTENT / "_index.md", "home")
    convert_listing_page("more.md", CONTENT / "more.md", "more")
    convert_plain_page("archive.md", CONTENT / "archive.md")
    # Not content/categories.md — that path would collide with the categories
    # taxonomy; the explicit url keeps the page at /categories/.
    convert_plain_page("categories.md", CONTENT / "categories-page.md", url="/categories/")
    write_term_pages()
    print("done")


if __name__ == "__main__":
    main()
