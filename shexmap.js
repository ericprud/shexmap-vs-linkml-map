#!/usr/bin/env node
/** Run ShExMap jobs: a JSON array on stdin, results as JSON on stdout.
 * job: {input, data (Turtle text), node, output, root, statics?}
 * result: {turtle, bindings, analysis} or {error} */
const SHEXJS = process.env.SHEXJS || require("path").join(__dirname, "../../shexjs/shexmap-extcalls-wt");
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

async function run (job) {
  const load = async f => (await ShExNode.load({shexc: [f]}, null, {index: true})).schema;
  const [input, output] = [await load(job.input), await load(job.output)];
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
  return {turtle: new N3.Writer().quadsToString(quads), bindings, conforms,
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
