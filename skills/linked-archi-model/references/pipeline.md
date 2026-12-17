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
  assignments/<seg>.md    each agent's brief, when the host starts the agents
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
words cut at speaker turns or paragraphs, each sharing a turn with the one before. A text it makes
one segment, some 2,000 words or fewer, you read yourself. Count words, not lines: a transcript's
line is a speaker's turn, and 400 lines can be 8,000 words.

**3. Extract.** Make the folder `candidates/`. Give each agent the brief below with its
placeholders filled: `SEG`, the segment's id; `FILE`, `A` and `B`, its file and lines; `SOURCE`,
its source's id; `TITLE`, the model's name, and `MODEL`, its file; `REGISTER`, the register's
file; `METAMODELS`, what the model conforms to. Write each command in full, `python3 <skill>/scripts/la-model …` with the paths: an agent
knows neither `la-model` nor the run's folder. Give it the types it may give too: `la-model types
MODEL` lists the element and relationship types of the metamodels the model conforms to, core's and
the model's own, as an entry names them. `la-model resolve MODEL NAME --type TYPE` refuses a type
the model's metamodels do not have. Each agent writes `candidates/<segment>.json` with its host's
own tool for writing files: the skill's `allowed-tools` pre-approves reading and `python3` only, and
the host's own rules say whether writing that file needs the person's leave. Then it checks the file
with `la-model register check MODEL REGISTER --candidates candidates/<segment>.json`, which writes
nothing, and corrects it until the check finds nothing to correct.

When the host starts the agents rather than you, write each brief to `assignments/<segment>.md`,
for the host to hand over with the skill's folder. Ask each agent to reply with the file it wrote,
how many entries, views and coverage ranges it holds, whether its check found nothing to correct,
what it marked `unresolved`, and what it found unclear: a candidates file has no room for that.

**4. Add, then locate.**

```bash
la-model register import REGISTER .cache/model-work/run-1/candidates/*.json
la-model register locate REGISTER
```

A file with a problem is refused with the others: send it back to its agent, whose own check
should have found it. A quote `locate`
cannot place goes back to its segment's agent, with the closest line or the places it is found:
the agent quotes it as written, or quotes more. Run `locate` again until nothing is sent back.

**5. Consolidate.** One entry for each thing, keeping every name it is called:

- entries of one name and type are one thing: `la-model register bind MODEL REGISTER ID --same OTHER`
  (`import` names them); left-out entries of one name may be too, keeping both reasons;
- two names for one thing are one entry only where the text says so ("the event feed, that is,
  Order events") or a speaker refers back; otherwise mark both `possibly_same_as`, for the person;
- one name with two types is one thing with a type in doubt (`--same`; the other type is kept in
  `types_considered`), or two things where the text says so;
- a correction ("not the warehouse system, the stock service") keeps the corrected entry. The
  other is made one with it when it was a wrong name for the same thing (`--same`; if it was
  marked `removed`, `bind` says so: take the mark out). When the text no longer means it at all
  (a call it corrects to another relationship), write it as a `left-out` entry in `register.json`:
  `"kind": "left-out"`, its `name`, a `reason` such as `"corrected at line 95: …"`, its quotes; out
  of every view;
- a type in doubt keeps the others in `types_considered`;
- making elements one can leave two relationships of one type between the same ends: `check`
  names them, to make one too (`--same`);
- views: the agents propose those the text asks for, with the quotes that ask, and `import` makes
  views named alike one. Complete each with what other segments give: the elements it shows, and
  the relationships between them. Propose more where they help, one for each question the text
  answers or each topic, without quotes: the sheet shows them as proposals.

What has no command is written into `register.json` itself: `possibly_same_as` on both entries, and
`views` (`{"name": …, "entries": [ids], "evidence": [quotes]}`).

Then `la-model register check MODEL REGISTER` until it reports no problem; what is open is for the
next step.

**6. Review.** `la-model register review MODEL REGISTER` writes `review.md`. Show it to the person,
or ask its questions in turn:

1. accept the list of the same name and type? Then `bind --exact`;
2. each entry to decide: which candidate, new (of one of the types considered: `--new --type
   TYPE`), or left out and why; a left-out entry the person wants modelled is answered the same
   way, `--existing` or `--new --type TYPE`;
3. each pair possibly one thing: `--same` or `--not-same`;
4. the relationships to add: each is added once its ends are decided, unless the person leaves it
   out; one the text only implies, only if the person says so (`--new`); one of a type in doubt, as
   the type the person chooses (`--new --type TYPE`);
5. what the texts remove: the model's, to remove in la-gram, or left out;
6. the views proposed: keep, change or drop;
7. lines not accounted for: what they are.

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
pull request, and approves or removes in la-gram what is Proposed. What the texts remove,
`register spec` lists last: the person removes it in la-gram, when the text says it goes (at
once, or when what replaces it is live). Keep the register until the
pull request is merged: it says what each addition was derived from and who decided what. Offer
to attach it to the pull request; it is not written to the model.

## The extracting agent's brief

> Read lines A to B of FILE, a part of a text about the model TITLE, `MODEL` (it conforms to
> METAMODELS), whose register is `REGISTER`. Where a segment comes before yours, line A is also its last; where one follows, B is
> also its first: a turn both read, so that nothing is lost where they meet. The lines just before A
> may say what your first ones refer to: read them for that, but quote and account for lines A to B
> only.
> Write `candidates/SEG.json`: `{"segment": "SEG", "entries": [...], "views": [...], "coverage": [...]}`.
>
> - An `element` entry for each element of architecture the text says something about: one it
>   adds, changes, removes or relates to another, also one the model already has, and also where
>   the text says how things are today (a decision record's context): the person binds it to the
>   model's. One named in passing, of which it says nothing, needs none. A process, a function or
>   a service only where the text names one, not for every verb. Give its `name` as the text names
>   it most clearly, every other name it uses (`names`), a `type` as the metamodel names it (with
>   `types_considered` when in doubt, each a type of the metamodel too), a `definition` when the
>   text says what it is. The types are those `la-model types MODEL` lists. A relationship's type
>   in doubt has its `types_considered` too.
> - Ask `la-model resolve MODEL NAME --type TYPE` about a name when it helps choose a name or a
>   type. When it finds the model's element of the name and type, name the entry as the model does
>   and keep the text's words in `names`: the person is asked about it in the list of the same
>   name and type. Do not decide whether the model has it.
> - A `relationship` entry for each relationship the text states between them, the model's too,
>   `from` and `to` the ids of element entries. One the text only implies has
>   `"origin": "inference"` in its quotes; the type is yours to choose either way, and choosing it
>   is no inference.
> - What the text says goes (retired, switched off, no longer called) is an `element` or
>   `relationship` entry like the others, with `"removed": true`: the model's, which a person
>   removes in la-gram; the commands never remove. Something goes only if the model has it: ask
>   `la-model resolve MODEL NAME`, which also lists an element's relationships by type. What was
>   gone before the text ("we haven't had one since the migration"), or a name a speaker corrects,
>   is no removal: `omitted`, or a `left-out` entry for the correction. An element's relationships
>   go with it: an entry for one only where the text says something of it.
> - A `left-out` entry, with a `reason`, for each person or team the text gives a part in what it
>   describes (an owner: a person adds ownership in la-gram; who builds or runs something); a
>   meeting's actions and decisions, for its record; what was considered and dropped; a
>   hypothetical. Who speaks, attends, writes or decides is the text's own record: `no-record`.
> - A view the text asks for ("one picture of the feed and what is around it") in `views`: a
>   `name`, the ids of the entries it shows (`entries`), and the quotes that ask for it
>   (`evidence`).
> - Every entry with its quotes: `{"source": "SOURCE", "quote": "…", "origin": "source-explicit"}`,
>   the words as written, enough to be found once. No line numbers, no IRIs. One sentence that
>   says several things is a quote of each entry it states.
> - Ids of your own: `SEG.e1`, `SEG.r1`, `SEG.x1`.
> - `coverage`: the lines you read that no quote uses, by their numbers in FILE, counted from 1
>   as `cat -n FILE` counts them: `"no-record"` for what names no architecture (greetings, the room, who
>   speaks next, who decided); `"omitted"`, with a `reason`, for what the text says that the model
>   does not record (a question answered later, an opinion, a risk raised, a reason for a change, a
>   negation that changes nothing); `"unresolved"` for what you cannot tell.
> - Then check the file: `la-model register check MODEL REGISTER --candidates candidates/SEG.json`.
>   It reads it as the coordinator will add it, places your quotes, and writes nothing. Correct what
>   it lists (a quote to give as written, or longer; a type; lines not accounted for) and run it
>   again, until it says `nothing to correct`.
>
> For example, of lines 40 to 60 of a depot's meeting, another text: its segment `s1-2` and its
> ids are the example's, not yours.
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
>   {"id": "s1-2.r2", "kind": "relationship", "type": "Flow", "from": "s1-2.e3", "to": "s1-2.e2",
>    "removed": true,
>    "evidence": [{"source": "s1", "quote": "the depot server stops sending scans to the courier app",
>                  "origin": "source-explicit"}]},
>   {"id": "s1-2.x1", "kind": "left-out", "name": "Depot team", "reason": "a team: it runs the parcel tracker",
>    "evidence": [{"source": "s1", "quote": "the depot team will run it", "origin": "source-explicit"}]}],
>  "views": [
>   {"name": "Parcel tracking", "entries": ["s1-2.e1", "s1-2.e2", "s1-2.r1"],
>    "evidence": [{"source": "s1", "quote": "can we have one picture of the tracking?",
>                  "origin": "source-explicit"}]}],
>  "coverage": [{"source": "s1", "lines": [41, 43], "status": "no-record"},
>               {"source": "s1", "lines": [57, 57], "status": "omitted",
>                "reason": "a question, answered in the next turn"}]}
> ```
>
> (`s1-2.e2`, the courier app, and `s1-2.e3`, the depot server, are other entries of the file, not
> shown.)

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
