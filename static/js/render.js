import { MAX_TAPE_ROWS, state } from "./state.js";
import { themeTokens } from "./theme.js";
import {
    fmtClock,
    fmtInt,
    fmtMb,
    fmtMoney,
    fmtShortTime,
    hexToRgba,
} from "./utils.js";

const byId = (id) => document.getElementById(id);

export const el = {
    connPill: byId("connPill"),
    connText: byId("connText"),
    runPill: byId("runPill"),
    runText: byId("runText"),
    simClock: byId("simClock"),

    runBtn: byId("runBtn"),
    pauseBtn: byId("pauseBtn"),
    stepBtn: byId("stepBtn"),
    resetBtn: byId("resetBtn"),
    speedButtons: [...document.querySelectorAll(".re-speed")],
    tabs: [...document.querySelectorAll(".re-tabs .re-tab[data-view]")],

    dropzone: byId("dropzone"),
    fileInput: byId("fileInput"),
    defaultResource: byId("defaultResource"),
    sessionDate: byId("sessionDate"),
    routingHint: byId("routingHint"),

    stagedBadge: byId("stagedBadge"),
    fileMeta: byId("fileMeta"),
    fileName: byId("fileName"),
    metaRows: byId("metaRows"),
    metaResources: byId("metaResources"),
    metaWindow: byId("metaWindow"),
    metaValid: byId("metaValid"),
    stagingErrors: byId("stagingErrors"),
    errorList: byId("errorList"),
    nextUp: byId("nextUp"),
    queueCount: byId("queueCount"),
    progressBar: byId("progressBar"),
    progressText: byId("progressText"),
    progressPct: byId("progressPct"),

    resourceSelect: byId("resourceSelect"),
    ladderView: byId("ladderView"),
    treeView: byId("treeView"),
    marketView: byId("marketView"),
    marketCanvas: byId("marketCanvas"),
    marketTooltip: byId("marketTooltip"),
    marketTable: byId("marketTable"),
    marketTableToggle: byId("marketTableToggle"),
    askLevels: byId("askLevels"),
    bidLevels: byId("bidLevels"),
    spreadValue: byId("spreadValue"),
    lastPrice: byId("lastPrice"),
    bookOrders: byId("bookOrders"),
    bidTree: byId("bidTree"),
    askTree: byId("askTree"),

    statRss: byId("statRss"),
    statPy: byId("statPy"),
    statPeak: byId("statPeak"),
    statCpu: byId("statCpu"),
    statMatchAvg: byId("statMatchAvg"),
    statOrders: byId("statOrders"),
    statTrades: byId("statTrades"),
    statVolume: byId("statVolume"),
    statQueue: byId("statQueue"),
    statHeapOps: byId("statHeapOps"),
    telemetryMode: byId("telemetryMode"),
    reportBtn: byId("reportBtn"),

    tradeCount: byId("tradeCount"),
    tradeRows: byId("tradeRows"),
    tapeEmpty: byId("tapeEmpty"),
    tapeNote: byId("tapeNote"),
    tradeExportBtn: byId("tradeExportBtn"),

    heapResource: byId("heapResource"),
    bidHeapArray: byId("bidHeapArray"),
    askHeapArray: byId("askHeapArray"),
};

const RUN_LABELS = {
    idle: "idle",
    running: "running",
    paused: "paused",
    finishing: "finishing",
    finished: "finished",
    error: "error",
};

export function renderAll() {
    renderStatus();
    renderStaging();
    renderBook();
    renderTelemetry();
}

