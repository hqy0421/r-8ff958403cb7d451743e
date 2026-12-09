const regions = ["north", "west", "south", "east"];
const depotNames = ["Harbor", "Junction", "Grove", "Bridge", "Crossing", "Terminal"];
const kinds = ["parcel", "pallet", "crate", "roll"];

function generator(seed) {
    let state = seed;
    return function next(maximum) {
        state = state * 48271 % 2147483647;
        return state % maximum;
    };
}

export function depotDirectory() {
    return regions.flatMap((region, index) =>
        depotNames.map((name, number) => ({
            id: index * depotNames.length + number,
            label: region.toUpperCase() + " " + name,
            region,
        }))
    );
}

export function consignmentBatch(size, seed) {
    const next = generator(seed);
    const depots = depotDirectory();
    const rows = [];
    for (let position = 0; position < size; position++) {
        const depot = depots[next(depots.length)];
        const due = next(20) - 8;
        const pieces = next(28) + 1;
        rows.push({
            reference: "FS-" + String(position + 10001).padStart(7, "0"),
            depot: depot.id,
            region: depot.region,
            kind: kinds[next(kinds.length)],
            pieces,
            weight: pieces * (next(120) + 10),
            due,
            dispatched: next(10) < 3,
        });
    }
    return { depots, rows };
}

export function matches(row, recipe) {
    if (row.dispatched) {
        return false;
    }
    if (recipe.region !== "all" && row.region !== recipe.region) {
        return false;
    }
    return recipe.operation !== "late" || row.due < 0;
}

export function emptyGroup(depot) {
    return {
        reference: String(depot.id),
        label: depot.label,
        shipments: 0,
        pieces: 0,
        weight: 0,
        overdue: 0,
        due: null,
    };
}

export function accumulate(group, row) {
    group.shipments += 1;
    group.weight += row.weight;
    group.pieces += row.pieces;
    group.overdue += Number(row.due < 0);
    group.due = group.due === null ? row.due : Math.min(group.due, row.due);
}

export function detailLine(row, depot) {
    return {
        reference: row.reference,
        label: depot.label + " · " + row.kind,
        shipments: 1,
        pieces: row.pieces,
        weight: row.weight,
        overdue: Number(row.due < 0),
        due: row.due,
    };
}

export function orderLines(lines, order) {
    return lines.sort((left, right) => {
        if (order === "weight" && left.weight !== right.weight) {
            return right.weight - left.weight;
        }
        if (order === "age" && left.due !== right.due) {
            return left.due - right.due;
        }
        if (left.reference === right.reference) {
            return 0;
        }
        return left.reference < right.reference ? -1 : 1;
    });
}

export function summarize(lines, limit) {
    const totals = {
        shipments: 0,
        pieces: 0,
        weight: 0,
        overdue: 0,
    };
    for (const line of lines) {
        for (const field of Object.keys(totals)) {
            totals[field] += line[field];
        }
    }
    return {
        totals,
        eligible: lines.length,
        lines: lines.slice(0, limit),
    };
}
