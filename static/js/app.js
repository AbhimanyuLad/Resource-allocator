import { state } from "./state.js";
import { MinHeap } from "./heap.js";
import { parseOrdersWorkbook } from "./excel.js";
import { createSocket } from "./socket.js";
import { initCharts, pushTelemetry, resetCharts } from "./charts.js";
import { getConfig } from "./config.js";
import { analyzeUpload } from "./lab.js";
import { openLiveReport } from "./report.js";
import {
    LiveMarketData,
    mountMarketChart,
    renderMarketTable,
} from "./market.js";
import "./theme.js";
import "./info.js";
import { getView } from "./view.js";
import {
    appendTradeRows,
    clearTape,
    el,
    populateResourceSelect,
    renderAll,
    renderBook,
    renderStatus,
    renderStaging,
    renderTelemetry,
} from "./render.js";
import { fmtClock, fmtInt, todayLocalISO, toast } from "./utils.js";

let socket = null;
let marketChart = null;
let marketDrawPending = false;
let marketTableVisible = false;

const compareRows = (a, b) =>
    a.timestampMs - b.timestampMs || a.rowNumber - b.rowNumber;

/* --------------------------------------------------------------------------
   Boot
   -------------------------------------------------------------------------- */

function init() {
    const config = getConfig();
    el.sessionDate.value = todayLocalISO();
    initCharts();
    populateResourceSelect([], "");
    marketChart = mountMarketChart({
        canvas: el.marketCanvas,
        tooltip: el.marketTooltip,
        emptyText: "No trades in this run yet.",
    });
    if (el.routingHint) {
        el.routingHint.textContent = `Files above ${fmtInt(
            config.liveRowLimit
        )} orders or ${config.liveFileSizeMb} MB switch to the Data Lab automatically.`;
    }
    wireEvents();

    socket = createSocket({
        onMessage: handleMessage,
        onStatus: handleConnectionStatus,
    });

    renderAll();
    requestAnimationFrame(frame);
    document.documentElement.dataset.appReady = "true";
}

window.addEventListener("error", (event) => {
    document.documentElement.dataset.appError = event.message || "error";
});

window.addEventListener("unhandledrejection", (event) => {
    document.documentElement.dataset.appError = String(
        event.reason?.message || event.reason || "unhandled rejection"
    );
});

/* --------------------------------------------------------------------------
   Connection
   -------------------------------------------------------------------------- */

function handleConnectionStatus(status) {
    state.connection = status;

    if (status === "disconnected") {
        if (state.started && !state.finished) {
            state.connectionWasLost = true;
            state.playing = false;
            if (state.runStatus === "running") state.runStatus = "paused";
            toast("Connection lost — simulation paused.", "error");
        }
    } else if (status === "connected") {
        if (state.connectionWasLost && state.started && !state.finished) {
            state.playing = false;
            state.runStatus = "paused";
            toast(
                "Reconnected. Press Reset before running again so the book stays consistent.",
                "error",
                6500
            );
        }
    }

    renderStatus();
    renderTelemetry();
}

function handleMessage(data) {
    switch (data.type) {
        case "connected":
            break;
        case "run_started":
            state.runId = data.run?.id ?? state.runId;
            if (state.started && !state.finished) state.runStatus = "running";
            renderStatus();
            break;
        case "ack":
            handleAck(data);
            break;
        case "telemetry":
            handleTelemetry(data);
            break;
        case "run_finished":
            handleRunFinished(data);
            break;
        case "book":
            handleBook(data);
            break;
        case "error":
            handleError(data);
            break;
        case "reset":
        case "pong":
            break;
        default:
            break;
    }
}

/* --------------------------------------------------------------------------
   Server messages
   -------------------------------------------------------------------------- */

