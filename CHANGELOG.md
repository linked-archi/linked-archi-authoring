# Changelog

Notable changes to linked-archi-authoring. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

The first release will be 0.1.0.

### Added

- The `linked-archi-view` skill and its command, `la-view`:
  - `add` draws a view into a model file from a short YAML or JSON spec: boxes, nesting, and
    lines with orthogonal routes, given or routed automatically. It is a dry run until
    `--write` or `--out`. It mints names in la-gram's layout, lays the file out with
    `la-gram-git fix`, compares the result with the planned change triple by triple, runs
    `la-gram-git check`, and draws a preview.
  - `add` can fill an empty diagram of the same name, and can add the relationships a view
    needs, such as an application's access to data lifted from the functions assigned to
    it, marked `prov:wasDerivedFrom` the relationships it stands for.
  - `render` draws views to SVG and PNG from the RDF alone; `inventory` lists a model's
    views; `check` reports integrity errors and modelling warnings; `fix-reifies` makes each
    `rdf:reifies` name its relationship's own ends; `doctor` shows what the command runs
    with.
- An invented example model (Acme online shop) and a view spec for it.
- `relationship-forms.json`: the predicate and qualified-form property of each relationship
  class of the metamodels la-gram bundles, and the license of each namespace they come from,
  with the tool that builds it.
