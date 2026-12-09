const columns = [
    ["reference", "Reference"],
    ["label", "Destination"],
    ["shipments", "Shipments"],
    ["pieces", "Pieces"],
    ["weight", "Weight (kg)"],
    ["overdue", "Overdue"],
    ["due", "Days to dispatch"],
];

function makeElement(tagName, text) {
    const element = document.createElement(tagName);
    if (text !== undefined) {
        element.textContent = String(text);
    }
    return element;
}

function formatValue(field, value) {
    if (field === "weight") {
        return (value / 10).toLocaleString("en-GB", { maximumFractionDigits: 1 });
    }
    if (field === "due" && value === null) {
        return "—";
    }
    return String(value);
}

function totalsSection(report) {
    const section = makeElement("section");
    section.className = "totals";
    for (const [field, label] of columns.slice(2, 6)) {
        const tile = makeElement("div");
        tile.append(
            makeElement("small", label),
            makeElement("strong", formatValue(field, report.totals[field])),
        );
        section.append(tile);
    }
    return section;
}

function manifestTable(report) {
    const table = makeElement("table");
    const head = makeElement("thead");
    const titleRow = makeElement("tr");
    for (const [, title] of columns) {
        const cell = makeElement("th", title);
        cell.scope = "col";
        titleRow.append(cell);
    }
    head.append(titleRow);
    const body = makeElement("tbody");
    for (const line of report.lines) {
        const row = makeElement("tr");
        for (const [field] of columns) {
            const cell = makeElement("td", formatValue(field, line[field]));
            row.append(cell);
        }
        body.append(row);
    }
    table.append(head, body);
    return table;
}

export function presentManifest(target, report) {
    const contents = document.createDocumentFragment();
    contents.append(totalsSection(report));
    if (report.eligible > 0) {
        contents.append(
            makeElement("p", report.lines.length + " of " + report.eligible + " results"),
            manifestTable(report),
        );
    } else {
        contents.append(makeElement("p", "No outstanding consignments in this selection."));
    }
    target.replaceChildren(contents);
    return {
        shown: target.querySelectorAll("tbody tr").length,
        shipments: report.totals.shipments,
        weight: report.totals.weight,
        first: report.lines[0]?.reference || "",
        last: report.lines.at(-1)?.reference || "",
    };
}
