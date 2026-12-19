# linked-archi-authoring
# `make check` validates the committed Agent Skills and runs the tests; there is no build step.

PY      ?= python3
SCRIPTS := skills/linked-archi-view/scripts
MODEL_SCRIPTS := skills/linked-archi-model/scripts
PYPATH  := PYTHONPATH=$(SCRIPTS):$(MODEL_SCRIPTS)
SKILLS_DIR ?= $(HOME)/.kiro/skills
# Maintainer-only: a checkout of @linked.archi/kernel, whose assets/ folder holds the
# metamodels la-gram bundles. `make forms` reads them; a consumer never needs it.
KERNEL  ?= ../../platform/linked-archi-kernel

.PHONY: help check test test-quiet skills doctor install-local uninstall-local forms example \
        docs docs-serve version bump release-notes release-check clean

help:
	@echo "check           validate the skills and run the tests"
	@echo "test            run the tests (verbose); the round trip through la-gram-git runs"
	@echo "                when la-gram-git is on PATH or LA_GRAM_GIT names it"
	@echo "test-quiet      run the tests (summary only)"
	@echo "skills          validate SKILL.md frontmatter and links"
	@echo "doctor          show what la-view and la-model run with"
	@echo "install-local   symlink the skill directories into SKILLS_DIR ($(SKILLS_DIR))"
	@echo "uninstall-local remove those symlinks"
	@echo "forms           rebuild relationship-forms.json and element-types.json from a kernel checkout"
	@echo "                (KERNEL=path, default $(KERNEL))"
	@echo "example         rebuild the example model, lay it out and check it with la-gram-git"
	@echo "docs            build the documentation site, strictly, into out/docs-site/"
	@echo "docs-serve      serve the documentation site while its pages are edited"
	@echo "version         print the manifest version"
	@echo "bump            set the version everywhere it is stated (TO=X.Y.Z)"
	@echo "release-notes   print the CHANGELOG section of the manifest's version"
	@echo "release-check   check that the tree is ready to be tagged as that version"
	@echo "clean           remove caches and work folders"

check: skills test-quiet

test:
	$(PYPATH) $(PY) -m unittest discover -s tests -t . -v

test-quiet:
	$(PYPATH) $(PY) -m unittest discover -s tests -t .

skills:
	$(PY) tests/validate_skills.py

doctor:
	$(PY) $(SCRIPTS)/la-view doctor
	@echo
	$(PY) $(MODEL_SCRIPTS)/la-model doctor

# Installation links exactly what is committed. It never generates or copies runtime.
install-local:
	@mkdir -p "$(SKILLS_DIR)"
	@for s in skills/*/; do \
	  name=$$(basename "$$s"); target="$(SKILLS_DIR)/$$name"; \
	  if [ -d "$$target" ] && [ ! -L "$$target" ]; then \
	    echo "  REFUSED $$name: $$target is a real directory"; \
	    if [ "$(FORCE)" != "1" ]; then continue; fi; \
	    rm -rf "$$target"; \
	  fi; \
	  rm -f "$$target"; ln -s "$(CURDIR)/skills/$$name" "$$target"; \
	  echo "  linked $$name -> $$target"; \
	done

uninstall-local:
	@for s in skills/*/; do \
	  name=$$(basename "$$s"); \
	  if [ -L "$(SKILLS_DIR)/$$name" ]; then rm "$(SKILLS_DIR)/$$name"; echo "  unlinked $$name"; \
	  elif [ -d "$(SKILLS_DIR)/$$name" ]; then echo "  SKIPPED $$name: real directory"; fi; \
	done

# Maintainer-only, and it says so rather than failing on a missing path: the tables are
# committed, and a skill never reads an ontology at run time. Each skill has its own copy of
# the forms table, as of the modules that read it; a test holds the copies the same.
KERNEL_VERSION = $(shell $(PY) -c "import json;print(json.load(open('$(KERNEL)/package.json'))['version'])" 2>/dev/null)