export function renderStatus() {
    const connected = state.connection === "connected";
    if (connected) {
        el.connPill.className = "re-pill re-pill-ok";
        el.connText.textContent = "ws live";
    } else if (state.connection === "connecting") {
        el.connPill.className = "re-pill re-pill-warn";
        el.connText.textContent = "connecting";
    } else {
        el.connPill.className = "re-pill re-pill-bad";
        el.connText.textContent = "offline";
    }

    let runClass = "re-pill";
    if (state.runStatus === "running") runClass += " re-pill-ok";
    else if (state.runStatus === "paused" || state.runStatus === "finishing") {
        runClass += " re-pill-warn";
    } else if (state.runStatus === "error") runClass += " re-pill-bad";
    else if (state.runStatus === "finished") runClass += " re-pill-ok";
    el.runPill.className = runClass;
    el.runText.textContent = RUN_LABELS[state.runStatus] || state.runStatus;

    el.simClock.textContent = state.rows.length
        ? fmtClock(state.simTime)
        : "--:--:--.---";

    const hasValidRows = state.rows.length > 0 && state.errors.length === 0;
    const stalled = state.connectionWasLost;
    el.runBtn.disabled =
        state.busy || !connected || !hasValidRows || state.started;
    el.pauseBtn.disabled = !state.started || state.finished || stalled;
    el.stepBtn.disabled =
        !state.started || state.finished || state.playing || state.inFlight || stalled;
    el.resetBtn.disabled = !state.rows.length && !state.started;
    if (el.reportBtn) el.reportBtn.disabled = !state.runId;
    if (el.tradeExportBtn) el.tradeExportBtn.disabled = !state.runId;

    const pauseIcon = el.pauseBtn.querySelector("i");
    if (pauseIcon) {
        pauseIcon.className = state.playing ? "bi bi-pause-fill" : "bi bi-play-fill";
    }
    el.pauseBtn.title = state.playing ? "Pause simulation (Space)" : "Resume simulation (Space)";

    for (const button of el.speedButtons) {
        button.classList.toggle(
            "is-active",
            Number(button.dataset.speed) === Number(state.speed)
        );
    }
}

export function renderStaging() {
    const remaining = state.staging ? state.staging.size : 0;
    const total = state.totalRows || state.rows.length;
    el.stagedBadge.textContent = `${remaining} left`;
    el.queueCount.textContent = String(remaining);

    el.fileMeta.classList.toggle("is-hidden", !state.fileName);
    el.fileName.textContent = state.fileName || "—";
    const meta = state.stagingMeta;
    el.metaRows.textContent = meta
        ? `${meta.validRows} / ${meta.totalRows}`
        : String(state.rows.length);
    el.metaResources.textContent = meta
        ? `${meta.resources.length} · ${meta.resources.join(", ")}`
        : "—";
    el.metaWindow.textContent =
        meta && meta.start !== null && meta.end !== null
            ? `${fmtShortTime(meta.start)} → ${fmtShortTime(meta.end)}`
            : "—";
    el.metaValid.textContent = `${state.rows.length} orders`;

    el.stagingErrors.classList.toggle("is-hidden", state.errors.length === 0);
    if (state.errors.length) {
        const fragment = document.createDocumentFragment();
        state.errors.slice(0, 25).forEach((error) => {
            const item = document.createElement("li");
            item.textContent = error.row
                ? `Row ${error.row}: ${error.message}`
                : error.message;
            fragment.appendChild(item);
        });
        if (state.errors.length > 25) {
            const item = document.createElement("li");
            item.textContent = `…and ${state.errors.length - 25} more`;
            fragment.appendChild(item);
        }
        el.errorList.replaceChildren(fragment);
    } else {
        el.errorList.replaceChildren();
    }

    el.nextUp.replaceChildren();
    if (!state.staging || state.staging.size === 0) {
        const item = document.createElement("li");
        item.className = "re-empty";
        item.textContent = state.finished
            ? "Queue empty — run complete."
            : state.rows.length
                ? "Queue empty."
                : "Load a spreadsheet to stage orders.";
        el.nextUp.appendChild(item);
    } else {
        const preview = state.staging.toSorted().slice(0, 5);
        for (const row of preview) {
            const item = document.createElement("li");
            item.className = "re-next-row";
            if (state.playing && row.timestampMs <= state.simTime) {
                item.classList.add("is-due");
            }

            const time = document.createElement("span");
            time.className = "re-next-time";
            time.textContent = fmtShortTime(row.timestampMs);

            const side = document.createElement("span");
            side.className = `re-side ${row.side === "BUY" ? "buy" : "sell"}`;
            side.textContent = row.side;

            const main = document.createElement("span");
            main.className = "re-next-main";
            const strong = document.createElement("b");
            strong.textContent = `${fmtInt(row.quantity)} @ ${fmtMoney(row.price)}`;
            main.appendChild(strong);

            const metaSpan = document.createElement("span");
            metaSpan.className = "re-next-meta";
            metaSpan.textContent = row.resource;

            item.append(time, side, main, metaSpan);
            el.nextUp.appendChild(item);
        }
    }

    const percent = total ? Math.min(100, Math.round((state.processed / total) * 100)) : 0;
    el.progressBar.style.width = `${percent}%`;
    el.progressText.textContent = `${fmtInt(state.processed)} / ${fmtInt(total)} rows`;
    el.progressPct.textContent = `${percent}%`;
}

