import {
    accumulate, detailLine, emptyGroup, matches, orderLines, summarize,
} from "./cargo.js";

class DispatchIndex {
    constructor(depots) {
        this.byDepot = new Map(depots.map(depot => [depot.id, depot]));
        this.groups = new Map();
        this.byRegion = new Map();
    }

    index(row) {
        if (row.dispatched) {
            return;
        }
        const depot = this.byDepot.get(row.depot);
        let group = this.groups.get(row.depot);
        if (!group) {
            group = emptyGroup(depot);
            this.groups.set(row.depot, group);
        }
        accumulate(group, row);
        let records = this.byRegion.get(row.region);
        if (!records) {
            records = [];
            this.byRegion.set(row.region, records);
        }
        records.push(row);
    }

    details(recipe) {
        const rows = recipe.region === "all"
            ? Array.from(this.byRegion.values()).flat()
            : this.byRegion.get(recipe.region) || [];
        return rows.filter(row => matches(row, recipe)).map(row =>
            detailLine(row, this.byDepot.get(row.depot))
        );
    }
}

export function prepareManifest(batch, recipe) {
    const index = new DispatchIndex(batch.depots);
    for (const row of batch.rows) {
        index.index(row);
    }
    const lines = recipe.operation === "group"
        ? Array.from(index.groups.values())
        : index.details(recipe);
    orderLines(lines, recipe.order);
    return summarize(lines, recipe.limit);
}
