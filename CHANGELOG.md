# Changelog

Notable changes to linked-archi-authoring. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

A release's section is its release notes: `make release-notes` prints it, and the release job
publishes that text on GitHub when the version is tagged.

## [Unreleased]

## [0.4.4] - 2026-12-19

### Added

- The documentation is published at <https://linked-archi.github.io/linked-archi-authoring/>: the
  README, each skill's `SKILL.md` and references, and these release notes, as the latest release has
  them.

## [0.4.3] - 2026-12-19

### Changed

- `relationship-forms.json` and `element-types.json` name `@linked.archi/kernel` 0.1.13 as their
  source, the kernel release with the ontologies they were built from. What they say is unchanged.

## [0.4.2] - 2026-12-17

### Added

- `la-model register check MODEL REGISTER --candidates FILE …` checks an agent's own candidates
  files before they are added: read as `register import` reads them, their quotes placed as
  `register locate` places them, and nothing written. It lists the quotes it cannot place, the
  problems of the files' entries and views, and the lines of their segment not accounted for, and
  says `nothing to correct` when there are none. The extracting agent's brief has it run the check
  until then.
- `register bind ID --new --type TYPE` makes an entry new as one of the types considered, or as
  another type the model could have; the type it had is kept in `types_considered`. The review
  sheet gives that answer for an entry of a type in doubt.
- A relationship entry may have `types_considered`, as an element entry has (Flow or Serving):
  `register check` refuses one of no metamodel the model conforms to, and the review sheet names
  them beside the relationship.
- A left-out entry the person wants modelled becomes an element entry: `register bind ID
  --existing IRI`, or `--new --type TYPE`. Its reason goes, and `bind` says what it was.
