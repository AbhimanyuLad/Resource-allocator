import { getConfig } from "./config.js?v=20261205-2";
import { jsonFetch } from "./api.js?v=20261205-2";
import { ReplayEngine } from "./replay.js?v=20261205-2";
import {
    formatHeapArray,
    populateSelect,
    renderLevels,
    renderTree,
} from "./bookview.js?v=20261205-2";
import { mountMarketChart, renderMarketTable } from "./market.js?v=20261205-2";
import { renderReport } from "./report.js?v=20261205-2";
import {
    escapeHtml,
    fmtClockUTC,
    fmtCompact,
    fmtInt,
    fmtMoney,
    fmtPct,
    fmtSeconds,
    fmtShortTimeUTC,
    toast,
} from "./utils.js?v=20261205-2";
import "./theme.js";
import "./info.js";

/* ==========================================================================
   Setup
   ========================================================================== */

const config = getConfig("re-session-config");
const byId = (id) => document.getElementById(id);

const el = {
    processing: byId("sessionProcessing"),
    failed: byId("sessionFailed"),
    ready: byId("sessionReady"),

    processingBar: byId("processingProgressBar"),
    processingPct: byId("processingProgressPct"),
    processingStage: byId("processingStage"),
    processingMessage: byId("processingMessage"),

    statusPill: byId("sessionStatusPill"),
    statusText: byId("sessionStatusText"),
    simClock: byId("simClock"),

    playBtn: byId("replayPlayBtn"),
    stopBtn: byId("replayStopBtn"),
    startBtn: byId("replayStartBtn"),
    endBtn: byId("replayEndBtn"),
    prevBtn: byId("replayPrevBtn"),
    nextBtn: byId("replayNextBtn"),
    speedButtons: [...document.querySelectorAll(".re-speed")],
    scrubber: byId("replayScrubber"),
    positionText: byId("replayPositionText"),
    progressText: byId("replayProgressText"),
    progressBar: byId("replayProgressBar"),
    loadWrap: byId("replayLoad"),
    loadBar: byId("replayLoadBar"),
    loadText: byId("replayLoadText"),
    modeBadge: byId("replayMode"),

    lastOrderBadge: byId("replayLastOrderBadge"),
    now: byId("replayNow"),
    nextUp: byId("replayNextUp"),
    queueCount: byId("replayQueueCount"),
    panelBar: byId("replayPanelProgress"),
    panelText: byId("replayPanelText"),
    panelPct: byId("replayPanelPct"),

    resourceSelect: byId("replayResourceSelect"),
    bookTabs: [...document.querySelectorAll("[data-book-view]")],
    ladderView: byId("replayLadderView"),
    treeView: byId("replayTreeView"),
    marketView: byId("replayMarketView"),
    askLevels: byId("replayAskLevels"),
    bidLevels: byId("replayBidLevels"),
    spread: byId("replaySpread"),
    last: byId("replayLast"),
    bookOrders: byId("replayBookOrders"),
    bidTree: byId("replayBidTree"),
    askTree: byId("replayAskTree"),
    bidHeapArray: byId("replayBidHeapArray"),
    askHeapArray: byId("replayAskHeapArray"),
    heapResource: byId("replayHeapResource"),
    marketCanvas: byId("replayMarketCanvas"),
    marketTooltip: byId("replayMarketTooltip"),
    marketTable: byId("replayMarketTable"),
    marketTableToggle: byId("replayMarketTableToggle"),

    statOrders: byId("replayStatOrders"),
    statTrades: byId("replayStatTrades"),
    statVolume: byId("replayStatVolume"),
    statBook: byId("replayStatBook"),
    statHeapOps: byId("replayStatHeapOps"),
    statQueue: byId("replayStatQueue"),
    statSpeed: byId("replayStatSpeed"),
    statEvent: byId("replayStatEvent"),

    tradeRows: byId("replayTradeRows"),
    tapeEmpty: byId("replayTapeEmpty"),
    tradeCount: byId("replayTradeCount"),
    tapeNote: byId("replayTapeNote"),

    tabs: [...document.querySelectorAll("[data-session-tab]")],
    panes: [...document.querySelectorAll("[data-session-pane]")],
    kpis: byId("sessionKpis"),
    analyticsResource: byId("analyticsMarketResource"),
    analyticsCanvas: byId("analyticsMarketCanvas"),
    analyticsTooltip: byId("analyticsMarketTooltip"),
    analyticsTable: byId("analyticsMarketTable"),
    analyticsTableToggle: byId("analyticsMarketTableToggle"),
    report: byId("sessionReport"),
};

