"""Write a changed model, put it in la-gram's form, and prove what changed.

1. The changed store is written to the work directory, in the model's format.
2. `la-gram-git fix` rewrites that file as la-gram's Save writes it, so a `git diff` of the
   model shows the change and nothing else.
3. The file is read back: its statements must be the old ones, less exactly the planned
   removals and plus exactly the planned additions. They are compared as triples, since
   la-gram decides which graph each goes in, and by value: la-gram writes a typed literal in
   its canonical form, as a store gives it back (`"…:30.12Z"` for `"…:30.120Z"`).
4. `la-gram-git check` runs on the new file and on the model as it is. A failure the change
   brings is a problem, one the model had already a warning. What la-gram-git reports without
   failing — warnings and info it counts, findings of its SPARQL-based rules such as a box
   outside the view's viewpoint — is compared too, and what the change adds is a warning:
   la-gram shows those to whoever opens the model.

Each line la-gram-git lists is named with the entries of the spec it is about, when the caller
says how to find them (`entries_of`). Nothing is written over the model here: the caller copies
the checked file into place.
"""
import contextlib
import os
import re
import shutil

import pyoxigraph as ox

from . import lagramgit
from .findings import CHECK, Finding
from .rdf import FORMATS, ModelError, serialize, triples

CHECKED = "la-gram-git-check.txt"
CHECKED_BEFORE = "la-gram-git-check.before.txt"
FIX_LOG = "la-gram-git-fix.txt"
TRIPLES_DIFF = "triples-diff.txt"
LISTED = 20  # findings a report lists; the saved outputs have every one
_IRI = re.compile(r"https?://[^\s()<>\"']*[^\s()<>\"'.,;:]")


class Written:
    def __init__(self):
        self.path = None
        self.report = []
        self.problems = []
        self.warnings = []
        self.store = None


def _stem(model):
    return os.path.splitext(os.path.basename(model.path))[0]


def clear(model, outdir, *more):
    """Remove what an earlier run left in the work directory, and the files `more`, so that
    nothing there is taken for this run's result when this run stops early."""
    stem = _stem(model)
    names = (f"{stem}.new{model.ext}", f"{stem}.before{model.ext}", CHECKED, CHECKED_BEFORE, FIX_LOG, TRIPLES_DIFF)
    for path in [os.path.join(outdir, n) for n in names] + list(more):
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


def write_checked(model, new_store, expected_added, outdir, fix=True, check=True, expected_removed=frozenset(),
                  entries_of=None):
    """Write `new_store` to the work directory and verify it; returns a `Written`.

    `expected_added` and `expected_removed` are the triples the change means to add and to
    remove; any other difference is a problem. With `fix`, la-gram-git must be found and
    must succeed, or it is a problem. `entries_of`, given a line of la-gram-git, says which
    entries of the spec it is about.
    """
    w = Written()
    w.path = os.path.join(outdir, f"{_stem(model)}.new{model.ext}")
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
            w.problems.append(Finding(f"la-gram-git fix failed: {_gist(out)} (all of it in {FIX_LOG})",
                                      by="la-gram-git fix"))
            _save(outdir, FIX_LOG, out)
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
        _save(outdir, TRIPLES_DIFF, "\n".join(
            [f"-? {t}" for t in sorted(map(str, stray_removed))] + [f"+? {t}" for t in sorted(map(str, unexpected))]
            + [f"+! {t}" for t in sorted(map(str, missing))] + [f"-! {t}" for t in sorted(map(str, kept))]))

    if check and command:
        _check(model, w, command, outdir, entries_of or (lambda line: []))
    return w


