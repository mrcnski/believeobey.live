HUGO_VERSION = 0.164.0
HUGO_TOOLS_PATH = /tmp/hugo-bin:/tmp/dart-sass

serve: hugo-check
	python3 tools/gitinfo.py
	hugo server

build: ensure-hugo deepen-history ensure-dart-sass
	python3 tools/gitinfo.py
	rm -rf public
	PATH="$(HUGO_TOOLS_PATH):$$PATH" hugo --minify

test: build
	bundle exec htmlproofer ./public --swap-urls '^https?\://(www\.)?believeobey\.live:' --ignore-urls "/parallel.thebookofenoch.info/,/www.gnosis.org/,/puritanboard.com/"

# The site needs hugo >= 0.146 extended (hugo.Data, build: front matter).
hugo-check:
	@minor=$$(hugo version 2>/dev/null | sed -nE 's/^hugo v[0-9]+\.([0-9]+).*/\1/p'); \
	if [ -z "$$minor" ] || [ "$$minor" -lt 146 ]; then \
		echo "ERROR: hugo >= 0.146 extended required, found: $$(hugo version 2>/dev/null || echo 'no hugo')"; \
		echo "       Fix: brew upgrade hugo && brew install sass"; \
		exit 1; \
	fi

# Like ensure-dart-sass: CI/Vercel build images have no (or an ancient) hugo,
# so fetch the pinned release there. Locally, insist on a new-enough brew hugo.
ensure-hugo:
	@minor=$$(PATH="$(HUGO_TOOLS_PATH):$$PATH" hugo version 2>/dev/null | sed -nE 's/^hugo v[0-9]+\.([0-9]+).*/\1/p'); \
	if [ -z "$$minor" ] || [ "$$minor" -lt 146 ]; then \
		if [ "$$(uname)" = "Linux" ]; then \
			echo "fetching hugo $(HUGO_VERSION) (CI/Vercel build image)"; \
			mkdir -p /tmp/hugo-bin; \
			curl -sL https://github.com/gohugoio/hugo/releases/download/v$(HUGO_VERSION)/hugo_extended_$(HUGO_VERSION)_linux-amd64.tar.gz | tar xz -C /tmp/hugo-bin hugo; \
		else \
			echo "ERROR: hugo >= 0.146 extended required, found: $$(hugo version 2>/dev/null || echo 'no hugo')"; \
			echo "       Fix: brew upgrade hugo && brew install sass"; \
			exit 1; \
		fi; \
	fi

# dart-sass is needed by Hugo Pipes (the scss uses css math that hugo's
# bundled libsass lacks). Vercel's Linux build image doesn't ship it; fetch a
# static binary there. Locally: brew install sass.
ensure-dart-sass:
	@command -v sass >/dev/null 2>&1 || { \
		if [ "$$(uname)" = "Linux" ]; then \
			echo "sass not found; fetching dart-sass (CI/Vercel build image)"; \
			curl -sL https://github.com/sass/dart-sass/releases/download/1.77.8/dart-sass-1.77.8-linux-x64.tar.gz | tar xz -C /tmp; \
		else \
			echo "ERROR: dart-sass not found. Fix: brew install sass"; \
			exit 1; \
		fi; \
	}

# "Last Updated" needs full git history; Vercel clones with --depth=10 AND has no
# remote configured, so a bare `git fetch --unshallow` is a silent no-op. The fix
# is to fetch from the repo URL reconstructed from Vercel's VERCEL_GIT_* env vars
# (public repo, so no auth needed). No-op locally. Never aborts the build.
deepen-history:
	@echo "== deepen-history =="
	@echo "before: shallow=$$(git rev-parse --is-shallow-repository) commits=$$(git rev-list --count HEAD)"
	@if [ -n "$$VERCEL_GIT_REPO_SLUG" ]; then \
		url="https://$${VERCEL_GIT_PROVIDER:-github}.com/$${VERCEL_GIT_REPO_OWNER}/$${VERCEL_GIT_REPO_SLUG}.git"; \
		echo "fetching full history from $$url ($$VERCEL_GIT_COMMIT_REF)"; \
		git fetch --unshallow "$$url" "$$VERCEL_GIT_COMMIT_REF" \
			|| git fetch "$$url" "$$VERCEL_GIT_COMMIT_REF" \
			|| echo "WARNING: could not deepen history"; \
	else \
		echo "not on Vercel; assuming a complete local clone"; \
	fi
	@echo "after: shallow=$$(git rev-parse --is-shallow-repository) commits=$$(git rev-list --count HEAD)"
