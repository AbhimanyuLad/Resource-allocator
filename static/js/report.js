import { openDialog } from "./info.js?v=20261205-2";
import { themeTokens, onThemeChange } from "./theme.js?v=20261205-2";
import {
    escapeHtml,
    fmtCompact,
    fmtInt,
    fmtMb,
    fmtMoney,
    fmtPct,
    fmtSeconds,
    fmtShortTime,
    hexToRgba,
} from "./utils.js?v=20261205-2";

let lastRender = null;

function statCard(label, value, sub = "") {
    return `
        <div class="re-stat-card">
            <span>${escapeHtml(label)}</span>
            <strong>${escapeHtml(value)}</strong>
            ${sub ? `<em>${escapeHtml(sub)}</em>` : ""}
        </div>
    `;
}

function kpiTile(label, value, sub = "") {
    return `
        <div class="re-kpi-tile">
            <span>${escapeHtml(label)}</span>
            <strong>${escapeHtml(value)}</strong>
            ${sub ? `<em>${escapeHtml(sub)}</em>` : ""}
        </div>
    `;
}

function resourceTable(resources) {
    if (!resources?.length) return "";
    const rows = resources
        .map(
            (resource) => `
            <tr>
                <td>${escapeHtml(resource.name)}</td>
                <td class="re-num">${fmtInt(resource.orders)}</td>
                <td class="re-num">${fmtInt(resource.filled_orders)}</td>
                <td class="re-num">${fmtInt(resource.trades)}</td>
                <td class="re-num">${fmtInt(resource.volume)}</td>
                <td class="re-num">${fmtMoney(resource.amount)}</td>
                <td class="re-num">${fmtInt(resource.book_orders)}</td>
            </tr>
        `
        )
        .join("");
    return `
        <div class="re-report-section">
            <div class="re-report-section-head">
                <h3>Per resource</h3>
                <span class="re-badge">${resources.length} resources</span>
            </div>
            <div class="re-table-wrap">
                <table class="re-report-table">
                    <thead><tr>
                        <th>Resource</th><th>Orders</th><th>Filled</th><th>Trades</th>
                        <th>Volume</th><th>Amount</th><th>Book</th>
                    </tr></thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
        </div>
    `;
}

function eventList(events) {
    if (!events?.length) return "";
    const items = events
        .map((event) => {
            const kind = String(event.kind || "event").replaceAll("_", " ");
            const start = event.start
                ? new Date(event.start).toLocaleTimeString([], {
                      hour12: false,
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                  })
                : "";
            return `
                <li class="re-event-item">
                    <span class="re-event-kind">${escapeHtml(kind)}</span>
                    <span class="re-event-time">${escapeHtml(start)}</span>
                    <span class="re-event-detail">${escapeHtml(event.detail || "")}</span>
                </li>
            `;
        })
        .join("");
    return `
        <div class="re-report-section">
            <div class="re-report-section-head">
                <h3>Simulated events</h3>
                <span class="re-badge">${events.length} events</span>
            </div>
            <ul class="re-event-list">${items}</ul>
        </div>
    `;
}

function chartCard(title, subtitle, canvasClass, hasData) {
    return `
        <div class="re-chart-card re-report-chart-card">
            <div class="re-chart-title"><span>${escapeHtml(title)}</span><em>${escapeHtml(subtitle)}</em></div>
            <div class="re-chart-wrap">
                ${
                    hasData
                        ? `<canvas class="${canvasClass}"></canvas>`
                        : `<div class="re-empty">No samples yet.</div>`
                }
            </div>
        </div>
    `;
}

function lineChart(canvas, labels, datasets, tokens, yTitle) {
    if (!canvas || !window.Chart) return null;
    return new window.Chart(canvas, {
        type: "line",
        data: { labels, datasets },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: {
                    display: datasets.length > 1,
                    position: "top",
                    align: "end",
                    labels: {
                        color: tokens.muted,
                        boxWidth: 8,
                        boxHeight: 2,
                        font: { family: tokens.mono, size: 8 },
                    },
                },
                tooltip: {
                    backgroundColor: tokens.surface,
                    borderColor: tokens.border,
                    borderWidth: 1,
                    titleColor: tokens.text,
                    bodyColor: tokens.muted,
                    titleFont: { family: tokens.mono, size: 9 },
                    bodyFont: { family: tokens.mono, size: 9 },
                    padding: 8,
                },
            },
            scales: {
                x: {
                    grid: { display: false },
                    border: { display: false },
                    ticks: {
                        color: tokens.dim,
                        maxTicksLimit: 5,
                        font: { family: tokens.mono, size: 8 },
                    },
                },
                y: {
                    beginAtZero: true,
                    border: { display: false },
                    title: {
                        display: Boolean(yTitle),
                        text: yTitle,
                        color: tokens.dim,
                        font: { family: tokens.mono, size: 8 },
                    },
                    grid: { color: hexToRgba(tokens.grid, 0.55) },
                    ticks: {
                        color: tokens.dim,
                        maxTicksLimit: 4,
                        font: { family: tokens.mono, size: 8 },
                    },
                },
            },
        },
    });
}

