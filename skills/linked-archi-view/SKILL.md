---
name: linked-archi-view
description: Add a diagram (view) to a Linked.Archi model file as la-gram writes it - boxes, nesting and lines with orthogonal routes, from a short YAML spec, the boxes placed by hand or in rows by the metamodel's layers - with a PNG preview and checks before anything is written. Also adds the relationships a view needs (application-level access lifted from the functions assigned to an application, marked prov:wasDerivedFrom), fills an empty diagram, draws any view to PNG, lists a model's views, checks a model's integrity, and repairs rdf:reifies left behind by a namespace change. Use for "draw these elements as a view", "add a diagram to the model", "show me view X", "which views are empty", "check the model file".
license: Apache-2.0
compatibility: Needs Python 3.10 or newer with pyoxigraph 0.5 (RDF 1.2), PyYAML for YAML specs, and la-gram-git from npm (Node.js 20 or newer) to write a file in la-gram's form. Chrome or Chromium gives PNG previews, SVG otherwise. Reads and writes .trig and .ttl model files; nothing is fetched at run time except la-gram-git through npx.
metadata:
  author: linked-archi
  version: "0.4.2"
  homepage: https://meta.linked.archi
allowed-tools: Read Bash(python3:*)
---

# Adding a view to a Linked.Archi model

Turn a question about the model into a diagram in the model file, safely: dry run, preview,
checks, then write. The file comes out as la-gram's *Save* writes it, so `git diff` shows the
view and the record of the edit, as la-gram keeps one, and nothing else; la-gram opens it.

## Invocation and companions

Owner command: `la-view`. Resolution order, first hit wins:

1. `la-view` on `PATH`;
2. `$LINKED_ARCHI_SKILLS_DIR/linked-archi-view/scripts/la-view`;
3. `scripts/la-view` in this skill's directory.

Run it as `python3 <path>/la-view …`. Run `la-view doctor` when anything is unresolved: it prints
the Python and pyoxigraph it runs with, how it finds `la-gram-git`, and the browser for previews.

Never search the filesystem for skills, scripts or model files, and never search from `/` or
`$HOME`. Work on the model file the user names; if the command cannot be resolved, report the
missing piece and stop.

`la-gram-git` is resolved by `$LA_GRAM_GIT` (a command, e.g. `node /path/la-gram-git.js`; a relative
path is taken from where `la-view` runs), then
`la-gram-git` on `PATH`, then `npx --yes @linked.archi/la-gram-git@0`, the release the skill reads
(network on first use; set `LA_GRAM_GIT_NPX=0` to forbid it). Without it, `add` refuses to write unless given `--no-fix`.

Optional companions: `linked-archi-query` (the linked-archi-apm package) to decide what a view
shows with tested questions over the model; `linked-archi-model`, of this package, to say what a
name means in the model (`la-model resolve`) and to add what the model lacks.

## When to use it, and when not

- "Draw X as a flow", "a diagram with all those elements", "add a view", "fill the empty view".
- "Show me view X" when la-gram is not at hand: `la-view render`.
- "Which views are there, which are empty?": `la-view inventory`. "Is the model sound?": `la-view check`.
- A validation error about `rdf:reifies` after a namespace change: `la-view fix-reifies`.

Not for: changing a view that is already drawn (move boxes in la-gram), PlantUML, BPMN or C4
diagrams, and deciding what a relationship type means.

## Commands

| Command | Does |
|---|---|
| `la-view add MODEL SPEC --outdir DIR [--write \| --out F] [--agent IRI] [--json]` | resolve, place, route, check, write, verify, preview, record the edit. A dry run unless `--write` or `--out`. The report is saved as text and as JSON; `--json` prints the JSON |
| `la-view render MODEL --outdir DIR (--label L \| --view IRI \| --all)` | SVG and PNG of views, from the RDF alone |
| `la-view inventory MODEL` | every view: kind, viewpoint, boxes, lines, members |
| `la-view check MODEL [-o REPORT.md]` | integrity errors and modelling warnings |
| `la-view fix-reifies MODEL --outdir DIR [--write \| --out F]` | make each `rdf:reifies` name its relationship's own ends |
| `la-view doctor` | what the command runs with |

Keep `--outdir` inside the workspace (e.g. `.cache/view-work`), never in the model's repository,
and delete it when done.

## Process

### 1. Choose the content with a query

List the elements and the relationship each line stands for, from a query whose results you
show. Run `la-view inventory MODEL` too: it shows whether a suitable empty diagram exists.

### 2. Check that it fits before drawing

- **Viewpoint:** set one only if every box fits it. Prefer a view without a viewpoint over one
  that breaks its viewpoint, and say why.
- **Relationships:** every line is a relationship of the model. When the picture needs one that
  does not exist — application-level access where only the application's functions access the
  data — use `create: {derivedFrom: auto}` (ArchiMate's DR3, from relationships the model
  states), and tell the user the model changes, not only a view
  ([view-serialization.md](references/view-serialization.md), *Relationships a view adds*). Every
  relationship `create` adds is marked `arch:approvalState arch:Proposed`: a person approves it.
  Give `source:` for what they come from, when a document or a meeting asked for the view: a
  part of it can be named by its lines, a quote or a time
  ([spec-format.md](references/spec-format.md), *source*).
- **Names:** a box's `label` is matched as la-model matches a name. When unsure what a name
  means in the model and linked-archi-model is installed, run `la-model resolve MODEL --from SPEC`
  before the dry run: it lists, for each box, the elements it could be.
