# Jekyll → Hugo migration (completed 2026-08-10)

The site was ported from Jekyll to Hugo and cut over on 2026-08-10. The Hugo
output was verified byte-equivalent against the last Jekyll build before the
switch (46/46 output files identical after normalizing documented engine
differences), and the deployed production pages were verified byte-identical
to a local build of the same commit.

## How the site builds now

- `make serve` — local dev server (needs brew hugo >= 0.146 extended + sass).
- `make build` — production build to `public/` (Vercel runs this; it fetches
  the pinned hugo 0.164.0 and dart-sass itself on Linux build images, so no
  Vercel dashboard config beyond vercel.json is needed).
- `make test` — build + htmlproofer (the pre-push hook runs this; html-proofer
  is the only remaining Ruby dependency).
- `tools/gitinfo.py` — generates `data/gitinfo.json`, the git-history data
  behind "Last Updated" (replaces the old last_modified_at plugin). It merges
  each page's history across its current path, its Jekyll-era `source_path:`,
  and its `dependencies:`. **Keep `source_path:` and `dependencies:` front
  matter keys forever** — they carry the pre-migration history. Its
  SKIP_COMMITS list holds the migration/restructure commit shas so the
  wholesale add/move of every content file doesn't appear in every page's
  update history.

## Content notes

- `content/posts/` is the source of truth. The old Jekyll sources survive in
  git history; unpublished drafts that existed at migration time were
  auto-converted and left untracked in `content/posts/`, with the Jekyll
  originals kept on disk (untracked) in `_posts/` and
  `_includes/study-fragments/` as backups until no longer wanted.
- Verse includes became shortcodes: `{{</* verse */>}}`,
  `{{</* simple-verse */>}}`, `{{</* inline-verse */>}}`,
  `{{</* study-link */>}}`, `{{</* image */>}}`, concordance links. Captions
  with inline links are the verse shortcode's inner content. Shared fragments
  are headless pages included with `{{%/* include "/fragments/weeks" */%}}`.
- kramdown IALs (`{: .caption}`) became goldmark block attributes
  (`{.caption}`).
- Hyvor comments key on `page-id` = the post's `slug:` front matter (the
  about page deliberately has none). Slugs were preserved byte-for-byte.

## Intentional differences from the Jekyll site

- `/category/Yeshua/` links now point at the real page `/category/yeshua/`
  (the raw-case links were 404s on the live site).
- Two prose passages inside the Thomas parallels table are now proper `<p>`
  paragraphs (goldmark wraps them; kramdown left bare text).
- A handful of apostrophes curl the other way (goldmark vs kramdown smart
  quotes).
- `og:image` no longer has a doubled slash on why-did-messiah-die.
- `vercel.json` is no longer served as part of the site (Jekyll copied it
  into `_site/`).
- Output is minified (`hugo --minify`).
