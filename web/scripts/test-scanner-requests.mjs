import assert from "node:assert/strict";
import test from "node:test";
import { build } from "esbuild";

const bundle = await build({
  entryPoints: ["src/features/applications/api/applications.ts"],
  bundle: true,
  write: false,
  format: "esm",
  platform: "node",
  plugins: [{
    name: "mock-scanner-transport",
    setup(api) {
      api.onResolve({ filter: /^@\/shared\/api\/client$/ }, () => ({ path: "client", namespace: "scanner-test" }));
      api.onLoad({ filter: /.*/, namespace: "scanner-test" }, () => ({
        contents: "export default { post: (url) => globalThis.scannerTestPost(url) };",
      }));
    },
  }],
});
const { scanApplication } = await import(`data:text/javascript;base64,${Buffer.from(bundle.outputFiles[0].text).toString("base64")}`);

test("concurrent scanner requests share one result", async () => {
  let resolve;
  let calls = 0;
  globalThis.scannerTestPost = () => {
    calls += 1;
    return new Promise((done) => { resolve = done; });
  };
  const first = scanApplication("shared");
  const second = scanApplication("shared");
  assert.equal(first, second);
  assert.equal(calls, 1);
  resolve({ data: { cv_id: "cv", scanner_status: "current" } });
  assert.equal((await first).scanner_status, "current");
});

test("a scan overtaken by edits follows the newest saved inputs once", async () => {
  for (const state of ["needs_rescan", "not_scanned", "stale"]) {
    let calls = 0;
    globalThis.scannerTestPost = async () => ({ data: {
      cv_id: "cv", scanner_status: ++calls === 1 ? state : "current",
    } });
    assert.equal((await scanApplication("changed")).scanner_status, "current");
    assert.equal(calls, 2);
  }
});

test("continued edits and incomplete scores do not create a rescan loop", async () => {
  let calls = 0;
  globalThis.scannerTestPost = async () => {
    calls += 1;
    return { data: { cv_id: "cv", scanner_status: "stale" } };
  };
  assert.equal((await scanApplication("still-changing")).scanner_status, "stale");
  assert.equal(calls, 2);
  calls = 0;
  globalThis.scannerTestPost = async () => {
    calls += 1;
    return { data: { cv_id: "cv", scanner_status: "current", scanner_result: { semantic: { summary: { job_fit: null } } } } };
  };
  await scanApplication("incomplete-score");
  assert.equal(calls, 1);
});

test("transport failures release the request so the user can retry", async () => {
  globalThis.scannerTestPost = async () => { throw new Error("offline"); };
  await assert.rejects(scanApplication("retry"), /offline/);
  globalThis.scannerTestPost = async () => ({ data: { cv_id: "cv", scanner_status: "current" } });
  assert.equal((await scanApplication("retry")).scanner_status, "current");
});
