---
name: linked-archi-model
description: Add elements and relationships to a Linked.Archi model file as la-gram writes them, from a short YAML spec - each marked Proposed for a person to approve, and derived from its source (a decision record, a document, a meeting recording) - with each type checked against the metamodels the model conforms to, duplicates refused, and the result checked as la-gram checks it before anything is written. Also starts a new model file as la-gram starts one, and lists what a model holds or what a name could mean in it, so that an agent refers to what is there instead of adding it again. A long text (a meeting's transcript, minutes, a set of decision records) is read in parts into a register of what it names, with quotes, for a person to confirm before the specs are written. Use for "add these applications to the model", "model what this decision introduces", "turn the meeting's decisions into model changes", "model what this transcript describes", "start a model for X", "is there an element for Y already".
license: Apache-2.0
compatibility: Needs Python 3.10 or newer with pyoxigraph 0.5 (RDF 1.2), PyYAML for YAML specs, and la-gram-git from npm (Node.js 20 or newer) to write a file in la-gram's form. Reads and writes .trig and .ttl model files; nothing is fetched at run time except la-gram-git through npx.
metadata:
  author: linked-archi
  version: "0.4.1"
  homepage: https://meta.linked.archi
allowed-tools: Read Bash(python3:*)
---

# Adding elements and relationships to a Linked.Archi model

Turn what a source says (a decision, a document, a meeting) into elements and relationships of
the model file, safely: look first, then a spec, a dry run, checks, then write. What is added is
marked Proposed and derived from its source, for a person to review in la-gram. The file comes
out as la-gram's *Save* writes it, so `git diff` shows the additions and the record of the edit,
and nothing else.

## Invocation and companions

Owner command: `la-model`. Resolution order, first hit wins:

1. `la-model` on `PATH`;
2. `$LINKED_ARCHI_SKILLS_DIR/linked-archi-model/scripts/la-model`;
3. `scripts/la-model` in this skill's directory.

Run it as `python3 <path>/la-model …`. Run `la-model doctor` when anything is unresolved: it
prints the Python and pyoxigraph it runs with, how it finds `la-gram-git`, and the tables it
checks types against.

Never search the filesystem for skills, scripts or model files, and never search from `/` or
`$HOME`. Work on the model file the user names; if the command cannot be resolved, report the
missing piece and stop.

`la-gram-git` is resolved by `$LA_GRAM_GIT` (a command, e.g. `node /path/la-gram-git.js`; a relative
path is taken from where `la-model` runs), then `la-gram-git` on `PATH`, then
`npx --yes @linked.archi/la-gram-git@0`, the release the skill reads (network on first use; set
`LA_GRAM_GIT_NPX=0` to forbid it). Without it, `add` and `new` refuse to write unless given `--no-fix`.

Companions: `linked-archi-view`, of the same package, draws a view of what was added. The optional
`linked-archi-query`, of the linked-archi-apm package, answers questions over the model with
tested queries.

## When to use it, and when not

- "Add these applications to the model", "model what ADR-7 decides", "turn the meeting's
  decisions into model changes": `la-model add`, with the source named.
- "Is there an element for X already?", "What could X mean in the model?":
  `la-model resolve MODEL X`. "What does the model hold?": `la-model inventory MODEL`.
- "Start a model for X": `la-model new`.
- A text too long to model in one go (an hour's transcript, a set of decision records):
  `la-model register`, the run in [pipeline.md](references/pipeline.md).

Not for: changing or removing what the model holds (renaming, retyping, merging two elements,
deleting: that is done in la-gram), approving what was proposed (a person does that, in
la-gram), drawing (linked-archi-view), properties other than a name, a definition and a folder,
making folders, and deciding what a type means.

## Commands

| Command | Does |
|---|---|
| `la-model resolve MODEL [NAME …] [--type T] [--from FILE] [--json]` | for each name, the elements it could be, best first, with their type, folder, relationships and views, and a status: `one`, `several`, `close` or `none`. Names from the command line, or from a file: a list, a la-model spec, a la-view spec or a register. It only reads |
| `la-model inventory MODEL [--find TEXT]` | the elements (name, type, IRI), relationships (type, from, to) and folders; with `--find`, the elements whose name has every word of TEXT or is close to it, and their relationships |
| `la-model types MODEL [--json]` | the element and relationship types a spec may name for the model: those of the metamodels it conforms to, core's and the model's own, as a spec writes them, element types by the band they are drawn in |
| `la-model add MODEL SPEC --outdir DIR [--write \| --out F] [--agent IRI] [--json]` | find what each entry means, refuse duplicates, write, verify, check, record the edit. A dry run unless `--write` or `--out`. The report is saved as text and as JSON; `--json` prints the JSON |
| `la-model new FILE --name NAME --outdir DIR [--namespace NS] [--prefix P] [--metamodel MM …] [--agent IRI]` | start a model file as la-gram starts one; never over a file that exists |
| `la-model register init\|segment\|import\|locate\|check\|review\|bind\|spec …` | a register of what a long text names, confirmed by a person, then the specs for `add` and la-view ([register.md](references/register.md)) |
| `la-model doctor` | what the command runs with |

Keep `--outdir` inside the workspace (e.g. `.cache/model-work`), never in the model's repository,
and delete it when done.

## Process

### 1. Read the source

List what it introduces: each element with its type and a definition in a sentence, and each
relationship between them or to what the model has. Keep to what the source says: what it only
implies is a question for the user, not an entry of the spec (a register keeps it as an entry
marked `inference`, for the person to decide: [pipeline.md](references/pipeline.md)). Note where
it is said: a decision record's IRI; the lines of a document, or the sentence to quote from it;
the part of a recording, from and to the second. The spec names that part, and the report shows
it ([spec-format.md](references/spec-format.md), *source*).

### 2. Look before adding

```bash
python3 <skill>/scripts/la-model resolve MODEL.trig "Order events" "Web shop" --type ApplicationComponent
```

Do it for every name, before the spec is written, or on the spec with `--from SPEC`: the model
may have the element under that name, under another name of it (`skos:altLabel`), under a close
one (with `--type`, also one of that type with a word more or less, "Stock figures" and "Stock",
or with most of its words, "account service" and "Customer accounts"), or as another type. Refer to what is there by its name in `from:` and `to:`, instead of
adding it again. `several` means the name needs the element's IRI; `close` and a name the model
has for another type are questions: the same thing, modelled or named otherwise, or another
thing? Ask. `resolve` decides nothing. `la-model inventory MODEL.trig` shows the types the model
uses and its folders.

### 3. Write the spec

Write it in the work directory: a one-off input, not a record. The format is in
[spec-format.md](references/spec-format.md); [the example](assets/examples/order-events.yaml)
runs against linked-archi-view's example model. Give `source:` for the change, or per entry. A
type is the metamodel's name for it (`ApplicationComponent`), with a prefix
(`am4:ApplicationComponent`), or a specialization the model declares: `la-model types MODEL`
lists them.

### 4. Dry run

```bash
python3 <skill>/scripts/la-model add MODEL.trig .cache/model-work/spec.yaml --outdir .cache/model-work
```

Read the report. Fix every **problem** in the spec: nothing is written while one remains. Each
problem and warning starts with the entries it is about (`element 2`, `relationship 1`), what
`la-gram-git check` finds too; `add-model-report.json` in the work directory lists them with
their `entries`, for a program to read (`--json` prints it).

- **A duplicate:** the model has an element of that type and name, or a relationship of that
  type between the same two elements. Refer to it by name instead. Set `duplicate: true` only
  when the source means another one, and say so.
- **A type of another metamodel:** the message names it. Choose a type of the model's
  metamodels, or ask; never change the metamodels the model conforms to so that a type fits.
- **`la-gram-git check` fails on what the change adds**, as it does for a relationship the
  metamodel does not allow between the two types: the source means another relationship, or the
  entry is wrong. Change the type, or leave the relationship out and name it to the user.

Treat warnings as decisions: an element named as one of another type, entries without a source
(ask what they come from), a model without a drawing, and what `la-gram-git check` finds in the
result that the model did not have, such as an application without an owner. That advice is for
the person who reviews the model: never add what the source does not say to make it go away.
Name it to the user.

Change only what a problem names, twice at most. After two attempts at the same problem, stop
and report it, with what was tried.

### 5. Write and verify

```bash
python3 <skill>/scripts/la-model add MODEL.trig .cache/model-work/spec.yaml --outdir .cache/model-work --write
git -C <model-repository> diff --stat
```

The report must say `unexpected removals 0; unexpected additions 0; missing 0` and
`la-gram-git check: passed` (or, for a model that failed it before, no new failure). `add` marks
what it adds `arch:approvalState arch:Proposed` and `prov:wasDerivedFrom` its sources, and records
the edit as la-gram records its own: each concept it changes gets `dcterms:modified` and
`prov:wasGeneratedBy` an activity of `linked-archi-model` at its version, so la-gram's provenance
panel shows when it changed and with what
([model-serialization.md](references/model-serialization.md)). If the model's repository names an
IRI for you (in its `AGENTS.md`, say), pass it as `--agent IRI`: the record names it beside the
skill, and what the edit adds is attributed to it (`prov:wasAttributedTo`). Never make one up.
Delete the spec with the work directory.

### 6. Hand off

Follow [modeller-round-trip.md](references/modeller-round-trip.md): the user commits and pushes,
confirms the push landed, reloads the model in la-gram before saving from it, and reviews what is
Proposed. Do not commit or push unless asked. When the model had no drawing, draw a view of what
was added with linked-archi-view before the model is opened in la-gram, or say that la-gram will
place every element in a grid.

## A new model

```bash
python3 <skill>/scripts/la-model new models/acme-depot.trig --name "Acme depot" \
    --namespace https://example.org/acme/depot/ --outdir .cache/model-work
```

It writes what la-gram writes for a new model: the model with its name, namespace and prefix,
the metamodels it conforms to (ArchiMate 4 unless `--metamodel` names others), and an empty first
diagram, *Default View*. The file is checked as `add` checks one. Ask for the model's namespace:
without `--namespace`, one is minted under `https://example.org/`, as la-gram mints one, and it is
in every IRI of the model from then on. Then `add` to it.

## A long text: the register

When the source is long, do not write one spec from it. Follow [pipeline.md](references/pipeline.md):
the text is cut into segments, read in parts (by agents of their own when the host can start
them), and what each part names goes into one register with its quotes
([register.md](references/register.md)). Commands locate the quotes, look the names up and check
the register; the person says, from `review.md`, what each entry is; then `register spec` writes
the specs, and `add` and la-view's `add` run them as above. What the text says goes is marked
`removed`: the specs add nothing for it, and the person removes it in la-gram.

```bash
python3 <skill>/scripts/la-model register init MODEL.trig .cache/model-work/run-1/register.json \
    --source notes/review.txt https://example.org/acme/meetings/2026-12-09-order-review.txt
python3 <skill>/scripts/la-model register check MODEL.trig .cache/model-work/run-1/register.json
```

A binding is the person's: never bind an entry because a name matched, or make one new because
nothing did.

## Output format

```markdown
Added <n> elements and <m> relationships to <model file>, from <source>.

| Added | Type | Name, or from → to |
|---|---|---|
| element | Application Component | Order events |
| relationship | Flow | Web shop → Order events |

<marked Proposed, for review in la-gram; attributed to the agent, when given>
<referred to, not added: what the model had already>
<left out, and why: what the source only implies, a relationship refused>
<for the reviewer: what la-gram-git check found in the result that the model did not have>
<verified: the report's triples line, la-gram-git check; not verified: opening it in la-gram>
<next step: review, commit, push, reload in la-gram — not done unless asked>
```

## Quality checks

- [ ] Every entry comes from the source named in the spec; an entry without one was asked about
- [ ] `resolve` was run for every name; what the model has is referred to, not added again
- [ ] `duplicate: true` only where the source means another one, and the user was told so
- [ ] Every type is of a metamodel the model conforms to; the model's metamodels were not changed
- [ ] Report: `unexpected removals 0; unexpected additions 0; missing 0`
- [ ] `la-gram-git check: passed`, or no failure the model did not have
- [ ] The findings la-gram-git lists that the model did not have are named to the user; nothing
      beyond the source was added to make them go away
- [ ] What was added is named to the user as Proposed, for review in la-gram
- [ ] A model without a drawing: a view drawn, or the grid layout named
- [ ] No problem worked on more than twice; one left is reported with what was tried
- [ ] The spec only in the work directory, and the directory deleted
- [ ] A long text: every binding in the register is the person's, and `register check` reported
      nothing open before `register spec`