- A relationship type that has no direction, as its metamodel says with `arch:undirected` on the
  class (ArchiMate's and Basic's Association, the Core's), is the same relationship either way
  round. `register check` finds two such entries the other way round to be one, and
  `register bind ID --same OTHER` makes them one; `--exact` and the review sheet accept the model's
  association whichever way it was entered; `la-model add` refuses the one the model has the other
  way round; and `la-view add` draws a link given the other way round as its relationship runs.
  A directed association is not one of them. `relationship-forms.json` marks these types
  `undirected`.

### Changed

- `register bind ID --same OTHER` makes two relationships between the same ends one, whatever
  their types: the entry kept keeps its type, and OTHER's is considered.
- `register bind ID --existing IRI` keeps a relationship entry's own type in `types_considered`
  when the entry takes the type of the model's relationship, as an element entry does.
- `la-model resolve NAME --type TYPE`, and the candidates of the review sheet, put an element of
  that type that has most of the name's words before one that is only close letter by letter:
  "account service" finds Customer accounts before Stock service. A word's plural -s is set aside,
  and a name's last word counts half.
- The extracting agent's brief says that an agent writes its candidates file with its host's own
  tool for files: the skill's `allowed-tools` pre-approves reading and `python3` only.

## [0.4.1] - 2026-12-16

### Added

- `la-model types MODEL` lists the element and relationship types a spec may name for the model:
  those of the metamodels it conforms to, core's and the model's own, each as a spec writes it,
  element types by the band they are drawn in. The agents that read a long text are given it.
- A register records what a text says goes: an element or relationship entry with
  `"removed": true`. It is the model's, or left out, never new: `check` refuses it as new, and
  says when the model has nothing to remove (naming a relationship of another type between the
  same ends, when there is one). The review sheet lists what to remove in la-gram in a section of
  its own, and `register spec` adds nothing for it, draws it in no view, and ends its steps with
  what to remove. A relationship to an element that goes is not added.
- The agents that read a long text propose the views it asks for, in their candidates files, each
  with the quotes that ask for it. `register import` makes views of one name one, `locate` places
  their quotes, their lines count as used, and the review sheet shows each view with its quote.

### Changed

- `la-model register bind ID --existing IRI` gives a relationship entry the type of the model's
  relationship, as it gives an element entry the type of the model's element.
- The review sheet has eight sections: *To remove in la-gram* is the fifth.
- A relationship the text only implies, every quote of it an inference, is added only when the
  person says so (`--new`): `register check` lists it as open, and the review sheet shows it with
  its quotes. It was added once its ends were decided, as one the text states is.
- The review sheet quotes each thing to remove, which says when it goes, and names the model's
  element; it warns when a removal's candidates are only close names, as binding one removes it.
  It shows every quote of a view, and marks a view no quote asks for as a proposal.
- `register bind ID --same OTHER` says when the entry kept takes OTHER's `removed` mark, keeps both
  reasons of two left-out entries, and keeps a name and the same name with an article ("the ERP",
  "ERP") once.
- The run's reference, `pipeline.md`, gives the extracting agents' brief placeholders for the
  model's name and file and the source's id, and has every command written in full. Briefs go to
  `assignments/` when the host starts the agents, and the reference says what each agent replies.
  The brief also covers:
  - the turn a segment shares with its neighbours, and the lines before it;
  - a removal of what the model has only;
  - risks, which are not modelled.

  The coordinator's step also covers corrections, one name with two types, and views completed
  from every segment.

### Fixed

- `la-model resolve` read a name's article as part of it: "the payments" was only close to
  Payments, and "the ERP" found nothing where "ERP" found Legacy ERP. A leading "the", "a" or "an"
  is set aside.

## [0.4.0] - 2026-12-16

### Added

- `la-model register` reads a long text into a model, in steps a person confirms. A transcript,
  minutes or a set of decision records is read in parts into one register, `register.json`: each
  element, relationship or thing left out that the text names, with the quotes that say it. A
  binding records what each entry is: an element of the model, a new one, or left out with a
  reason, and who decided. Its commands:
  - `init` starts a register for a model and its source files, each fingerprinted;
  - `segment` cuts each source at speaker turns or paragraphs into parts of about 2,000 words,
    for agents to read;
  - `import` adds the agents' candidates files;
  - `locate` finds the lines of each quote, and lists the quotes it cannot place, to send back;
  - `check` lists problems (a type of no metamodel the model conforms to, also among the types an
    entry considered, a binding to an element of another type, two entries of one type and name, a
    quote not where it says) apart from what is still open: an entry not decided, entries possibly
    the same, lines no one accounted for. A message that suggests an answer gives its command;
  - `review` writes `review.md` for the person: first the entries with the name and type of one
    element of the model, to accept together, then each entry to decide with its quotes and
    candidates, the relationships to add, the views proposed and the sources' lines;
  - `bind` writes an answer back: existing, new, left out, or two entries made one; `--exact`
    accepts the first list, and leaves an entry already answered as it is;
  - `spec` writes, from a register with nothing open, `model-spec.yaml`, every quote a part of its
    document, and then, from the dry run of `la-model add`, a spec for each view, by IRI.

  The references `register.md` and `pipeline.md` describe the file and the run.
- `la-model add` takes a `key` for each entry of a spec. A relationship's `from` or `to` can name
  a new element by its key, also when the model has an element of the same name, and the JSON
  report gives each key with the IRI minted for it.
- `la-model resolve --from` reads a register: each element entry's names, with its type.

### Changed

- `la-model resolve --type` offers as close an element of that type whose name has a word more
  or less than the name looked up: Stock for "Stock figures", a name too long to be close to it
  letter by letter.
- A relationship's end that is missing is reported as "an element's key, name or IRI is
  required".

## [0.3.0] - 2026-12-16

### Added

- `la-model resolve` says what names could mean in a model, before a spec is written. For each
  name it lists the elements it could be, best first: the same name, another name of the
  element (`skos:altLabel`), a close name, and with `--type`, those of that type before the
  others. Each comes with its type, folder, relationships and views, and each name gets a
  status: `one`, `several`, `close` or `none`. It takes names on the command line, or from a
  list, a la-model spec or a la-view spec (`--from`), and prints text or JSON (`--json`). It
  only reads.
- A source can name the part of a document or a recording that a change comes from, written as
  a fragment of its IRI: lines (`#line=40,42`, RFC 5147), characters (`#char=`), a quote, found
  in the document's local copy and named by the lines it is on, or a time (`#t=754,781`, Media
  Fragments). `sources:` names each document once, for entries to refer to. With the
  document's file, lines, characters and quotes are checked against it. The report numbers
  what the change is derived from and marks each entry with its numbers.
- `la-view add` takes `source:` too, for the relationships a view adds: for the whole spec, or
  for one line in its `create`. A relationship it adds with neither a source nor `derivedFrom`
  is warned of.
- `la-view add` places the boxes a spec gives no `x` and `y`, in rows by the bands of the
  model's metamodel, top first: ArchiMate's motivation, strategy, business, application,
  technology, implementation and migration. A box of no band, such as an ArchiMate 4 process,
  goes with the boxes it is related to. Each row is ordered to keep lines short. Placed boxes
  go below the boxes the spec places itself, and inside a box, under its name. A placed box
  with nothing inside is as wide as its name needs.
- Every problem and warning of `la-model add` and `la-view add` names the entries of the spec
  it is about (`element 2`, `relationship 1`, `box web-shop`, `link 3`, `view`). So does each
  line of what `la-gram-git check` finds, matched to the entry that added or drew the concept
  it is about.
- Both `add` commands save their report as JSON too, in `add-model-report.json` and
  `add-view-report.json`. `--json` prints it, and prints JSON also when the command cannot
  run. Its `outcome` is `written`, `dry_run` or `refused`.
- `element-types.json` gives each element type its band in the metamodel's diagrams
  (`arch:diagramGroupOrder`). linked-archi-view has its own copy.

### Changed

- Both skills match a name the same way: as written, then with case, spaces, hyphens and
  underscores aside. `la-view add` finds a box's `label` this way. It lists the elements' IRIs
  when several have the name, and gives the closest names when none has it. 0.2.0 matched a
  box's name only as written.