function handleAck(data) {
    if (!state.started) return;

    if (state.staging && state.staging.size) state.staging.pop();
    state.currentRow = null;
    state.inFlight = false;
    state.processed = data.run?.processed_rows ?? state.processed + 1;

    if (data.book) {
        state.books.set(data.book.resource, data.book);
        if (!state.selectedResource) {
            state.selectedResource = data.book.resource;
            populateResourceSelect(
                state.resources.length ? state.resources : [data.book.resource],
                state.selectedResource
            );
        }
    }
    if (data.heap) state.heaps.set(data.heap.resource, data.heap);
    if (data.trades?.length) {
        appendTradeRows(data.trades, data.book?.resource);
        if (state.market) {
            const side = data.order?.side || state.currentRow?.side || "BUY";
            data.trades.forEach((trade) => {
                state.market.addTrade(data.book.resource, {
                    timestampMs: Date.parse(trade.simulated_at),
                    price: trade.price,
                    quantity: trade.quantity,
                    side,
                });
            });
            scheduleMarketDraw();
        }
    }
    if (data.metrics?.cumulative) {
        state.telemetry = {
            ...(state.telemetry || {}),
            ...data.metrics.cumulative,
            book_orders: data.metrics.book_orders,
        };
    }
    if (data.run) {
        state.runId = data.run.id;
        if (data.run.status === "RUNNING" && !state.finished && !state.finishing) {
            state.runStatus = state.playing ? "running" : "paused";
        }
    }

    renderStaging();
    renderBook();
    renderTelemetry();
    renderStatus();

    if (!state.staging || state.staging.size === 0) {
        finishSimulation();
        return;
    }
    pump();
}

function handleTelemetry(data) {
    const now = performance.now();
    const trades = Number(data.trades || 0);

    if (state.lastTelemetryAt) {
        const seconds = (now - state.lastTelemetryAt) / 1000;
        const delta = Math.max(0, trades - state.lastTelemetryTrades);
        state.tps = seconds > 0 ? delta / seconds : 0;
    }
    state.lastTelemetryAt = now;
    state.lastTelemetryTrades = trades;
    state.telemetry = data;

    if (!state.runId && data.run?.id) state.runId = data.run.id;

    if (!state.resources.length && data.books) {
        const names = Object.keys(data.books);
        if (names.length) {
            state.resources = names;
            state.selectedResource = state.selectedResource || names[0];
            populateResourceSelect(state.resources, state.selectedResource);
            renderBook();
        }
    }

    pushTelemetry(data, state.tps);
    renderTelemetry();
    renderStatus();
}

function handleRunFinished(data) {
    if (!state.started) return;
    state.runStatus = "finished";
    state.finished = true;
    state.finishing = false;
    state.playing = false;
    if (data.run?.id) state.runId = data.run.id;
    renderAll();
    scheduleMarketDraw();
    toast("Run complete. Reset to replay.", "success");
}

function handleBook(data) {
    if (data.book) state.books.set(data.book.resource, data.book);
    if (data.heap) state.heaps.set(data.heap.resource, data.heap);
    renderBook();
    scheduleMarketDraw();
}

function handleError(data) {
    const message = data.message || "Unknown exchange error.";
    const row = data.row;
    toast(row ? `Row ${row}: ${message}` : message, "error", 6500);

    if (!state.started || !state.currentRow) return;
    if (row !== null && row !== undefined && row !== state.currentRow.rowNumber) {
        return;
    }

    if (state.staging && state.staging.size) state.staging.pop();
    state.processed += 1;
    state.rowErrors += 1;
    state.currentRow = null;
    state.inFlight = false;
    state.playing = false;
    state.runStatus = /no active run/i.test(message) ? "error" : "paused";

    renderStaging();
    renderStatus();
}

/* --------------------------------------------------------------------------
   File loading
   -------------------------------------------------------------------------- */