- **Nesting:** nest only where a structural relationship exists (a function in its component).
- **One placement:** la-gram draws an element once in a view, and a relationship once.

### 3. Write the spec

Write it in the work directory: a one-off input, not a record of the view. The format is in
[spec-format.md](references/spec-format.md); [the example](assets/examples/order-data-flow.yaml)
runs against [an example model](assets/examples/acme-shop.trig). Lay the boxes out by
[layout-and-routing.md](references/layout-and-routing.md) before writing coordinates, or leave
out `x` and `y` for `add` to place the boxes in rows by the metamodel's layers (business above
application above technology), which suits a layered view and makes a first draft of any other.

### 4. Dry run, and look

```bash
python3 <skill>/scripts/la-view add MODEL.trig .cache/view-work/spec.yaml --outdir .cache/view-work
```

Read the report, open the PNG. Fix every **problem**: nothing is written while one remains,
and the PNG then shows the spec as it stands, the boxes and lines at fault in red. Each problem
and warning starts with the entries it is about (`box web-shop`, `link 3`, `view`), what
`la-gram-git check` finds too; `add-view-report.json` in the work directory lists them with
their `entries`, and every box's place, for a program to read (`--json` prints it). Treat
warnings as decisions: relationships alike, nesting without a relationship, a parent's name
space, a name la-gram would cut short, a drawing far from where la-gram opens a view, and what
la-gram's validation finds in the result that the model did not have, such as a box outside the
view's viewpoint. Keep crossings low. Repeat.

- **Fix the spec, not the model.** What the view brings, fix in the spec: drop the viewpoint,
  move or resize a box. What la-gram's validation advises is for the person who reviews the
  model: never change the model to make advice go away. Name what is left to the user.
- **Change only what a problem names, twice at most.** After two attempts at the same problem,
  stop and report it, with what was tried.

### 5. Write and verify

```bash
python3 <skill>/scripts/la-view add MODEL.trig .cache/view-work/spec.yaml --outdir .cache/view-work --write
git -C <model-repository> diff --stat
python3 <skill>/scripts/la-view check MODEL.trig
```

The report must say `unexpected removals 0; unexpected additions 0; missing 0`, every view check
0, and `la-gram-git check: passed` (or, for a model that failed it before, no new failure).
`la-gram-git check` validates the file as la-gram does, with the SHACL shapes of the model's
metamodels; its findings line counts what it reports without failing, before and after. A view
without a viewpoint adds one warning, which la-gram-git counts without naming.
`add` records the edit as la-gram records its own: each concept it changes gets `dcterms:modified`
and `prov:wasGeneratedBy` an activity of `linked-archi-view` at its version, so la-gram's
provenance panel shows when it changed and with what ([view-serialization.md](references/view-serialization.md),
*The record of an edit*). la-gram's next edit of the concept replaces the record; Git keeps the history.
If the model's repository names an IRI for you (in its `AGENTS.md`, say), pass it as `--agent IRI`:
the record names it beside the skill, and what the edit makes, the view and the relationships, is
attributed to it (`prov:wasAttributedTo`), which stays when la-gram replaces the record. Never make
one up.
Delete the spec with the work directory: once someone moves a box in la-gram a saved spec is
stale, and the model's RDF is the only record of the view.

### 6. Hand off

Follow [modeller-round-trip.md](references/modeller-round-trip.md): the user commits and pushes,
confirms the push landed, and reloads the model in la-gram before saving from it. Do not commit
or push unless asked.

## A view that exists: read the RDF

To see a view, read it from the model file — `render --label NAME`, `inventory`, `check` — never
from a spec, saved or remembered. `add` makes a view or fills an empty diagram; it does not
change a drawn one.

## Repairs

- **`rdf:reifies` names other IRIs than the relationship's ends** (after a namespace change made
  by a tool that missed triple terms): `la-view fix-reifies MODEL --outdir DIR`, then `--write`.
  It changes only those statements. la-gram makes the same repair when it opens the file.
- **A merge conflict in a model file:** la-gram-git's merge driver merges by element
  ([modeller-round-trip.md](references/modeller-round-trip.md), *Merging*).

## Output format

```markdown
Added "<view name>" to <model file> (<n> boxes, <m> lines<, k relationships added>).

<what it shows: a short flow sketch or table>

<left out on purpose, and why>
<model changes beyond the view: relationships added, marked Proposed, what they derive from, caveats>
<verified: the report's triples line, the checks, la-gram-git check, the preview looked at;
 not verified: opening it in la-gram>
<next step: commit, push, reload in la-gram — not done unless asked>
```

## Quality checks

- [ ] The content comes from a query whose results were shown
- [ ] The viewpoint fits every box, or none is set
- [ ] The preview was looked at; no problems left; crossings kept low
- [ ] Report: `unexpected removals 0; unexpected additions 0; missing 0`; every view check 0
- [ ] `la-gram-git check: passed`, or no failure the model did not have
- [ ] Each finding la-gram-git lists that the model did not have is fixed in the spec, or named
      to the user; nothing in the model was changed to make advice go away
- [ ] No problem worked on more than twice; one left is reported with what was tried
- [ ] `la-view check`: 0 errors after the write
- [ ] Relationships added are named to the user as Proposed, with their caveats
- [ ] The spec only in the work directory, and the directory deleted
