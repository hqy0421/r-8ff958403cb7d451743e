function selectTask(entry) {
    return {
        start: entry.startTime,
        duration: entry.duration,
        name: entry.name,
    };
}

function localResource(entry) {
    const url = new URL(entry.name, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/assets/")) {
        return null;
    }
    return {
        path: url.pathname,
        initiator: entry.initiatorType,
        start: entry.startTime,
        end: entry.responseEnd,
        duration: entry.duration,
        transfer: entry.transferSize,
        encoded: entry.encodedBodySize,
        decoded: entry.decodedBodySize,
        protocol: entry.nextHopProtocol,
    };
}

export class ActivityWindow {
    constructor() {
        this.supported = PerformanceObserver.supportedEntryTypes.includes("longtask");
        this.entries = [];
        this.marks = [];
        this.observer = null;
        this.start = null;
        this.end = null;
    }

    open() {
        if (this.start !== null) {
            throw new Error("Sample already started");
        }
        if (this.supported) {
            this.observer = new PerformanceObserver(list => {
                this.entries.push(...list.getEntries().map(selectTask));
            });
            this.observer.observe({ type: "longtask", buffered: true });
        }
        this.start = performance.now();
        this.mark("start");
    }

    mark(name) {
        const instant = performance.now();
        performance.mark("release-sample:" + name);
        this.marks.push({ name, time: instant });
        return instant;
    }

    async finish() {
        this.end = this.mark("presented");
        // Allow already finished tasks to reach the observer callback.
        await new Promise(resolve => setTimeout(resolve, 0));
        if (this.observer) {
            this.entries.push(...this.observer.takeRecords().map(selectTask));
            this.observer.disconnect();
        }
        const tasks = this.entries.filter(entry =>
            entry.start < this.end && entry.start + entry.duration > this.start
        );
        const resources = performance.getEntriesByType("resource")
            .filter(entry => entry.startTime >= this.start && entry.responseEnd <= this.end)
            .map(localResource)
            .filter(Boolean);
        return {
            start: this.start,
            end: this.end,
            marks: this.marks,
            supported: this.supported,
            tasks,
            resources,
        };
    }
}