async function handleFile(file, { silent = false } = {}) {
    if (!file) return;
    if (!/\.(xlsx|xls)$/i.test(file.name)) {
        toast("Choose an .xlsx or .xls workbook.", "error");
        return;
    }

    const config = getConfig();
    const liveSizeBytes = (config.liveFileSizeMb || 2) * 1024 * 1024;
    if (file.size > liveSizeBytes) {
        if (!file.name.toLowerCase().endsWith(".xlsx")) {
            toast(
                "Large .xls files cannot be analyzed. Save the workbook as .xlsx first.",
                "error",
                7000
            );
            if (el.fileInput) el.fileInput.value = "";
            return;
        }
        const reason = `This workbook is ${(file.size / (1024 * 1024)).toFixed(
            1
        )} MB, above the ${config.liveFileSizeMb} MB live limit. Live replay sends one order at a time; switching to Data Lab batch analysis.`;
        if (el.fileInput) el.fileInput.value = "";
        state.file = null;
        toast(reason, "info", 7000);
        await analyzeUpload(file, reason);
        return;
    }

    if (state.started && !state.finished) {
        resetSimulation({ notify: false });
    }

    state.busy = true;
    state.file = file;
    renderStatus();

    try {
        const buffer = await file.arrayBuffer();
        const result = parseOrdersWorkbook(buffer, {
            fileName: file.name,
            defaultResource: el.defaultResource.value,
            sessionDate: el.sessionDate.value,
        });

        if (result.rows.length > (config.liveRowLimit || 5000)) {
            if (!file.name.toLowerCase().endsWith(".xlsx")) {
                toast(
                    "Large .xls files cannot be analyzed. Save the workbook as .xlsx first.",
                    "error",
                    7000
                );
                return;
            }
            const reason = `This workbook has ${fmtInt(
                result.rows.length
            )} orders, above the ${fmtInt(
                config.liveRowLimit
            )}-order live limit. One-at-a-time replay would be extremely slow; switching to Data Lab batch analysis.`;
            toast(reason, "info", 7000);
            state.busy = false;
            state.file = null;
            renderStatus();
            await analyzeUpload(file, reason);
            return;
        }

        applyWorkbook(result);

        if (!silent) {
            if (result.errors.length) {
                toast(
                    `${result.errors.length} issue(s) found. Fix the workbook and load it again.`,
                    "error",
                    6500
                );
            } else if (result.rows.length) {
                toast(
                    `${result.rows.length} orders staged across ${result.meta.resources.length} resource(s).`,
                    "success"
                );
            } else {
                toast("No valid orders found.", "error");
            }
        }
    } catch (error) {
        toast(`Could not read the workbook: ${error.message}`, "error");
    } finally {
        state.busy = false;
        if (el.fileInput) el.fileInput.value = "";
        renderStatus();
    }
}

function applyWorkbook(result) {
    state.fileName = result.meta.fileName;
    state.sheetName = result.meta.sheetName;
    state.rows = result.rows;
    state.errors = result.errors;
    state.stagingMeta = result.meta;
    state.totalRows = result.rows.length;
    state.resources = result.meta.resources;
    state.selectedResource = result.meta.resources[0] || "";
    state.rowErrors = 0;

    resetRunState();
    clearTape();
    resetCharts();
    populateResourceSelect(state.resources, state.selectedResource);
    renderAll();
}

/* --------------------------------------------------------------------------
   Simulation control
   -------------------------------------------------------------------------- */

function resetRunState() {
    state.started = false;
    state.playing = false;
    state.finished = false;
    state.finishing = false;
    state.runStatus = "idle";
    state.runId = null;
    state.connectionWasLost = false;
    state.processed = 0;
    state.currentRow = null;
    state.inFlight = false;
    state.rowErrors = 0;
    state.books.clear();
    state.heaps.clear();
    state.market = null;
    state.telemetry = null;
    state.history = [];
    state.lastTelemetryAt = 0;
    state.lastTelemetryTrades = 0;
    state.tps = 0;
    state.staging = new MinHeap(compareRows);
    state.rows.forEach((row) => state.staging.push(row));
    state.simTime = state.rows[0]?.timestampMs || 0;
    state.lastReal = performance.now();
    marketTableVisible = false;
    if (marketChart) marketChart.clear();
    if (el.marketTable) el.marketTable.classList.add("is-hidden");
    if (el.marketTableToggle) el.marketTableToggle.classList.remove("is-active");
}

function startSimulation() {
    if (state.busy || !state.rows.length || state.errors.length) return;
    if (state.connection !== "connected") {
        toast("WebSocket is not connected yet.", "error");
        return;
    }
    if (state.started) return;

    resetRunState();
    clearTape();
    resetCharts();
    createLiveMarket();

    state.started = true;
    state.playing = true;
    state.runStatus = "running";
    state.processed = 0;
    state.simTime = state.rows[0].timestampMs;
    state.lastReal = performance.now();

    const sent = socket.send({
        type: "start",
        file_name: state.fileName,
        total_rows: state.rows.length,
    });
    if (!sent) {
        state.started = false;
        state.playing = false;
        state.runStatus = "idle";
        toast("Could not reach the exchange. Check the connection.", "error");
        renderAll();
        return;
    }

    renderAll();
    toast(`Streaming ${state.rows.length} orders at ${state.speed}x.`, "success");
    pump();
}

