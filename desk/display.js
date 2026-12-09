const word = {
    eligible: "Eligible for release",
    insufficient: "More comparable samples needed",
    regression: "Regression detected",
    complete: "Recorded",
    leased: "In progress",
    withdrawn: "Withdrawn",
    failed: "Failed",
    timeout: "Expired",
    trial: "Trial",
    stable: "Stable",
    within: "Within budget",
    over: "Over budget",
    unmeasured: "Waiting for evidence",
    reference_first: "Reference runs first",
    candidate_first: "Candidate runs first",
    first: "First arm",
    second: "Second arm",
};

const timeFormat = new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
});

export function label(value) {
    return word[value] || value;
}

export function localDate(value) {
    return value ? timeFormat.format(new Date(value)) : "—";
}

export function num(value, unit = "", places = 2) {
    if (value === null || value === undefined) {
        return "—";
    }
    const text = Number(value).toLocaleString(undefined, {
        minimumFractionDigits: 0,
        maximumFractionDigits: places,
    });
    return unit ? text + " " + unit : text;
}

export function node(tag, cls, content) {
    const element = document.createElement(tag);
    if (cls) {
        element.className = cls;
    }
    if (content !== undefined && content !== null) {
        element.textContent = content;
    }
    return element;
}

export function action(name, handler, cls = "") {
    const button = node("button", cls, name);
    button.type = "button";
    button.addEventListener("click", handler);
    return button;
}

export function link(name, path, cls = "") {
    const a = node("a", cls, name);
    a.href = path;
    return a;
}

export function pill(value) {
    return node("span", "pill " + value, label(value));
}

function headerRow(columns) {
    const row = node("tr");
    for (const name of columns) {
        const heading = node("th", null, name);
        heading.scope = "col";
        row.append(heading);
    }
    return row;
}

export function table(columns, rows) {
    const element = node("table");
    const header = node("thead");
    header.append(headerRow(columns));
    const body = node("tbody");
    for (const cells of rows) {
        const row = node("tr");
        for (const cell of cells) {
            const wrapper = node("td");
            if (cell instanceof Node) {
                wrapper.append(cell);
            } else {
                wrapper.textContent = cell ?? "—";
            }
            row.append(wrapper);
        }
        body.append(row);
    }
    element.append(header, body);
    return element;
}

export function renderMetrics(target, metrics) {
    const rows = metrics.map(item => {
        const digits = item.unit === "B" ? 0 : 2;
        const summary = (sample) => {
            const stack = node("div", "stat", num(sample.median, item.unit, digits));
            if (sample.count) {
                const bounds = num(sample.minimum, "", digits) + "–" + num(sample.maximum, item.unit, digits);
                stack.append(node("small", null, bounds + " over " + sample.count));
            }
            return stack;
        };
        const title = node("div", "stat", item.title);
        const allowance = num(item.margin.absolute, item.unit, digits);
        title.append(node("small", null, "+" + allowance + " and " + num(item.margin.relative, "%")));
        return [
            title, summary(item.reference), summary(item.candidate),
            num(item.limit, item.unit, digits), pill(item.state),
        ];
    });
    target.replaceChildren(table(
        ["Measure", "Reference median", "Candidate median", "Candidate limit", "Result"], rows,
    ));
}

export function renderOrderCheck(target, view) {
    const panel = document.getElementById("order-panel");
    const report = view.assessment;
    if (!report.order_recheck || !Array.isArray(report.order_reports)) {
        if (panel) {
            panel.hidden = true;
        }
        target.replaceChildren();
        return;
    }
    panel.hidden = false;
    const cards = report.order_reports.map((order) => {
        const card = node("div", "order-card " + order.outcome);
        const head = node("div", "order-head");
        head.append(node("strong", null, label(order.order)), pill(order.outcome));
        card.append(head);
        card.append(node("p", "subtle",
            order.sequence[0] + " first → " + order.sequence[1] + " second · "
            + order.counts.reference + " reference / " + order.counts.candidate + " candidate"));
        const rows = order.metrics.map((item) => {
            const digits = item.unit === "B" ? 0 : 2;
            return [
                item.title,
                num(item.reference.median, item.unit, digits),
                num(item.candidate.median, item.unit, digits),
                num(item.limit, item.unit, digits),
                pill(item.state),
            ];
        });
        card.append(table(["Measure", "Reference median", "Candidate median", "Candidate limit", "Result"], rows));
        if (order.outcome === "insufficient") {
            const need = Object.entries(order.missing || {})
                .filter(([, count]) => count > 0)
                .map(([arm, count]) => count + " more " + arm)
                .join(", ");
            if (need) {
                card.append(node("p", "order-need", "Still needed in this order: " + need));
            }
        }
        if (order.outcome === "regression") {
            card.append(node("p", "order-block",
                "This order is stably over budget and blocks the channel cutover."));
        }
        return card;
    });
    target.replaceChildren(...cards);
}

