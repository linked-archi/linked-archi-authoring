# Working on linked-archi-authoring

| Path | Holds |
|---|---|
| `README.md` | what the package is, installing it, a first run |
| `apm.yml` | the APM manifest: the skills the package installs |
| `skills/<name>/` | one Agent Skill: `SKILL.md`, `references/`, `assets/`, and its runtime in `scripts/` |
| `tests/` | the tests, and `validate_skills.py`, which checks every `SKILL.md` |
| `tools/` | maintainer scripts that build committed assets; never installed |
| `eval/` | the evaluation of `la-model register`: invented texts, what is expected of each, and `evaluate.py`, which scores a run's register; never installed |
| `CHANGELOG.md` | what changed, for whoever installs the package |
| `mkdocs.yml`, `docs/` | the documentation site: `docs/` links to the README, the CHANGELOG, this file and the skills, which are its pages |

## Principles and conventions

- **la-gram's form is the contract.** A file the skills write must open in la-gram and come out
  of its *Save* unchanged, so that `git diff` shows the change and nothing else. Write RDF, then
  let `la-gram-git fix` lay the file out; never format a model file by hand. Every write compares
  the file before and after, triple by triple, against the planned change, and `la-gram-git check`
  must pass on it whenever it passed on the original.
- **Names follow la-gram's layout.** Elements, relationships, views and folders are
  `{namespace}{kind}/{uuid}`; boxes and lines are `{view}#node-{uuid}` and `{view}#link-{uuid}`;
  parts of a line are named after it. A name that exists is never changed.
- **The metamodel is data.** What a relationship class is written as comes from
  `assets/relationship-forms.json`, built from the ontologies by `tools/build_relationship_forms.py`,
  and which element types a model may have, and the band each is drawn in, from
  `assets/element-types.json`, built by `tools/build_element_types.py`. `make forms` builds
  both: don't edit a table by hand, and don't code a modelling language's rules.
- **Dry run first.** A command that changes a model writes to its work folder and reports; it
  changes the model only with `--write` or `--out`, and only when no check failed.
- **A skill is self-contained.** Its runtime code and assets live in its own directory, so that
  installing it is a copy or a link. The only dependencies are Python with pyoxigraph and PyYAML,
  and la-gram-git from npm.
- **What the skills share is one file in each.** `bootstrap.py`, `rdf.py`, `forms.py`,
  `writer.py`, `lagramgit.py`, `provenance.py`, `names.py`, `sources.py`, `findings.py` and
  `elements.py`, and `relationship-forms.json` and `element-types.json`, are the same file in
  every skill that has them: change every copy, and a test fails while they differ. A skill's name, command and
  version are in its package's `__init__.py`, so that a shared module says nothing of one skill.
- **`SKILL.md`** has only the frontmatter keys `tests/validate_skills.py` accepts, and its
  version matches `apm.yml`. Detail goes to `references/`, loaded when the task needs it.
- **Invented data only.** Examples, tests and documentation use `example.org` and Acme. No real
  organisation's model, names or IRIs, in files or in commit messages.
- **Comments** say why.
- **No working notes.** Don't add `.agents/`, `.kiro/`, `todo/`, plan or proposal files.

## Finishing a change

1. **Tests.** `make check` validates the skills and runs the tests. Run them once with
   la-gram-git available too, so that the round trip through it runs:
   `LA_GRAM_GIT="node /path/to/la-gram-git.js" make test`, or with `la-gram-git` on `PATH`. A
   fixed bug gets a test that fails without the fix.
2. **Assets.** After a change to the metamodels, `make forms KERNEL=/path/to/kernel`. Each table
   records the license of each namespace it draws on; `NOTICE` states them, and a test fails when
   they differ. After a change to the example's builder, `make example`, which must pass
   `la-gram-git check`.
3. **Documentation.** The skill's `SKILL.md` and `references/` describe what the commands do;
   `README.md` stays short. They are the documentation site's pages too: `make docs` builds it
   strictly, so a link has to name a file, and a new reference needs its line in `mkdocs.yml`'s `nav`.
4. **`CHANGELOG.md`**, under *Unreleased*, written for someone who installs the package.

## Releasing

1. `make bump TO=X.Y.Z` sets the version in `apm.yml`, in each `SKILL.md`, in each runtime package
   and in the README's install line; a test fails while any of them disagrees.
2. In `CHANGELOG.md`, *Unreleased* becomes `## [X.Y.Z] - YYYY-MM-DD`, and the links at its end
   follow.
3. Commit, push to `main`, and wait for CI. `make release-check` says whether the tree is ready.
4. Tag the commit `vX.Y.Z` and push the tag. The release job checks the tag against `apm.yml` and
   publishes the version's section of `CHANGELOG.md` as the release's notes.