function pump() {
    if (!state.started || !state.playing || state.finished || state.inFlight) {
        return;
    }
    if (!state.staging || state.staging.size === 0) {
        finishSimulation();
        return;
    }
    const next = state.staging.peek();
    if (!next || next.timestampMs > state.simTime) return;
    sendOrder(next);
}

function sendOrder(row) {
    const sent = socket.send({
        type: "order",
        row: row.rowNumber,
        order: {
            customer_code: row.customerCode,
            resource: row.resource,
            side: row.side,
            quantity: row.quantity,
            price: row.price,
            timestamp: new Date(row.timestampMs).toISOString(),
        },
    });
    if (!sent) {
        state.playing = false;
        state.runStatus = "paused";
        toast("Could not send the order: socket is offline.", "error");
        renderAll();
        return;
    }
    state.currentRow = row;
    state.inFlight = true;
    renderStatus();
}

function finishSimulation() {
    if (!state.started || state.finished || state.finishing) return;
    state.finishing = true;
    state.playing = false;
    state.runStatus = "finishing";
    renderStatus();

    if (!socket.send({ type: "finish" })) {
        state.finished = true;
        state.finishing = false;
        state.runStatus = "finished";
        renderAll();
    }
}

function resetSimulation({ notify = true } = {}) {
    if (state.connection === "connected" && state.started) {
        socket.send({ type: "reset" });
    }
    resetRunState();
    clearTape();
    resetCharts();
    populateResourceSelect(state.resources, state.selectedResource);
    renderAll();
    if (notify) toast("Simulation reset. Press Run to replay.", "info");
}

function togglePause() {
    if (!state.started || state.finished) return;
    state.playing = !state.playing;
    state.lastReal = performance.now();
    state.runStatus = state.playing ? "running" : "paused";
    renderStatus();
    if (state.playing) pump();
}

function stepOne() {
    if (!state.started || state.finished || state.inFlight) return;
    if (!state.staging || state.staging.size === 0) {
        finishSimulation();
        return;
    }

    state.playing = false;
    state.runStatus = "paused";
    state.lastReal = performance.now();

    const next = state.staging.peek();
    state.simTime = Math.max(state.simTime, next.timestampMs);
    el.simClock.textContent = fmtClock(state.simTime);
    sendOrder(next);
    renderStatus();
}

function setSpeed(value) {
    const speed = Number(value);
    if (!Number.isFinite(speed) || speed <= 0) return;
    state.speed = speed;
    renderStatus();
}

/* --------------------------------------------------------------------------
   Market map
   -------------------------------------------------------------------------- */

function createLiveMarket() {
    const config = getConfig();
    if (!state.rows.length) {
        state.market = null;
        return;
    }
    const first = state.rows[0].timestampMs;
    const last = state.rows[state.rows.length - 1].timestampMs;
    const duration = Math.max(1, last - first);
    const bucketCount = config.marketBuckets || 120;
    const bucketMs = Math.max(250, duration / bucketCount);
    state.market = new LiveMarketData({
        startMs: first,
        bucketMs,
        bucketCount,
        priceBins: config.marketPriceBins || 28,
    });
}

function marketTabActive() {
    return el.marketView && !el.marketView.classList.contains("is-hidden");
}

function drawLiveMarket() {
    if (!marketChart) return;
    if (!marketTabActive()) return;
    const market = state.market?.getMarket(state.selectedResource) || null;
    marketChart.draw(market);
    if (marketTableVisible) renderMarketTable(el.marketTable, market);
}

function scheduleMarketDraw() {
    if (!marketTabActive() || marketDrawPending) return;
    marketDrawPending = true;
    setTimeout(() => {
        marketDrawPending = false;
        drawLiveMarket();
    }, 180);
}

function toggleMarketTable() {
    marketTableVisible = !marketTableVisible;
    el.marketTable.classList.toggle("is-hidden", !marketTableVisible);
    el.marketTableToggle.classList.toggle("is-active", marketTableVisible);
    if (marketTableVisible) drawLiveMarket();
}

/* --------------------------------------------------------------------------
   Clock
   -------------------------------------------------------------------------- */

