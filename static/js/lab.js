import { getConfig, csrfToken } from "./config.js";
import { getView, setView } from "./view.js";
import { renderReport, destroyReport } from "./report.js";
import { mountMarketChart, renderMarketTable } from "./market.js";
import {
    escapeHtml,
    fmtCompact,
    fmtInt,
    fmtMb,
    fmtMoney,
    fmtPct,
    fmtSeconds,
    fmtShortTime,
    toast,
    todayLocalISO,
    toDateTimeLocal,
} from "./utils.js";

const config = getConfig();

const el = {
    badge: document.getElementById("labRunBadge"),
    banner: document.getElementById("labBanner"),
    preset: document.getElementById("labPreset"),
    presetDescription: document.getElementById("labPresetDescription"),
    estimate: document.getElementById("labOrderEstimate"),
    orders: document.getElementById("labOrders"),
    seed: document.getElementById("labSeed"),
    start: document.getElementById("labStart"),
    durationValue: document.getElementById("labDurationValue"),
    durationUnit: document.getElementById("labDurationUnit"),
    resources: document.getElementById("labResources"),
    volatility: document.getElementById("labVolatility"),
    tick: document.getElementById("labTick"),
    arrival: document.getElementById("labArrival"),
    buyBias: document.getElementById("labBuyBias"),
    aggressive: document.getElementById("labAggressive"),
    roundBias: document.getElementById("labRoundBias"),
    correlation: document.getElementById("labCorrelation"),
    sizeMedian: document.getElementById("labSizeMedian"),
    sizeSigma: document.getElementById("labSizeSigma"),
    mmMix: document.getElementById("labMmMix"),
    retailMix: document.getElementById("labRetailMix"),
    instMix: document.getElementById("labInstMix"),
    generateBtn: document.getElementById("labGenerateBtn"),
    generateOnlyBtn: document.getElementById("labGenerateOnlyBtn"),
    cancelBtn: document.getElementById("labCancelBtn"),
    progress: document.getElementById("labProgress"),
    progressBar: document.getElementById("labProgressBar"),
    progressPct: document.getElementById("labProgressPct"),
    stageText: document.getElementById("labStageText"),
    progressMessage: document.getElementById("labProgressMessage"),
    fileInput: document.getElementById("labFileInput"),
    defaultResource: document.getElementById("labDefaultResource"),
    sessionDate: document.getElementById("labSessionDate"),
    uploadBtn: document.getElementById("labUploadBtn"),
    newBtn: document.getElementById("labNewBtn"),
    empty: document.getElementById("labEmpty"),
    resultContent: document.getElementById("labResultContent"),
    resultTitle: document.getElementById("labResultTitle"),
    resultMeta: document.getElementById("labResultMeta"),
    downloads: document.getElementById("labDownloads"),
    summary: document.getElementById("labSummary"),
    marketPanel: document.getElementById("labMarketPanel"),
    marketResource: document.getElementById("labMarketResource"),
    marketTableToggle: document.getElementById("labMarketTableToggle"),
    marketCanvas: document.getElementById("labMarketCanvas"),
    marketTooltip: document.getElementById("labMarketTooltip"),
    marketTable: document.getElementById("labMarketTable"),
    report: document.getElementById("labReport"),
    events: document.getElementById("labEvents"),
    eventCount: document.getElementById("labEventCount"),
    recipe: document.getElementById("labRecipe"),
};

const lab = {
    jobId: null,
    running: false,
    polling: null,
    pollingBusy: false,
    pollFailures: 0,
    result: null,
    chart: null,
    tableVisible: false,
    bannerKind: "info",
};

