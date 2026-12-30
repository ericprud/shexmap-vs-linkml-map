#!/usr/bin/env python3
"""Run every job in cases.yaml on both platforms, compare, and write results.json.

    uv run run.py            exit status 1 if any check fails

Graphs are compared by isomorphism after giving numeric literals one lexical form
("172"^^xsd:float and "1.72E2"^^xsd:float are one value).
"""
import json
import subprocess
import sys
from pathlib import Path

import rdflib
import yaml
from linkml.validator import validate
from linkml_map import ObjectTransformer
from linkml_runtime import SchemaView
from rdflib import Graph, Literal, URIRef
from rdflib.compare import graph_diff, to_isomorphic

from bridge import context, json_to_rdf, rdf_to_json, root_frame

HERE = Path(__file__).parent
XSD = "http://www.w3.org/2001/XMLSchema#"


def canonical(graph):
    out = Graph()
    for s, p, o in graph:
        if isinstance(o, Literal) and str(o.datatype) in (XSD + "float", XSD + "double", XSD + "decimal"):
            o = Literal(repr(float(o)), datatype=o.datatype)
        out.add((s, p, o))
    return out


def diff(a, b):
    """'' when the graphs are the same, else what differs"""
    a, b = to_isomorphic(canonical(a)), to_isomorphic(canonical(b))
    if a == b:
        return ""
    _, only_a, only_b = graph_diff(a, b)
    return "\n".join([f"- {t}" for t in sorted(only_a.serialize(format="nt").split("\n")) if t] +
                     [f"+ {t}" for t in sorted(only_b.serialize(format="nt").split("\n")) if t])


def load(path):
    if path.suffix == ".ttl":
        return Graph().parse(path, format="turtle")
    return yaml.safe_load(path.read_text())


def linkml_run(folder, job, source):
    """(the JSON linkml-map was given, the JSON it answered, that as RDF)"""
    k = job["linkml"]
    src, tgt = folder / "linkml" / k["source"], folder / "linkml" / k["target"]
    if isinstance(source, Graph):
        source = rdf_to_json(source, src, k["class"], job["node"], job.get("source_context"))
    tr = ObjectTransformer(
        specification=yaml.safe_load((folder / "linkml" / k["spec"]).read_text()),
        source_schemaview=SchemaView(str(src)), target_schemaview=SchemaView(str(tgt)),
        unrestricted_eval=k.get("unrestricted", False))
    out = tr.map_object(json.loads(json.dumps(source, default=str)), source_type=k["class"])
    return source, out, json_to_rdf(prune(out), context(tgt, job.get("target_context")), job["root"])


def prune(v):
    if isinstance(v, dict):
        return {k: prune(x) for k, x in v.items() if x is not None}
    return [prune(x) for x in v] if isinstance(v, list) else v


def unordered(v):
    """for comparing JSON whose lists are sets"""
    if isinstance(v, dict):
        return json.dumps({k: unordered(x) for k, x in v.items()}, sort_keys=True)
    return sorted(unordered(x) for x in v) if isinstance(v, list) else json.dumps(v, default=str)


def node(jobs):
    r = subprocess.run(["node", "shexmap.js"], input=json.dumps(jobs), capture_output=True, text=True, cwd=HERE)
    if r.returncode:
        sys.exit(r.stderr)
    return json.loads(r.stdout)


