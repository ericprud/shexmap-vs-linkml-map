#!/usr/bin/env python3
"""Fill page.html with the case files and results.json -> dist/index.html"""
import datetime
import json
import subprocess
from importlib.metadata import version
from pathlib import Path

import yaml

HERE = Path(__file__).parent
SHORT = {"bp": "Blood pressure", "bp-nested": "Nested reports", "personinfo": "PersonInfo", "measurements": "Measurements"}


def commit(repo):
    return subprocess.check_output(["git", "-C", str(HERE / repo), "rev-parse", "--short", "HEAD"], text=True).strip()


def dump(obj):
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=100).strip()


results = {r["job"]: r for r in json.loads((HERE / "results.json").read_text())}
cases = []
for c in yaml.safe_load((HERE / "cases.yaml").read_text()):
    d, jobs = HERE / "cases" / c["id"], []
    for j in c["jobs"]:
        r, k, (i, o) = results[j["id"]], j["linkml"], j["shexmap"]
        def f(name, kind, text): return {"name": name, "kind": kind, "text": text.strip()}
        def read(sub, n): return (d / sub / n).read_text()
        def semacts(n): return read("shexmap/separate", n.replace(".shex", ".semacts.ttl"))
        jobs.append({"label": j["label"], "triples": r["triples"],
                     "checks": [{"name": x["name"], "ok": x["ok"]} for x in r["checks"]],
                     "panes": [
                         [f("Input schema", "shex", read("shexmap", i)), f("Output schema", "shex", read("shexmap", o))],
                         [f("Specification", "spec", read("linkml", k["spec"])), f("Source schema", "yaml", read("linkml", k["source"])),
                          f("Target schema", "yaml", read("linkml", k["target"]))]],
                     # the ShExMap pane again, with the SemActs in documents of their own
                     "separate": [f("Input schema", "shex", read("shexmap/separate", i)), f("Input SemActs", "semacts", semacts(i)),
                                  f("Output schema", "shex", read("shexmap/separate", o)), f("Output SemActs", "semacts", semacts(o))],
                     # one input and one output, each as ShExMap and as linkml-map has it
                     "data": {"turtle": [r["source_rdf"], r["shexmap_turtle"] or "# no triples"],
                              "yaml": [dump(r["source_json"]), dump(r["linkml_json"])]},
                     # what gets from one to the other; `ours` are the terms not derived from the schema
                     "jsonld": [{"context": dump(r[s + "_context"]), "frame": dump(r[s + "_frame"]),
                                 "ours": list(j.get(s + "_context") or {})} for s in ("source", "target")]})
    cases.append({"id": c["id"], "short": SHORT[c["id"]], "title": c["title"], "origin": c["origin"], "native": c["native"], "jobs": jobs})

page = (HERE / "page.html").read_text()
for key, value in {"LINKML_VERSION": "version " + version("linkml-map").split(".post")[0],
                   "LINKML_COMMIT": commit("../../linkml/linkml-map"), "SHEXJS_COMMIT": commit("../../shexjs/shexmap-vs-linkml-map-wt"),
                   "DATE": datetime.date.today().strftime("%-d %B %Y"),
                   "DATA": json.dumps({"cases": cases}, ensure_ascii=False).replace("</", "<\\/")}.items():
    page = page.replace(f"@{key}@", value)
(HERE / "dist").mkdir(exist_ok=True)
(HERE / "dist/index.html").write_text(page)
print("dist/index.html", len(page) // 1024, "KB")
