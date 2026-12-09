import {
    accumulate, detailLine, emptyGroup, matches, orderLines, summarize,
} from "./cargo.js";

function groupManifest(batch, recipe) {
    const lines = [];
    for (const depot of batch.depots) {
        const group = emptyGroup(depot);
        for (const row of batch.rows) {
            if (depot.id === row.depot && matches(row, recipe)) {
                accumulate(group, row);
            }
        }
        if (group.shipments > 0) {
            lines.push(group);
        }
    }
    return lines;
}

function inspectManifest(batch, recipe) {
    const rows = batch.rows.filter(row => matches(row, recipe));
    return rows.map(row => {
        const depot = batch.depots.find(entry => entry.id === row.depot);
        return detailLine(row, depot);
    });
}

export function prepareManifest(batch, recipe) {
    const lines = recipe.operation === "group"
        ? groupManifest(batch, recipe)
        : inspectManifest(batch, recipe);
    orderLines(lines, recipe.order);
    return summarize(lines, recipe.limit);
}