function initLab() {
    if (!el.generateBtn) return;

    el.sessionDate.value = todayLocalISO();
    const start = new Date();
    start.setHours(9, 15, 0, 0);
    el.start.value = toDateTimeLocal(start);

    populatePresets();
    lab.chart = mountMarketChart({
        canvas: el.marketCanvas,
        tooltip: el.marketTooltip,
        emptyText: "No market data yet.",
    });

    el.preset.addEventListener("change", () => applyPreset(el.preset.value));
    el.generateBtn.addEventListener("click", () => startGenerate(true));
    el.generateOnlyBtn.addEventListener("click", () => startGenerate(false));
    el.cancelBtn.addEventListener("click", cancelJob);
    el.uploadBtn.addEventListener("click", () => {
        const file = el.fileInput.files?.[0];
        if (!file) {
            toast("Choose an .xlsx workbook first.", "error");
            return;
        }
        uploadFile(file);
    });
    el.newBtn.addEventListener("click", resetLab);
    el.marketResource.addEventListener("change", drawMarket);
    el.marketTableToggle.addEventListener("click", toggleMarketTable);

    [
        el.orders,
        el.durationValue,
        el.durationUnit,
        el.resources,
        el.volatility,
        el.tick,
        el.arrival,
        el.buyBias,
        el.aggressive,
        el.roundBias,
        el.correlation,
        el.sizeMedian,
        el.sizeSigma,
        el.mmMix,
        el.retailMix,
        el.instMix,
    ].forEach((input) => {
        input.addEventListener("input", updateEstimate);
        input.addEventListener("change", updateEstimate);
    });

    document.addEventListener("re:viewchange", (event) => {
        if (event.detail.view === "lab" && lab.result) {
            requestAnimationFrame(refreshVisuals);
        }
    });

    updateEstimate();
    applyPreset("balanced");
    showBanner("");
    setRunning(false);
}

function populatePresets() {
    const presets = config.presets || [];
    el.preset.replaceChildren();
    presets.forEach((preset) => {
        const option = document.createElement("option");
        option.value = preset.id;
        option.textContent = preset.label;
        el.preset.appendChild(option);
    });
    if (presets.some((preset) => preset.id === "balanced")) {
        el.preset.value = "balanced";
    } else if (presets.length) {
        el.preset.value = presets[0].id;
    }
}

function applyPreset(presetId) {
    const preset = (config.presets || []).find((item) => item.id === presetId);
    if (!preset) return;
    const params = preset.params || {};
    el.presetDescription.textContent = preset.description || "";
    if (params.arrival) el.arrival.value = params.arrival;

    const setNumber = (input, value, multiplier = 1, digits = 0) => {
        if (value === undefined || value === null) return;
        const number = Number(value) * multiplier;
        input.value = String(
            digits ? Number(number.toFixed(digits)) : Math.round(number)
        );
    };

    setNumber(el.volatility, params.volatility_bps, 1, 1);
    setNumber(el.tick, params.tick_size, 1, 4);
    setNumber(el.buyBias, params.buy_bias, 100);
    setNumber(el.aggressive, params.aggressive_ratio, 100);
    setNumber(el.roundBias, params.round_number_bias, 100);
    setNumber(el.correlation, params.correlation, 100);
    setNumber(el.sizeMedian, params.size_median, 1, 1);
    setNumber(el.sizeSigma, params.size_sigma, 1, 2);
    if (params.participant_mix) {
        setNumber(el.mmMix, params.participant_mix.market_maker, 100);
        setNumber(el.retailMix, params.participant_mix.retail, 100);
        setNumber(el.instMix, params.participant_mix.institution, 100);
    }
    updateEstimate();
}

function updateEstimate() {
    const orders = Number(el.orders.value);
    const duration =
        Number(el.durationValue.value) *
        (el.durationUnit.value === "minutes" ? 60 : 1);
    if (!Number.isFinite(orders) || !Number.isFinite(duration) || orders <= 0) {
        el.estimate.textContent = "—";
        return;
    }
    el.estimate.textContent = `${fmtCompact(orders)} orders · ${fmtSeconds(duration)}`;
}

function parseResources(text) {
    const items = String(text || "")
        .split(/[,;\n]+/)
        .map((part) => part.trim())
        .filter(Boolean);
    if (!items.length) throw new Error("Add at least one resource.");
    const seen = new Set();
    return items.map((item) => {
        const [rawName, rawPrice] = item.split(":").map((part) => part.trim());
        const name = String(rawName || "").toUpperCase();
        if (!name) throw new Error("Resource names cannot be empty.");
        if (seen.has(name)) throw new Error(`Duplicate resource: ${name}`);
        seen.add(name);
        const basePrice = rawPrice === undefined || rawPrice === "" ? 100 : Number(rawPrice);
        if (!Number.isFinite(basePrice) || basePrice <= 0) {
            throw new Error(`Base price for ${name} must be positive.`);
        }
        return { name, base_price: basePrice };
    });
}

