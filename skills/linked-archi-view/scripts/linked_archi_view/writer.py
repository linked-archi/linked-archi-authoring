"""Write a changed model, put it in la-gram's form, and prove what changed.

1. The changed store is written to the work directory, in the model's format.
2. `la-gram-git fix` rewrites that file as la-gram's Save writes it, so a `git diff` of the
   model shows the change and nothing else.
3. The file is read back: its statements must be the old ones plus exactly the planned
   ones, none removed (compared as triples, since la-gram decides which graph each goes in).
4. `la-gram-git check` runs on the new file and on the old one, so a finding the model
   already had is told from one the change brings.

Nothing is written over the model here: the caller copies the checked file into place.
"""
import os
import shutil

import pyoxigraph as ox

from . import lagramgit
from .rdf import FORMATS, ModelError, serialize, triples


class Written:
    def __init__(self):
        self.path = None
        self.report = []
        self.problems = []
        self.warnings = []
        self.store = None


def write_checked(model, new_store, expected_added, outdir, fix=True, check=True, expected_removed=frozenset()):
    """Write `new_store` to the work directory and verify it; returns a `Written`.

    `expected_added` and `expected_removed` are the triples the change means to add and to
    remove; any other difference is a problem. With `fix`, la-gram-git must be found and
    must succeed, or it is a problem.
    """
    w = Written()
    stem = os.path.splitext(os.path.basename(model.path))[0]
    w.path = os.path.join(outdir, f"{stem}.new{model.ext}")
    serialize(model, new_store, w.path)

    command = None
    if fix or check:
        command, how = lagramgit.resolve()
        if command is None:
            (w.problems if fix else w.warnings).append(f"la-gram-git {how}")
            if fix:
                w.report.append("la-gram-git: not found; pass --no-fix to write without la-gram's form")
                return w
    if fix and command:
        code, out = lagramgit.run(command, ["fix", os.path.abspath(w.path)], cwd=outdir)
        w.report.append(f"la-gram-git fix: exit {code}")
        if code != 0:
            w.problems.append("la-gram-git fix failed: " + (out.splitlines()[-1] if out else "no output"))
            _save(outdir, "la-gram-git-fix.txt", out)
            return w
    elif not fix:
        w.warnings.append("written without la-gram-git fix: the file is valid RDF but not laid out as la-gram "
                          "writes it, so a text diff shows every line; run `la-gram-git fix` on it, or open and "
                          "save it in la-gram")

    try:
        parsed = ox.Store()
        with open(w.path, "rb") as f:
            parsed.extend(ox.parse(f.read(), format=FORMATS[model.ext]))
    except (SyntaxError, ValueError) as e:
        w.problems.append(f"the written file does not parse: {e}")
        return w
    w.store = parsed
    old, new = triples(model.store), triples(parsed)
    removed, added = old - new, new - old
    unexpected, missing = added - expected_added, expected_added - added
    stray_removed, kept = removed - expected_removed, expected_removed - removed
    w.report.append(f"triples: {len(old)} -> {len(new)} (+{len(added)} -{len(removed)}); "
                    f"unexpected removals {len(stray_removed)}; unexpected additions {len(unexpected)}; "
                    f"missing {len(missing) + len(kept)}")
    if stray_removed or unexpected or missing or kept:
        w.problems.append("the written file does not change exactly the intended statements (see the triples line)")
        _save(outdir, "triples-diff.txt", "\n".join(
            [f"-? {t}" for t in sorted(map(str, stray_removed))] + [f"+? {t}" for t in sorted(map(str, unexpected))]
            + [f"+! {t}" for t in sorted(map(str, missing))] + [f"-! {t}" for t in sorted(map(str, kept))]))

    if check and command:
        new_code, new_out = lagramgit.run(command, ["check", os.path.abspath(w.path)], cwd=outdir)
        _save(outdir, "la-gram-git-check.txt", new_out)
        if new_code == 0:
            w.report.append("la-gram-git check: passed")
        else:
            before = os.path.join(outdir, f"{stem}.before{model.ext}")
            shutil.copyfile(model.path, before)
            old_code, old_out = lagramgit.run(command, ["check", os.path.abspath(before)], cwd=outdir)
            _save(outdir, "la-gram-git-check.before.txt", old_out)
            os.remove(before)
            if old_code == 0:
                w.problems.append("la-gram-git check fails on the new file and passed on the model: see "
                                  "la-gram-git-check.txt")
            else:
                w.warnings.append("la-gram-git check fails on the model already; compare la-gram-git-check.txt "
                                  "with la-gram-git-check.before.txt for what the change adds")
            w.report.append(f"la-gram-git check: exit {new_code} (the model before: exit {old_code})")
    return w


def _save(outdir, name, text):
    with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
        f.write((text or "") + "\n")


def install(written, target):
    """Copy the checked file over `target`."""
    if not written.path or written.problems:
        raise ModelError("refusing to write a file that did not pass its checks")
    shutil.copyfile(written.path, target)