const state = {
    session: config.initial || {},
    header: null,
    events: [],
    engine: null,
    cursor: 0,
    simTime: 0,
    speed: 1,
    playing: false,
    loaded: false,
    loading: false,
    loadAbort: null,
    cursorDrag: false,
    tab: "replay",
    bookView: "ladder",
    resource: "",
    marketTableVisible: false,
    analyticsTableVisible: false,
    analysis: null,
    marketChart: null,
    analyticsChart: null,
    marketDrawPending: false,
    analyticsDrawPending: false,
    pollTimer: null,
    polling: false,
    progressSocket: null,
    lastTick: performance.now(),
};

/* ==========================================================================
   Boot
   ========================================================================== */

function init() {
    state.marketChart = mountMarketChart({
        canvas: el.marketCanvas,
        tooltip: el.marketTooltip,
        emptyText: "No trades at this replay position.",
        timeMode: "utc",
    });
    state.analyticsChart = mountMarketChart({
        canvas: el.analyticsCanvas,
        tooltip: el.analyticsTooltip,
        emptyText: "No trades in this session.",
        timeMode: "utc",
    });

    wireEvents();
    renderClock();

    if (state.session.status === "READY") {
        showReady();
        startLoading();
    } else if (state.session.status === "FAILED") {
        showFailed();
    } else {
        showProcessing();
        watchProgress();
    }

    requestAnimationFrame(frame);
}

/* ==========================================================================
   Processing status
   ========================================================================== */

function showProcessing() {
    el.processing?.classList.remove("is-hidden");
    el.failed?.classList.add("is-hidden");
    el.ready?.classList.add("is-hidden");
    setStatusPill("processing");
}

function showFailed(payload = state.session) {
    el.processing?.classList.add("is-hidden");
    el.failed?.classList.remove("is-hidden");
    el.ready?.classList.add("is-hidden");
    setStatusPill("failed");
    // The server rendered the failure copy; update it if the poll discovered
    // the failure after the page loaded.
    if (payload?.error) {
        const message = el.failed?.querySelector(".re-processing-message");
        if (message) message.textContent = payload.error;
    }
}

function setStatusPill(status) {
    if (!el.statusPill || !el.statusText) return;
    const base = "re-pill";
    if (status === "ready") el.statusPill.className = `${base} re-pill-ok`;
    else if (status === "failed") el.statusPill.className = `${base} re-pill-bad`;
    else el.statusPill.className = `${base} re-pill-warn`;
    el.statusText.textContent = status;
}

/**
 * Prefer the progress WebSocket: the consumer pushes the same status payload
 * the HTTP endpoint returns. If the socket cannot connect, fall back to the
 * polling endpoint so processing never appears frozen.
 */
function watchProgress() {
    if (!window.WebSocket) {
        pollStatus();
        return;
    }

    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${protocol}://${window.location.host}/ws/sessions/${config.sessionId}/`;
    let socket;
    try {
        socket = new WebSocket(url);
    } catch (error) {
        pollStatus();
        return;
    }
    state.progressSocket = socket;
    let terminal = false;

    socket.addEventListener("message", (event) => {
        let payload;
        try {
            payload = JSON.parse(event.data);
        } catch (error) {
            return;
        }
        if (payload.type === "error") {
            terminal = true;
            toast(payload.message || "Session not found.", "error");
            try {
                socket.close();
            } catch (error) {
                // already closing
            }
            return;
        }
        if (!payload.status) return;

        state.session = payload;
        updateProcessing(payload);
        if (payload.status === "READY" || payload.status === "FAILED") {
            terminal = true;
            try {
                socket.close();
            } catch (error) {
                // already closing
            }
            window.location.reload();
        }
    });

    socket.addEventListener("close", () => {
        state.progressSocket = null;
        if (!terminal) pollStatus();
    });

    socket.addEventListener("error", () => {
        // The close event that follows triggers the polling fallback.
    });
}

async function pollStatus() {
    if (state.polling) return;
    state.polling = true;
    try {
        const payload = await jsonFetch(config.statusUrl);
        state.session = payload;
        updateProcessing(payload);
        if (payload.status === "READY" || payload.status === "FAILED") {
            state.polling = false;
            // The page was rendered while the session was still processing,
            // so a refresh is the cleanest way to pick up the final counts,
            // downloads, or error details.
            window.location.reload();
            return;
        }
    } catch (error) {
        toast(`Status check failed: ${error.message}`, "error");
    } finally {
        state.polling = false;
    }
    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(pollStatus, 1000);
}

