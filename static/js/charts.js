import { MAX_CHART_POINTS } from "./state.js";
import { themeTokens, onThemeChange } from "./theme.js";
import { fmtShortTime, hexToRgba } from "./utils.js";

let memoryChart = null;
let throughputChart = null;

function baseOptions(tokens) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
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
                displayColors: false,
            },
        },
        scales: {
            x: {
                display: false,
                grid: { display: false },
            },
            y: {
                beginAtZero: true,
                border: { display: false },
                grid: { color: hexToRgba(tokens.grid, 0.55) },
                ticks: {
                    color: tokens.dim,
                    maxTicksLimit: 4,
                    font: { family: tokens.mono, size: 8 },
                },
            },
        },
    };
}

export function initCharts() {
    if (!window.Chart) return;

    const tokens = themeTokens();
    window.Chart.defaults.color = tokens.muted;
    window.Chart.defaults.font.family = tokens.mono;

    const memoryCanvas = document.getElementById("memoryChart");
    const throughputCanvas = document.getElementById("throughputChart");
    if (!memoryCanvas || !throughputCanvas) return;

    memoryChart = new window.Chart(memoryCanvas, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "RSS",
                    data: [],
                    borderColor: tokens.cyan,
                    backgroundColor: hexToRgba(tokens.cyan, 0.08),
                    fill: false,
                    tension: 0.35,
                    pointRadius: 0,
                    borderWidth: 1.7,
                },
                {
                    label: "Py heap",
                    data: [],
                    borderColor: tokens.violet,
                    backgroundColor: hexToRgba(tokens.violet, 0.06),
                    fill: false,
                    tension: 0.35,
                    pointRadius: 0,
                    borderWidth: 1.7,
                },
            ],
        },
        options: baseOptions(tokens),
    });

    throughputChart = new window.Chart(throughputCanvas, {
        type: "bar",
        data: {
            labels: [],
            datasets: [
                {
                    label: "trades / sec",
                    data: [],
                    backgroundColor: hexToRgba(tokens.amber, 0.55),
                    hoverBackgroundColor: hexToRgba(tokens.amber, 0.8),
                    borderRadius: 2,
                    borderWidth: 0,
                    barPercentage: 0.8,
                    categoryPercentage: 0.9,
                },
            ],
        },
        options: baseOptions(tokens),
    });

    applyChartTheme();
    onThemeChange(applyChartTheme);
}

function applyChartTheme() {
    if (!memoryChart && !throughputChart) return;
    const tokens = themeTokens();
    if (window.Chart) {
        window.Chart.defaults.color = tokens.muted;
        window.Chart.defaults.font.family = tokens.mono;
    }
    for (const chart of [memoryChart, throughputChart]) {
        if (!chart) continue;
        chart.options.plugins.tooltip.backgroundColor = tokens.surface;
        chart.options.plugins.tooltip.borderColor = tokens.border;
        chart.options.plugins.tooltip.titleColor = tokens.text;
        chart.options.plugins.tooltip.bodyColor = tokens.muted;
        chart.options.plugins.tooltip.titleFont.family = tokens.mono;
        chart.options.plugins.tooltip.bodyFont.family = tokens.mono;
        chart.options.scales.y.grid.color = hexToRgba(tokens.grid, 0.55);
        chart.options.scales.y.ticks.color = tokens.dim;
        chart.options.scales.y.ticks.font.family = tokens.mono;
    }
    if (memoryChart) {
        memoryChart.data.datasets[0].borderColor = tokens.cyan;
        memoryChart.data.datasets[0].backgroundColor = hexToRgba(tokens.cyan, 0.08);
        memoryChart.data.datasets[1].borderColor = tokens.violet;
        memoryChart.data.datasets[1].backgroundColor = hexToRgba(tokens.violet, 0.06);
        memoryChart.update("none");
    }
    if (throughputChart) {
        throughputChart.data.datasets[0].backgroundColor = hexToRgba(tokens.amber, 0.55);
        throughputChart.data.datasets[0].hoverBackgroundColor = hexToRgba(tokens.amber, 0.8);
        throughputChart.update("none");
    }
}

export function pushTelemetry(sample, tradesPerSecond) {
    if (!memoryChart || !throughputChart) return;

    const label = fmtShortTime(Date.now());
    const rss = Number(sample.rss_mb);
    const py = sample.py_current_mb === null || sample.py_current_mb === undefined
        ? null
        : Number(sample.py_current_mb);

    memoryChart.data.labels.push(label);
    memoryChart.data.datasets[0].data.push(Number.isFinite(rss) ? rss : null);
    memoryChart.data.datasets[1].data.push(Number.isFinite(py) ? py : null);

    throughputChart.data.labels.push(label);
    throughputChart.data.datasets[0].data.push(
        Number.isFinite(tradesPerSecond) ? tradesPerSecond : 0
    );

    trimChart(memoryChart);
    trimChart(throughputChart);

    memoryChart.update("none");
    throughputChart.update("none");
}

function trimChart(chart) {
    const excess = chart.data.labels.length - MAX_CHART_POINTS;
    if (excess > 0) {
        chart.data.labels.splice(0, excess);
        for (const dataset of chart.data.datasets) {
            dataset.data.splice(0, excess);
        }
    }
}

export function resetCharts() {
    for (const chart of [memoryChart, throughputChart]) {
        if (!chart) continue;
        chart.data.labels = [];
        for (const dataset of chart.data.datasets) {
            dataset.data = [];
        }
        chart.update("none");
    }
}