function frame(now) {
    if (state.playing && state.started && !state.finished) {
        const delta = Math.min(now - state.lastReal, 250);
        state.simTime += delta * state.speed;

        // Never let the clock run past the order we are waiting on. This keeps
        // the timeline honest when a high speed outruns the socket round-trip.
        if (state.inFlight && state.currentRow) {
            state.simTime = Math.min(state.simTime, state.currentRow.timestampMs);
        }

        el.simClock.textContent = fmtClock(state.simTime);
        pump();
    }
    state.lastReal = now;
    requestAnimationFrame(frame);
}

/* --------------------------------------------------------------------------
   UI wiring
   -------------------------------------------------------------------------- */

function setBookView(view) {
    el.tabs.forEach((tab) => {
        tab.classList.toggle("is-active", tab.dataset.view === view);
    });
    el.ladderView.classList.toggle("is-hidden", view !== "ladder");
    el.treeView.classList.toggle("is-hidden", view !== "tree");
    el.marketView.classList.toggle("is-hidden", view !== "market");
    if (view === "market") drawLiveMarket();
}

function wireEvents() {
    el.fileInput.addEventListener("change", () => {
        const file = el.fileInput.files?.[0];
        if (file) handleFile(file);
    });

    ["dragenter", "dragover"].forEach((eventName) => {
        el.dropzone.addEventListener(eventName, (event) => {
            event.preventDefault();
            el.dropzone.classList.add("is-dragover");
        });
    });
    ["dragleave", "dragend"].forEach((eventName) => {
        el.dropzone.addEventListener(eventName, () => {
            el.dropzone.classList.remove("is-dragover");
        });
    });
    el.dropzone.addEventListener("drop", (event) => {
        event.preventDefault();
        event.stopPropagation();
        el.dropzone.classList.remove("is-dragover");
        const file = event.dataTransfer?.files?.[0];
        if (file) handleFile(file);
    });

    el.runBtn.addEventListener("click", startSimulation);
    el.pauseBtn.addEventListener("click", togglePause);
    el.stepBtn.addEventListener("click", stepOne);
    el.resetBtn.addEventListener("click", () => resetSimulation());

    for (const button of el.speedButtons) {
        button.addEventListener("click", () => setSpeed(button.dataset.speed));
    }

    el.resourceSelect.addEventListener("change", () => {
        state.selectedResource = el.resourceSelect.value;
        renderBook();
        if (marketTabActive()) drawLiveMarket();
        if (state.connection === "connected" && state.selectedResource) {
            socket.send({ type: "book", resource: state.selectedResource });
        }
    });

    el.tabs.forEach((tab) => {
        tab.addEventListener("click", () => setBookView(tab.dataset.view));
    });

    if (el.marketTableToggle) {
        el.marketTableToggle.addEventListener("click", toggleMarketTable);
    }

    if (el.reportBtn) {
        el.reportBtn.addEventListener("click", () => {
            if (state.runId) openLiveReport(state.runId);
            else toast("Run a simulation first to open a report.", "info");
        });
    }

    if (el.tradeExportBtn) {
        el.tradeExportBtn.addEventListener("click", () => {
            if (!state.runId) {
                toast("Run a simulation first to export trades.", "info");
                return;
            }
            window.location.assign(`/api/runs/${state.runId}/trades.xlsx`);
        });
    }

    document.addEventListener("re:viewchange", (event) => {
        if (event.detail.view === "lab") {
            if (state.playing) {
                state.playing = false;
                if (state.started && !state.finished) state.runStatus = "paused";
                renderStatus();
            }
        } else {
            renderAll();
            if (marketTabActive()) requestAnimationFrame(drawLiveMarket);
        }
    });

    document.addEventListener("re:themechange", () => {
        renderBook();
        renderStatus();
        if (marketTabActive()) drawLiveMarket();
    });

    for (const input of [el.defaultResource, el.sessionDate]) {
        input.addEventListener("change", () => {
            if (state.file) handleFile(state.file, { silent: true });
        });
    }

    document.addEventListener("keydown", (event) => {
        const target = event.target;
        if (
            target instanceof HTMLElement &&
            (target.matches("input, textarea, select") || target.isContentEditable)
        ) {
            return;
        }
        if (event.code === "Space") {
            event.preventDefault();
            if (!state.started) startSimulation();
            else togglePause();
        } else if (event.key.toLowerCase() === "s") {
            event.preventDefault();
            stepOne();
        } else if (event.key.toLowerCase() === "r") {
            event.preventDefault();
            resetSimulation();
        }
    });
}

init();
