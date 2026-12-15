# linked-archi-authoring
# `make check` validates the committed Agent Skills and runs the tests; there is no build step.

PY      ?= python3
SCRIPTS := skills/linked-archi-view/scripts
PYPATH  := PYTHONPATH=$(SCRIPTS)
SKILLS_DIR ?= $(HOME)/.kiro/skills
# Maintainer-only: a checkout of @linked.archi/kernel, whose assets/ folder holds the
# metamodels la-gram bundles. `make forms` reads them; a consumer never needs it.
KERNEL  ?= ../../platform/linked-archi-kernel

.PHONY: help check test test-quiet skills doctor install-local uninstall-local forms example \
        version clean

help:
	@echo "check           validate the skills and run the tests"
	@echo "test            run the tests (verbose); the round trip through la-gram-git runs"
	@echo "                when la-gram-git is on PATH or LA_GRAM_GIT names it"
	@echo "test-quiet      run the tests (summary only)"
	@echo "skills          validate SKILL.md frontmatter and links"
	@echo "doctor          show what la-view runs with"
	@echo "install-local   symlink the skill directories into SKILLS_DIR ($(SKILLS_DIR))"
	@echo "uninstall-local remove those symlinks"
	@echo "forms           rebuild relationship-forms.json from a kernel checkout"
	@echo "                (KERNEL=path, default $(KERNEL))"
	@echo "example         rebuild the example model, lay it out and check it with la-gram-git"
	@echo "version         print the manifest version"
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

# Maintainer-only, and it says so rather than failing on a missing path: the table is
# committed, and the skill never reads an ontology at run time.
KERNEL_VERSION = $(shell $(PY) -c "import json;print(json.load(open('$(KERNEL)/package.json'))['version'])" 2>/dev/null)

forms:
	@test -d "$(KERNEL)/assets" || { \
	  echo "make forms needs a checkout of @linked.archi/kernel."; \
	  echo "  looked for: $(KERNEL)/assets"; \
	  echo "  override:   make forms KERNEL=/path/to/kernel"; \
	  exit 1; }
	$(PY) tools/build_relationship_forms.py "$(KERNEL)/assets" \
	  --source "@linked.archi/kernel $(KERNEL_VERSION), assets/"

# Writes the committed example model, then runs la-gram-git fix and check on it. The model
# is built from fixed ids, so an unchanged builder gives a byte-identical file.
example:
	$(PY) tools/build_example_model.py

VERSION ?= $(shell $(PY) -c "import re,pathlib;m=re.search(r'^version:\s*(\S+)',pathlib.Path('apm.yml').read_text(),re.M);print(m.group(1).strip(chr(34)+chr(39)))")

version:
	@echo "$(VERSION)"

clean:
	@find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@rm -rf .cache out dist
