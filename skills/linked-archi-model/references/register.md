# The register: what long texts name, before the model changes

A long text (a meeting's transcript, its minutes, a set of decision records) is read by agents
in parts. What they find goes into one file, `register.json`, in the run's folder. A person says
what each entry is: an element of the model, a new one, or nothing for the model. Only then does
`register spec` write the specs that `la-model add` and `la-view add` run.
[pipeline.md](pipeline.md) is the run, step by step; this is the file and its commands.

```json
{
  "model": "https://example.org/acme/shop/model",
  "sources": [
    {"id": "s1", "iri": "https://example.org/acme/meetings/2026-12-09-order-review.txt",
     "file": "../texts/order-review.txt", "sha256": "584d…", "media_type": "text/plain",
     "coverage": [{"lines": [1, 1], "status": "no-record"}]}
  ],
  "entries": [
    {"id": "e2", "kind": "element", "name": "Order events", "names": ["the order events feed"],
     "type": "ApplicationComponent", "types_considered": ["ApplicationInterface"],
     "definition": "Publishes each change of an order once.",
     "evidence": [{"source": "s1", "quote": "Every change of an order goes out once, on the order events feed.",
                   "selector": {"kind": "lines", "start": 6, "end": 6}, "origin": "source-explicit",
                   "segment": "s1-1"}],
     "binding": {"state": "new", "by": "person", "candidates": []}},
    {"id": "e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent", "evidence": ["…"],
     "binding": {"state": "existing", "iri": "https://example.org/acme/shop/element/82ed…", "by": "rule"}},
    {"id": "r1", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e2", "evidence": ["…"]},
    {"id": "x1", "kind": "left-out", "name": "Dana", "reason": "a person", "evidence": ["…"]}
  ],
  "views": [{"name": "Order events", "entries": ["e1", "e2", "r1"]}]
}
```

## The file

| Key | |
|---|---|
| `model` | the IRI of the model the register is for; the commands refuse another model file |
| `sources` | the texts read (below) |
| `entries` | what the texts name, each with the quotes that say it (below) |
| `views` | the views a person may want: `name`; `entries`, the ids of the elements and relationships shown; `viewpoint` and `folder`, optional, as la-view's spec takes them; `evidence`, the quotes where the text asks for it, as an entry's |

### sources

| Key | |
|---|---|
| `id` | `s1`, `s2`, …: a letter, then letters, digits, `.`, `_` or `-` |
| `iri` | where the document is published or kept, without a fragment; what is added is `prov:wasDerivedFrom` a part of it |
| `file` | its copy here, relative to the register |
| `sha256` | of the file's bytes, when the register was started. A file that changed since is a problem: its quotes' lines no longer say where they are |
| `media_type` | `text/plain`, `text/markdown`, `text/vtt`, … |
| `coverage` | how lines no quote uses are accounted for: `{"lines": [first, last], "status": …, "reason": …}`, counted from 1 |

Every line with text on it is accounted for: `used` by a quote of an entry or a view, or marked
`no-record` (nothing for the model: greetings, small talk), `omitted` (with a `reason`: an opinion,
a question answered later, a reason for a change) or `unresolved` (not understood; a `reason`
helps). Any status may have a `reason`. A line two statuses are given counts as the
first of `used`, `no-record`, `omitted`, `unresolved`. Blank lines, and a WebVTT or SRT file's
cue numbers and timings, are not counted.

### entries

Every entry has an `id`, unique in the register (an agent's own are written `s1-2.e1`), a
`kind`, and `evidence`: one quote at least. An entry no quote states is not generated.

| Kind | Keys |
|---|---|
| `element` | `name` (one line); `names`, the other names the text uses; `type`, as `la-model add` takes it (`la-model types MODEL` lists them); `types_considered`, the others it could be; `definition`; `folder`, of the model, by name or IRI; `removed`; `binding`; `possibly_same_as`, the ids of element entries that may be the same thing |
| `relationship` | `type`; `types_considered`, the others it could be; `from` and `to`, the ids of element entries; `definition`; `removed`; `binding` |
| `left-out` | `name`, optional; `reason`: a person, a team, a meeting, an action, a decision for the meeting's record, something considered and dropped, a hypothetical |

`merged` lists the ids of the entries made one with it (`register bind ID --same OTHER`).

`removed: true` marks what the text says goes: retired, switched off, no longer called. It is the
model's element or relationship, which a person removes in la-gram once the model is written,
or it is left out; it is never new. The commands add to a model and never remove from it: the
review sheet and `register spec` list what to remove. A relationship to an element that goes is
not added.

### evidence

| Key | |
|---|---|
| `source` | the id of a source |
| `quote` | the words of the source, as it writes them: enough to be found once, never paraphrased |
| `selector` | where it is, written by `register locate`: `{"kind": "lines", "start": 41, "end": 42}`, counted from 1, both included; `characters`, counted from 0, the end after the last character (plain text only); `time`, seconds in a recording |
| `origin` | `source-explicit` when the text says it; `inference` when the reader concluded it, such as a relationship the text implies. The type is the reader's choice either way: choosing one the text does not name is no inference |
| `segment` | the id of the segment it was read in, so that a quote not found goes back to that agent |

A quote is matched with spaces and line endings read as one space, then case aside, then, in
Markdown, without `*`, `_` and `` ` ``. In a spec, a quote becomes `{document: s1, lines: [41, 42]}`,
and in the model `<IRI#line=40,42>` (RFC 5147 counts from 0, between lines).

### binding

| Key | |
|---|---|
| `state` | `unresolved`; `existing`, the model's element or relationship; `new`; `left-out` |
| `iri` | the model's, for `existing` |
| `reason` | why, for `left-out` |
| `by` | who decided: `person`, or `rule` when a person accepted the list of the same name and type (`--exact`). Entries made one (`--same`) are recorded in the kept entry's `merged` |
| `candidates` | the IRIs `register review` listed, best first; `[]` when it found none |

A relationship with no binding is new, unless the model has one of its type between its ends, or
it or one of its ends is `removed`.
A binding changes nothing in the model: another name the text uses for an element of the model
is in the register, and not written to the model.

## Checks

`la-model register check MODEL REGISTER` lists two things apart.

**Problems**, which must be fixed:
- a key, kind or value of the wrong form; an id given twice; a reference to no entry;
- a type of no metamodel the model conforms to, as an entry's `type` or among its
  `types_considered`, or a relationship type of another one;
- a binding to an element the model does not have, or of another type (bind it again: the entry
  takes the element's type), or to a relationship that is not of its type between its ends;
- two element entries of one type and name not marked `possibly_same_as`: one thing, or two
  that need names apart;
- two relationship entries of one type between the same ends, as making their ends one can leave
  them: one thing. A type whose metamodel says it has no direction (`arch:undirected`, as
  ArchiMate's and Basic's Association) has the same ends either way round, here and wherever the
  register is compared with the model;
- an entry marked `removed` that is `new`: what goes is the model's, or left out;
- a quote not where its selector says;
- a source whose file changed.

**Open**, to decide before the specs are written:
- an element entry not decided;
- entries `possibly_same_as`;
- two entries bound to one element;
- a relationship the model has already, not bound to it;
- a relationship whose end is left out;
- a relationship marked `removed` that the model does not have between its ends (when the model
  has one of another type there, the message names it), or one between a new element and
  another;
- a relationship that would be added to an element marked `removed`;
- a relationship the text only implies (every quote of it an `inference`) and no one answered for:
  it is added only when the person says so (`--new`);
- a quote not located;
- lines not accounted for.

**Warnings**, for the person to know: what will be written as asked but may not be meant, such
as a new element of a name and type the model has, or a view that shows what is left out or
removed.

`--json` prints `problems`, `open` and `warnings`, each with its `entries`, the `counts` (with
`to_remove`, what is marked `removed` and bound to the model's), the
`coverage` of each source by status, and `ready`: no problem and nothing open. Exit 1 when there
is a problem; what is open does not fail the check. A message that suggests an answer writes it
as `la-model register bind MODEL REGISTER …`.

## Commands

| Command | Does |
|---|---|
| `la-model register init MODEL REGISTER --source FILE IRI …` | starts the register: the model's IRI, each source fingerprinted. Never over a register that exists |
| `la-model register segment REGISTER [--words N] [--overlap N]` | `segments.json` beside it: each source cut where a speaker's turn starts (`Dana:`, `[00:12:34] Dana (PM):`, `**Dana:**`, `<v Dana>`), else at paragraphs and headings, into parts of about N words (2,000), each starting N turns (1) before the previous one ends. A turn or paragraph longer than a part is cut at its lines |
| `la-model register import REGISTER FILE …` | adds the candidates files the agents wrote: their entries, views and coverage as they are, every file or none. Views whose files would have one name (`view-<name>.yaml`) are one: what they show and their quotes together. Names entries of one kind, name and type, to make one or name apart |
| `la-model register locate REGISTER` | each quote's lines, an entry's or a view's, written into the register. A quote found several times is narrowed by the lines given and then its segment's; one not found, or still in several places, is listed to send back to its segment's agent, with the closest line or the places |
| `la-model register check MODEL REGISTER` | as above |
| `la-model register check MODEL REGISTER --candidates FILE …` | an agent's own candidates files, before they are imported: read as `import` reads them, added to a copy of the register, their quotes placed as `locate` places them, and checked; nothing is written. Lists the quotes it cannot place, the problems of the files' entries and views, and the lines of their segment not accounted for; `nothing to correct` when there are none, else exit 1 |
| `la-model register review MODEL REGISTER [--limit N]` | `review.md` for the person and `resolve.json` beside the register; each entry to decide keeps the candidates listed |
| `la-model register bind MODEL REGISTER ENTRY ANSWER` | one answer written back (below) |
| `la-model register bind MODEL REGISTER --exact` | binds every entry of the sheet's first list, `by: rule`; an entry already answered is left as it is |
| `la-model register spec MODEL REGISTER [--added REPORT]` | the specs (below), from a register with no problem and nothing open |
| `la-model resolve MODEL --from REGISTER` | what each element entry's names could mean, with its type; entries left out are not looked up |

Every command takes `--json`. Exit codes: 0 done, 1 problems (or quotes to send back), 2 could
not run.

### Answers

| Answer | |
|---|---|
| `--existing N` | the review's candidate N |
| `--existing IRI` | an element (for a relationship entry, a relationship) of the model, by IRI, `prefix:local` or local name. The entry takes its type, and keeps the one it had in `types_considered` |
| `--new` | a new element or relationship; refused for an entry marked `removed` |
| `--new --type TYPE` | new, of TYPE: one of the types considered, or another the model could have. The type it had is kept in `types_considered` |
| `--left-out WHY` | nothing for the model, and why |
| `--same OTHER` | OTHER is this entry too: ENTRY is kept, with its name, type and definition (OTHER's where it has none); OTHER's names, the types it was given, its quotes and its binding go to it, and every relationship and view that named OTHER names ENTRY. Two relationships between the same ends are one whatever their types: ENTRY's type is kept, OTHER's considered. Two the other way round are one when no type OTHER has or may be has a direction (an association): ENTRY's ends are kept. When OTHER's has one and ENTRY's none, OTHER is the one to keep (`bind OTHER --same ENTRY`), as `bind` says. A name that is one of ENTRY's with an article ("the ERP", "ERP") is kept once. Two left-out entries keep both reasons. When OTHER is marked `removed`, ENTRY is, and `bind` says so when ENTRY was not: the mark may have been the other name's only. Two entries answered differently are refused |
| `--not-same OTHER` | the two marked `possibly_same_as` are two things |
| `--unresolved` | to decide again |

A left-out entry the model should have becomes an element entry with `--existing IRI` (or N) or
`--new --type TYPE`: its reason goes, and `bind` says what it was.

`--by rule` records a decision made by accepting a list; the default is `person`.

### The review sheet

`review.md` asks, in order:

1. **The same name and type**: entries still to decide with the name and type of one element of
   the model, and relationships the model has between those, of its type (either way round for an
   association), to accept together with `--exact`.
   An entry already answered is not on it: the rule never changes an answer.
2. **To decide**: each other element entry, with its other names, the types considered, two
   quotes, and the candidates numbered, each with its type, folder, views and relationships. With
   types considered, it gives the answer that makes it new as one of them (`--new --type TYPE`).
3. **Possibly one thing**: the pairs marked `possibly_same_as`.
4. **Decided, and the relationships to add**: a relationship is added as it is once its ends are
   decided; the person leaves out any the model should not have (`--left-out WHY`). One the text
   only implies is shown with its quotes, and added only if the person says so (`--new`). One of a
   type in doubt names the types considered too. A left-out entry the model should have becomes
   an element: `--new --type TYPE`, or `--existing IRI`.
5. **To remove in la-gram**: each entry marked `removed`, and what it is: the model's, to remove
   once the model is written, or left out, or still to decide; with its quotes, which say when it
   goes (at once, or once what replaces it is live).
6. **The views proposed**, each with what it shows and its quotes, or marked a proposal when no
   quote asks for it: to keep, change or drop in `views`.
7. **The sources' lines**, by status.
8. **What else is open, and problems.**

A section with nothing to ask says so.

### The specs

`register spec` writes `model-spec.yaml` (`.json` without PyYAML) beside the register: every new
element, and every relationship that is not the model's, each with the entry's id as its `key`.
A relationship's end is a new element's key, or an existing element's IRI. Every quote becomes a
part of its document in `source:`, the documents in `sources:` with their files. A new entry the
model has one of already, as the person decided, is given `duplicate: true`. Do not edit it:
change the register and write it again. What the texts remove is in no spec and no view:
`register spec` lists it (`removals` in `--json`), and its last step to run next is to remove it
in la-gram, when the texts say it goes.

A view's spec, `view-<name>.yaml`, gives every box and line by IRI. A new element's IRI is the one
the dry run of `la-model add` mints, so views showing something new are written by
`register spec … --added OUTDIR/add-model-report.json`, after that dry run; a view of what the
model has is written at once. `--added` is refused when the register changed since
`model-spec.yaml` was written. The command prints the commands to run next.