forms:
	@test -d "$(KERNEL)/assets" || { \
	  echo "make forms needs a checkout of @linked.archi/kernel."; \
	  echo "  looked for: $(KERNEL)/assets"; \
	  echo "  override:   make forms KERNEL=/path/to/kernel"; \
	  exit 1; }
	$(PY) tools/build_relationship_forms.py "$(KERNEL)/assets" \
	  --source "@linked.archi/kernel $(KERNEL_VERSION), assets/"
	cp skills/linked-archi-view/assets/relationship-forms.json skills/linked-archi-model/assets/
	$(PY) tools/build_element_types.py "$(KERNEL)/assets" \
	  --source "@linked.archi/kernel $(KERNEL_VERSION), assets/"
	cp skills/linked-archi-model/assets/element-types.json skills/linked-archi-view/assets/

# Writes the committed example model, then runs la-gram-git fix and check on it. The model
# is built from fixed ids, so an unchanged builder gives a byte-identical file.
example:
	$(PY) tools/build_example_model.py

# The documentation site, from the pages docs/ links to. MkDocs and its theme come from
# requirements-docs.txt, into a virtual environment of their own, so that nothing is installed
# beside the skills' Python.
DOCS_VENV := .cache/docs-venv

$(DOCS_VENV)/bin/mkdocs: requirements-docs.txt
	$(PY) -m venv $(DOCS_VENV)
	$(DOCS_VENV)/bin/python -m pip install --quiet -r requirements-docs.txt
	@touch $@

docs: $(DOCS_VENV)/bin/mkdocs
	NO_MKDOCS_2_WARNING=true $(DOCS_VENV)/bin/mkdocs build --strict

docs-serve: $(DOCS_VENV)/bin/mkdocs
	NO_MKDOCS_2_WARNING=true $(DOCS_VENV)/bin/mkdocs serve --strict

VERSION ?= $(shell $(PY) -c "import re,pathlib;m=re.search(r'^version:\s*(\S+)',pathlib.Path('apm.yml').read_text(),re.M);print(m.group(1).strip(chr(34)+chr(39)))")

# Prints the version alone, for a caller that compares it with something: the release job
# refuses a tag that disagrees with it.
version:
	@echo "$(VERSION)"

# The version is stated beside apm.yml where it cannot be read from it: in each SKILL.md,
# the only version an installed skill carries; in each runtime package, which records it in
# the models it edits; and in the README's install line. TO, not VERSION: VERSION reads the
# manifest, and a bump writes it.
bump:
	@test -n "$(TO)" || { echo "usage: make bump TO=X.Y.Z" >&2; exit 1; }
	@$(PY) tests/version_sync.py --set "$(TO)"
	@echo "  now write the CHANGELOG section for $(TO): release-notes needs it"

# The CHANGELOG section of VERSION, which the release job publishes as the release's notes.
release-notes:
	@notes=$$(awk -v v="$(VERSION)" \
	  '$$0 ~ "^## \\[" v "\\]" {found=1; next} \
	   found && (/^## \[/ || /^\[[^]]+\]: /) {exit} \
	   found {print}' CHANGELOG.md \
	  | sed -e '/./,$$!d' \
	  | awk 'NF{last=NR} {line[NR]=$$0} END{for(i=1;i<=last;i++) print line[i]}'); \
	if [ -z "$$(printf '%s' "$$notes" | tr -d '[:space:]')" ]; then \
	  echo "REFUSED: CHANGELOG.md has no section for $(VERSION)." >&2; \
	  echo "  Add '## [$(VERSION)] - YYYY-MM-DD' with what changed, then retry." >&2; \
	  exit 1; \
	fi; \
	printf '%s\n' "$$notes"

# What a maintainer runs before tagging. It tags nothing and pushes nothing.
release-check: check
	@printf '\n'
	@$(PY) tests/version_sync.py
	@if [ -n "$$(git status --porcelain)" ]; then \
	  echo "REFUSED: the working tree has changes. Commit them first:"; \
	  git status --short | sed 's/^/    /'; exit 1; \
	fi
	@echo "  working tree clean"
	@$(MAKE) --no-print-directory release-notes >/dev/null
	@echo "  release notes: $$($(MAKE) --no-print-directory release-notes | wc -l | tr -d ' ') lines from CHANGELOG.md"
	@printf 'Ready. Push the release commit to main and wait for CI, then tag it:\n'
	@printf '  git tag -a v$(VERSION) -m "v$(VERSION)"\n'
	@printf '  git push origin v$(VERSION)\n'
	@printf 'The release job checks the tag against apm.yml and publishes the notes.\n'

clean:
	@find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@rm -rf .cache out dist