- A line given neither `points` nor `bends` keeps its straight line or Z when nothing is in
  the way. When that route would run through a box, along another line, or end where another
  line ends on the same box, the line is routed around them. A spec that 0.2.0 drew without a
  problem is drawn as before, except for a line that ended where another did, which 0.2.0
  warned of. A line between a box and a box inside it is now routed; 0.2.0 refused it.
- A box given no `w` or `h` grows to hold the boxes drawn inside it, with 40px at the sides
  and top and 20px below. 0.2.0 kept it at 120 × 55 and refused the boxes inside as being
  outside it.
- `la-view add` refuses a key it does not know, at the top of a spec and in `create`, as
  `la-model add` does. 0.2.0 ignored it.
- `la-view add` refuses to create a relationship of a type from a metamodel the model does not
  conform to, as `la-model add` does: `la-gram-git check` does not report one. 0.2.0 added it.
- A problem with the change's `source` is reported once, as `source: …`, instead of once for
  each entry.

## [0.2.0] - 2026-12-16

### Added

- The `linked-archi-model` skill and its command, `la-model`:
  - `add` adds elements and relationships to a model file from a short YAML or JSON spec. It
    is a dry run until `--write` or `--out`. It checks each element's and relationship's type
    against the metamodels the model conforms to, and finds each end, folder and source by
    name or IRI, with the closest names when it cannot. It refuses a second element of a type
    and name the model has, and a second relationship of a type between the same two elements,
    unless the spec says `duplicate: true`.
  - Everything `add` writes is marked `arch:approvalState arch:Proposed`, for a person to
    approve, and `prov:wasDerivedFrom` its source: a decision record, a document, the part of a
    recording where it was said, or a concept of the model. The report names each entry without
    a source.
  - `add` writes, lays out, compares and checks the file as `la-view add` does, and records its
    edit as la-gram records its own; `--agent IRI` attributes what it adds to the agent that
    ran it. It warns when the model has no drawing, since la-gram then places every element in a
    grid on its first diagram, with the relationships between them, as it opens the model.
  - `new` starts a model file as la-gram starts one: the model, its namespace and prefix, the
    metamodels it conforms to, and an empty first diagram. It never writes over a file.
  - `inventory` lists a model's elements, relationships and folders; `--find TEXT` lists what a
    name could mean in it. `doctor` shows what the command runs with.
- `element-types.json`: the element types of the metamodels la-gram bundles, and the namespaces
  of each metamodel, with the tool that builds it. `make forms` builds it with the relationship
  table.

## [0.1.0] - 2026-12-16

The first release.

### Added

- The `linked-archi-view` skill and its command, `la-view`:
  - `add` draws a view into a model file from a short YAML or JSON spec: boxes, nesting, and
    lines with orthogonal routes, given or routed automatically. It is a dry run until
    `--write` or `--out`. It mints names in la-gram's layout, lays the file out with
    `la-gram-git fix`, and compares the result with the planned change triple by triple. It
    runs `la-gram-git check` on the result and on the model: it refuses a failure the change
    brings, and lists the findings the change adds, such as a box outside the view's viewpoint.
    It draws a preview, also of a spec it refuses, with the boxes and lines at fault in red.
    It warns of a name la-gram would cut short in its box, and of a drawing that starts far
    from where la-gram opens a view; the preview wraps and cuts names as la-gram does.
  - `add` can fill an empty diagram of the same name, and can add the relationships a view
    needs, such as an application's access to data lifted from the functions assigned to
    it by ArchiMate's derivation rule DR3, marked `prov:wasDerivedFrom` the relationships it
    stands for. It takes as premises only relationships the model states, not a potential
    derivation nothing confirms. Every relationship it adds is marked
    `arch:approvalState arch:Proposed`, for a person to approve.
  - `add` records its edit as la-gram records its own: each concept it changes gets
    `dcterms:modified`, and `prov:wasGeneratedBy` an editing activity of `linked-archi-view`
    at its version, so la-gram's provenance panel shows when it changed and with what.
    `--agent IRI` names the agent that ran the skill in the record as well, and attributes to
    it what the edit makes, the relationships and a new view (`prov:wasAttributedTo`), which
    stays when la-gram replaces the record at a later edit.
  - `render` draws views to SVG and PNG from the RDF alone; `inventory` lists a model's
    views; `check` reports integrity errors and modelling warnings; `fix-reifies` makes each
    `rdf:reifies` name its relationship's own ends; `doctor` shows what the command runs
    with, and says when the la-gram-git it finds is not a 0.x release.
  - Without la-gram-git installed, the command runs `@linked.archi/la-gram-git@0` through `npx`.
- An invented example model (Acme online shop) and a view spec for it.
- `relationship-forms.json`: the predicate and qualified-form property of each relationship
  class of the metamodels la-gram bundles, and the license of each namespace they come from,
  with the tool that builds it.

[Unreleased]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.4.4...HEAD
[0.4.4]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/linked-archi/linked-archi-authoring/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/linked-archi/linked-archi-authoring/releases/tag/v0.1.0