function updateProcessing(payload) {
    const progress = Math.max(0, Math.min(100, Number(payload.progress) || 0));
    if (el.processingBar) el.processingBar.style.width = `${progress}%`;
    if (el.processingPct) el.processingPct.textContent = `${Math.round(progress)}%`;
    if (el.processingStage) {
        const stage = String(payload.stage || "queued");
        el.processingStage.textContent = stage.charAt(0).toUpperCase() + stage.slice(1);
    }
    if (el.processingMessage && payload.message) {
        el.processingMessage.textContent = payload.message;
    }
}

/* ==========================================================================
   Ready: load timeline + analysis
   ========================================================================== */

function showReady() {
    el.processing?.classList.add("is-hidden");
    el.failed?.classList.add("is-hidden");
    el.ready?.classList.remove("is-hidden");
    setStatusPill("ready");
    updateTransport();
}

function startLoading() {
    if (state.loading || state.loaded) return;
    state.loading = true;
    state.loadAbort = new AbortController();
    loadAnalysis();
    loadTimeline()
        .then(() => {
            state.loading = false;
            state.loaded = true;
            finishLoading();
        })
        .catch((error) => {
            state.loading = false;
            if (error.name === "AbortError") return;
            el.loadText.textContent = `Could not load the replay: ${error.message}`;
            el.loadText.classList.add("is-error");
            toast(`Could not load the replay: ${error.message}`, "error", 7000);
        });
}

async function loadTimeline() {
    const response = await fetch(config.timelineUrl, {
        signal: state.loadAbort.signal,
        headers: { Accept: "application/x-ndjson" },
    });
    if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
    }

    const totalBytes = Number(response.headers.get("Content-Length") || 0);
    let received = 0;
    let buffer = "";
    let lastProgress = 0;

    const consume = (line) => {
        const text = line.trim();
        if (!text) return;
        let value;
        try {
            value = JSON.parse(text);
        } catch (error) {
            // A malformed line means a truncated/corrupt timeline. Stop early
            // rather than replaying a half-understood event.
            throw new Error("The replay timeline is not valid JSON.");
        }

        if (!state.header) {
            if (value.type !== "session" || !Array.isArray(value.resources)) {
                throw new Error("The replay header is missing or invalid.");
            }
            state.header = value;
            state.engine = new ReplayEngine(value, {
                bucketCount: config.marketBuckets,
                priceBins: config.marketPriceBins,
            });
            state.resource = value.resources[0] || "";
            state.simTime = value.start_ms || 0;
            populateSelect(
                el.resourceSelect,
                value.resources,
                state.resource,
                "No resource"
            );
            return;
        }
        state.events.push(value);
    };

    const consumeBuffer = (flush = false) => {
        let newline = buffer.indexOf("\n");
        while (newline !== -1) {
            consume(buffer.slice(0, newline));
            buffer = buffer.slice(newline + 1);
            newline = buffer.indexOf("\n");
        }
        if (flush && buffer.trim()) {
            consume(buffer);
            buffer = "";
        }
    };

    if (!response.body) {
        // Fallback for browsers without ReadableStream on fetch.
        buffer = await response.text();
        consumeBuffer(true);
    } else {
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            received += value.byteLength;
            buffer += decoder.decode(value, { stream: true });
            consumeBuffer();

            const fraction = totalBytes
                ? received / totalBytes
                : state.header?.order_count
                  ? state.events.length / state.header.order_count
                  : 0;
            if (fraction - lastProgress > 0.01) {
                lastProgress = fraction;
                updateLoadProgress(fraction);
            }
        }
        buffer += decoder.decode();
        consumeBuffer(true);
    }

    if (!state.header) {
        throw new Error("The replay timeline is empty.");
    }
    if (state.events.length !== state.header.order_count) {
        toast(
            `Replay loaded ${fmtInt(state.events.length)} of ${fmtInt(
                state.header.order_count
            )} events.`,
            "info"
        );
    }
    updateLoadProgress(1);
}

function updateLoadProgress(fraction) {
    const percent = Math.max(0, Math.min(100, Math.round(fraction * 100)));
    if (el.loadBar) el.loadBar.style.width = `${percent}%`;
    if (el.loadText && percent < 100) {
        el.loadText.textContent = `Streaming the replay timeline… ${percent}%`;
    }
}