def main():
    cases = yaml.safe_load((HERE / "cases.yaml").read_text())
    todo = [(c, HERE / "cases" / c["id"], j) for c in cases for j in c["jobs"]]

    prepared = []
    for case, folder, job in todo:
        source = load(folder / job["data"])
        given, answered, graph = linkml_run(folder, job, source)
        rdf = source if isinstance(source, Graph) else json_to_rdf(
            source, context(folder / "linkml" / job["linkml"]["source"], job.get("source_context")), job["node"])
        prepared.append((rdf, given, answered, graph))

    jobs = [{"input": str(f / "shexmap" / j["shexmap"][0]), "output": str(f / "shexmap" / j["shexmap"][1]),
              "data": rdf.serialize(format="turtle"), "node": j["node"], "root": j["root"], "statics": j.get("statics")}
             for (_, f, j), (rdf, *_) in zip(todo, prepared)]
    shexmap = node(jobs)
    separate = node([{**j, "separate": True} for j in jobs])
    conform = node([{"schema": str(f / "shexmap" / j["shexmap"][1]), "data": g.serialize(format="turtle"), "node": j["root"]}
                    for (_, f, j), (_, _, _, g) in zip(todo, prepared)])

    results, failed = [], 0
    for (case, folder, job), (rdf, given, answered, lgraph), sx, sep, conf in zip(todo, prepared, shexmap, separate, conform):
        checks = []

        def check(name, problem):
            nonlocal failed
            failed += bool(problem)
            checks.append({"name": name, "ok": not problem, "detail": problem or ""})

        k = job["linkml"]
        tgt = folder / "linkml" / k["target"]
        tctx = context(tgt, job.get("target_context"))
        if "error" in sx:
            check("ShExMap runs", sx["error"])
            sgraph = Graph()
        else:
            sgraph = Graph().parse(data=sx["turtle"], format="turtle")
        native = {"shexmap": sgraph, "linkml": lgraph}[case["native"]]
        if job.get("authored"):
            native = sgraph
        if "expected" in job:
            exp = load(folder / job["expected"])
            if isinstance(exp, Graph):
                for s, p, o in job.get("expected_lacks", []):
                    exp.add((URIRef(s), URIRef(p), Literal(o)))
            else:
                exp = json_to_rdf(prune(exp), tctx, job["root"])
            check("ShExMap gives the value worked out by hand" if job.get("authored") else "the shipped example gives its shipped output"
                  + (" plus the static variable's triple" if job.get("expected_lacks") else ""), diff(native, exp))
        check("both platforms give the same graph", diff(sgraph, lgraph))
        check("the linkml-map output conforms to the ShEx output schema",
              "" if conf.get("conforms") else json.dumps(conf)[:800])
        if len(sgraph):
            obj = rdf_to_json(sgraph, tgt, k["target_class"], job["root"], job.get("target_context"))
            report = validate(obj, str(tgt), k["target_class"])
            check("the ShExMap output conforms to the LinkML target schema",
                  "; ".join(r.message for r in report.results))
        # the YAML and Turtle views of the data are one thing
        src, sctx = folder / "linkml" / k["source"], context(folder / "linkml" / k["source"], job.get("source_context"))
        check("the input YAML, expanded with the input @context, is the input Turtle",
              diff(json_to_rdf(prune(given), sctx, job["node"]), rdf))
        framed = rdf_to_json(rdf, src, k["class"], job["node"], job.get("source_context"))
        check("framing the input Turtle as YAML and expanding it again loses nothing",
              diff(json_to_rdf(framed, sctx, job["node"]), rdf))
        if len(sgraph):
            check("the output Turtle, framed as YAML, is linkml-map's output (ignoring list order and nulls)",
                  "" if unordered(obj) == unordered(prune(answered)) else json.dumps([obj, answered], default=str))
        check("the schemas and their separate SemActs add up to the inline schemas",
              sep.get("error") or ", ".join(sep["differs"]))
        check("ShExMap gives the same graph with the SemActs in separate documents",
              sep.get("error") or diff(Graph().parse(data=sep["turtle"], format="turtle"), sgraph))
        results.append({"case": case["id"], "job": job["id"], "label": job["label"], "triples": len(sgraph),
                        "checks": checks, "source_rdf": pretty(rdf),
                        "source_json": json.loads(json.dumps(given, default=str)),
                        "linkml_json": json.loads(json.dumps(answered, default=str)),
                        "shexmap_turtle": pretty(sgraph), "bindings": sx.get("bindings"),
                        "analysis": sx.get("analysis"),
                        "source_context": sctx, "source_frame": root_frame(src, k["class"], job["node"]),
                        "target_context": tctx, "target_frame": root_frame(tgt, k["target_class"], job["root"])})
        print(f"{job['id']:<18}{len(sgraph):>4} triples")
        for c in checks:
            print("   ", "ok  " if c["ok"] else "FAIL", c["name"], *(["\n" + c["detail"]] if not c["ok"] else []))
    (HERE / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
    n = sum(len(r["checks"]) for r in results)
    print(f"\n{n - failed} of {n} checks pass")
    return 1 if failed else 0


PREFIXES = {"xsd": XSD, "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
            "fhir": "http://hl7.org/fhir-rdf/", "sct": "http://snomed.info/sct/", "med": "http://dam.example/med#",
            "pi": "https://w3id.org/linkml/examples/personinfo/", "schema": "http://schema.org/",
            "flat": "https://w3id.org/linkml/examples/quantity_value/", "P": "http://example.org/P/"}


def pretty(graph):
    used = " ".join(t.n3() for tr in graph for t in tr)
    g = Graph(bind_namespaces="none")
    for p, ns in PREFIXES.items():
        if ns in used:
            g.bind(p, ns)
    for t in graph:
        g.add(t)
    return g.serialize(format="turtle").strip()


if __name__ == "__main__":
    sys.exit(main())
