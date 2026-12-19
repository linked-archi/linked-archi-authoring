# linked-archi-authoring

Agent Skills for writing [Linked.Archi](https://meta.linked.archi) architecture models in the
form the [la-gram](https://app.linked.archi/la-gram/) modeller reads and writes, so that a
model an agent changed opens in la-gram, and `git diff` shows the change and nothing else.

**linked-archi-view** adds a diagram to a model file. The agent picks the elements and
relationships, places the boxes, and writes a short spec:

```yaml
view: {label: Order data flow, folder: Data flows}
nodes:
  web-shop: {label: Web shop, x: 40, y: 160}
  order:    {label: Order, x: 240, y: 160}
  payments: {label: Payments, x: 440, y: 60}
links:
  - {from: web-shop, to: order, type: WriteAccess}
  - {from: payments, to: order, type: ReadAccess, create: {derivedFrom: auto}}
```

A box given no `x` and `y` is placed by the skill, in rows by the metamodel's layers: business
above application above technology. `la-view add` finds each element by name, routes the lines
around the boxes, checks the view, draws a PNG preview, and writes the model in la-gram's form:
names in la-gram's layout, the file laid out by `la-gram-git fix`, compared triple by triple
with the planned change, and validated by `la-gram-git check` as la-gram validates it; the
report lists what that finds in the result and not in the model. Until it is given `--write`,
the model is not touched. A line whose
relationship does not exist yet can add it, marked `prov:wasDerivedFrom` the relationships it
stands for and Proposed, for a person to approve. The edit is recorded as la-gram records its
own, so la-gram shows what changed when, and with which tool.

The same command draws any view to PNG (`render`), lists a model's views (`inventory`), checks
a model's integrity (`check`), and repairs `rdf:reifies` left behind by a namespace change
(`fix-reifies`). The skill's [SKILL.md](skills/linked-archi-view/SKILL.md) says how an agent
uses it, and [spec-format.md](skills/linked-archi-view/references/spec-format.md) how a view is
written.

**linked-archi-model** adds elements and relationships to a model file, from what a source
says: a decision record, a document, a meeting. The agent asks first what each name could mean
in the model (`la-model resolve`), and writes a spec:

```yaml
source: https://example.org/acme/decisions/ADR-7
elements:
  - {name: Order events, type: ApplicationComponent}
relationships:
  - {type: Flow, from: Web shop, to: Order events}
```

`la-model add` checks each type against the metamodels the model conforms to and finds each end
by name. It refuses an element of a type and name the model has, and a second relationship of a
type between the same two elements, unless the spec says another is meant. Everything it adds
is marked Proposed and `prov:wasDerivedFrom` its source, for a person to review in la-gram: a
document, or the part of it where it is said, by its lines, a quote or the minutes of a
recording. It is written and checked as `la-view add` writes and checks a view. Both commands
name the entry of the spec each problem is about, and save their report as JSON too.
`la-model new` starts a model file as la-gram starts one.

A text too long for one spec, such as an hour's transcript or a set of decision records, is read
in parts into a register (`la-model register`): each thing the text names, with the quotes that
say it, the lines of each quote found by a command, and every line accounted for. A person says
from a review sheet what each entry is: an element of the model, a new one, or nothing for the
model. Only then are the specs written, for `la-model add` and `la-view add` to run. The skill's
[SKILL.md](skills/linked-archi-model/SKILL.md) says how an agent uses it, and
[pipeline.md](skills/linked-archi-model/references/pipeline.md) how a long text is read.

The metamodel a model conforms to can be designed with an agent too:
[linked-archi-metamodelling](https://github.com/linked-archi/linked-archi-metamodelling) drafts it
as a Metamodel Studio project, for a person to fine-tune in the studio.

## Install

With [APM](https://microsoft.github.io/apm/), from the project that will use the skills:

```bash
apm install linked-archi/linked-archi-authoring#v0.4.3
apm install /absolute/path/to/linked-archi-authoring   # a local clone
```

The tag pins a release; without it, APM installs `main` as it is. The
[CHANGELOG](CHANGELOG.md) says what each release changed.

Or link the skills into an agent's skills folder from a clone:

```bash
make install-local SKILLS_DIR=~/.claude/skills
```

The skills need:

- Python 3.10 or newer, with pyoxigraph 0.5 and PyYAML: `pip install pyoxigraph PyYAML`;
- Node.js 20 or newer for [la-gram-git](https://www.npmjs.com/package/@linked.archi/la-gram-git):
  `npm install --global @linked.archi/la-gram-git@0`, or nothing, and the skills run its 0.x
  releases through `npx`;
- Chrome or Chromium for linked-archi-view's PNG previews; without one, previews are SVG.

`la-view doctor` and `la-model doctor` show what they found.

## Try it

On a copy of the example model, from a clone:

```bash
S=skills/linked-archi-view
mkdir -p .cache/try && cp $S/assets/examples/acme-shop.trig .cache/try/
$S/scripts/la-view inventory .cache/try/acme-shop.trig
$S/scripts/la-view add .cache/try/acme-shop.trig $S/assets/examples/order-data-flow.yaml \
    --outdir .cache/view-work
```

`.cache/view-work/` now holds the preview, `order-data-flow.png`, the report,
`add-view-report.txt` and its JSON twin, and the checked file. Run the same `add` with
`--write` to change the model.

The same copy takes what an example decision adds:

```bash
M=skills/linked-archi-model
$M/scripts/la-model resolve .cache/try/acme-shop.trig --from $M/assets/examples/order-events.yaml
$M/scripts/la-model add .cache/try/acme-shop.trig $M/assets/examples/order-events.yaml \
    --outdir .cache/model-work
```

`resolve` says, for each name of the spec, what the model could mean by it: `Web shop` and
`Order` are there; `Order events` only comes close to `Order`, a data object, and
`Publish order changes` to nothing.

The report, `.cache/model-work/add-model-report.txt`, lists what would be added and what
la-gram-git's check finds in the result that the model did not have.

## Working on it

`make check` validates the skills and runs the tests. [AGENTS.md](AGENTS.md) has the rules for
changing the package.

The documentation of the latest release is published at
<https://linked-archi.github.io/linked-archi-authoring/>. Its pages are this README, each skill's
`SKILL.md` and references, and the CHANGELOG; `make docs` builds them into `out/docs-site/`.

## License

Apache-2.0. See [NOTICE](NOTICE) for what is derived from the Linked.Archi ontologies.