function finishLoading() {
    if (el.loadBar) el.loadBar.style.width = "100%";
    if (el.loadText) el.loadText.textContent = "Replay ready.";
    el.loadWrap?.classList.add("is-ready");
    // Hide the loading strip after a moment; the transport carries the state.
    setTimeout(() => el.loadWrap?.classList.add("is-hidden"), 700);

    populateSelect(el.resourceSelect, state.header.resources, state.resource);
    state.cursor = 0;
    state.simTime = state.header.start_ms;
    renderPlayback();
    updateTransport();

    if (location.hash === "#analytics") {
        setTab("analytics");
    }

    const params = new URLSearchParams(window.location.search);
    if (params.has("autoplay")) {
        play();
    }
}

async function loadAnalysis() {
    try {
        const analysis = await jsonFetch(config.analysisUrl);
        state.analysis = analysis;
        renderAnalytics(analysis);
    } catch (error) {
        if (el.report) {
            el.report.innerHTML = `<div class="re-empty">Could not load analytics: ${escapeHtml(
                error.message
            )}</div>`;
        }
    }
}

/* ==========================================================================
   Transport
   ========================================================================== */

function play() {
    if (!state.loaded || !state.events.length) return;
    if (state.cursor >= state.events.length) {
        seekTo(0);
    }
    state.playing = true;
    state.lastTick = performance.now();
    updateTransport();
}

function pause() {
    state.playing = false;
    updateTransport();
}

function togglePlay() {
    if (state.playing) pause();
    else play();
}

function seekTo(index) {
    if (!state.engine) return;
    const target = Math.max(0, Math.min(state.events.length, Math.trunc(index)));
    state.engine.seek(state.events, target);
    state.cursor = target;
    state.simTime =
        target > 0
            ? state.events[target - 1][0]
            : state.header?.start_ms || state.simTime;
    renderPlayback();
}

function stepNext() {
    if (!state.loaded || state.cursor >= state.events.length) return;
    pause();
    const event = state.events[state.cursor];
    state.engine.apply(event);
    state.cursor += 1;
    state.simTime = event[0];
    renderPlayback();
}

function stepPrev() {
    if (!state.loaded || state.cursor <= 0) return;
    pause();
    seekTo(state.cursor - 1);
}

function skipStart() {
    if (!state.loaded) return;
    pause();
    seekTo(0);
}

function stopPlayback() {
    if (!state.loaded) return;
    pause();
    seekTo(0);
}

function skipEnd() {
    if (!state.loaded) return;
    pause();
    // Applying 150k events can take a moment; let the button state paint
    // before the replay starts catching up.
    requestAnimationFrame(() => {
        seekTo(state.events.length);
    });
}

/**
 * Advance simulation time on every animation frame. Events whose timestamp
 * falls inside this frame are applied in order. This is the same "clock owns
 * playback" idea as a media player, just with market events instead of audio.
 */
function frame(now) {
    const delta = Math.min(now - state.lastTick, 250);
    state.lastTick = now;

    if (state.playing && state.loaded) {
        const target = state.simTime + delta * state.speed;
        let applied = false;
        while (
            state.cursor < state.events.length &&
            state.events[state.cursor][0] <= target
        ) {
            state.engine.apply(state.events[state.cursor]);
            state.cursor += 1;
            applied = true;
        }
        state.simTime = Math.min(target, state.header?.end_ms ?? target);

        if (state.cursor >= state.events.length) {
            state.playing = false;
            state.simTime = state.header?.end_ms ?? state.simTime;
        }
        if (applied) renderPlayback();
        else renderClock();
    }
    requestAnimationFrame(frame);
}

function updateTransport() {
    const hasEvents = state.loaded && state.events.length > 0;
    for (const button of [
        el.playBtn,
        el.stopBtn,
        el.startBtn,
        el.endBtn,
        el.prevBtn,
        el.nextBtn,
        ...el.speedButtons,
    ]) {
        if (button) button.disabled = !hasEvents;
    }
    if (el.scrubber) {
        el.scrubber.disabled = !hasEvents;
        el.scrubber.max = String(state.events.length);
        if (!state.cursorDrag) el.scrubber.value = String(state.cursor);
    }

    const icon = el.playBtn?.querySelector("i");
    if (icon) {
        icon.className = state.playing ? "bi bi-pause-fill" : "bi bi-play-fill";
    }
    if (el.playBtn) {
        el.playBtn.title =
            state.loaded && state.cursor >= state.events.length
                ? "Replay from start"
                : "Play / pause (Space)";
    }
    if (el.modeBadge) {
        let label = "paused";
        if (!state.loaded) label = "loading";
        else if (state.playing) label = "playing";
        else if (state.cursor >= state.events.length) label = "finished";
        el.modeBadge.textContent = label;
    }
    for (const button of el.speedButtons) {
        button.classList.toggle(
            "is-active",
            Number(button.dataset.speed) === Number(state.speed)
        );
    }
    if (el.statSpeed) el.statSpeed.textContent = `${state.speed}x`;
    renderClock();
}