function barChart(canvas, labels, data, tokens, yTitle) {
    if (!canvas || !window.Chart) return null;
    return new window.Chart(canvas, {
        type: "bar",
        data: {
            labels,
            datasets: [
                {
                    label: "matches",
                    data,
                    backgroundColor: hexToRgba(tokens.green, 0.55),
                    hoverBackgroundColor: hexToRgba(tokens.green, 0.82),
                    borderRadius: 2,
                    borderWidth: 0,
                    barPercentage: 0.82,
                    categoryPercentage: 0.9,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: tokens.surface,
                    borderColor: tokens.border,
                    borderWidth: 1,
                    titleColor: tokens.text,
                    bodyColor: tokens.muted,
                    titleFont: { family: tokens.mono, size: 9 },
                    bodyFont: { family: tokens.mono, size: 9 },
                    padding: 8,
                },
            },
            scales: {
                x: {
                    grid: { display: false },
                    border: { display: false },
                    ticks: {
                        color: tokens.dim,
                        maxTicksLimit: 6,
                        maxRotation: 0,
                        autoSkip: true,
                        font: { family: tokens.mono, size: 7 },
                    },
                },
                y: {
                    beginAtZero: true,
                    border: { display: false },
                    title: {
                        display: Boolean(yTitle),
                        text: yTitle,
                        color: tokens.dim,
                        font: { family: tokens.mono, size: 8 },
                    },
                    grid: { color: hexToRgba(tokens.grid, 0.55) },
                    ticks: {
                        color: tokens.dim,
                        maxTicksLimit: 4,
                        font: { family: tokens.mono, size: 8 },
                    },
                },
            },
        },
    });
}

function destroyCharts(container) {
    if (container._reportCharts) {
        container._reportCharts.forEach((chart) => {
            try {
                chart.destroy();
            } catch (error) { /* already gone */ }
        });
        container._reportCharts = [];
    }
}

export function destroyReport(container) {
    if (!container) return;
    destroyCharts(container);
    container.replaceChildren();
    if (lastRender && lastRender.container === container) lastRender = null;
}

