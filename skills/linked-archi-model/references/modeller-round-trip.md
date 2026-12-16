# A model file with two writers: commit, push, reload, review, merge

A model file in Git is written by la-gram, when people save from it, and by edits made outside
it, such as this skill's. What goes wrong is the hand-off between them, rarely the edit.

## After adding to a model

1. `git diff --stat`: new lines, and a few changed ones where a value joined a subject; nothing
   else removed.
2. `la-model inventory MODEL --find NAME` for what was added: each new element is there, once.
3. The user commits and pushes; an agent does neither unless asked. Then **confirm the push
   landed**:

   ```bash
   git fetch origin && git status -sb    # "## main...origin/main", no [ahead N]
   ```

   A push that did not land leaves la-gram showing the old model, which reads as "the elements
   are missing".
4. In la-gram: open the model again, or pull (*Save to Git* repositories). When the new elements
   are not in the model tree, la-gram is showing its own older copy.
5. **Do not save from a la-gram that does not show the new elements.** Its save writes its older
   copy over the repository, and what was added disappears. Tell anyone else who has the model open.

## Review

Everything the skill adds is marked Proposed. Whoever reviews the change opens each new element
and relationship in la-gram and sets *Approval state* to Approved, or deletes it. A relationship
that ArchiMate allows but the source does not support is for the reviewer to take out too. What
the report listed from `la-gram-git check` that the model did not have, such as an application
without an owner, is advice for the reviewer: it is not fixed by adding what the source does not
say.

A model with no drawing at all is laid out by la-gram as it opens it: every element in a grid on
its first diagram ([model-serialization.md](model-serialization.md), *A model without a drawing*).
Draw a view of what matters with linked-archi-view first, or say so.

## Merging

A save from la-gram and an outside edit made on the same base can conflict as text on lines both
touched for unrelated reasons. Merge by element, not by picking a side: la-gram-git's merge driver
does that, with la-gram's own merge.

```bash
npm install --global @linked.archi/la-gram-git@0
la-gram-git init merge-driver      # once per clone; commit the .gitattributes it writes
```

From then on Git merges model files by element. Where two changes meet, such as one property
changed both ways, it exits 1, leaves the version from before both changes there, never conflict
markers, and lists the conflicts in words. Resolve those in la-gram, then commit. Never resolve
from a copy of the file that something else may be rewriting at the same time, such as an
editor's merge tool.
