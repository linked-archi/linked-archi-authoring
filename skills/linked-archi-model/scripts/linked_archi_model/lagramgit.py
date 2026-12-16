"""la-gram-git: la-gram's own engine on the command line (npm package @linked.archi/la-gram-git).

`fix` rewrites a model file exactly as la-gram's Save writes it — order, prefixes, layout,
graphs — and changes no triple. `check` opens the file as la-gram's File › Open does and
validates it as its Validation tab does, with the SHACL shapes of the metamodels the model
declares. It fails a file that does not parse, is not in la-gram's form, refers to what it
does not have, or has a shape's violation; warnings and info it counts, and the findings of
the shapes' SPARQL-based rules (viewpoint conformance, ArchiMate's principles) it lists, both
without failing. With them the skill writes only RDF and leaves how the file is written, and
what a valid model is, to la-gram.

Resolved in this order: the command in `$LA_GRAM_GIT` (e.g. `node /path/la-gram-git.js`),
`la-gram-git` on PATH, then `npx --yes @linked.archi/la-gram-git@0`, which needs the network
the first time (set `LA_GRAM_GIT_NPX=0` to never use it).
"""
import os
import re
import shlex
import shutil
import subprocess
from collections import Counter

PACKAGE = "@linked.archi/la-gram-git"
# The major version this module reads. npx fetches its newest release: another major may lay a
# file out differently, or print its findings otherwise.
MAJOR = "0"
NPX_PACKAGE = f"{PACKAGE}@{MAJOR}"

_COUNTED = re.compile(r"^(\d+) warnings?, (\d+) info$")
_RULES = re.compile(r"^(\d+) from the shapes' SPARQL-based rules")
_MORE = re.compile(r"^… and \d+ more$")


def resolve():
    """The command as a list of words, and how it was found; (None, why) when there is none."""
    env = os.environ.get("LA_GRAM_GIT", "").strip()
    if env:
        # It runs in the work directory, where a path given relative to here would not be found.
        return [os.path.abspath(w) if os.sep in w and not os.path.isabs(w) and os.path.exists(w) else w
                for w in shlex.split(env)], "$LA_GRAM_GIT"
    exe = shutil.which("la-gram-git")
    if exe:
        return [exe], "PATH"
    npx = shutil.which("npx")
    if npx and os.environ.get("LA_GRAM_GIT_NPX", "1") != "0":
        return [npx, "--yes", NPX_PACKAGE], "npx"
    return None, f"not found: install it with `npm install --global {NPX_PACKAGE}`, or set LA_GRAM_GIT"


def run(command, args, cwd=None, timeout=600):
    """Run la-gram-git; returns (exit code, output). Output is stdout and stderr together."""
    try:
        done = subprocess.run(command + args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, f"la-gram-git could not run: {e}"
    return done.returncode, (done.stdout + done.stderr).strip()


def version(command):
    code, out = run(command, ["--version"], timeout=300)
    return out.splitlines()[-1].strip() if code == 0 and out else None


class CheckOutput:
    """What `check` printed for one file, read from its text: la-gram-git has no other output.

    `failures` are the lines that fail the file, and `notes` the findings it lists without
    failing: the SPARQL-based rules' findings, the IRIs outside the layout, a metamodel it does
    not have. `warnings` and `info` it counts without naming them. `rules` is how many findings
    the SPARQL-based rules have; it lists 50 at most, and `cut` says it stopped. `names`, the
    paths the file was checked under, become `<file>`, so that two files' lines compare.
    """

    def __init__(self, text, names=()):
        self.failures, self.notes = [], []
        self.warnings = self.info = self.rules = 0
        self.cut = False
        for line in (text or "").splitlines():
            for name in sorted(names, key=len, reverse=True):
                line = line.replace(name, "<file>")
            if line.startswith("    "):
                self.failures.append(line.strip())
            elif line.startswith("  · "):
                note = line[4:].strip()
                counted, rules = _COUNTED.match(note), _RULES.match(note)
                if counted:
                    self.warnings, self.info = int(counted[1]), int(counted[2])
                elif rules:
                    self.rules = int(rules[1])
                elif _MORE.match(note):
                    self.cut = True
                else:
                    self.notes.append(note)


def compare(before, after):
    """What a change did to the findings: (failures it adds, notes it adds, notes it removes)."""
    def minus(a, b):
        return list((Counter(a) - Counter(b)).elements())
    return (minus(after.failures, before.failures), minus(after.notes, before.notes),
            minus(before.notes, after.notes))
