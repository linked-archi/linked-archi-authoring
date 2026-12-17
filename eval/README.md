# The evaluation of the register

How well a run of [the pipeline](../skills/linked-archi-model/references/pipeline.md) turns a
text into a register: what the extracting agents find and how they type it, how `register review`
ranks the model's elements, and how much is left for the person to answer. The texts are
invented, about the Acme example model
([acme-shop.trig](../skills/linked-archi-view/assets/examples/acme-shop.trig)), and each says
what a careful reader makes of it. Nothing here is installed with the skills.

`evaluate.py` runs no agent: whoever evaluates runs the agents, on the folder it prepares, and
then scores the register they leave.

## The cases

| Case | What it asks of a reader |
|---|---|
| `01-several-names` | one element, called by three names |
| `02-one-name-two-elements` | two elements of the model share a name: the name alone binds neither (`model.yaml` adds them first) |
| `03-a-correction` | a speaker corrects a name: the corrected one is not meant |
| `04-considered-and-dropped` | a service considered and dropped: left out |
| `05-a-negation` | a call no longer made: the model's relationship, marked `removed`, for a person to remove in la-gram |
| `06-a-hypothetical` | "if we ever build…": left out |
| `07-a-type-in-doubt` | a component or an interface: the type, and the other considered |
| `08-an-implied-relationship` | a flow the text implies: `origin: inference` |
| `09-people-and-teams` | a team and a person: left out |
| `10-another-models-element` | an element another team models: left out |
| `documents` | two decision records and a design note: three sources, some 350 words |
| `meeting` | a review meeting's transcript, some 1,400 words: all of the above in one text |
| `long-meeting` | a quarterly review's transcript, some 8,000 words in four segments, on a model of 34 elements (`model.yaml` adds 22 to the example): all of the above, with what the text removes and the views it asks for |

## A case

`case.yaml` has:

- `title`;
- `sources`: each text's `file` and `iri`, in order: the register calls them `s1`, `s2`, …;
- `model_spec`, if the case needs more of the model: a `la-model add` spec applied to the example
  model before the run, whose `key`s name its elements in the bindings below;
- `expected`:
  - `elements`: `name`, `names` (every other name the text uses), `type`, `types_considered`,
    `binding` (`new`; `existing`, the model's element of the name and type; or
    `{existing: KEY}`), `removed: true` when the text says it goes, `quotes`;
  - `relationships`: `type`, `from` and `to` (elements' names), `binding` (`new` or
    `existing`), `origin: inference` when the text only implies it, `removed: true` when the text
    says it goes, `quotes`;
  - `left_out`: `name`, `reason`, `quotes`;
  - `views`: `name`, the elements it `shows`, and `quotes` where the text asks for it.

A quote is its text, of the first source, or `{source: s2, quote: …}`. Each must be found once in
its text, as `register locate` finds it.

## A run

```bash
python3 eval/evaluate.py prepare eval/cases/meeting RUN
# the run: references/pipeline.md, steps 2 to 6, in RUN/work, on its register.json and acme-shop.trig
python3 eval/evaluate.py score eval/cases/meeting RUN    # what the agents extracted
python3 eval/evaluate.py answer eval/cases/meeting RUN   # the person's answers, as the case gives them
python3 eval/evaluate.py score eval/cases/meeting RUN    # and the whole run
```

`RUN` is a new folder outside the repository. **prepare** makes `RUN/work`, the agents' folder: it
copies the example model there and applies the case's `model_spec`, copies the texts into
`RUN/work/texts/`, and starts the register with the case's IRIs. Beside it, it writes
`RUN/prepared.json`: the IRI of each of the case's elements and relationships the model has. Give
the agents `RUN/work` and the pipeline's brief, never `case.yaml` or what else is in `RUN`: they say
what is expected.

**answer** is the person, answering as the case says: entries that are one thing made one
(`--same`), what is still marked possibly one thing kept two (`--not-same`), an element of the
case's that the agents wrote only as left out modelled (`--existing IRI`, or `--new --type
TYPE`), the list of the same name and type accepted (`--exact`), every other element decided, and
a binding by rule that the case disagrees with corrected. An entry the case does not have is left
out, unless the model has it: an element of its name and type, or a relationship of its type
between its ends. Such an entry adds nothing, and stands, bound to the model's or left out; so
does a relationship the model has, marked `removed`, with an end the case removes, which goes
with that element. A relationship is answered only when the case's differs from what `register spec` would make of it: new, once its
ends are decided, unless the model has it or the text only implies it (`--new` then, when the case
adds it). An entry marked `removed` that the case adds as new
loses the mark, as a person would take it out, before it is bound. It keeps the register as the agents left it in
`RUN/register.extracted.json`, and its answers in `RUN/answers.json`. A person may answer
instead, with `register bind`.

**oracle** makes the register the case describes, with the commands: its entries imported and
located, every other line said to hold nothing to record, its views proposed, then answered. It
must be ready for `register spec` and score in full: `tests/test_eval.py` runs it on every case.

**score** prints the comparison and writes it to `RUN/score.json`:

| Measure | Counts |
|---|---|
| elements | the case's elements an entry is, by any of its names (recall), and the entries that are one of them (precision); an entry for what the case leaves out counts against it; several entries for one element; the extras, apart from those the model has, which add nothing; the case's elements written as left out |
| types | the entry's type is the case's; for a type in doubt, the case's type and those it considered all weighed |
| relationships | an entry of the type between the same elements; one of another type is listed apart, and so are the extras the model has; one the model has, marked `removed`, with an end the case removes, counts neither way |
| left out | a left-out entry of the case's name, or whose quotes share four words in a row with the case's |
| removals | what the case says goes, marked `removed` by an entry that is it; entries marked `removed` that the case does not remove, but for the model's relationships of an element it removes |
| quotes, lines | quotes located; lines with text not accounted for |
| views | the view of the name, or the one showing at least half of it, and how much of it it shows; of those the text asks for, how many were proposed with a quote |
| candidates | the model's element listed first, or among the first five, by `register review` |
| bindings | as the case says; by rule; bound before the person answered |
| answers | how many the person gave, for how many entries; how many corrected a binding by rule of the case's entries, and how many undid one of an entry the case does not have |
| check | whether `register check` finds the register ready |

Elements, types, relationships, left-out entries and removals are scored from `register.extracted.json` when
`answer` kept it, so that the person's answers do not hide what the agents found; the rest from
`register.json`.

## A new case

A folder in `cases/` with its text, invented (Acme, `example.org`), and its `case.yaml`; then
`make check`, whose `tests/test_eval.py` finds each quote once and scores the oracle in full.
