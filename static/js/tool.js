import { getConfig } from "./config.js?v=20261205-2";
import { jsonFetch, postJson } from "./api.js?v=20261205-2";
import {
    fmtCompact,
    fmtInt,
    fmtSeconds,
    toDateTimeLocal,
    toast,
} from "./utils.js?v=20261205-2";
import "./theme.js";
import "./info.js";

/**
 * Order-tool page.
 *
 * Generation is a background job because writing 150k rows to an .xlsx takes
 * tens of seconds. When it finishes we can either offer the download or hand
 * the workbook straight to the session processor.
 */

const config = getConfig("re-tool-config");
const byId = (id) => document.getElementById(id);

const el = {
    preset: byId("toolPreset"),
    presetDescription: byId("toolPresetDescription"),
    estimate: byId("toolOrderEstimate"),
    orders: byId("toolOrders"),
    seed: byId("toolSeed"),
    start: byId("toolStart"),
    durationValue: byId("toolDurationValue"),
    durationUnit: byId("toolDurationUnit"),
    resources: byId("toolResources"),
    volatility: byId("toolVolatility"),
    tick: byId("toolTick"),
    arrival: byId("toolArrival"),
    buyBias: byId("toolBuyBias"),
    aggressive: byId("toolAggressive"),
    roundBias: byId("toolRoundBias"),
    correlation: byId("toolCorrelation"),
    sizeMedian: byId("toolSizeMedian"),
    sizeSigma: byId("toolSizeSigma"),
    mmMix: byId("toolMmMix"),
    retailMix: byId("toolRetailMix"),
    instMix: byId("toolInstMix"),

    generateBtn: byId("toolGenerateBtn"),
    downloadOnlyBtn: byId("toolDownloadOnlyBtn"),
    cancelBtn: byId("toolCancelBtn"),
    progress: byId("toolProgress"),
    progressBar: byId("toolProgressBar"),
    progressPct: byId("toolProgressPct"),
    stageText: byId("toolStageText"),
    progressMessage: byId("toolProgressMessage"),

    error: byId("toolError"),
    errorMessage: byId("toolErrorMessage"),
    empty: byId("toolEmpty"),
    result: byId("toolResult"),
    resultTitle: byId("toolResultTitle"),
    resultMeta: byId("toolResultMeta"),
    resultBadge: byId("toolResultBadge"),
    resultStats: byId("toolResultStats"),
    downloadBtn: byId("toolDownloadBtn"),
    openSessionBtn: byId("toolOpenSessionBtn"),
};

const state = {
    jobId: null,
    job: null,
    running: false,
    polling: null,
    pollBusy: false,
    failures: 0,
    openAsSession: false,
};

/* ==========================================================================
   Boot
   ========================================================================== */

function init() {
    if (!el.generateBtn) return;

    const start = new Date();
    start.setHours(9, 15, 0, 0);
    el.start.value = toDateTimeLocal(start);

    populatePresets();
    applyPreset("balanced");

    el.preset.addEventListener("change", () => applyPreset(el.preset.value));
    el.generateBtn.addEventListener("click", () => startGeneration(true));
    el.downloadOnlyBtn.addEventListener("click", () => startGeneration(false));
    el.cancelBtn.addEventListener("click", cancelJob);
    el.openSessionBtn.addEventListener("click", startSessionFromJob);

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
        input?.addEventListener("input", updateEstimate);
        input?.addEventListener("change", updateEstimate);
    });

    updateEstimate();
    setRunning(false);
}

