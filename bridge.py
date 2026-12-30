"""RDF <-> the JSON a LinkML schema describes, by JSON-LD.

linkml-map reads and writes JSON/YAML/TSV, not RDF.  A LinkML schema already says what
IRI each slot is, and `gen-jsonld-context` turns that into an @context; so RDF comes in by
framing on the root node, and goes out by expanding, with one context derived from the
schema.  `overrides` patches what the schema leaves unsaid (e.g. that a list is ordered).
"""
import functools
import json
import logging

from linkml.generators.jsonldcontextgen import ContextGenerator
from linkml_runtime import SchemaView
import rdflib
from pyld import jsonld
from rdflib import Graph

rdflib.NORMALIZE_LITERALS = False  # keep "110"^^xsd:float as written

logging.getLogger("linkml").setLevel(logging.ERROR)
logging.getLogger("linkml_runtime").setLevel(logging.ERROR)


@functools.lru_cache
def _context(schema_path):
    return ContextGenerator(str(schema_path)).serialize()


def context(schema_path, overrides=None):
    """The schema's @context.  LinkML types a `uriorcurie` slot as an xsd:anyURI literal;
    in a graph the value is a node, so those are coerced to @id.  Multivalued slots are
    @sets, so that one value is still framed as a list of one."""
    ctx = json.loads(_context(schema_path))["@context"]
    for term in ctx.values():
        if isinstance(term, dict) and term.get("@type") == "xsd:anyURI":
            term["@type"] = "@id"
    sv = SchemaView(str(schema_path))
    for cls in sv.all_classes():
        for slot in sv.class_induced_slots(cls):
            if slot.multivalued and isinstance(ctx.get(slot.name), dict):
                ctx[slot.name]["@container"] = "@set"
    return {**ctx, **(overrides or {})}


def json_to_rdf(obj, ctx, root=None):
    doc = json.loads(json.dumps(obj, default=str))
    doc = {"@context": ctx, **({"@id": root} if root and "id" not in doc else {}), **doc}
    nquads = jsonld.to_rdf(doc, {"format": "application/n-quads"})
    return Graph().parse(data=nquads, format="nt")


def frame(sv, cls, seen=()):
    """The frame of a class: nested objects where the schema inlines them, bare
    references where it doesn't (or where a class would nest in itself).  `@id: {}` matches
    any node; without it a node having none of the nested properties would be left out."""
    out = {"@id": {}}
    for slot in sv.class_induced_slots(cls):
        if slot.range in sv.all_classes():
            inline = sv.is_inlined(slot) and slot.range not in seen
            out[slot.name] = {"@embed": "@always", **frame(sv, slot.range, (*seen, cls))} if inline else {"@embed": "@never"}
    return out


def root_frame(schema_path, cls, root):
    return {**frame(SchemaView(str(schema_path)), cls), "@id": root}


def rdf_to_json(graph, schema_path, cls, root, overrides=None):
    sv, ctx = SchemaView(str(schema_path)), context(schema_path, overrides)
    expanded = jsonld.from_rdf(graph.serialize(format="nt"), {"format": "application/n-quads", "useRdfType": True})
    framed = jsonld.frame(expanded, {"@context": ctx, **root_frame(schema_path, cls, root)},
                          {"omitGraph": True, "omitDefault": True})
    framed.pop("@context", None)
    if not sv.get_identifier_slot(cls):
        framed.pop("@id", framed.pop("id", None))
    return _native(framed, ctx)


NATIVE = {"xsd:float": float, "xsd:double": float, "xsd:decimal": float, "xsd:integer": int,
          "xsd:boolean": lambda s: s in ("true", "1")}


def _native(value, ctx, key=None):
    """typed literals compact to their lexical forms; give JSON its numbers back"""
    if isinstance(value, dict):
        return {k: _native(v, ctx, k) for k, v in value.items()
                if not (k in ("id", "@id") and str(v).startswith("_:"))}
    if isinstance(value, list):
        return [_native(v, ctx, key) for v in value]
    term = ctx.get(key)
    cast = NATIVE.get(term.get("@type")) if isinstance(term, dict) else None
    return cast(value) if cast and isinstance(value, str) else value
