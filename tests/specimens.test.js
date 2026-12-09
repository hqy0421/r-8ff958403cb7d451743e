import assert from "node:assert/strict";
import test from "node:test";
import { consignmentBatch } from "../specimen/cargo.js";
import { prepareManifest as classic } from "../specimen/classic.js";
import { prepareManifest as indexed } from "../specimen/indexed.js";

const scenarios = [
    { operation: "group", region: "all", order: "weight", limit: 10 },
    { operation: "late", region: "west", order: "age", limit: 24 },
    { operation: "list", region: "north", order: "reference", limit: 32 },
];

for (const recipe of scenarios) {
    test("equivalent edition results for " + recipe.operation, () => {
        for (const size of [40, 2400, 28000]) {
            for (const seed of [2, 71, 392]) {
                const batch = consignmentBatch(size, seed);
                const reference = classic(batch, recipe);
                const candidate = indexed(batch, recipe);
                assert.deepEqual(candidate, reference);
                assert.ok(candidate.lines.length <= recipe.limit);
                assert.ok(candidate.eligible >= candidate.lines.length);
            }
        }
    });
}

test("each edition accounts for consignments before truncating the report", () => {
    const batch = consignmentBatch(1000, 21);
    const eligible = batch.rows.filter(row => !row.dispatched);
    const report = classic(batch, scenarios[0]);
    assert.equal(report.totals.shipments, eligible.length);
    assert.equal(report.totals.weight, eligible.reduce((sum, row) => sum + row.weight, 0));
});