function renderClock() {
    const total = state.events.length;
    const percent = total ? (state.cursor / total) * 100 : 0;
    if (el.simClock) {
        el.simClock.textContent = state.loaded
            ? fmtClockUTC(state.simTime)
            : "--:--:--.---";
    }
    if (el.positionText) {
        el.positionText.textContent = `${fmtInt(state.cursor)} / ${fmtInt(total)} orders`;
    }
    if (el.progressText) el.progressText.textContent = `${Math.round(percent)}%`;
    if (el.progressBar) el.progressBar.style.width = `${percent}%`;
    if (el.panelBar) el.panelBar.style.width = `${percent}%`;
    if (el.panelText) {
        el.panelText.textContent = `${fmtInt(state.cursor)} / ${fmtInt(total)} rows`;
    }
    if (el.panelPct) el.panelPct.textContent = `${Math.round(percent)}%`;
    if (el.scrubber && !state.cursorDrag) {
        el.scrubber.value = String(state.cursor);
    }
}

/* ==========================================================================
   Replay rendering
   ========================================================================== */

function renderPlayback() {
    updateTransport();
    renderNow();
    renderNextUp();
    renderStats();
    renderBook();
    renderTape();
    scheduleReplayMarket();
}

function renderNow() {
    const order = state.engine?.lastOrder;
    if (!order) {
        if (el.now) {
            el.now.innerHTML = '<p class="re-empty">Press play to start the replay.</p>';
        }
        if (el.lastOrderBadge) el.lastOrderBadge.textContent = "—";
        return;
    }

    if (el.lastOrderBadge) el.lastOrderBadge.textContent = `#${order.seq}`;
    if (!el.now) return;

    const [whole, fraction] = Number(order.price).toFixed(2).split(".");
    el.now.innerHTML = `
        <div class="re-now-order">
            <div class="re-now-side ${order.side === "BUY" ? "buy" : "sell"}">
                ${order.side}
            </div>
            <div class="re-now-main">
                <div class="re-now-price">
                    ${escapeHtml(whole)}<span>.${escapeHtml(fraction)}</span>
                </div>
                <div class="re-now-meta">
                    <strong>${fmtInt(order.quantity)}</strong> ${escapeHtml(order.resource)}
                    <span>· ${escapeHtml(order.customer)}</span>
                </div>
            </div>
            <div class="re-now-status">
                <span class="re-status-badge ${order.status.toLowerCase()}">
                    ${escapeHtml(order.status.replaceAll("_", " "))}
                </span>
                <span>${fmtInt(order.executed)} filled · ${fmtInt(order.remaining)} left</span>
            </div>
        </div>
        <div class="re-now-time">${fmtClockUTC(order.time)}</div>
        ${
            state.engine.lastTrades.length
                ? `<div class="re-now-fills">${state.engine.lastTrades
                      .map(
                          (trade) =>
                              `<span>${fmtInt(trade.quantity)} @ ${fmtMoney(trade.price)}</span>`
                      )
                      .join("")}</div>`
                : ""
        }
    `;
}

