# From a long text to the model: the run

For a text too long to read and model in one go: a meeting's transcript, its minutes, a set of
decision records and design notes. Agents read it in parts and quote what it names; commands
count, look up, check and write; a person says what each thing is before anything is written.
The file is [the register](register.md).

## Who does what

- **The coordinator**, one agent: owns the run's folder and the register; cuts the work, starts
  the extracting agents, adds their findings, makes entries one, runs every command, and asks
  the person.
- **Extracting agents**, one per segment, in parallel when the host can start agents; otherwise
  the coordinator reads the segments one after another. Each reads its own segment only and
  writes its own candidates file. It may run `la-model resolve` and `la-model inventory`, which
  only read.
- **The commands**: everything that counts lines, looks names up, checks or writes.
- **The person**: what each entry is, and later, approving in la-gram what was added.

No agent writes Turtle, gives a quote's lines or offsets (`locate` finds them), or writes an IRI it
made up. Only `la-model add` and `la-view add`, run on the specs `register spec` writes, change the
model.

## The run's folder

In the work folder, never in the model's repository:

```
.cache/model-work/run-<id>/
  register.json           the coordinator's
  segments.json           the parts each agent reads
  candidates/<seg>.json   one per extracting agent
  resolve.json, review.md for the person; the answers go back into register.json
  model-spec.yaml, view-<name>.yaml
  model/, view-<name>/    the dry runs: their reports and checked files
```

## The steps

`la-model` is `python3 <skill>/scripts/la-model`; `la-view` is linked-archi-view's command.

**1. Start.** One source per file, each with its IRI: ask for it, never make one up.

```bash
la-model register init MODEL.trig .cache/model-work/run-1/register.json \
    --source notes/2026-12-09-order-review.txt https://example.org/acme/meetings/2026-12-09-order-review.txt
```

**2. Segment.** `la-model register segment REGISTER` writes `segments.json`: parts of about 2,000
words cut at speaker turns or paragraphs, each sharing a turn with the one before. A text of a
few hundred lines is one segment: read it yourself.

**3. Extract.** Make the folder `candidates/`. Give each agent its segment (the file, the
lines), the brief below, and what the model conforms to: `la-model inventory MODEL` shows it,
and the types the model has. Every type of the metamodels is in this skill's tables, by IRI:
element types in `assets/element-types.json` (`types`; `metamodels` gives each metamodel's
namespaces), relationship types in `assets/relationship-forms.json` (`classes`).
`la-model resolve MODEL NAME --type TYPE` refuses a type the model's metamodels do not have.
Each agent writes `candidates/<segment>.json`.

**4. Add, then locate.**

```bash
la-model register import REGISTER .cache/model-work/run-1/candidates/*.json
la-model register locate REGISTER
```

A file with a problem is refused with the others: send it back to its agent. A quote `locate`
cannot place goes back to its segment's agent, with the closest line or the places it is found:
the agent quotes it as written, or quotes more. Run `locate` again until nothing is sent back.

**5. Consolidate.** One entry for each thing, keeping every name it is called:

- entries of one name and type are one thing: `la-model register bind MODEL REGISTER ID --same OTHER`
  (`import` names them);