export function renderReport(container, report, { embedded = false, includeEvents = true } = {}) {
    if (!container || !report) return;
    destroyCharts(container);
    const tokens = themeTokens();
    const summary = report.summary || {};
    const matching = report.matching || {};
    const process = report.process || {};
    const series = report.series || [];
    const mode = report.mode === "session" ? "Session" : "Run";
    const sourceName =
        report.run?.file_name || report.source?.file_name || report.title || "";
    const status = report.run?.status || report.source?.kind || "";
    const labels = series.map((sample) =>
        sample.elapsed_s !== null && sample.elapsed_s !== undefined
            ? `${Math.round(sample.elapsed_s)}s`
            : fmtShortTime(Date.parse(sample.t))
    );
    const hasSeries = series.length > 0;
    const latencyHistogram = report.latency_histogram;
    const hasLatencyHistogram = Boolean(latencyHistogram?.counts?.length);
    const downloads = report.downloads || {};

    const actions =
        !embedded && (downloads.trades || downloads.report)
            ? `
            <div class="re-report-actions">
                ${downloads.trades ? `<a class="re-btn" href="${escapeHtml(downloads.trades)}" download><i class="bi bi-file-earmark-excel"></i> Export trades</a>` : ""}
                ${downloads.report ? `<a class="re-btn" href="${escapeHtml(downloads.report)}" download><i class="bi bi-file-earmark-arrow-down"></i> Export report</a>` : ""}
            </div>
        `
            : "";

    const kpis = [
        kpiTile("Orders", fmtInt(summary.orders), "processed"),
        kpiTile("Trades", fmtInt(summary.trades), "matches"),
        kpiTile("Volume", fmtCompact(summary.volume), "units"),
        kpiTile("Fill rate", fmtPct(summary.fill_rate), "orders with fills"),
        kpiTile("Peak RSS", fmtMb(process.peak_rss_mb), "server process"),
        kpiTile("Py peak", fmtMb(process.py_peak_mb), "tracemalloc"),
        kpiTile(
            "p95 match",
            matching.match_ms_p95 !== undefined
                ? `${Number(matching.match_ms_p95).toFixed(3)} ms`
                : "—",
            "engine only"
        ),
        kpiTile("Wall time", fmtSeconds(summary.wall_time_seconds), "end to end"),
    ].join("");

    const runCards = [
        statCard("Duration", fmtSeconds(summary.duration_seconds), "simulated session"),
        statCard("Orders / sec", fmtInt(summary.orders_per_second), "overall"),
        statCard("Trades / sec", fmtInt(summary.trades_per_second), "overall"),
        statCard("Quantity fill", fmtPct(summary.quantity_fill_rate), "executed / ordered"),
        statCard("Resting orders", fmtInt(summary.resting_orders), "at end"),
        statCard("Avg trade", fmtMoney(summary.avg_trade_price), "price"),
    ].join("");

    const matchingCards = [
        statCard("Match avg", `${Number(matching.match_ms_avg || 0).toFixed(3)} ms`),
        statCard("p50", `${Number(matching.match_ms_p50 || 0).toFixed(3)} ms`),
        statCard("p95", `${Number(matching.match_ms_p95 || 0).toFixed(3)} ms`),
        statCard("p99", `${Number(matching.match_ms_p99 || 0).toFixed(3)} ms`),
        statCard("Max", `${Number(matching.match_ms_max || 0).toFixed(3)} ms`),
        statCard("Heap ops", fmtInt(matching.heap_ops), "pushes + pops"),
    ].join("");

    const processCards = [
        statCard("RSS now", fmtMb(process.rss_mb), "process"),
        statCard("RSS peak", fmtMb(process.peak_rss_mb), "process"),
        statCard("Py heap now", process.py_current_mb != null ? fmtMb(process.py_current_mb) : "off"),
        statCard("Py heap peak", fmtMb(process.py_peak_mb), "tracemalloc"),
        statCard(
            "CPU time",
            fmtSeconds((process.cpu_user_s || 0) + (process.cpu_system_s || 0)),
            "user + system"
        ),
        statCard("CPU avg", fmtPct(process.cpu_percent), "sampled"),
        statCard("Threads", fmtInt(process.threads)),
        statCard("Uptime", fmtSeconds(process.uptime_s), "process"),
        statCard("Parse", fmtSeconds(process.parse_s), "workbook"),
        statCard("Matching", fmtSeconds(process.matching_s), "heaps"),
        statCard("DB save", fmtSeconds(process.save_s), "batch inserts"),
    ].join("");

    const header = embedded
        ? `
            <div class="re-report-section-head">
                <h3>Analytics report</h3>
                <span class="re-badge">${escapeHtml(mode)}</span>
            </div>
        `
        : `
            <div class="re-report-head">
                <div>
                    <span class="re-eyebrow">ANALYTICS · ${escapeHtml(mode)}</span>
                    <h2 id="reportTitle">${escapeHtml(report.title || sourceName || "Exchange report")}</h2>
                    <p class="re-report-meta">
                        ${escapeHtml(sourceName)}${status ? ` · ${escapeHtml(status)}` : ""}
                        ${summary.orders ? ` · ${fmtInt(summary.orders)} orders` : ""}
                    </p>
                </div>
                ${actions}
            </div>
        `;

    const html = `
        <div class="re-report ${embedded ? "re-report-embedded" : ""}">
            ${header}

            <div class="re-kpi-row">${kpis}</div>

            <div class="re-report-section">
                <div class="re-report-section-head"><h3>Run</h3></div>
                <div class="re-stat-cards">${runCards}</div>
            </div>

            <div class="re-report-section">
                <div class="re-report-section-head"><h3>Matching engine</h3></div>
                <div class="re-stat-cards">${matchingCards}</div>
            </div>

            <div class="re-report-section">
                <div class="re-report-section-head">
                    <h3>Process consumption</h3>
                    <span class="re-badge">${fmtInt(process.samples)} samples</span>
                </div>
                <div class="re-stat-cards">${processCards}</div>
            </div>

            <div class="re-report-charts">
                ${chartCard("MEMORY", "RSS · PY HEAP", "js-report-memory", hasSeries)}
                ${chartCard("CPU", "PROCESS %", "js-report-cpu", hasSeries)}
                ${chartCard(
                    hasLatencyHistogram ? "LATENCY DISTRIBUTION" : "LATENCY",
                    hasLatencyHistogram ? "MATCH COUNT" : "AVG · P95",
                    hasLatencyHistogram ? "js-report-latency-hist" : "js-report-latency",
                    hasLatencyHistogram || hasSeries
                )}
                ${chartCard("CUMULATIVE", "ORDERS · TRADES", "js-report-throughput", hasSeries)}
            </div>

            ${resourceTable(report.resources)}
            ${includeEvents ? eventList(report.events) : ""}
        </div>
    `;

    container.innerHTML = html;
    container._reportCharts = [];
    if (hasSeries) {
        const memoryChart = lineChart(
            container.querySelector(".js-report-memory"),
            labels,
            [
                {
                    label: "RSS",
                    data: series.map((sample) => sample.rss_mb),
                    borderColor: tokens.cyan,
                    backgroundColor: "transparent",
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                },
                {
                    label: "Py heap",
                    data: series.map((sample) => sample.py_current_mb),
                    borderColor: tokens.violet,
                    backgroundColor: "transparent",
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                },
            ],
            tokens,
            "MB"
        );
        const cpuChart = lineChart(
            container.querySelector(".js-report-cpu"),
            labels,
            [
                {
                    label: "CPU",
                    data: series.map((sample) => sample.cpu_percent),
                    borderColor: tokens.amber,
                    backgroundColor: "transparent",
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                },
            ],
            tokens,
            "%"
        );
        const latencyChart = hasLatencyHistogram
            ? null
            : lineChart(
                  container.querySelector(".js-report-latency"),
                  labels,
                  [
                      {
                          label: "Average",
                          data: series.map((sample) => sample.match_ms_avg),
                          borderColor: tokens.green,
                          backgroundColor: "transparent",
                          borderWidth: 2,
                          tension: 0.3,
                          pointRadius: 0,
                      },
                      {
                          label: "p95",
                          data: series.map((sample) => sample.match_ms_p95),
                          borderColor: tokens.amber,
                          backgroundColor: "transparent",
                          borderWidth: 2,
                          tension: 0.3,
                          pointRadius: 0,
                      },
                  ],
                  tokens,
                  "ms"
              );
        const latencyHistChart = hasLatencyHistogram
            ? barChart(
                  container.querySelector(".js-report-latency-hist"),
                  latencyHistogram.labels,
                  latencyHistogram.counts,
                  tokens,
                  "matches"
              )
            : null;
        const throughputChart = lineChart(
            container.querySelector(".js-report-throughput"),
            labels,
            [
                {
                    label: "Orders",
                    data: series.map((sample) => sample.orders),
                    borderColor: tokens.cyan,
                    backgroundColor: "transparent",
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                },
                {
                    label: "Trades",
                    data: series.map((sample) => sample.trades),
                    borderColor: tokens.amber,
                    backgroundColor: "transparent",
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                },
            ],
            tokens,
            "count"
        );
        container._reportCharts = [
            memoryChart,
            cpuChart,
            latencyChart,
            latencyHistChart,
            throughputChart,
        ].filter(Boolean);
    }

    lastRender = { container, report, options: { embedded, includeEvents } };
}

export async function openLiveReport(runId) {
    const modal = document.getElementById("reportModal");
    const content = document.getElementById("reportContent");
    const trigger = document.getElementById("reportBtn");
    if (!modal || !content || !runId) return;
    openDialog(modal, trigger);
    content.innerHTML = `
        <div class="re-report-loading">
            <span class="re-spinner"></span>
            Loading run report…
        </div>
    `;
    try {
        const response = await fetch(`/api/runs/${runId}/report/`, {
            headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const report = await response.json();
        renderReport(content, report, { embedded: false });
    } catch (error) {
        content.innerHTML = `
            <div class="re-empty">
                Could not load the report: ${escapeHtml(error.message)}
            </div>
        `;
    }
}

onThemeChange(() => {
    if (lastRender && lastRender.container.isConnected) {
        renderReport(lastRender.container, lastRender.report, lastRender.options);
    }
});