export function populateResourceSelect(resources, selected) {
    el.resourceSelect.replaceChildren();
    if (!resources.length) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = "No file";
        el.resourceSelect.appendChild(option);
        el.resourceSelect.disabled = true;
        return;
    }

    for (const resource of resources) {
        const option = document.createElement("option");
        option.value = resource;
        option.textContent = resource;
        el.resourceSelect.appendChild(option);
    }
    el.resourceSelect.disabled = false;
    el.resourceSelect.value = resources.includes(selected) ? selected : resources[0];
}

export function renderBook() {
    const resource = state.selectedResource;
    el.heapResource.textContent = resource || "—";
    el.resourceSelect.value = resource || "";

    const book = resource ? state.books.get(resource) : null;
    const heap = resource ? state.heaps.get(resource) : null;

    if (!book) {
        clearLevels(el.askLevels, "asks");
        clearLevels(el.bidLevels, "bids");
        el.spreadValue.textContent = "—";
        el.lastPrice.textContent = "—";
        el.bookOrders.textContent = "0";
        renderTree(el.bidTree, [], "bid");
        renderTree(el.askTree, [], "ask");
        el.bidHeapArray.textContent = "[]";
        el.askHeapArray.textContent = "[]";
        return;
    }

    const asks = [...(book.asks || [])].sort((a, b) => b.price - a.price);
    const bids = [...(book.bids || [])].sort((a, b) => b.price - a.price);
    const maxQuantity = Math.max(
        1,
        ...asks.map((level) => level.quantity),
        ...bids.map((level) => level.quantity)
    );

    renderLevels(el.askLevels, asks, "ask", maxQuantity);
    renderLevels(el.bidLevels, bids, "bid", maxQuantity);

    el.spreadValue.textContent = book.spread === null || book.spread === undefined
        ? "—"
        : fmtMoney(book.spread);
    el.lastPrice.textContent = book.last_trade === null || book.last_trade === undefined
        ? "—"
        : fmtMoney(book.last_trade);
    el.bookOrders.textContent = fmtInt(book.book_orders || 0);

    renderTree(el.bidTree, heap?.bids || [], "bid");
    renderTree(el.askTree, heap?.asks || [], "ask");
    el.bidHeapArray.textContent = formatHeapArray(heap?.bids || [], "bid");
    el.askHeapArray.textContent = formatHeapArray(heap?.asks || [], "ask");
}

function clearLevels(container, side) {
    container.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "re-empty";
    empty.textContent = `No resting ${side}.`;
    container.appendChild(empty);
    container._rows = new Map();
}

function renderLevels(container, levels, side, maxQuantity) {
    if (!levels.length) {
        clearLevels(container, side === "ask" ? "asks" : "bids");
        return;
    }

    if (!container._rows) container._rows = new Map();
    if (container.firstElementChild?.classList.contains("re-empty")) {
        container.replaceChildren();
    }

    const previousRows = container._rows;
    const nextRows = new Map();

    for (const level of levels) {
        const key = Number(level.price).toFixed(2);
        let row = previousRows.get(key);
        const isNew = !row;

        if (!row) {
            row = document.createElement("div");
            row.className = `re-level is-${side}`;
            row.innerHTML = `
                <span class="re-level-price"></span>
                <span class="re-level-bar"><span></span></span>
                <span class="re-level-qty"></span>
                <span class="re-level-orders"></span>
            `;
        }

        const previousQuantity = Number(row.dataset.quantity || 0);
        row.querySelector(".re-level-price").textContent = fmtMoney(level.price);
        row.querySelector(".re-level-qty").textContent = fmtInt(level.quantity);
        row.querySelector(".re-level-orders").textContent = fmtInt(level.orders);
        row.querySelector(".re-level-bar > span").style.width = `${Math.max(
            4,
            Math.round((level.quantity / maxQuantity) * 100)
        )}%`;
        row.dataset.quantity = String(level.quantity);

        if (isNew) {
            row.classList.remove("is-new");
            void row.offsetWidth;
            row.classList.add("is-new");
        } else if (previousQuantity > level.quantity) {
            row.classList.remove("is-fill");
            void row.offsetWidth;
            row.classList.add("is-fill");
        }

        nextRows.set(key, row);
        container.appendChild(row);
    }

    for (const [key, row] of previousRows) {
        if (!nextRows.has(key)) row.remove();
    }
    container._rows = nextRows;
}

const SVG_NS = "http://www.w3.org/2000/svg";
const TREE_NODES = 7;

