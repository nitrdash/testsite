// Run after test_crawl.py:  OUT_DIR=public node tests/test_search.mjs
import assert from "node:assert";
import { readFile } from "node:fs/promises";
import { createSearcher } from "../site/search.js";

const dir = process.env.OUT_DIR;
const s = createSearcher(async (u) => JSON.parse(await readFile(`${dir}/${u.split("?")[0]}`, "utf8")));
await s.init();
async function count(extra) {
  const session = await s.start({ terms: [], exclude: [], mode: "all", field: "d", ...extra });
  let n = 0;
  while (!session.done) n += (await session.next()).length;
  return n;
}
const all = await count({});
const noTalking = await count({ terms: ["no talking"] });
assert.equal(all, 108);
assert.equal(noTalking, 32);                       // "no more talking" must not match
assert.equal(await count({ terms: ["tap"] }), 0);  // whole words only
assert.equal(await count({ terms: ["耳かき"] }), 20);
assert.equal(await count({ terms: ["no talking"], exclude: ["wooden bowls"] }), 16);
assert.equal(await count({ terms: ["rain", "whispering"], mode: "any" }), 36);
assert.equal(await count({ terms: ["ASMR video"] }), 0);
assert.equal(await count({ terms: ["ASMR video"], field: "t" }), 108);
assert.equal(await count({ terms: ["constructor"] }), 20);
assert.equal(await count({ terms: ["valueOf"] }), 0);
console.log("search OK");
assert.equal(await count({ terms: ["tap"], endings: true }), 32);
assert.equal(await count({ terms: ["no talking"], source: "dm" }), 0);
assert.equal(await count({ maxMinutes: 10 }), 0);
assert.equal(await count({ notChannels: ["chan aaaa"] }), 0);
assert.equal(await count({ sort: "random" }), 108);
console.log("new options OK");
assert.equal(await count({ terms: [["ear cleaning", "耳かき"]] }), 20);
assert.equal(await count({ terms: ["耳かき"], maxSubs: 1000 }), 20);
assert.equal(await count({ maxSubs: 100 }), 0);
assert.equal(await count({ sort: "smallest" }), 108);
console.log("translations and sizes OK");
