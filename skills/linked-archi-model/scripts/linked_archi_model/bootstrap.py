"""Find a Python that has pyoxigraph before anything imports it.

pyoxigraph is the only RDF library here that reads and writes RDF 1.2 TriG, which la-gram's
model files are (`rdf:reifies <<( s p o )>>`). The running interpreter is tried first, then
the virtual environment `$LINKED_ARCHI_VENV`, by default `~/.cache/linked-archi-venv`, which
the command re-executes itself in.
"""
import os
import sys

MIN_PYOXIGRAPH = (0, 5)
VENV = os.environ.get("LINKED_ARCHI_VENV", os.path.expanduser("~/.cache/linked-archi-venv"))
INSTALL = (
    f"  python3 -m venv {VENV}\n"
    f"  {VENV}/bin/pip install 'pyoxigraph>=0.5,<0.6' 'PyYAML>=6'\n"
    "or set LINKED_ARCHI_VENV to a virtual environment that has them."
)


def pyoxigraph_version():
    """The installed pyoxigraph's version as a tuple, or None."""
    try:
        import pyoxigraph
    except ImportError:
        return None
    try:
        return tuple(int(p) for p in pyoxigraph.__version__.split(".")[:2])
    except (AttributeError, ValueError):
        return (0, 0)


def ensure_runtime():
    version = pyoxigraph_version()
    if version is not None and version >= MIN_PYOXIGRAPH:
        return
    python = os.path.join(VENV, "bin", "python")
    if os.path.exists(python) and os.path.realpath(python) != os.path.realpath(sys.executable) \
            and not os.environ.get("_LINKED_ARCHI_REEXEC"):
        os.environ["_LINKED_ARCHI_REEXEC"] = "1"
        os.execv(python, [python] + sys.argv)
    found = "not installed" if version is None else "version %d.%d, older than 0.5" % version
    sys.stderr.write(f"ERROR: pyoxigraph 0.5 or newer is needed to read RDF 1.2 TriG ({found}).\n{INSTALL}\n")
    sys.exit(2)
