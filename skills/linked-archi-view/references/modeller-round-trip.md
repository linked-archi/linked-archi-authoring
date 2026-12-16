# A model file with two writers: commit, push, reload, merge

A model file in Git is written by la-gram, when people save from it, and by edits made outside
it, such as this skill's. What goes wrong is the hand-off between them, rarely the edit.

## After writing a view

1. `git diff --stat`: new lines, and a few changed ones where a value joined a subject; nothing
   else removed. Relationships the view added are marked `arch:approvalState arch:Proposed`:
   whoever reviews the change approves them (`arch:Approved`) or takes them out.
2. `la-view check MODEL`: 0 errors. `la-gram-git check MODEL` passes, as `la-view add` checked.
3. The user commits and pushes; an agent does neither unless asked. Then **confirm the push
   landed**:

   ```bash
   git fetch origin && git status -sb    # "## main...origin/main", no [ahead N]
   ```

   A push that did not land leaves la-gram showing the old model, which reads as "the view is
   missing".
4. In la-gram: open the model again, or pull (*Save to Git* repositories). When the new view is
   not in the list, la-gram is showing its own older copy.
5. **Do not save from a la-gram that does not show the new view.** Its save writes its older
   copy over the repository: views, relationships and repairs disappear. Tell anyone else who has
   the model open.

When the user says a view is empty, run `la-view inventory MODEL` first: it tells "empty in the
file" from "not loaded in la-gram", and catches looking at another view.

## Merging

A save from la-gram and an outside edit made on the same base can conflict as text on lines both
touched for unrelated reasons. Merge by element, not by picking a side: la-gram-git's merge driver
does that, with la-gram's own merge.

```bash
npm install --global @linked.archi/la-gram-git@0
la-gram-git init merge-driver      # once per clone; commit the .gitattributes it writes
```

From then on Git merges model files by element. Where two changes meet — one property changed
both ways, a box moved both ways — it exits 1 and leaves the version from before both changes
there, never conflict markers, and lists the conflicts in words. Resolve those in la-gram, then
commit. Never resolve from a copy of the file that something else may be rewriting at the same
time, such as an editor's merge tool.

## Namespace changes

When a tool renames a model's namespace but misses the IRIs inside `rdf:reifies <<( … )>>`, every
relationship fails validation. la-gram repairs that as it opens the file; without la-gram:

```bash
la-view fix-reifies MODEL --outdir .cache/view-work            # a dry run: what would change
la-view fix-reifies MODEL --outdir .cache/view-work --write
```

Anyone who saves from a copy older than the repair brings the old IRIs back: pull first, then save.
