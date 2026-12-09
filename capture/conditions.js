function networkState() {
    const connection = navigator.connection;
    if (!connection) {
        return { type: "unknown", rtt: null, downlink: null, saveData: null };
    }
    return {
        type: connection.effectiveType || "unknown",
        rtt: connection.rtt,
        downlink: connection.downlink,
        saveData: connection.saveData,
    };
}

export function readConditions() {
    return {
        agent: navigator.userAgent,
        platform: navigator.platform,
        language: navigator.language,
        width: window.innerWidth,
        height: window.innerHeight,
        dpr: window.devicePixelRatio,
        threads: navigator.hardwareConcurrency,
        memory: navigator.deviceMemory || null,
        visibility: document.visibilityState,
        network: networkState(),
        zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches,
        timeOrigin: performance.timeOrigin,
    };
}

export function frameBoundary() {
    return new Promise(resolve => {
        requestAnimationFrame(first => {
            requestAnimationFrame(second => resolve({ first, second }));
        });
    });
}

export function navigationRecord() {
    const navigation = performance.getEntriesByType("navigation")[0];
    if (!navigation) {
        return null;
    }
    return {
        type: navigation.type,
        responseStart: navigation.responseStart,
        responseEnd: navigation.responseEnd,
        domInteractive: navigation.domInteractive,
        encodedBodySize: navigation.encodedBodySize,
    };
}
