/**
 * Field-guide content for the small "i" buttons.
 *
 * Every entry is plain HTML injected into one shared modal. Keeping the copy
 * here means a template only has to declare ``data-info="key"``.
 */
const INFO = {
    "session-upload": {
        title: "What a session is",
        html: `
            <p>A <strong>session</strong> is one order workbook. Uploading it starts a
            one-time server job that parses the rows, matches every order against the
            price-time heaps, and records the result.</p>
            <ul>
                <li><strong>Parsing</strong> validates timestamp, side, quantity, and price.</li>
                <li><strong>Matching</strong> runs the same engine as every other session.</li>
                <li><strong>Saving</strong> bulk-inserts orders and trades and writes a compact replay file.</li>
            </ul>
            <p>The browser only streams the finished replay, so a 100,000-row workbook never
            turns into 100,000 WebSocket round trips. Processing progress is polled from the
            session status endpoint.</p>
        `,
    },
    "session-player": {
        title: "The session player",
        html: `
            <p>The transport bar plays the recorded timeline like a soundtrack.</p>
            <ul>
                <li><strong>Play / pause</strong> — Space.</li>
                <li><strong>Stop</strong> — pause and return to the first order.</li>
                <li><strong>Previous / next order</strong> — ← / →.</li>
                <li><strong>Jump to start / end</strong> — Home / End.</li>
                <li><strong>Scrub</strong> — drag the timeline, then release to seek.</li>
                <li><strong>Speed</strong> — 0.5x to 60x simulated seconds per real second.</li>
            </ul>
            <p>Seeking backwards resets the browser book and replays the event log up to the
            target. That is exact because every fill is already in the timeline; the browser
            never has to re-match orders.</p>
        `,
    },
    "session-book": {
        title: "The replayed order book",
        html: `
            <p>Each resource owns two binary heaps. The replay rebuilds them from the
            recorded outcomes:</p>
            <ul>
                <li><strong>Bids</strong> — a max-heap keyed by <code>(-price, timestamp, sequence)</code>.</li>
                <li><strong>Asks</strong> — a min-heap keyed by <code>(price, timestamp, sequence)</code>.</li>
            </ul>
            <p>The root is always the best price. A fill consumes the opposite root, then the
            next one, exactly like the Python engine. The ladder aggregates resting orders by
            price; the tree view draws the raw heap array.</p>
        `,
    },
    "session-market": {
        title: "Reading the Market Map",
        html: `
            <p>Every trade in the session is aggregated into adaptive time buckets.</p>
            <ul>
                <li><strong>Candles</strong> — open, high, low and close of trade prices in each bucket.</li>
                <li><strong>Heatmap</strong> — traded volume at each price, faint to bright.</li>
                <li><strong>Volume bars</strong> — buy-initiated volume above the baseline, sell-initiated below.</li>
            </ul>
            <p>Price and volume use separate panels sharing one time axis; there is no second
            y-axis. The replay tab draws the map up to the current position; the analytics
            tab draws the complete session.</p>
        `,
    },
    "session-stats": {
        title: "Playback stats",
        html: `
            <p>These counters follow the <strong>replay cursor</strong>:</p>
            <ul>
                <li><strong>Orders</strong> — events applied so far.</li>
                <li><strong>Trades / volume</strong> — matches reached at this point.</li>
                <li><strong>Book</strong> — resting orders across every resource.</li>
                <li><strong>Heap ops</strong> — pushes plus pops performed by the browser heaps.</li>
                <li><strong>Queue</strong> — events still ahead of the cursor.</li>
            </ul>
            <p>The <strong>Analytics</strong> tab reports the complete processed session instead,
            including fill rate, latency percentiles, and process memory.</p>
        `,
    },
    "session-tape": {
        title: "Trade tape",
        html: `
            <p>The tape holds the latest 80 matches at the current replay position. Buy and
            sell order ids are the order's sequence in the timeline, so they line up with
            the heap tree and the "last order" card.</p>
            <p>The full trade history is stored in the database and can be exported to Excel
            from the session header or the analytics tab.</p>
        `,
    },
    "session-heaps": {
        title: "Heap internals",
        html: `
            <p>These are the raw heap arrays, root first. Bids display their negated price
            key (for example <code>-143.15</code>) because the engine uses a min-heap for both
            sides; the most negative bid wins. Asks display the price directly.</p>
            <p>Peek is O(1), push/pop are O(log n), and matching <em>k</em> resting orders is
            O(k log n). The tree view shows the first seven array nodes.</p>
        `,
    },
    tool: {
        title: "The order tool",
        html: `
            <p>The generator writes a real <code>.xlsx</code> with timestamped limit orders.</p>
            <ul>
                <li><strong>Presets</strong> fill the form with a coherent starting recipe.</li>
                <li><strong>Seed</strong> makes the generated market reproducible.</li>
                <li><strong>Participant mix</strong> controls market makers, retail, and institutions.</li>
                <li><strong>Arrival model</strong> shapes when orders appear.</li>
            </ul>
            <p>Use <strong>Workbook only</strong> to download the file, or <strong>Generate &amp;
            open session</strong> to process it immediately. Both paths use the same session
            pipeline and the same heap engine.</p>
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
            <p>Number of synthetic orders in the workbook. The intended large-data range is
            <strong>1–2 lakh (100,000–200,000)</strong>. The server limit is configurable.
            Large runs are matched in memory in tens of seconds because the session pipeline
            avoids per-order database round trips.</p>
        `,
    },
    "lab-seed": {
        title: "Seed",
        html: `
            <p>The random seed makes the generated dataset and simulated events reproducible.
            The same parameters and seed produce the same workbook. The seed is recorded in
            the workbook's Read Me sheet.</p>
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
            <p>Comma-separated <code>NAME:PRICE</code> pairs. Each resource gets its own buy
            and sell heaps, its own Market Map, and its own analytics row. Example:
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
            <p>Base probability that an order is a buy. Participant profiles and recent price
            movement adjust this slightly, so the realised mix is not exactly the input value.</p>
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
            market makers are smaller, institutions larger. A Pareto-like tail and occasional
            block orders produce realistic size diversity.</p>
        `,
    },
    "lab-mix": {
        title: "Participant mix",
        html: `
            <p>Relative activity of the three profiles. The server normalises the three values,
            so they do not have to add up to 100.</p>
            <ul>
                <li><strong>Market makers</strong> — frequent, small, two-sided, mostly passive.</li>
                <li><strong>Retail</strong> — smaller, mixed, more round-number clustering.</li>
                <li><strong>Institutions</strong> — larger, fewer, more aggressive.</li>
            </ul>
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