function renderNextUp() {
    if (!el.nextUp) return;
    const remaining = state.events.length - state.cursor;
    if (el.queueCount) el.queueCount.textContent = fmtInt(remaining);
    el.nextUp.replaceChildren();

    if (!state.header) {
        const item = document.createElement("li");
        item.className = "re-empty";
        item.textContent = "Events will appear as the timeline loads.";
        el.nextUp.appendChild(item);
        return;
    }

    if (!remaining) {
        const item = document.createElement("li");
        item.className = "re-empty";
        item.textContent = "End of session. Press play to watch it again.";
        el.nextUp.appendChild(item);
        return;
    }

    for (let index = state.cursor; index < Math.min(state.cursor + 5, state.events.length); index += 1) {
        const event = state.events[index];
        const [time, customerIndex, resourceIndex, sideBit, quantity, price] = event;
        const item = document.createElement("li");
        item.className = "re-next-row";
        item.innerHTML = `
            <span class="re-next-time">${fmtShortTimeUTC(time)}</span>
            <span class="re-side ${sideBit ? "buy" : "sell"}">${sideBit ? "BUY" : "SELL"}</span>
            <span class="re-next-main"><b>${fmtInt(quantity)} @ ${fmtMoney(price)}</b></span>
            <span class="re-next-meta">${escapeHtml(
                state.header.resources[resourceIndex] || "—"
            )}</span>
        `;
        el.nextUp.appendChild(item);
    }
}

function renderStats() {
    if (!state.engine) return;
    if (el.statOrders) el.statOrders.textContent = fmtInt(state.cursor);
    if (el.statTrades) el.statTrades.textContent = fmtInt(state.engine.tradeTotal);
    if (el.statVolume) el.statVolume.textContent = fmtInt(state.engine.tradeVolume);
    if (el.statBook) el.statBook.textContent = fmtInt(state.engine.bookOrders);
    if (el.statHeapOps) el.statHeapOps.textContent = fmtInt(state.engine.heapOps);
    if (el.statQueue) {
        el.statQueue.textContent = fmtInt(state.events.length - state.cursor);
    }
    if (el.statSpeed) el.statSpeed.textContent = `${state.speed}x`;
    if (el.statEvent) {
        el.statEvent.textContent = state.engine.lastOrder
            ? `#${state.engine.lastOrder.seq}`
            : "—";
    }
}

function renderBook() {
    if (!el.resourceSelect) return;
    const resource = state.resource;
    if (el.heapResource) el.heapResource.textContent = resource || "—";
    el.resourceSelect.value = resource || "";

    const book = state.engine?.snapshot(resource) || null;
    if (!book) {
        renderLevels(el.askLevels, [], "ask", 1);
        renderLevels(el.bidLevels, [], "bid", 1);
        if (el.spread) el.spread.textContent = "—";
        if (el.last) el.last.textContent = "—";
        if (el.bookOrders) el.bookOrders.textContent = "0";
        renderTree(el.bidTree, [], "bid");
        renderTree(el.askTree, [], "ask");
        if (el.bidHeapArray) el.bidHeapArray.textContent = "[]";
        if (el.askHeapArray) el.askHeapArray.textContent = "[]";
        return;
    }

    // Snapshot asks are ascending (best last); the ladder shows the highest
    // ask at the top and the best ask next to the spread.
    const asks = [...book.asks].reverse();
    const bids = [...book.bids];
    const maxQuantity = Math.max(
        1,
        ...asks.map((level) => level.quantity),
        ...bids.map((level) => level.quantity)
    );
    renderLevels(el.askLevels, asks, "ask", maxQuantity);
    renderLevels(el.bidLevels, bids, "bid", maxQuantity);

    if (el.spread) {
        el.spread.textContent =
            book.spread === null || book.spread === undefined
                ? "—"
                : fmtMoney(book.spread);
    }
    if (el.last) {
        el.last.textContent =
            book.last_trade === null || book.last_trade === undefined
                ? "—"
                : fmtMoney(book.last_trade);
    }
    if (el.bookOrders) el.bookOrders.textContent = fmtInt(book.book_orders);

    const bidHeap = state.engine.heapView(resource, "BUY");
    const askHeap = state.engine.heapView(resource, "SELL");
    renderTree(el.bidTree, bidHeap, "bid");
    renderTree(el.askTree, askHeap, "ask");
    if (el.bidHeapArray) el.bidHeapArray.textContent = formatHeapArray(bidHeap, "bid");
    if (el.askHeapArray) el.askHeapArray.textContent = formatHeapArray(askHeap, "ask");
}

