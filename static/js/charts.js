import { MAX_CHART_POINTS } from "./state.js";
import { fmtShortTime } from "./utils.js";

let memoryChart = null;
let throughputChart = null;

function baseOptions() {
    return {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
            legend: { display: false },
            tooltip: {
                backgroundColor: "rgba(10, 15, 22, 0.95)",
                borderColor: "#243448",
                borderWidth: 1,
                titleColor: "#dbe7f3",
                bodyColor: "#a9bbcd",
                titleFont: { family: "JetBrains Mono", size: 9 },
                bodyFont: { family: "JetBrains Mono", size: 9 },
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
                grid: { color: "rgba(29, 42, 58, 0.55)" },
                ticks: {
                    color: "#5a6b7e",
                    maxTicksLimit: 4,
                    font: { family: "JetBrains Mono", size: 8 },
                },
            },
        },
    };
}

export function initCharts() {
    if (!window.Chart) return;

    window.Chart.defaults.color = "#8093a8";
    window.Chart.defaults.font.family = "JetBrains Mono";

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
                    borderColor: "#5bd7ff",
                    backgroundColor: "rgba(91, 215, 255, 0.08)",
                    fill: false,
                    tension: 0.35,
                    pointRadius: 0,
                    borderWidth: 1.7,
                },
                {
                    label: "Py heap",
                    data: [],
                    borderColor: "#a78bfa",
                    backgroundColor: "rgba(167, 139, 250, 0.06)",
                    fill: false,
                    tension: 0.35,
                    pointRadius: 0,
                    borderWidth: 1.7,
                },
            ],
        },
        options: baseOptions(),
    });

    throughputChart = new window.Chart(throughputCanvas, {
        type: "bar",
        data: {
            labels: [],
            datasets: [
                {
                    label: "trades / sec",
                    data: [],
                    backgroundColor: "rgba(255, 200, 87, 0.55)",
                    hoverBackgroundColor: "rgba(255, 200, 87, 0.8)",
                    borderRadius: 2,
                    borderWidth: 0,
                    barPercentage: 0.8,
                    categoryPercentage: 0.9,
                },
            ],
        },
        options: baseOptions(),
    });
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
