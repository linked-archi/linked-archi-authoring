# linked-archi-authoring

Agent Skills for writing [Linked.Archi](https://meta.linked.archi) architecture models in the
form the [la-gram](https://app.linked.archi/la-gram/) modeller reads and writes, so that a
model an agent changed opens in la-gram, and `git diff` shows the change and nothing else.

The first skill, **linked-archi-view**, adds a diagram to a model file. The agent picks the
elements and relationships, places the boxes, and writes a short spec:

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

`la-view add` finds each element by name, routes the lines, checks the view, draws a PNG
preview, and writes the model in la-gram's form: names in la-gram's layout, the file laid out
by `la-gram-git fix`, compared triple by triple with the planned change, and validated by
`la-gram-git check` as la-gram validates it; the report lists what that finds in the result and
not in the model. Until it is given `--write`, the model is not touched. A line whose
relationship does not exist yet can add it, marked `prov:wasDerivedFrom` the relationships it
stands for and Proposed, for a person to approve. The edit is recorded as la-gram records its
own, so la-gram shows what changed when, and with which tool.

The same command draws any view to PNG (`render`), lists a model's views (`inventory`), checks
a model's integrity (`check`), and repairs `rdf:reifies` left behind by a namespace change
(`fix-reifies`). The skill's [SKILL.md](skills/linked-archi-view/SKILL.md) says how an agent
uses it, and its [references](skills/linked-archi-view/references/) say how a view is
written.

## Install

With [APM](https://microsoft.github.io/apm/), from the project that will use the skill:

```bash
apm install linked-archi/linked-archi-authoring#v0.1.0
apm install /absolute/path/to/linked-archi-authoring   # a local clone
```

The tag pins a release; without it, APM installs `main` as it is. The
[CHANGELOG](CHANGELOG.md) says what each release changed.

Or link the skill into an agent's skills folder from a clone:

```bash
make install-local SKILLS_DIR=~/.claude/skills
```

The skill needs:

- Python 3.10 or newer, with pyoxigraph 0.5 and PyYAML: `pip install pyoxigraph PyYAML`;
- Node.js 20 or newer for [la-gram-git](https://www.npmjs.com/package/@linked.archi/la-gram-git):
  `npm install --global @linked.archi/la-gram-git@0`, or nothing, and the skill runs its 0.x
  releases through `npx`;
- Chrome or Chromium for PNG previews; without one, previews are SVG.

`la-view doctor` shows what it found.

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
`add-view-report.txt`, and the checked file. Run the same `add` with `--write` to change the
model.

## Working on it

`make check` validates the skills and runs the tests. [AGENTS.md](AGENTS.md) has the rules for
changing the package.

## License

Apache-2.0. See [NOTICE](NOTICE) for what is derived from the Linked.Archi ontologies.