function renderTape() {
    if (!el.tradeRows) return;
    const trades = state.engine ? [...state.engine.tape].reverse() : [];
    el.tradeRows.replaceChildren();
    if (el.tapeEmpty) el.tapeEmpty.classList.toggle("is-hidden", trades.length > 0);

    for (const trade of trades) {
        const row = document.createElement("div");
        row.className = "re-trade-row";
        row.innerHTML = `
            <span class="re-trade-time">${fmtShortTimeUTC(trade.time)}</span>
            <span class="re-trade-resource">${escapeHtml(trade.resource)}</span>
            <span class="re-trade-qty">${fmtInt(trade.quantity)}</span>
            <span class="re-trade-price">${fmtMoney(trade.price)}</span>
            <span class="re-trade-link"><b>#${trade.buy_order_id}</b><i>↔</i><b>#${trade.sell_order_id}</b></span>
            <span class="re-trade-amount">${fmtMoney(trade.amount)}</span>
        `;
        el.tradeRows.appendChild(row);
    }

    if (el.tradeCount) {
        el.tradeCount.textContent = `${fmtInt(state.engine?.tradeTotal || 0)} trades`;
    }
    if (el.tapeNote) {
        el.tapeNote.textContent = `The tape keeps the latest ${Math.min(
            trades.length,
            80
        )} matches at the current replay position.`;
    }
}

function scheduleReplayMarket() {
    if (state.tab !== "replay" || state.bookView !== "market") return;
    if (state.marketDrawPending) return;
    state.marketDrawPending = true;
    setTimeout(() => {
        state.marketDrawPending = false;
        drawReplayMarket();
    }, 160);
}

function drawReplayMarket() {
    if (!state.marketChart || !state.engine) return;
    const market = state.engine.market.getMarket(state.resource) || null;
    state.marketChart.draw(market);
    if (state.marketTableVisible) {
        renderMarketTable(el.marketTable, market, { timeMode: "utc" });
    }
}

/* ==========================================================================
   Analytics
   ========================================================================== */

function kpiTile(label, value, sub = "") {
    return `
        <div class="re-kpi-tile">
            <span>${escapeHtml(label)}</span>
            <strong>${escapeHtml(value)}</strong>
            ${sub ? `<em>${escapeHtml(sub)}</em>` : ""}
        </div>
    `;
}

function renderAnalytics(analysis) {
    const summary = analysis.summary || {};
    const process = analysis.report?.process || {};
    if (el.kpis) {
        el.kpis.innerHTML = [
            kpiTile("Orders", fmtInt(summary.orders), "processed"),
            kpiTile("Trades", fmtInt(summary.trades), "matches"),
            kpiTile("Volume", fmtCompact(summary.volume), "units"),
            kpiTile("Fill rate", fmtPct(summary.fill_rate), "orders with fills"),
            kpiTile("Simulated span", fmtSeconds(summary.duration_seconds), "market time"),
            kpiTile("Match p95", `${Number(analysis.matching?.match_ms_p95 || 0).toFixed(3)} ms`, "engine only"),
            kpiTile("Processing", fmtSeconds(process.wall_time_s), "wall clock"),
            kpiTile("Peak RSS", `${Number(process.peak_rss_mb || 0).toFixed(1)} MB`, "server process"),
        ].join("");
    }

    const resources = Object.keys(analysis.market || {});
    populateSelect(
        el.analyticsResource,
        resources,
        resources[0] || "",
        "No market data"
    );
    if (resources.length) {
        el.analyticsResource.disabled = false;
    }

    if (analysis.report) {
        renderReport(el.report, analysis.report, {
            embedded: true,
            includeEvents: true,
        });
    } else if (el.report) {
        el.report.innerHTML = '<div class="re-empty">No report is available.</div>';
    }

    if (state.tab === "analytics") {
        requestAnimationFrame(drawAnalyticsMarket);
    }
}

function drawAnalyticsMarket() {
    if (!state.analyticsChart || !state.analysis) return;
    const resource = el.analyticsResource?.value;
    const market = state.analysis.market?.[resource] || null;
    state.analyticsChart.draw(market);
    if (state.analyticsTableVisible) {
        renderMarketTable(el.analyticsTable, market, { timeMode: "utc" });
    }
}

/* ==========================================================================
   Tabs and views
   ========================================================================== */

function setTab(tab) {
    state.tab = tab === "analytics" ? "analytics" : "replay";
    for (const button of el.tabs) {
        button.classList.toggle("is-active", button.dataset.sessionTab === state.tab);
    }
    for (const pane of el.panes) {
        pane.classList.toggle(
            "is-hidden",
            pane.dataset.sessionPane !== state.tab
        );
    }
    if (window.location.hash === "#analytics" && state.tab !== "analytics") {
        history.replaceState(null, "", window.location.pathname + window.location.search);
    } else if (state.tab === "analytics") {
        history.replaceState(null, "", "#analytics");
    }

    if (state.tab === "analytics") {
        requestAnimationFrame(() => {
            drawAnalyticsMarket();
            // Report charts are created while the pane is hidden in some
            // flows; re-render once the pane has layout.
            if (state.analysis?.report) {
                renderReport(el.report, state.analysis.report, {
                    embedded: true,
                    includeEvents: true,
                });
            }
        });
    } else {
        renderBook();
        scheduleReplayMarket();
    }
}