function collectParams() {
    const orders = Number(el.orders.value);
    if (!Number.isInteger(orders) || orders <= 0) {
        throw new Error("Orders must be a positive whole number.");
    }
    if (orders > (config.labMaxOrders || 250000)) {
        throw new Error(`Orders cannot exceed ${fmtInt(config.labMaxOrders)}.`);
    }
    const durationValue = Number(el.durationValue.value);
    if (!Number.isFinite(durationValue) || durationValue <= 0) {
        throw new Error("Duration must be greater than zero.");
    }
    const durationSeconds =
        durationValue * (el.durationUnit.value === "minutes" ? 60 : 1);
    const seed = Number(el.seed.value);
    if (!Number.isInteger(seed) || seed < 0) {
        throw new Error("Seed must be a non-negative whole number.");
    }
    const volatility = Number(el.volatility.value);
    const tick = Number(el.tick.value);
    if (!Number.isFinite(tick) || tick <= 0) {
        throw new Error("Tick size must be positive.");
    }
    const mix = {
        market_maker: Number(el.mmMix.value),
        retail: Number(el.retailMix.value),
        institution: Number(el.instMix.value),
    };
    if (!Object.values(mix).every(Number.isFinite) || Object.values(mix).reduce((a, b) => a + b, 0) <= 0) {
        throw new Error("Participant mix must contain at least one positive value.");
    }
    return {
        preset: el.preset.value,
        orders,
        duration_seconds: Math.round(durationSeconds),
        start: el.start.value || null,
        seed,
        resources: parseResources(el.resources.value),
        arrival: el.arrival.value,
        volatility_bps: volatility,
        buy_bias: Number(el.buyBias.value) / 100,
        participant_mix: mix,
        size_median: Number(el.sizeMedian.value),
        size_sigma: Number(el.sizeSigma.value),
        aggressive_ratio: Number(el.aggressive.value) / 100,
        tick_size: tick,
        round_number_bias: Number(el.roundBias.value) / 100,
        correlation: Number(el.correlation.value) / 100,
    };
}

function setRunning(running) {
    lab.running = running;
    el.generateBtn.disabled = running;
    el.generateOnlyBtn.disabled = running;
    el.uploadBtn.disabled = running;
    el.cancelBtn.classList.toggle("is-hidden", !running);
    el.progress.classList.toggle("is-hidden", !running && !lab.result);
    el.badge.textContent = running ? "running" : lab.result ? "done" : "idle";
}

function setProgress(progress, stage, message) {
    const value = Math.max(0, Math.min(100, Number(progress) || 0));
    el.progress.classList.remove("is-hidden");
    el.progressBar.style.width = `${value}%`;
    el.progressPct.textContent = `${Math.round(value)}%`;
    el.stageText.textContent = String(stage || "working");
    el.progressMessage.textContent = message || "Working…";
}

function showBanner(message, kind = "info") {
    lab.bannerKind = kind;
    if (!message) {
        el.banner.classList.add("is-hidden");
        el.banner.textContent = "";
        return;
    }
    el.banner.textContent = message;
    el.banner.className = `re-banner is-${kind}`;
    el.banner.classList.remove("is-hidden");
}

function showError(message, details = []) {
    showBanner(message, "error");
    if (details?.length) {
        const list = document.createElement("ul");
        details.slice(0, 10).forEach((detail) => {
            const item = document.createElement("li");
            item.textContent = detail;
            list.appendChild(item);
        });
        el.banner.appendChild(list);
    }
    toast(message, "error", 6500);
}

async function startGenerate(analyze) {
    if (lab.running) return;
    let params;
    try {
        params = collectParams();
    } catch (error) {
        toast(error.message, "error");
        return;
    }
    showBanner("");
    await startJob({
        url: "/api/lab/jobs/",
        options: {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken(),
            },
            body: JSON.stringify({ ...params, analyze }),
        },
        message: analyze ? "Submitting generation job…" : "Submitting workbook job…",
    });
}