- two names for one thing are one entry only where the text says so ("the event feed, that is,
  Order events") or a speaker refers back; otherwise mark both `possibly_same_as`, for the person;
- a correction ("not the warehouse system, the stock service") keeps the corrected entry, and the
  other only if the text still means it;
- a type in doubt keeps the others in `types_considered`;
- making elements one can leave two relationships of one type between the same ends: `check`
  names them, to make one too (`--same`);
- propose views in `views`: one for each view the text asks for, else each question it answers, or
  each topic.

What has no command is written into `register.json` itself: `possibly_same_as` on both entries, and
`views` (`{"name": …, "entries": [ids]}`).

Then `la-model register check MODEL REGISTER` until it reports no problem; what is open is for the
next step.

**6. Review.** `la-model register review MODEL REGISTER` writes `review.md`. Show it to the person,
or ask its questions in turn:

1. accept the list of the same name and type? Then `bind --exact`;
2. each entry to decide: which candidate, new, or left out and why;
3. each pair possibly one thing: `--same` or `--not-same`;
4. the relationships to add: each is added once its ends are decided, unless the person leaves it
   out;
5. the views proposed: keep, change or drop;
6. lines not accounted for: what they are.

Write each answer with `la-model register bind`, then `check` again. Bind only what the person
said; a lookup that finds nothing makes nothing new by itself.

**7. Specs, and a dry run.**

```bash
la-model register spec MODEL REGISTER
la-model add MODEL REGISTER_DIR/model-spec.yaml --outdir REGISTER_DIR/model
la-model register spec MODEL REGISTER --added REGISTER_DIR/model/add-model-report.json
la-view add REGISTER_DIR/model/<model>.new.trig REGISTER_DIR/view-<name>.yaml --outdir REGISTER_DIR/view-<name>
```

`register spec` prints these with the run's paths: each view is drawn on the result of the one
before, the first on the dry run's. A problem in `la-model add` or `la-view add` names its entry,
whose `key` is the register's id: fix the register, not the spec, and write the specs again.
What `la-gram-git check` finds in the result is for the person, as in `la-model add` (SKILL.md, 4).

**8. Write, on a branch.** Run the last `la-view add` again with `--out MODEL`; with no view, run
`la-model add` again with `--write`. Then hand off as for any change: the person commits, opens a
pull request, and approves or removes in la-gram what is Proposed. Keep the register until the
pull request is merged: it says what each addition was derived from and who decided what. Offer
to attach it to the pull request; it is not written to the model.

## The extracting agent's brief

> Read lines A to B of FILE, a part of a text about the model MODEL (it conforms to METAMODELS).
> Write `candidates/SEG.json`: `{"segment": "SEG", "entries": [...], "coverage": [...]}`.
>
> - An `element` entry for each element of architecture the text says something about: one it
>   adds, changes, removes or relates to another, also one the model already has, and also where
>   the text says how things are today (a decision record's context): the person binds it to the
>   model's. One named in passing, of which it says nothing, needs none. A process, a function or
>   a service only where the text names one, not for every verb. Give its `name` as the text names
>   it most clearly, every other name it uses (`names`), a `type` as the metamodel names it (with
>   `types_considered` when in doubt, each a type of the metamodel too), a `definition` when the
>   text says what it is.
> - Ask `la-model resolve MODEL NAME --type TYPE` about a name when it helps choose a name or a
>   type. When it finds the model's element of the name and type, name the entry as the model does
>   and keep the text's words in `names`: the person is asked about it in the list of the same
>   name and type. Do not decide whether the model has it.
> - A `relationship` entry for each relationship the text states between them, the model's too,
>   `from` and `to` the ids of element entries. One the text only implies has `origin: inference`;
>   the type is yours to choose either way, and choosing it is no inference.
> - A `left-out` entry, with a `reason`, for each person or team the text gives a part in what it
>   describes (an owner: a person adds ownership in la-gram; who builds or runs something); a
>   meeting's actions and decisions, for its record; what was considered and dropped; a
>   hypothetical; and what the text says is removed or no longer done (the commands add and never
>   remove: "a removal, for a person to make in la-gram"). Who speaks, attends, writes or decides
>   is the text's own record: `no-record`.
> - Every entry with its quotes: `{"source": "s1", "quote": "…", "origin": "source-explicit"}`,
>   the words as written, enough to be found once. No line numbers, no IRIs.
> - Ids of your own: `SEG.e1`, `SEG.r1`, `SEG.x1`.
> - `coverage`: the lines you read that no quote uses, by the numbers of the numbered text
>   (`cat -n FILE`): `"no-record"` for what names no architecture (greetings, the room, who
>   speaks next, who decided); `"omitted"`, with a `reason`, for what the text says that the model
>   does not record (a question answered later, an opinion, a reason for a change, a negation that
>   changes nothing, a view asked for: the coordinator proposes it); `"unresolved"` for what you
>   cannot tell.
>
> For example, of lines 40 to 60 of a depot's meeting:
>
> ```json
> {"segment": "s1-2",
>  "entries": [
>   {"id": "s1-2.e1", "kind": "element", "name": "Parcel tracker", "names": ["the tracking API"],
>    "type": "ApplicationComponent", "types_considered": ["ApplicationInterface"],
>    "evidence": [{"source": "s1", "quote": "the tracking API, the parcel tracker as we call it now",
>                  "origin": "source-explicit"}]},
>   {"id": "s1-2.r1", "kind": "relationship", "type": "Flow", "from": "s1-2.e1", "to": "s1-2.e2",
>    "evidence": [{"source": "s1", "quote": "the courier app gets every scan from it",
>                  "origin": "source-explicit"}]},
>   {"id": "s1-2.x1", "kind": "left-out", "name": "Depot team", "reason": "a team: it runs the parcel tracker",
>    "evidence": [{"source": "s1", "quote": "the depot team will run it", "origin": "source-explicit"}]}],
>  "coverage": [{"source": "s1", "lines": [41, 43], "status": "no-record"},
>               {"source": "s1", "lines": [57, 57], "status": "omitted",
>                "reason": "a question, answered in the next turn"}]}
> ```
>
> (`s1-2.e2`, the courier app, is another entry of the file, not shown.)

## Sizes to start from

- A one-hour meeting is some 8,000 to 9,000 words: four or five segments.
- A segment of about 2,000 words leaves an agent room for the text, the model's types and its
  lookups.
- A large model's names are not handed to the agents: they ask `resolve` about the names they
  read.

## Quality checks

- [ ] Every source has an IRI the person gave, and its file was not changed during the run
- [ ] Every quote located; every line with text accounted for
- [ ] `register check`: no problem, nothing open, before `register spec`
- [ ] Every binding is the person's, or `rule` for a list the person accepted
- [ ] What is left out says why; nothing the text only implies was added as stated
- [ ] The dry runs passed `la-gram-git check`; their findings named to the person
- [ ] The register kept until the merge, attached if the person wants it; then the work folder deleted