function setBookView(view) {
    state.bookView = view;
    for (const button of el.bookTabs) {
        button.classList.toggle("is-active", button.dataset.bookView === view);
    }
    el.ladderView?.classList.toggle("is-hidden", view !== "ladder");
    el.treeView?.classList.toggle("is-hidden", view !== "tree");
    el.marketView?.classList.toggle("is-hidden", view !== "market");
    if (view === "market") drawReplayMarket();
}

/* ==========================================================================
   Event wiring
   ========================================================================== */

function wireEvents() {
    el.playBtn?.addEventListener("click", togglePlay);
    el.stopBtn?.addEventListener("click", stopPlayback);
    el.startBtn?.addEventListener("click", skipStart);
    el.endBtn?.addEventListener("click", skipEnd);
    el.prevBtn?.addEventListener("click", stepPrev);
    el.nextBtn?.addEventListener("click", stepNext);

    for (const button of el.speedButtons) {
        button.addEventListener("click", () => {
            const speed = Number(button.dataset.speed);
            if (!Number.isFinite(speed) || speed <= 0) return;
            state.speed = speed;
            updateTransport();
        });
    }

    el.scrubber?.addEventListener("input", () => {
        state.cursorDrag = true;
        // Pause while dragging so the preview position is not overwritten by
        // the animation-frame player.
        pause();
        const index = Number(el.scrubber.value);
        const event = index > 0 ? state.events[index - 1] : null;
        const time = event ? event[0] : state.header?.start_ms;
        if (el.positionText) {
            el.positionText.textContent = `${fmtInt(index)} / ${fmtInt(state.events.length)} orders`;
        }
        if (el.simClock && time !== undefined) {
            el.simClock.textContent = fmtClockUTC(time);
        }
    });
    el.scrubber?.addEventListener("change", () => {
        // Capture the target before pause(): updateTransport() would
        // otherwise reset the slider to the old cursor value.
        const target = Number(el.scrubber.value);
        state.cursorDrag = false;
        pause();
        seekTo(target);
    });

    for (const button of el.tabs) {
        button.addEventListener("click", () => setTab(button.dataset.sessionTab));
    }
    for (const button of el.bookTabs) {
        button.addEventListener("click", () => setBookView(button.dataset.bookView));
    }

    el.resourceSelect?.addEventListener("change", () => {
        state.resource = el.resourceSelect.value;
        renderBook();
        scheduleReplayMarket();
    });

    el.marketTableToggle?.addEventListener("click", () => {
        state.marketTableVisible = !state.marketTableVisible;
        el.marketTable?.classList.toggle("is-hidden", !state.marketTableVisible);
        el.marketTableToggle.classList.toggle("is-active", state.marketTableVisible);
        if (state.marketTableVisible) drawReplayMarket();
    });

    el.analyticsTableToggle?.addEventListener("click", () => {
        state.analyticsTableVisible = !state.analyticsTableVisible;
        el.analyticsTable?.classList.toggle(
            "is-hidden",
            !state.analyticsTableVisible
        );
        el.analyticsTableToggle.classList.toggle(
            "is-active",
            state.analyticsTableVisible
        );
        if (state.analyticsTableVisible) drawAnalyticsMarket();
    });

    el.analyticsResource?.addEventListener("change", drawAnalyticsMarket);

    document.addEventListener("keydown", (event) => {
        const target = event.target;
        if (
            target instanceof HTMLElement &&
            (target.matches("input, textarea, select, button, a, [role='button']") ||
                target.isContentEditable)
        ) {
            return;
        }
        if (event.code === "Space") {
            event.preventDefault();
            togglePlay();
        } else if (event.key === "ArrowLeft") {
            event.preventDefault();
            stepPrev();
        } else if (event.key === "ArrowRight") {
            event.preventDefault();
            stepNext();
        } else if (event.key === "Home") {
            event.preventDefault();
            skipStart();
        } else if (event.key === "End") {
            event.preventDefault();
            skipEnd();
        }
    });

    document.addEventListener("re:themechange", () => {
        renderBook();
        scheduleReplayMarket();
    });
}

init();