function renderTree(svg, nodes, side) {
    svg.replaceChildren();
    svg.setAttribute("viewBox", "0 0 360 200");

    const shown = nodes.slice(0, TREE_NODES);
    if (!shown.length) {
        const text = document.createElementNS(SVG_NS, "text");
        text.setAttribute("x", "180");
        text.setAttribute("y", "100");
        text.setAttribute("text-anchor", "middle");
        text.setAttribute("fill", "#5a6b7e");
        text.setAttribute("font-size", "10");
        text.setAttribute("font-family", "JetBrains Mono");
        text.textContent = "empty";
        svg.appendChild(text);
        svg._ids = new Set();
        return;
    }

    const tokens = themeTokens();
    const previousIds = svg._ids || new Set();
    const nextIds = new Set(shown.map((node) => node.order_id));
    const width = 360;
    const padX = 34;
    const top = 30;
    const levelGap = 58;

    const xFor = (index) => {
        const level = Math.floor(Math.log2(index + 1));
        const first = 2 ** level - 1;
        const inLevel = index - first;
        const count = 2 ** level;
        return padX + ((inLevel + 0.5) * (width - padX * 2)) / count;
    };
    const yFor = (index) =>
        top + Math.floor(Math.log2(index + 1)) * levelGap;

    const color = side === "bid" ? tokens.green : tokens.red;
    const fill = hexToRgba(color, 0.1);
    const lineColor = hexToRgba(tokens.muted, 0.3);

    for (let index = 1; index < shown.length; index += 1) {
        const parent = (index - 1) >> 1;
        const line = document.createElementNS(SVG_NS, "line");
        line.setAttribute("x1", String(xFor(parent)));
        line.setAttribute("y1", String(yFor(parent) + 15));
        line.setAttribute("x2", String(xFor(index)));
        line.setAttribute("y2", String(yFor(index) - 15));
        line.setAttribute("stroke", lineColor);
        line.setAttribute("stroke-width", "1");
        svg.appendChild(line);
    }

    shown.forEach((node, index) => {
        const x = xFor(index);
        const y = yFor(index);
        const group = document.createElementNS(SVG_NS, "g");
        group.setAttribute("class", "re-node");
        if (!previousIds.has(node.order_id)) group.classList.add("is-new");

        const title = document.createElementNS(SVG_NS, "title");
        title.textContent = `#${node.order_id} · ${fmtMoney(node.price)} · ${node.remaining} left`;
        group.appendChild(title);

        const rect = document.createElementNS(SVG_NS, "rect");
        rect.setAttribute("x", String(x - 29));
        rect.setAttribute("y", String(y - 15));
        rect.setAttribute("width", "58");
        rect.setAttribute("height", "30");
        rect.setAttribute("rx", "7");
        rect.setAttribute("fill", fill);
        rect.setAttribute("stroke", color);
        rect.setAttribute("stroke-opacity", "0.45");
        group.appendChild(rect);

        const price = document.createElementNS(SVG_NS, "text");
        price.setAttribute("x", String(x));
        price.setAttribute("y", String(y - 1));
        price.setAttribute("text-anchor", "middle");
        price.setAttribute("fill", color);
        price.setAttribute("font-size", "9");
        price.setAttribute("font-family", "JetBrains Mono");
        price.textContent = fmtMoney(node.price);
        group.appendChild(price);

        const id = document.createElementNS(SVG_NS, "text");
        id.setAttribute("x", String(x));
        id.setAttribute("y", String(y + 10));
        id.setAttribute("text-anchor", "middle");
        id.setAttribute("fill", tokens.muted);
        id.setAttribute("font-size", "7");
        id.setAttribute("font-family", "JetBrains Mono");
        id.textContent = `#${node.order_id}`;
        group.appendChild(id);

        svg.appendChild(group);
    });

    if (nodes.length > shown.length) {
        const more = document.createElementNS(SVG_NS, "text");
        more.setAttribute("x", "356");
        more.setAttribute("y", "196");
        more.setAttribute("text-anchor", "end");
        more.setAttribute("fill", tokens.dim);
        more.setAttribute("font-size", "8");
        more.setAttribute("font-family", "JetBrains Mono");
        more.textContent = `+${nodes.length - shown.length} in array`;
        svg.appendChild(more);
    }

    svg._ids = nextIds;
}

