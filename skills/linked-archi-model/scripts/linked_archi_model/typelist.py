"""The types a spec may name: `la-model types`.

`inventory` shows the types a model's elements and relationships have; an agent reading a text needs
those it may give: every element and relationship type of the metamodels the model conforms to, and
core's, and the classes the model declares under them. Each is written as a spec's `type` takes it:
its local name when that name means it for this model, else with its prefix (`arch:Association`, as
ArchiMate's is `Association`). Element types are grouped by the bands the metamodel draws them in.
"""
import json

from . import COMMAND, __version__
from .elements import ElementTypes, namespace, own_types, resolve
from .forms import Forms, model_relationship_types, resolve_type
from .names import Contents
from .rdf import ModelError, local

NO_BAND = "in no band"


def _written(model, iri, means):
    """The type as a spec writes it: the local name when it means this type, else the compact IRI."""
    try:
        if means(local(iri)) == iri:
            return local(iri)
    except ModelError:
        pass
    return model.compact(iri)


def types_of(model, table=None, forms=None, contents=None):
    """{"elements": [...], "relationships": [...]}: each with type (as a spec writes it), iri, label, metamodel,
    and for an element its band."""
    table, forms, contents = table or ElementTypes(), forms or Forms(), contents or Contents(model)
    spaces = table.spaces(model)

    def element_means(name):
        return resolve(model, table, contents, name)[0]

    def relationship_means(name):
        return resolve_type(model, forms, name)[0]

    def metamodel_of(iri):
        if namespace(iri) == table.core:
            return "Linked.Archi Core"
        for mm in model.metamodels:
            if namespace(iri) in table.metamodels.get(mm, {}).get("namespaces", []):
                return table.metamodels[mm]["label"]
        return ", ".join(table.metamodels_of(iri)) or "the model's own"

    def band_of(iri):
        for mm in model.metamodels:
            index = table.types.get(iri, {}).get("bands", {}).get(mm)
            bands = table.metamodels.get(mm, {}).get("bands") or []
            if isinstance(index, int) and 0 <= index < len(bands):
                return bands[index][1]
        return None

    elements = []
    for iri, label in sorted(table.allowed(model).items(), key=lambda x: x[1]):
        elements.append({"type": _written(model, iri, element_means), "iri": iri, "label": label,
                         "metamodel": metamodel_of(iri), "band": band_of(iri)})
    for iri, label in sorted(own_types(model, table).items(), key=lambda x: x[1]):
        elements.append({"type": _written(model, iri, element_means), "iri": iri, "label": label,
                         "metamodel": "the model's own", "band": None})
    found = {iri for iri in forms.classes if namespace(iri) in spaces}
    found |= set(model_relationship_types(model))  # a class of a metamodel the table does not know, as the model uses it
    relationships = [{"type": _written(model, iri, relationship_means), "iri": iri, "label": local(iri),
                      "metamodel": metamodel_of(iri)}
                     for iri in sorted(found, key=lambda i: (metamodel_of(i) == "Linked.Archi Core", local(i)))]
    return {"elements": elements, "relationships": relationships}


def run(model, as_json=False):
    """`la-model types`: prints the types; returns 0."""
    table = ElementTypes()
    found = types_of(model, table)
    c = model.compact
    conforms = [table.metamodels.get(m, {}).get("label", c(m)) for m in model.metamodels]
    unknown = table.unknown_metamodels(model)
    if as_json:
        print(json.dumps({"command": f"{COMMAND} types", "version": __version__,
                          "model": {"iri": model.model_iri, "name": model.label(model.model_iri),
                                    "conforms_to": conforms, "unknown_metamodels": unknown},
                          **found, "exit": 0}, indent=2, ensure_ascii=False))
        return 0
    print(f"model: {model.label(model.model_iri)} ({c(model.model_iri)}), conforms to "
          f"{', '.join(conforms) or 'no metamodel'}")
    if unknown:
        print(f"not in the skill's tables, so their types are not listed: {', '.join(c(m) for m in unknown)}; a "
              "type the model's elements already have is taken all the same")
    print("element types, as a spec's `type` names them:")
    by_metamodel = {}
    for e in found["elements"]:
        by_metamodel.setdefault(e["metamodel"], []).append(e)
    for name, items in by_metamodel.items():
        bands = {}
        for e in items:
            bands.setdefault(e["band"] or NO_BAND, []).append(e["type"])
        if len(bands) == 1:
            print(f"  {name}: {', '.join(sorted(next(iter(bands.values()))))}")
            continue
        print(f"  {name}:")
        order = [b[1] for mm in model.metamodels for b in table.metamodels.get(mm, {}).get("bands") or []]
        for band in sorted(bands, key=lambda b: (order.index(b) if b in order else len(order), b)):
            print(f"    {band}: {', '.join(sorted(bands[band]))}")
    print("relationship types:")
    by_metamodel = {}
    for r in found["relationships"]:
        by_metamodel.setdefault(r["metamodel"], []).append(r["type"])
    for name, items in by_metamodel.items():
        print(f"  {name}: {', '.join(items)}")
    return 0