def _check(model, w, command, outdir, entries_of):
    """`la-gram-git check` on the new file and on the model as it is, and what the change adds."""
    after_code, after_text = lagramgit.run(command, ["check", os.path.abspath(w.path)], cwd=outdir)
    _save(outdir, CHECKED, after_text)
    # Checked as a copy beside the new file, so that both are named alike in la-gram-git's output.
    before_path = os.path.join(outdir, f"{_stem(model)}.before{model.ext}")
    shutil.copyfile(model.path, before_path)
    try:
        before_code, before_text = lagramgit.run(command, ["check", os.path.abspath(before_path)], cwd=outdir)
    finally:
        os.remove(before_path)
    _save(outdir, CHECKED_BEFORE, before_text)
    after = lagramgit.CheckOutput(after_text, (os.path.abspath(w.path), os.path.basename(w.path)))
    before = lagramgit.CheckOutput(before_text, (os.path.abspath(before_path), os.path.basename(before_path)))
    failures, added, gone = lagramgit.compare(before, after)

    if after_code == 0:
        w.report.append("la-gram-git check: passed")
    else:
        w.report.append(f"la-gram-git check: exit {after_code} (the model before: exit {before_code})")
        if after_code != 1:
            w.problems.append(Finding(f"la-gram-git check could not run: {_gist(after_text)} (all of it in {CHECKED})",
                                      by=CHECK))
        elif not after.failures:
            w.problems.append(Finding(f"la-gram-git check fails, and its output could not be read: see {CHECKED}",
                                      by=CHECK))
        elif before_code == 0 or failures:
            w.problems.append(_listing(model, "la-gram-git check fails on what the change adds",
                                       failures or after.failures, entries_of))
        else:
            w.warnings.append(f"la-gram-git check fails on the model already, and on nothing the change adds: "
                              f"compare {CHECKED} with {CHECKED_BEFORE}")
    if before_code not in (0, 1) or after_code not in (0, 1):
        w.warnings.append("la-gram-git's findings are not compared: it did not check both files")
        return

    cut = "; its lists stop at 50" if before.cut or after.cut else ""
    w.report.append(f"la-gram-git findings, the model -> the result: warnings {before.warnings} -> {after.warnings}, "
                    f"info {before.info} -> {after.info}, SPARQL-based rules {before.rules} -> {after.rules}; "
                    f"listed: {len(added)} new, {len(gone)} gone{cut}")
    more = [_count(n, word) for n, word in ((after.warnings - before.warnings, "warning"), (after.info - before.info, "info"))
            if n > 0]
    if more:
        w.warnings.append(f"la-gram-git counts {' and '.join(more)} more than the model had, and does not say which: "
                          "it counts its shapes' warnings and info without listing them")
    if added:
        added.sort(key=lambda line: 0 if line.startswith(("violation", "warning")) else 1)  # stable: its order kept
        head = f"la-gram-git lists {_count(len(added), 'finding')} the model did not have"
        if cut:
            head += " (some may be older ones it did not list before: its lists stop at 50)"
        w.warnings.append(_listing(model, head, added, entries_of))


def _count(n, word):
    return f"{n} {word}" if n == 1 or word == "info" else f"{n} {word}s"


def _gist(text):
    """The line that says what went wrong: the first naming an error, else the last."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return next((line for line in lines if "Error" in line), lines[-1] if lines else "no output")


def _listing(model, head, lines, entries_of):
    """`head`, then `lines` one under another, each after the entries it is about, their IRIs shortened as
    elsewhere in the report: a finding that keeps each line with its entries."""
    named = [(line, entries_of(line)) for line in lines]
    shown = [f"      {', '.join(entries) + ': ' if entries else ''}{_shorten(model, line)}"
             for line, entries in named[:LISTED]]
    if len(lines) > LISTED:
        shown.append(f"      … and {len(lines) - LISTED} more in {CHECKED}")
    return Finding("\n".join([f"{head}:"] + shown), by=CHECK, lines=named)


def _shorten(model, line):
    def short(m):
        s = model.compact(m[0])
        return m[0] if s.startswith("<") else s
    return _IRI.sub(short, line)


def _save(outdir, name, text):
    with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
        f.write((text or "") + "\n")


def install(written, target):
    """Copy the checked file over `target`."""
    if not written.path or written.problems:
        raise ModelError("refusing to write a file that did not pass its checks")
    shutil.copyfile(written.path, target)