function formatHeapArray(nodes, side) {
    if (!nodes.length) return "[]";
    return `[${nodes
        .map((node) => {
            const price = side === "bid" ? -Number(node.price) : Number(node.price);
            return `(${price.toFixed(2)} #${node.order_id} ${node.remaining})`;
        })
        .join(" ")}]`;
}

export function renderTelemetry() {
    const telemetry = state.telemetry;
    const queue = state.staging ? state.staging.size : 0;

    if (telemetry) {
        el.statRss.textContent = telemetry.rss_mb != null ? fmtMb(telemetry.rss_mb) : "—";
        el.statPy.textContent = telemetry.py_current_mb != null
            ? fmtMb(telemetry.py_current_mb)
            : "off";
        el.statPeak.textContent = telemetry.py_peak_mb != null
            ? fmtMb(telemetry.py_peak_mb)
            : "—";
        el.statCpu.textContent = telemetry.cpu_percent != null
            ? `${Number(telemetry.cpu_percent).toFixed(1)}%`
            : "—";
        el.statMatchAvg.textContent = telemetry.orders
            ? `${Number(telemetry.match_ms_avg).toFixed(2)} ms`
            : "—";
        el.statOrders.textContent = fmtInt(telemetry.orders);
        el.statTrades.textContent = fmtInt(telemetry.trades);
        el.statVolume.textContent = fmtInt(telemetry.volume);
        el.statHeapOps.textContent = fmtInt(telemetry.heap_ops);
    } else {
        el.statRss.textContent = "—";
        el.statPy.textContent = "—";
        el.statPeak.textContent = "—";
        el.statCpu.textContent = "—";
        el.statMatchAvg.textContent = "—";
        el.statOrders.textContent = fmtInt(state.processed);
        el.statTrades.textContent = fmtInt(state.tradeTotal);
        el.statVolume.textContent = "—";
        el.statHeapOps.textContent = "—";
    }

    el.statQueue.textContent = fmtInt(queue);
    el.telemetryMode.textContent = state.connection === "connected" ? "live" : "offline";
}

export function appendTradeRows(trades, resource) {
    if (!trades.length) return;

    el.tapeEmpty.classList.add("is-hidden");

    for (const trade of trades) {
        const row = document.createElement("div");
        row.className = "re-trade-row";

        const time = document.createElement("span");
        time.className = "re-trade-time";
        const parsedTime = Date.parse(trade.simulated_at);
        time.textContent = Number.isNaN(parsedTime) ? "—" : fmtClock(parsedTime);

        const resourceCell = document.createElement("span");
        resourceCell.className = "re-trade-resource";
        resourceCell.textContent = resource || "—";

        const quantity = document.createElement("span");
        quantity.className = "re-trade-qty";
        quantity.textContent = fmtInt(trade.quantity);

        const price = document.createElement("span");
        price.className = "re-trade-price";
        price.textContent = fmtMoney(trade.price);

        const link = document.createElement("span");
        link.className = "re-trade-link";
        const buy = document.createElement("b");
        buy.textContent = `#${trade.buy_order_id}`;
        const arrow = document.createElement("i");
        arrow.textContent = "↔";
        const sell = document.createElement("b");
        sell.textContent = `#${trade.sell_order_id}`;
        link.append(buy, arrow, sell);

        const amount = document.createElement("span");
        amount.className = "re-trade-amount";
        amount.textContent = fmtMoney(trade.amount);

        row.append(time, resourceCell, quantity, price, link, amount);
        el.tradeRows.prepend(row);
    }

    while (el.tradeRows.children.length > MAX_TAPE_ROWS) {
        el.tradeRows.lastElementChild.remove();
    }

    state.tradeTotal += trades.length;
    state.trades.unshift(...[...trades].reverse());
    state.trades = state.trades.slice(0, MAX_TAPE_ROWS);
    el.tradeCount.textContent = `${fmtInt(state.tradeTotal)} trades`;
    if (el.tapeNote) {
        el.tapeNote.textContent = `The tape shows the latest ${Math.min(
            el.tradeRows.children.length,
            MAX_TAPE_ROWS
        )} of ${fmtInt(state.tradeTotal)} matches; export includes all trades.`;
    }
}

export function clearTape() {
    el.tradeRows.replaceChildren();
    el.tapeEmpty.classList.remove("is-hidden");
    el.tradeCount.textContent = "0 trades";
    if (el.tapeNote) {
        el.tapeNote.textContent =
            "The tape shows the latest 80 matches; export includes every trade in the run.";
    }
    state.tradeTotal = 0;
    state.trades = [];
}