async function startJob({ url, options, message }) {
    setRunning(true);
    setProgress(0, "queued", message || "Starting…");
    el.badge.textContent = "queued";
    if (lab.result) {
        el.resultContent.classList.add("is-stale");
    }
    try {
        const response = await fetch(url, options);
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(payload.error || `HTTP ${response.status}`);
        }
        lab.jobId = payload.job_id;
        lab.pollFailures = 0;
        setProgress(payload.progress || 0, payload.stage || "queued", payload.message || "Queued");
        startPolling();
    } catch (error) {
        setRunning(false);
        el.resultContent.classList.remove("is-stale");
        el.badge.textContent = "error";
        showError(error.message || "Could not start the job.");
    }
}

async function uploadFile(file, { reason = "" } = {}) {
    if (lab.running) {
        toast("A Data Lab job is already running.", "error");
        return;
    }
    if (!file.name.toLowerCase().endsWith(".xlsx")) {
        toast("Data Lab uploads must be .xlsx workbooks.", "error");
        return;
    }
    showBanner(reason, "info");
    const form = new FormData();
    form.append("file", file);
    form.append("default_resource", el.defaultResource.value || "DEFAULT");
    form.append("session_date", el.sessionDate.value || todayLocalISO());
    await startJob({
        url: "/api/lab/upload/",
        options: {
            method: "POST",
            headers: { "X-CSRFToken": csrfToken() },
            body: form,
        },
        message: "Uploading workbook…",
    });
    if (el.fileInput) el.fileInput.value = "";
}

function startPolling() {
    stopPolling();
    lab.polling = setInterval(pollJob, 650);
    pollJob();
}

function stopPolling() {
    if (lab.polling) {
        clearInterval(lab.polling);
        lab.polling = null;
    }
    lab.pollingBusy = false;
}