/* ==========================================================================
   Presets and parameters
   ========================================================================== */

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
        const basePrice =
            rawPrice === undefined || rawPrice === "" ? 100 : Number(rawPrice);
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
    if (orders > (config.maxOrders || 250000)) {
        throw new Error(`Orders cannot exceed ${fmtInt(config.maxOrders)}.`);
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
    const tick = Number(el.tick.value);
    if (!Number.isFinite(tick) || tick <= 0) {
        throw new Error("Tick size must be positive.");
    }
    const mix = {
        market_maker: Number(el.mmMix.value),
        retail: Number(el.retailMix.value),
        institution: Number(el.instMix.value),
    };
    if (
        !Object.values(mix).every(Number.isFinite) ||
        Object.values(mix).reduce((total, value) => total + value, 0) <= 0
    ) {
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
        volatility_bps: Number(el.volatility.value),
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

/* ==========================================================================
   Generation job
   ========================================================================== */

async function startGeneration(openAsSession) {
    if (state.running) return;
    let params;
    try {
        params = collectParams();
    } catch (error) {
        toast(error.message, "error");
        return;
    }

    state.openAsSession = Boolean(openAsSession);
    state.failures = 0;
    clearError();
    el.result?.classList.add("is-hidden");
    el.empty?.classList.add("is-hidden");
    setRunning(true);
    setProgress(0, "queued", "Submitting the generation job…");

    try {
        const payload = await postJson("/api/tool/jobs/", params);
        state.jobId = payload.job_id;
        state.job = payload;
        startPolling();
    } catch (error) {
        setRunning(false);
        showError(error.message);
    }
}

function startPolling() {
    stopPolling();
    state.polling = setInterval(pollJob, 700);
    pollJob();
}

function stopPolling() {
    if (state.polling) {
        clearInterval(state.polling);
        state.polling = null;
    }
    state.pollBusy = false;
}

async function pollJob() {
    if (!state.jobId || state.pollBusy) return;
    state.pollBusy = true;
    try {
        const payload = await jsonFetch(`/api/tool/jobs/${state.jobId}/`);
        state.job = payload;
        state.failures = 0;
        setProgress(payload.progress, payload.stage, payload.message);
        if (payload.status === "done") {
            stopPolling();
            setRunning(false);
            if (state.openAsSession) {
                await startSessionFromJob();
            } else {
                renderResult(payload);
                toast("Workbook generated.", "success");
            }
        } else if (payload.status === "failed" || payload.status === "cancelled") {
            stopPolling();
            setRunning(false);
            showError(payload.error || payload.message || "Generation failed.");
        }
    } catch (error) {
        state.failures += 1;
        if (state.failures >= 8) {
            stopPolling();
            setRunning(false);
            showError(`Lost contact with the generation job: ${error.message}`);
        }
    } finally {
        state.pollBusy = false;
    }
}

async function cancelJob() {
    if (!state.jobId || !state.running) return;
    el.cancelBtn.disabled = true;
    try {
        await postJson(`/api/tool/jobs/${state.jobId}/cancel/`, {});
        toast("Cancelling the generation job…", "info");
    } catch (error) {
        toast("Could not cancel the job.", "error");
    } finally {
        el.cancelBtn.disabled = false;
    }
}

/* ==========================================================================
   Result and session handoff
   ========================================================================== */

function renderResult(payload) {
    el.empty?.classList.add("is-hidden");
    el.result?.classList.remove("is-hidden");
    el.progress?.classList.add("is-hidden");
    el.resultBadge.textContent = "workbook ready";
    el.resultTitle.textContent = `Generated ${fmtInt(payload.order_count)} orders`;
    const params = payload.params || {};
    el.resultMeta.textContent = `seed ${params.seed ?? "—"} · ${
        (params.resources || []).map((item) => item.name).join(", ") || "—"
    }`;

    const resources = params.resources || [];
    el.resultStats.innerHTML = `
        <div><span>ORDERS</span><strong>${fmtInt(payload.order_count)}</strong></div>
        <div><span>RESOURCES</span><strong>${fmtInt(resources.length)}</strong></div>
        <div><span>DURATION</span><strong>${fmtSeconds(params.duration_seconds || 0)}</strong></div>
        <div><span>SEED</span><strong>${fmtInt(params.seed)}</strong></div>
    `;

    const ordersUrl = payload.downloads?.orders;
    if (ordersUrl) {
        el.downloadBtn.href = ordersUrl;
        el.downloadBtn.classList.remove("is-hidden");
    } else {
        el.downloadBtn.classList.add("is-hidden");
    }
    el.openSessionBtn.disabled = false;
}

async function startSessionFromJob() {
    if (!state.jobId) return;
    el.openSessionBtn.disabled = true;
    el.result?.classList.remove("is-hidden");
    el.empty?.classList.add("is-hidden");
    el.progress?.classList.remove("is-hidden");
    setProgress(100, "starting", "Sending the workbook to the session processor…");

    try {
        const payload = await postJson("/api/sessions/from-job/", {
            job_id: state.jobId,
        });
        setProgress(100, "starting", "Session created. Opening the player…");
        window.location.assign(`${payload.url}?autoplay=1`);
    } catch (error) {
        el.openSessionBtn.disabled = false;
        showError(error.message);
        if (state.job) renderResult(state.job);
    }
}

/* ==========================================================================
   UI helpers
   ========================================================================== */

function setRunning(running) {
    state.running = running;
    el.generateBtn.disabled = running;
    el.downloadOnlyBtn.disabled = running;
    el.cancelBtn.classList.toggle("is-hidden", !running);
    el.progress?.classList.toggle("is-hidden", !running);
    if (running) {
        el.error?.classList.add("is-hidden");
    }
}

function setProgress(progress, stage, message) {
    const value = Math.max(0, Math.min(100, Number(progress) || 0));
    el.progress?.classList.remove("is-hidden");
    if (el.progressBar) el.progressBar.style.width = `${value}%`;
    if (el.progressPct) el.progressPct.textContent = `${Math.round(value)}%`;
    if (el.stageText) {
        const label = String(stage || "working");
        el.stageText.textContent = label.charAt(0).toUpperCase() + label.slice(1);
    }
    if (el.progressMessage) el.progressMessage.textContent = message || "Working…";
}

function showError(message) {
    if (el.errorMessage) el.errorMessage.textContent = message;
    el.error?.classList.remove("is-hidden");
    toast(message, "error", 6500);
}

function clearError() {
    el.error?.classList.add("is-hidden");
}

init();
