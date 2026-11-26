const INFO = {
    staging: {
        title: "Staging and file routing",
        html: `
            <p>Orders are parsed in your browser with SheetJS, validated row by row,
            sorted by timestamp, and held in a <strong>min-heap</strong>. The heap root
            is always the next order the simulation clock should send.</p>
            <p>If a workbook is larger than the live limit, the app does not try to replay
            it one order at a time. It switches to the <strong>Data Lab</strong> and runs a
            batch analysis in memory, because a per-order WebSocket + database round trip
            becomes extremely slow at tens of thousands of orders.</p>
        `,
    },
    clock: {
        title: "Simulation clock",
        html: `
            <p>Simulation time starts at the first order timestamp and advances at the
            selected multiplier. While an order is in flight, the clock is clamped to that
            order's timestamp, so <strong>the clock never shows a time the exchange has not
            actually processed</strong>.</p>
            <p>At 20x the limiting factor is the acknowledgement round trip, not the clock.
            Use 1x or 4x for a smooth visual replay; use the Data Lab for large files.</p>
        `,
    },
    book: {
        title: "The order book",
        html: `
            <p>Each resource owns two binary heaps:</p>
            <ul>
                <li><strong>Bids</strong> — a max-heap keyed by <code>(-price, timestamp, sequence)</code>.</li>
                <li><strong>Asks</strong> — a min-heap keyed by <code>(price, timestamp, sequence)</code>.</li>
            </ul>
            <p>The root is the best price. A trade occurs when the best bid price is at
            least the best ask price. Price has priority; equal prices use timestamp, then
            arrival sequence. Fills consume the smaller remaining quantity; any remainder
            stays on the book.</p>
        `,
    },
    market: {
        title: "Reading the Market Map",
        html: `
            <p>Every trade is aggregated into adaptive time buckets. There are three marks:</p>
            <ul>
                <li><strong>Candles</strong> — open, high, low and close of trade prices in each bucket.</li>
                <li><strong>Heatmap</strong> — traded volume at each price, from low (faint) to high (bright).</li>
                <li><strong>Volume bars</strong> — buy-initiated volume above the baseline, sell-initiated below.</li>
            </ul>
            <p>Price and volume use separate panels that share one time axis; there is no
            second y-axis. Use <strong>Table</strong> to read the exact bucket values.</p>
        `,
    },
    telemetry: {
        title: "Telemetry definitions",
        html: `
            <ul>
                <li><strong>RSS</strong> — resident memory of the entire Python server process.</li>
                <li><strong>Py heap</strong> — memory tracked by <code>tracemalloc</code>.</li>
                <li><strong>CPU</strong> — process CPU percentage; it can exceed 100% across cores.</li>
                <li><strong>Match avg</strong> — time inside the matching engine only, excluding
                database writes and the WebSocket round trip.</li>
                <li><strong>Heap ops</strong> — cumulative heap pushes and pops performed by the engine.</li>
            </ul>
            <p>The <strong>report</strong> button opens a full run and process report with
            latency percentiles, memory history, CPU time, and per-resource tables.</p>
        `,
    },
    tape: {
        title: "Trade tape and export",
        html: `
            <p>The live tape keeps the latest 80 matches in the DOM so the page stays
            responsive. <strong>Export</strong> downloads every trade in the run as an
            Excel workbook, with both customer codes, both order IDs, price, quantity,
            amount, reference, and simulated time.</p>
            <p>The same export option is available for a Data Lab analysis.</p>
        `,
    },
    heaps: {
        title: "Heap internals",
        html: `
            <p>These are the raw heap arrays, root first. Bids display their negated price
            key (e.g. <code>-143.15</code>) because Python's <code>heapq</code> is a min-heap;
            the most negative value wins. Asks display the price directly.</p>
            <p>Peek is O(1), push/pop are O(log n), and matching <em>k</em> resting orders is
            O(k log n). The tree view shows the first seven array nodes.</p>
        `,
    },
    report: {
        title: "Analytics report",
        html: `
            <p>The report combines the <strong>run</strong> (orders, trades, fill rate,
            per-resource activity) with the <strong>matching engine</strong> (latency
            percentiles, heap operations) and the <strong>server process</strong> (RSS,
            Python heap, CPU time, threads, uptime).</p>
            <p>Live runs are sampled roughly once per second into the database. Data Lab
            jobs sample while generating and matching, then include the series in the result.</p>
        `,
    },
    lab: {
        title: "Data Lab",
        html: `
            <p>The Data Lab is a separate, in-memory analysis path. It generates a real
            <code>.xlsx</code> workbook and then matches every order with the same heap
            engine used by the live exchange.</p>
            <p>Large jobs are not written order-by-order to MySQL; that would dominate the
            runtime. The result includes the Market Map, analytics, simulated events,
            the generated workbook, and full trade/report exports.</p>
        `,
    },
    "lab-preset": {
        title: "Presets",
        html: `
            <p>A preset fills the form with a coherent starting recipe: arrival model,
            volatility, aggression, participant mix, sizes, and rounding. Every field can
            be edited afterwards; the seed makes the run reproducible.</p>
        `,
    },
    "lab-orders": {
        title: "Order count",
        html: `
            <p>Number of synthetic orders in the workbook. The intended large-data range
            is <strong>1–2 lakh (100,000–200,000)</strong>. The server limit is
            configurable; very large runs are still matched in tens of seconds because
            they avoid per-order database writes.</p>
        `,
    },
    "lab-seed": {
        title: "Seed",
        html: `
            <p>The random seed makes the generated dataset and simulated events
            reproducible. The same parameters and seed produce the same workbook. The seed
            is recorded in the workbook's Read Me sheet.</p>
        `,
    },
    "lab-start": {
        title: "Session start",
        html: `
            <p>The simulated date/time of the first order. Generated timestamps are spread
            across the requested duration from this point.</p>
        `,
    },
    "lab-duration": {
        title: "Duration",
        html: `
            <p>The wall-clock span of the synthetic session. Order arrivals are distributed
            across this window using the selected arrival model.</p>
        `,
    },
    "lab-resources": {
        title: "Resources",
        html: `
            <p>Comma-separated <code>NAME:PRICE</code> pairs. Each resource gets its own
            buy and sell heaps, its own Market Map, and its own analytics row. Example:
            <code>RICE:100, STEEL:80, COPPER:120</code>.</p>
        `,
    },
    "lab-volatility": {
        title: "Volatility",
        html: `
            <p>Price-shock scale in basis points per square-root minute. Higher values make
            the mid-price move more between orders. The generator also switches volatility
            regimes and adds occasional jumps.</p>
        `,
    },
    "lab-tick": {
        title: "Tick size",
        html: `
            <p>Minimum price increment. Generated prices snap to this tick, with optional
            round-number clustering on top.</p>
        `,
    },
    "lab-arrival": {
        title: "Arrival model",
        html: `
            <ul>
                <li><strong>Uniform</strong> — even arrivals.</li>
                <li><strong>Poisson</strong> — exponential gaps.</li>
                <li><strong>U-shaped</strong> — busy open and close.</li>
                <li><strong>Bursty</strong> — event clusters plus a U-shaped background.</li>
            </ul>
        `,
    },
    "lab-buybias": {
        title: "Buy bias",
        html: `
            <p>Base probability that an order is a buy. Participant profiles and recent
            price movement adjust this slightly, so the realised mix is not exactly the
            input value.</p>
        `,
    },
    "lab-aggressive": {
        title: "Aggressive share",
        html: `
            <p>Share of orders placed through the current mid rather than resting passively.
            Aggressive orders are the ones that consume the opposite heap. Higher values
            produce more trades and a thinner book.</p>
        `,
    },
    "lab-round": {
        title: "Round-number bias",
        html: `
            <p>Probability that a generated price snaps to a nearby round level such as
            <code>100.00</code> or <code>100.50</code>. Retail flow clusters around
            psychological prices in real markets.</p>
        `,
    },
    "lab-correlation": {
        title: "Cross-resource correlation",
        html: `
            <p>How much resources share a common market shock. At 0% each resource moves
            independently; at 100% one common factor drives all of them.</p>
        `,
    },
    "lab-size": {
        title: "Order sizes",
        html: `
            <p>Median and lognormal dispersion. Participant profiles scale the median:
            market makers are smaller, institutions larger. A Pareto-like tail and
            occasional block orders produce realistic size diversity.</p>
        `,
    },
    "lab-mix": {
        title: "Participant mix",
        html: `
            <p>Relative activity of the three profiles. The server normalises the three
            values, so they do not have to add up to 100.</p>
            <ul>
                <li><strong>Market makers</strong> — frequent, small, two-sided, mostly passive.</li>
                <li><strong>Retail</strong> — smaller, mixed, more round-number clustering.</li>
                <li><strong>Institutions</strong> — larger, fewer, more aggressive.</li>
            </ul>
        `,
    },
    "lab-events": {
        title: "Simulated events",
        html: `
            <p>Event windows generated from the seed: liquidity bursts, volatility regimes,
            and price jumps. They are the synthetic "news" that makes order flow cluster
            and volatility change over the session.</p>
        `,
    },
};

