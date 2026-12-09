import { frameBoundary, navigationRecord, readConditions } from "./conditions.js";
import { ActivityWindow } from "./timeline.js";
import { consignmentBatch } from "/assets/specimen/cargo.js";
import { presentManifest } from "/assets/specimen/render.js";

const buildLoaders = {
    classic: () => import("/assets/specimen/classic.js"),
    indexed: () => import("/assets/specimen/indexed.js"),
};

async function readConfig() {
    const url = new URL(location.href);
    const ticket = url.searchParams.get("ticket");
    const channel = url.searchParams.get("channel") || "trial";
    const endpoint = ticket
        ? "/api/ticket/" + encodeURIComponent(ticket)
        : "/api/preview/" + encodeURIComponent(channel);
    const response = await fetch(endpoint);
    if (!response.ok) {
        throw new Error("Could not open the requested run");
    }
    return { ticket, config: await response.json() };
}

async function deliver(ticket, payload) {
    const response = await fetch("/api/result/" + encodeURIComponent(ticket), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!response.ok) {
        const message = await response.json().catch(() => ({}));
        throw new Error(message.error || "Sample delivery failed (" + response.status + ")");
    }
    return response.json();
}

async function measureScene(config) {
    const conditions = readConditions();
    const windowRecord = new ActivityWindow();
    const target = document.getElementById("manifest");
    const recipe = config.recipe;
    windowRecord.open();
    const engine = await buildLoaders[config.build]();
    windowRecord.mark("module-ready");
    const batch = consignmentBatch(recipe.size, recipe.seed);
    windowRecord.mark("data-ready");
    const report = engine.prepareManifest(batch, recipe);
    windowRecord.mark("computed");
    const output = presentManifest(target, report);
    windowRecord.mark("committed");
    const frames = await frameBoundary();
    const timeline = await windowRecord.finish();
    return {
        conditions,
        timeline,
        frames,
        output,
        navigation: navigationRecord(),
        scene: recipe.scene,
        build: config.build,
    };
}

async function openPublishedManifest(config) {
    const { recipe, build } = config;
    const engine = await buildLoaders[build]();
    const batch = consignmentBatch(recipe.size, recipe.seed);
    const target = document.getElementById("manifest");
    presentManifest(target, engine.prepareManifest(batch, recipe));
}

async function openManifest() {
    const status = document.getElementById("status");
    const { ticket, config } = await readConfig();
    document.getElementById("scene").textContent = config.recipe.scene;
    document.getElementById("edition").textContent = config.build;
    if (!ticket) {
        await openPublishedManifest(config);
        status.textContent = "Published manifest";
        return;
    }
    try {
        const payload = await measureScene(config);
        await deliver(ticket, { state: "complete", payload });
        status.textContent = "Sample recorded";
    } catch (error) {
        await deliver(ticket, { state: "failed", message: String(error) });
        throw error;
    }
}

openManifest().catch(error => {
    document.getElementById("status").textContent = error.message;
});
