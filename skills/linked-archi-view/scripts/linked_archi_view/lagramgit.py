"""la-gram-git: la-gram's own engine on the command line (npm package @linked.archi/la-gram-git).

`fix` rewrites a model file exactly as la-gram's Save writes it — order, prefixes, layout,
graphs — and changes no triple; `check` fails a file that does not parse, is not in that
form, refers to what it does not have, or breaks a SHACL shape of its metamodels. With them
the skill writes only RDF and leaves how the file is written to la-gram.

Resolved in this order: the command in `$LA_GRAM_GIT` (e.g. `node /path/la-gram-git.js`),
`la-gram-git` on PATH, then `npx --yes @linked.archi/la-gram-git`, which needs the network
the first time (set `LA_GRAM_GIT_NPX=0` to never use it).
"""
import os
import shlex
import shutil
import subprocess

PACKAGE = "@linked.archi/la-gram-git"


def resolve():
    """The command as a list of words, and how it was found; (None, why) when there is none."""
    env = os.environ.get("LA_GRAM_GIT", "").strip()
    if env:
        return shlex.split(env), "$LA_GRAM_GIT"
    exe = shutil.which("la-gram-git")
    if exe:
        return [exe], "PATH"
    npx = shutil.which("npx")
    if npx and os.environ.get("LA_GRAM_GIT_NPX", "1") != "0":
        return [npx, "--yes", PACKAGE], "npx"
    return None, "not found: install it with `npm install --global @linked.archi/la-gram-git`, or set LA_GRAM_GIT"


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