let lastFocus = null;

export function openDialog(modal, trigger = null) {
    if (!modal) return;
    lastFocus = trigger || document.activeElement;
    modal.hidden = false;
    document.body.classList.add("re-modal-open");
    const closeButton = modal.querySelector(".re-modal-close");
    if (closeButton) closeButton.focus();
}

export function closeDialog(modal) {
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    if (!document.querySelector(".re-modal:not([hidden])")) {
        document.body.classList.remove("re-modal-open");
    }
    if (lastFocus && typeof lastFocus.focus === "function") {
        lastFocus.focus();
        lastFocus = null;
    }
}

function openInfo(key, trigger) {
    const content = INFO[key];
    const modal = document.getElementById("infoModal");
    const title = document.getElementById("infoTitle");
    const body = document.getElementById("infoBody");
    if (!content || !modal || !title || !body) return;
    title.textContent = content.title;
    body.innerHTML = content.html;
    openDialog(modal, trigger);
}

document.addEventListener("click", (event) => {
    const infoButton = event.target.closest("[data-info]");
    if (infoButton) {
        event.preventDefault();
        openInfo(infoButton.dataset.info, infoButton);
        return;
    }
    const closeTarget = event.target.closest("[data-modal-close]");
    if (closeTarget) {
        const modal = closeTarget.closest(".re-modal");
        closeDialog(modal);
    }
});

document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    document.querySelectorAll(".re-modal:not([hidden])").forEach((modal) => {
        closeDialog(modal);
    });
});
