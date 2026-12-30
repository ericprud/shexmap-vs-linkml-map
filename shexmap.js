#!/usr/bin/env node
/** Run ShExMap jobs: a JSON array on stdin, results as JSON on stdout.
 * job: {input, data (Turtle text), node, output, root, statics?, separate?}
 * separate: read each schema from separate/ beside it, and its SemActs from separate/<name>.semacts.ttl
 * result: {turtle, bindings, analysis} or {error} */
const SHEXJS = process.env.SHEXJS || require("path").join(__dirname, "../../shexjs/shexmap-vs-linkml-map-wt");
const req = require("module").createRequire(SHEXJS + "/packages/extension-map/package.json");
const reduceReq = require("module").createRequire(SHEXJS + "/package.json");
const N3 = req("n3");
const ShExNode = req("@shexjs/node")({rdfjs: N3});
const ShExTerm = req("@shexjs/term");
const {ShExValidator, resultMapToShapeExprTest} = req("@shexjs/validator");
const {ctor: RdfJsDb} = req("@shexjs/neighborhood-rdfjs");
const Mapper = req("@shexjs/extension-map")({rdfjs: N3, Validator: ShExValidator});
const Reduce = reduceReq("@shexjs/extension-reduce"), evaluate = reduceReq("@shexjs/extension-reduce-js");
const Wasi = reduceReq("@shexjs/extension-wasi");
const {applyOverlay, overlayPrefixes} = reduceReq("@shexjs/semact-overlay");
const Path = require("path"), {readFileSync} = require("fs"), {pathToFileURL} = require("url");

const loadInline = async f => (await ShExNode.load({shexc: [f]}, null, {index: true})).schema;

/** a schema with no SemActs in it, plus those in the document beside it */
async function loadSeparate (inline) {
  const file = Path.join(Path.dirname(inline), "separate", Path.basename(inline)), base = pathToFileURL(file).href;
  const schema = await loadInline(file);
  if (/"(semActs|startActs)"/.test(comparable(schema, file)))
    throw Error(file + " still has SemActs in it");
  const actions = new N3.Store(new N3.Parser({baseIRI: base, format: "text/turtle"})
                               .parse(readFileSync(file.replace(/\.shex$/, ".semacts.ttl"), "utf8")));
  for (const p in overlayPrefixes(actions))
    if (p in schema._prefixes)
      throw Error(`${file} still declares ${p}:, which only its SemActs use`);
  return applyOverlay(schema, actions, {base, prefixes: schema._prefixes});
}

/** a schema as text: no parser bookkeeping, labels relative to the file, layout of codes ignored */
function comparable (schema, file) {
  const sorted = v => Array.isArray(v) ? v.map(sorted) : v === null || typeof v !== "object" ? v :
    Object.fromEntries(Object.keys(v).filter(k => k[0] !== "_").sort()
                       .map(k => [k, k === "code" ? v[k].replace(/\s+/g, " ").trim() : sorted(v[k])]));
  return JSON.stringify(sorted(schema)).split(pathToFileURL(Path.dirname(file)).href + "/").join("");
}

async function run (job) {
  const load = job.separate ? loadSeparate : loadInline;
  const [input, output] = [await load(job.input), await load(job.output)];
  const differs = [];
  if (job.separate)
    for (const [f, schema] of [[job.input, input], [job.output, output]])
      if (comparable(schema, Path.join(Path.dirname(f), "separate", "x")) !== comparable(await loadInline(f), f))
        differs.push(Path.basename(f));
  const callers = () => [Reduce.caller({evaluate}), Wasi.caller()];
  const statics = job.statics || {};
  const store = new N3.Store(new N3.Parser({format: "text/turtle"}).parse(job.data));
  const validator = new ShExValidator(input, RdfJsDb(store), {noCache: true});
  Mapper.register(validator, {ShExTerm, callers: callers()});
  const res = resultMapToShapeExprTest(validator.validateShapeMap([{node: job.node, shape: ShExValidator.Start}]));
  if ("errors" in res)
    throw Error("the data does not match the input schema: " + JSON.stringify(res.errors).slice(0, 600));
  const bindings = Mapper.bindingTree(res);
  const materializer = new Mapper.ThreadedMaterializer(output, {staticVars: statics, callers: callers()});
  const quads = materializer.materialize(bindings, job.root);
  // and does the graph conform to the output schema?
  const conforms = quads.length === 0 ? null :
    !("errors" in resultMapToShapeExprTest(new ShExValidator(output, RdfJsDb(new N3.Store(quads)), {noCache: true})
                                           .validateShapeMap([{node: job.root, shape: ShExValidator.Start}])));
  return {turtle: new N3.Writer().quadsToString(quads), bindings, conforms, differs,
          failures: materializer._failures.map(f => f.error || "unbound " + f.variable),
          analysis: Mapper.analyse(input, output, {staticVars: Object.keys(statics)}).toString()};
}

/** does `data` conform to a schema? */
async function check ({schema, data, node}) {
  const {schema: s} = await ShExNode.load({shexc: [schema]}, null, {index: true});
  const store = new N3.Store(new N3.Parser({format: "text/turtle"}).parse(data));
  const r = resultMapToShapeExprTest(new ShExValidator(s, RdfJsDb(store), {noCache: true})
                                     .validateShapeMap([{node, shape: ShExValidator.Start}]));
  return {conforms: !("errors" in r), errors: r.errors};
}

let text = "";
process.stdin.on("data", d => text += d).on("end", async () => {
  await Wasi.ready();
  const out = [];
  for (const job of JSON.parse(text))
    out.push(await (job.schema ? check(job) : run(job)).catch(e => ({error: e.message})));
  console.log(JSON.stringify(out));
});
