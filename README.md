# ShExMap and linkml-map, side by side

Two flagship examples from each platform, ported to the other, run on both and compared as RDF.

**The page: https://ericprud.github.io/shexmap-vs-linkml-map/** (pushing a new `dist/` to `main` redeploys it)

    uv run run.py          # run and compare everything; exit 1 if a check fails; writes results.json
    uv run build_page.py   # page.html + cases + results.json -> dist/index.html

Needs `../../linkml/linkml-map`, and a built shex.js that has `%Map` extension calls:
`../../shexjs/shexmap-vs-linkml-map-wt` (branch `shexmap-vs-linkml-map`), or set `SHEXJS`.

| case | ships with | ported to |
| --- | --- | --- |
| `bp`, `bp-nested` | ShExMap | linkml-map |
| `personinfo`, `measurements` | linkml-map | ShExMap |

`cases.yaml` lists the runs. `bridge.py` turns RDF into the JSON linkml-map reads (JSON-LD
framing) and its output back into RDF, from the LinkML schemas; linkml-map has no RDF loader.

## One input, one output

ShExMap reads and writes Turtle, linkml-map YAML. `run.py` checks that each pair is the same data:
the YAML expanded with its `@context` is the Turtle, and framing the Turtle loses nothing. The
page shows either form, and the `@context` and frame, which `results.json` records.

## SemActs in separate documents

`cases/*/shexmap/separate/` has each ShExMap schema without its SemActs, and `<name>.semacts.ttl`
with them, as an [`sa:Overlay`](https://github.com/shexjs/shex.js/tree/main/packages/semact-overlay).
Labels in it resolve against the schema's location. Prefixes that only the codes use are declared
in it (`sa:declare`), not in the schema; the others are the schema's. `run.py` checks that the two add up to the inline schema and give the same output, so
a change to one form has to be made in the other. The page's "Separate SemActs" switch shows them.

## Changes to the copied files

* `measurements/linkml/quantity_value.yaml`: `range: cm` is not a type; now `string`.
* `measurements/linkml/quantity_value_flat.yaml`: added the `linkml:types` import, its prefix, a
  default range and `range: float`, so that it loads by itself.
* `bp`, FHIR to DAM: the comparison adds the static variable's triple, `med:someConstProp
  "123-456"`, which the shipped expected output omits.

## Reproducing this state

The results and page were made with these commits:

| repo, at `~/checkouts/<org>/<repo>` | commit |
| --- | --- |
| https://github.com/linkml/linkml-map (`main`, after 0.6.2) | `65d3295643414ad7a00e5c56bb4a02e1ee843797` |
| https://github.com/shexjs/shex.js (branch `shexmap-vs-linkml-map`) | `791b005d023ce449dcc9b8c9255ad4db5e2f61a8` |

That shex.js branch merges two that are not in its `main`: `shexmap-extension-calls` (`%Map` codes
that call another extension) and `semact-overlay-prefixes-nested` (`sa:declare`).

Check out shex.js at `shexjs/shexmap-vs-linkml-map-wt`, or point `SHEXJS` at it, then `npm ci` and
`make ALL` there. `uv.lock` pins the Python packages. `dist/index.html` is the built page; it needs
nothing but a browser (its fonts come from Google Fonts, with fallbacks).

## License

MIT (`LICENSE`), except the example files copied from shex.js (MIT) and linkml-map (Apache 2.0),
some of them modified. `NOTICE` lists them, and `LICENSES/` has their licenses.