async function pollJob() {
    if (!lab.jobId || lab.pollingBusy) return;
    lab.pollingBusy = true;
    try {
        const response = await fetch(`/api/lab/jobs/${lab.jobId}/`, {
            headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const payload = await response.json();
        lab.pollFailures = 0;
        setProgress(payload.progress, payload.stage, payload.message);
        el.badge.textContent = payload.status;
        if (payload.status === "done") {
            stopPolling();
            setProgress(100, "done", payload.message || "Analysis complete.");
            await loadResult();
            setRunning(false);
            el.badge.textContent = "done";
            toast("Data Lab analysis complete.", "success");
        } else if (payload.status === "failed" || payload.status === "cancelled") {
            stopPolling();
            setRunning(false);
            el.resultContent.classList.remove("is-stale");
            el.badge.textContent = payload.status;
            showError(
                payload.error || payload.message || "The Data Lab job failed.",
                payload.error_details || []
            );
        }
    } catch (error) {
        lab.pollFailures += 1;
        if (lab.pollFailures >= 8) {
            stopPolling();
            setRunning(false);
            el.badge.textContent = "error";
            showError(`Lost contact with the Data Lab job: ${error.message}`);
        }
    } finally {
        lab.pollingBusy = false;
    }
}

async function loadResult() {
    const response = await fetch(`/api/lab/jobs/${lab.jobId}/result/`, {
        headers: { Accept: "application/json" },
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `HTTP ${response.status}`);
    }
    const result = await response.json();
    renderResult(result);
}

async function cancelJob() {
    if (!lab.jobId || !lab.running) return;
    el.cancelBtn.disabled = true;
    try {
        await fetch(`/api/lab/jobs/${lab.jobId}/cancel/`, {
            method: "POST",
            headers: { "X-CSRFToken": csrfToken() },
        });
        toast("Cancelling the job…", "info");
    } catch (error) {
        toast("Could not cancel the job.", "error");
    } finally {
        el.cancelBtn.disabled = false;
    }
}

function renderResult(result) {
    lab.result = result;
    el.resultContent.classList.remove("is-stale");
    el.empty.classList.add("is-hidden");
    el.resultContent.classList.remove("is-hidden");
    el.progress.classList.remove("is-hidden");

    const summary = result.summary || {};
    const report = result.report;
    const sourceName = result.source?.file_name || "Synthetic dataset";
    el.resultTitle.textContent =
        report?.title || result.params?.preset || sourceName || "Data Lab result";
    el.resultMeta.textContent = `${fmtInt(summary.orders)} orders · ${fmtInt(
        summary.trades
    )} trades · ${sourceName}`;

    renderDownloads(result);
    if (report) {
        el.summary.classList.add("is-hidden");
        el.summary.replaceChildren();
    } else {
        el.summary.classList.remove("is-hidden");
        renderBasicSummary(summary, result);
    }

    const marketResources = Object.keys(result.market || {});
    if (marketResources.length) {
        el.marketPanel.classList.remove("is-hidden");
        el.marketResource.replaceChildren();
        marketResources.forEach((resource) => {
            const option = document.createElement("option");
            option.value = resource;
            option.textContent = resource;
            el.marketResource.appendChild(option);
        });
        el.marketResource.value = marketResources[0];
        lab.tableVisible = false;
        el.marketTable.classList.add("is-hidden");
        el.marketTableToggle.classList.remove("is-active");
    } else {
        el.marketPanel.classList.add("is-hidden");
    }

    if (report) {
        el.report.classList.remove("is-hidden");
        renderReport(el.report, report, { embedded: true, includeEvents: false });
    } else {
        el.report.classList.add("is-hidden");
        destroyReport(el.report);
    }

    renderEvents(result.events || []);
    renderRecipe(result);

    if (getView() === "lab") {
        requestAnimationFrame(refreshVisuals);
    }
}

function renderBasicSummary(summary, result) {
    const resources = Object.keys(result.market || {}).length;
    el.summary.innerHTML = `
        <div class="re-kpi-tile"><span>Orders</span><strong>${fmtInt(summary.orders)}</strong><em>generated</em></div>
        <div class="re-kpi-tile"><span>Resources</span><strong>${fmtInt(resources || (result.source?.resources || []).length)}</strong><em>books</em></div>
        <div class="re-kpi-tile"><span>Source</span><strong>${escapeHtml(result.source?.kind || "generated")}</strong><em>workbook ready</em></div>
    `;
}

function renderDownloads(result) {
    el.downloads.replaceChildren();
    const downloads = result.downloads || {};
    const items = [];
    if (downloads.orders) {
        items.push({
            href: downloads.orders,
            label: result.source?.kind === "upload" ? "Source workbook" : "Orders workbook",
            icon: "bi-file-earmark-spreadsheet",
        });
    }
    if (downloads.trades) {
        items.push({ href: downloads.trades, label: "Export trades", icon: "bi-file-earmark-excel" });
    }
    if (downloads.report) {
        items.push({
            href: downloads.report,
            label: "Export report",
            icon: "bi-file-earmark-arrow-down",
        });
    }
    items.forEach((item) => {
        const link = document.createElement("a");
        link.className = "re-btn";
        link.href = item.href;
        link.download = "";
        const icon = document.createElement("i");
        icon.className = `bi ${item.icon}`;
        link.append(icon, document.createTextNode(` ${item.label}`));
        el.downloads.appendChild(link);
    });
}

function renderEvents(events) {
    el.events.replaceChildren();
    el.eventCount.textContent = `${events.length} event${events.length === 1 ? "" : "s"}`;
    if (!events.length) {
        const empty = document.createElement("div");
        empty.className = "re-empty";
        empty.textContent = "No explicit events in this recipe.";
        el.events.appendChild(empty);
        return;
    }
    events.forEach((event) => {
        const item = document.createElement("div");
        item.className = "re-event-item";

        const kind = document.createElement("span");
        kind.className = "re-event-kind";
        kind.textContent = String(event.kind || "event").replaceAll("_", " ");

        const time = document.createElement("span");
        time.className = "re-event-time";
        const start = event.start ? new Date(event.start) : null;
        time.textContent = start && !Number.isNaN(start.getTime())
            ? start.toLocaleTimeString([], { hour12: false })
            : "—";

        const detail = document.createElement("span");
        detail.className = "re-event-detail";
        detail.textContent = event.detail || "";

        item.append(kind, time, detail);
        el.events.appendChild(item);
    });
}

function renderRecipe(result) {
    const params = result.params || {};
    const summary = result.summary || {};
    const resources =
        params.resources?.map((resource) =>
            typeof resource === "string" ? resource : resource.name
        ) ||
        result.source?.resources ||
        [];
    const mix = params.participant_mix;
    const rows = [
        ["Source", result.source?.file_name || "generated"],
        ["Seed", params.seed ?? "—"],
        ["Orders", fmtInt(summary.orders)],
        ["Simulated duration", fmtSeconds(summary.duration_seconds)],
        ["Resources", resources.join(", ") || "—"],
        ["Arrival", params.arrival || "—"],
        ["Volatility", params.volatility_bps != null ? `${params.volatility_bps} bps/min` : "—"],
        ["Tick size", params.tick_size ?? "—"],
        ["Buy bias", params.buy_bias != null ? fmtPct(params.buy_bias * 100) : "—"],
        ["Aggressive", params.aggressive_ratio != null ? fmtPct(params.aggressive_ratio * 100) : "—"],
        ["Round-number bias", params.round_number_bias != null ? fmtPct(params.round_number_bias * 100) : "—"],
        ["Correlation", params.correlation != null ? fmtPct(params.correlation * 100) : "—"],
        [
            "Participant mix",
            mix
                ? `MM ${fmtPct(mix.market_maker * 100)} · Retail ${fmtPct(
                      mix.retail * 100
                  )} · Inst ${fmtPct(mix.institution * 100)}`
                : "—",
        ],
        ["Size median / sigma", `${params.size_median ?? "—"} / ${params.size_sigma ?? "—"}`],
        ["Preset", params.preset || "—"],
    ];
    el.recipe.replaceChildren();
    rows.forEach(([label, value]) => {
        const item = document.createElement("div");
        item.className = "re-recipe-item";
        const span = document.createElement("span");
        span.textContent = label;
        const strong = document.createElement("strong");
        strong.textContent = String(value);
        item.append(span, strong);
        el.recipe.appendChild(item);
    });
}

function drawMarket() {
    if (!lab.chart || !lab.result) return;
    const resource = el.marketResource.value;
    const market = lab.result.market?.[resource] || null;
    lab.chart.draw(market);
    if (lab.tableVisible) renderMarketTable(el.marketTable, market);
}

function toggleMarketTable() {
    lab.tableVisible = !lab.tableVisible;
    el.marketTable.classList.toggle("is-hidden", !lab.tableVisible);
    el.marketTableToggle.classList.toggle("is-active", lab.tableVisible);
    if (lab.tableVisible) {
        const resource = el.marketResource.value;
        renderMarketTable(el.marketTable, lab.result?.market?.[resource] || null);
    }
}

function refreshVisuals() {
    if (!lab.result) return;
    drawMarket();
    if (lab.result.report) {
        renderReport(el.report, lab.result.report, {
            embedded: true,
            includeEvents: false,
        });
    }
}

function resetLab() {
    if (lab.running) {
        toast("Cancel the running job before starting over.", "error");
        return;
    }
    stopPolling();
    lab.jobId = null;
    lab.result = null;
    lab.tableVisible = false;
    if (lab.chart) lab.chart.clear();
    destroyReport(el.report);
    el.report.classList.add("is-hidden");
    el.marketPanel.classList.add("is-hidden");
    el.resultContent.classList.add("is-hidden");
    el.resultContent.classList.remove("is-stale");
    el.empty.classList.remove("is-hidden");
    el.summary.replaceChildren();
    el.downloads.replaceChildren();
    el.events.replaceChildren();
    el.recipe.replaceChildren();
    el.progress.classList.add("is-hidden");
    el.progressBar.style.width = "0%";
    el.progressPct.textContent = "0%";
    el.stageText.textContent = "Queued";
    el.progressMessage.textContent = "Waiting…";
    el.badge.textContent = "idle";
    el.marketTable.classList.add("is-hidden");
    el.marketTableToggle.classList.remove("is-active");
    showBanner("");
    setRunning(false);
}

export async function analyzeUpload(file, reason = "") {
    setView("lab");
    const panel = document.querySelector('[data-view-panel="lab"]');
    if (panel) panel.scrollTop = 0;
    if (reason) showBanner(reason, "info");
    await uploadFile(file, { reason });
}

initLab();