function omissionDetail(observation, omission, canWithdraw) {
    const detail = node("div", "stat");
    detail.append(pill(observation.status));
    if (omission && observation.status === "complete") {
        detail.append(node("small", null, omission));
    }
    if (observation.note) {
        detail.append(node("small", null, observation.note));
    }
    if (observation.status === "complete") {
        detail.append(action("Withdraw", () => canWithdraw(observation), "text-button"));
    }
    return detail;
}

export function renderObservations(target, view, onWithdraw, onInspect) {
    if (!view.observations.length) {
        target.replaceChildren(node("p", "muted-empty", "The first collection ticket is ready."));
        return;
    }
    const { preferred, omitted } = view.assessment.samples;
    const selected = new Set(preferred ? Object.values(preferred.samples).flat() : []);
    const rows = view.observations.map(observation => {
        const cost = observation.metrics;
        const omission = omitted[observation.id] || (selected.has(observation.id) ? "" : "Different browser conditions");
        const identity = node("div", "stat");
        identity.append(action("Round " + observation.round, () => onInspect(observation), "text-button"));
        identity.append(node("small", null, observation.arm + " · " + observation.build));
        if (observation.order) {
            identity.append(node("small", null,
                label(observation.order) + " · " + label(observation.order_position)));
        }
        return [
            identity, omissionDetail(observation, omission, onWithdraw),
            num(cost?.elapsed, "ms"), num(cost?.compute, "ms"), num(cost?.blocking, "ms"),
            num(cost?.bytes, "B", 0), num(observation.output?.shown, "", 0),
        ];
    });
    target.replaceChildren(table(
        ["Attempt", "Evidence", "Elapsed", "Compute", "Blocking", "Transfer", "Rows"], rows,
    ));
}

export function renderCondition(target, samples) {
    if (!samples.preferred) {
        target.replaceChildren(node("p", "subtle", "Browser conditions will be shown after the first sample."));
        return;
    }
    const item = samples.preferred.conditions;
    const pieces = [
        item.viewport.join(" × ") + " at " + item.dpr + " DPR",
        item.platform + " · " + item.threads + " logical threads",
        item.network + " network class",
        item.language + (item.reducedMotion ? " · reduced motion" : ""),
    ];
    const list = node("ul", "condition-list");
    list.append(...pieces.map(piece => node("li", null, piece)));
    const detail = node("details", "agent-detail");
    detail.append(node("summary", null, "Browser identity"), node("p", "subtle", item.agent));
    if (samples.alternatives.length) {
        detail.append(node("p", "subtle", samples.alternatives.length + " other browser condition groups."));
    }
    target.replaceChildren(list, detail);
}

const phaseTitles = {
    "module-ready": "Load build module",
    "data-ready": "Generate consignments",
    computed: "Compute manifest",
    committed: "Commit the table",
    presented: "Wait for presentation",
    "frame-gap": "Gap between animation frames",
};

export function renderCosts(target, data) {
    if (!data?.samples) {
        target.replaceChildren(node("p", "muted-empty", "No sample breakdown for this build."));
        return;
    }
    const group = node("div", "cost-grid");
    const phases = node("div");
    phases.append(node("h3", null, "Operation stages"));
    const points = Object.entries(data.phases).map(([phase, current]) => [
        phaseTitles[phase] || phase, num(current.median, "ms"), num(current.p90, "ms"),
    ]);
    phases.append(table(["Stage", "Median", "90th percentile"], points));
    const resources = node("div");
    resources.append(node("h3", null, "Resources completed during the operation"));
    if (data.resources.length) {
        const rows = data.resources.map(resource => [
            resource.path, num(resource.samples, "", 0),
            num(resource.transfer, "B", 0), num(resource.duration.median, "ms"),
        ]);
        resources.append(table(["Resource", "Samples", "Total transfer", "Median"], rows));
    } else {
        resources.append(node("p", "subtle", "No resource timing entries inside this window."));
    }
    group.append(phases, resources);
    target.replaceChildren(group);
}

export function renderHistory(target, deliveries) {
    if (!deliveries.length) {
        target.replaceChildren(node("p", "muted-empty", "The channel still serves the initial build."));
        return;
    }
    const results = deliveries.map(delivery => [
        "r" + delivery.seq,
        delivery.kind === "promotion" ? "Promoted" : "Rolled back",
        delivery.build,
        localDate(delivery.stamp),
    ]);
    target.replaceChildren(table(["Revision", "Change", "Build", "Time"], results));
}
