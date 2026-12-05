import { themeTokens, onThemeChange } from "./theme.js?v=20261205-2";
import {
    fmtInt,
    fmtMoney,
    fmtShortTime,
    fmtShortTimeUTC,
    hexToRgba,
} from "./utils.js?v=20261205-2";

function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
}

/**
 * Incremental aggregation for replay and analytics.
 *
 * Every fill becomes a bucket update. The chart only ever draws the aggregated
 * ~120-bucket view, never every trade, so it scales from hundreds to hundreds
 * of thousands of replayed trades.
 */
export class LiveMarketData {
    constructor({ startMs, bucketMs, bucketCount = 120, priceBins = 28 }) {
        this.startMs = startMs;
        this.bucketMs = Math.max(1, bucketMs);
        this.bucketCount = Math.max(1, bucketCount);
        this.priceBins = Math.max(1, priceBins);
        this.resources = new Map();
    }

    clear() {
        this.resources.clear();
    }

    get hasData() {
        return this.resources.size > 0;
    }

    addTrade(resource, trade) {
        const timestamp = Number(trade.timestampMs);
        const price = Number(trade.price);
        const quantity = Number(trade.quantity);
        if (!Number.isFinite(timestamp) || !Number.isFinite(price) || !Number.isFinite(quantity)) {
            return;
        }
        const index = clamp(
            Math.floor((timestamp - this.startMs) / this.bucketMs),
            0,
            this.bucketCount - 1
        );
        let data = this.resources.get(resource);
        if (!data) {
            data = { buckets: new Map() };
            this.resources.set(resource, data);
        }
        let bucket = data.buckets.get(index);
        if (!bucket) {
            bucket = {
                open: null,
                high: null,
                low: null,
                close: null,
                volume: 0,
                buy: 0,
                sell: 0,
                levels: new Map(),
            };
            data.buckets.set(index, bucket);
        }
        if (bucket.open === null) {
            bucket.open = price;
            bucket.high = price;
            bucket.low = price;
        } else {
            bucket.high = Math.max(bucket.high, price);
            bucket.low = Math.min(bucket.low, price);
        }
        bucket.close = price;
        bucket.volume += quantity;
        if (trade.side === "BUY") bucket.buy += quantity;
        else bucket.sell += quantity;
        bucket.levels.set(price, (bucket.levels.get(price) || 0) + quantity);
    }

    getMarket(resource) {
        const data = this.resources.get(resource);
        if (!data || data.buckets.size === 0) return null;

        // Do not use Math.min(...prices): a large session can have enough
        // distinct price levels to exceed the JavaScript argument limit.
        let priceMin = Infinity;
        let priceMax = -Infinity;
        data.buckets.forEach((bucket) => {
            bucket.levels.forEach((_, price) => {
                if (price < priceMin) priceMin = price;
                if (price > priceMax) priceMax = price;
            });
        });
        if (!Number.isFinite(priceMin)) return null;
        if (priceMax <= priceMin) priceMax = priceMin + 0.01;
        const priceStep = (priceMax - priceMin) / this.priceBins;

        const buckets = [];
        for (let index = 0; index < this.bucketCount; index += 1) {
            const bucket = data.buckets.get(index);
            const heat = new Array(this.priceBins).fill(0);
            if (bucket) {
                bucket.levels.forEach((quantity, price) => {
                    const bin = clamp(
                        Math.floor((price - priceMin) / priceStep),
                        0,
                        this.priceBins - 1
                    );
                    heat[bin] += quantity;
                });
            }
            buckets.push({
                i: index,
                t_s: (index * this.bucketMs) / 1000,
                open: bucket ? bucket.open : null,
                high: bucket ? bucket.high : null,
                low: bucket ? bucket.low : null,
                close: bucket ? bucket.close : null,
                volume: bucket ? bucket.volume : 0,
                buy: bucket ? bucket.buy : 0,
                sell: bucket ? bucket.sell : 0,
                heat,
            });
        }

        return {
            bucket_ms: this.bucketMs,
            start_ms: this.startMs,
            price_min: priceMin,
            price_max: priceMax,
            price_bins: this.priceBins,
            buckets,
        };
    }
}

function priceScale(min, max, top, height) {
    return (price) => top + ((max - price) / (max - min)) * height;
}

function drawEmpty(canvas, message) {
    const ctx = canvas.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = canvas.parentElement.clientWidth || 1;
    const height = canvas.parentElement.clientHeight || 1;
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const tokens = themeTokens();
    ctx.fillStyle = tokens.dim;
    ctx.font = "11px " + tokens.mono;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(message, width / 2, height / 2);
    return null;
}

function drawMarketCanvas(canvas, market, emptyText, formatTime = fmtShortTime) {
    if (!market || !market.buckets?.length) {
        return drawEmpty(canvas, emptyText || "No trades in this run yet.");
    }
    const tokens = themeTokens();
    const wrap = canvas.parentElement;
    const width = wrap.clientWidth || 0;
    const height = wrap.clientHeight || 0;
    if (width < 80 || height < 80) return null;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const margin = { left: 62, right: 16, top: 16, bottom: 24 };
    const plotWidth = Math.max(20, width - margin.left - margin.right);
    const plotHeight = Math.max(20, height - margin.top - margin.bottom);
    const priceHeight = plotHeight * 0.64;
    const gap = 14;
    const volumeTop = margin.top + priceHeight + gap;
    const volumeHeight = Math.max(16, plotHeight - priceHeight - gap);
    const volumeBase = volumeTop + volumeHeight / 2;

    const buckets = market.buckets;
    const bucketWidth = plotWidth / buckets.length;
    let priceMin = Number(market.price_min);
    let priceMax = Number(market.price_max);
    if (!Number.isFinite(priceMin) || !Number.isFinite(priceMax) || priceMax <= priceMin) {
        const closes = buckets.filter((b) => b.close !== null).map((b) => b.close);
        if (!closes.length) return drawEmpty(canvas, emptyText || "No trades in this run yet.");
        priceMin = Infinity;
        priceMax = -Infinity;
        for (const close of closes) {
            if (close < priceMin) priceMin = close;
            if (close > priceMax) priceMax = close;
        }
        if (priceMax <= priceMin) priceMax = priceMin + 0.01;
    }
    const padding = (priceMax - priceMin) * 0.06;
    priceMin -= padding;
    priceMax += padding;
    const priceY = priceScale(priceMin, priceMax, margin.top, priceHeight);

    const bins = Number(market.price_bins) || 28;
    let maxHeat = 0;
    let maxVolume = 0;
    buckets.forEach((bucket) => {
        (bucket.heat || []).forEach((quantity) => {
            if (quantity > maxHeat) maxHeat = quantity;
        });
        if (bucket.buy > maxVolume) maxVolume = bucket.buy;
        if (bucket.sell > maxVolume) maxVolume = bucket.sell;
    });

    // Heatmap ------------------------------------------------------------
    if (maxHeat > 0) {
        const heatStep = (market.price_max - market.price_min) / bins;
        buckets.forEach((bucket, bucketIndex) => {
            const heat = bucket.heat || [];
            heat.forEach((quantity, bin) => {
                if (!quantity) return;
                const normalized = Math.log1p(quantity) / Math.log1p(maxHeat);
                const alpha = 0.09 + 0.5 * normalized;
                ctx.fillStyle = `rgba(${tokens.heatRgb}, ${alpha})`;
                const from = market.price_min + bin * heatStep;
                const to = from + heatStep;
                const x = margin.left + bucketIndex * bucketWidth;
                const yTop = priceY(Math.min(to, priceMax));
                const yBottom = priceY(Math.max(from, priceMin));
                ctx.fillRect(
                    x,
                    yTop,
                    Math.max(1, bucketWidth),
                    Math.max(1, yBottom - yTop)
                );
            });
        });
    }

    // Price grid + labels ------------------------------------------------
    ctx.font = `9px ${tokens.mono}`;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const gridColor = hexToRgba(tokens.grid, 0.55);
    for (let i = 0; i <= 4; i += 1) {
        const price = priceMax - ((priceMax - priceMin) * i) / 4;
        const y = priceY(price);
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(margin.left, y);
        ctx.lineTo(margin.left + plotWidth, y);
        ctx.stroke();
        ctx.fillStyle = tokens.muted;
        ctx.fillText(fmtMoney(price), margin.left - 8, y);
    }

    // Time grid + labels -------------------------------------------------
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const timeTicks = Math.min(5, Math.max(2, Math.floor(buckets.length / 20)));
    for (let i = 0; i <= timeTicks; i += 1) {
        const index = Math.round((buckets.length - 1) * (i / timeTicks));
        const x = margin.left + index * bucketWidth + bucketWidth / 2;
        ctx.strokeStyle = gridColor;
        ctx.beginPath();
        ctx.moveTo(x, margin.top);
        ctx.lineTo(x, volumeTop + volumeHeight);
        ctx.stroke();
        const ms = market.start_ms + index * market.bucket_ms;
        ctx.fillStyle = tokens.muted;
        ctx.fillText(formatTime(ms), x, margin.top + plotHeight + 5);
    }

    // Candles ------------------------------------------------------------
    const bodyWidth = Math.max(1, Math.min(10, bucketWidth * 0.62));
    buckets.forEach((bucket, index) => {
        if (bucket.close === null) return;
        const x = margin.left + index * bucketWidth + bucketWidth / 2;
        const color = bucket.close >= bucket.open ? tokens.green : tokens.red;
        ctx.strokeStyle = color;
        ctx.fillStyle = color;
        ctx.lineWidth = 1;
        const highY = priceY(bucket.high);
        const lowY = priceY(bucket.low);
        const openY = priceY(bucket.open);
        const closeY = priceY(bucket.close);
        ctx.beginPath();
        ctx.moveTo(x, highY);
        ctx.lineTo(x, lowY);
        ctx.stroke();
        const top = Math.min(openY, closeY);
        const bodyHeight = Math.max(1, Math.abs(openY - closeY));
        ctx.fillRect(x - bodyWidth / 2, top, bodyWidth, bodyHeight);
    });

    // Last price marker --------------------------------------------------
    const lastBucket = [...buckets].reverse().find((bucket) => bucket.close !== null);
    if (lastBucket) {
        const y = priceY(lastBucket.close);
        ctx.strokeStyle = hexToRgba(tokens.amber, 0.7);
        ctx.beginPath();
        ctx.moveTo(margin.left, y);
        ctx.lineTo(margin.left + plotWidth, y);
        ctx.stroke();
        ctx.fillStyle = tokens.amber;
        ctx.textAlign = "left";
        ctx.textBaseline = "bottom";
        ctx.font = `9px ${tokens.mono}`;
        ctx.fillText(`last ${fmtMoney(lastBucket.close)}`, margin.left + 4, y - 2);
    }

    // Volume -------------------------------------------------------------
    ctx.strokeStyle = hexToRgba(tokens.grid, 0.8);
    ctx.beginPath();
    ctx.moveTo(margin.left, volumeBase);
    ctx.lineTo(margin.left + plotWidth, volumeBase);
    ctx.stroke();
    const barWidth = Math.max(1, Math.min(9, bucketWidth * 0.62));
    buckets.forEach((bucket, index) => {
        const x = margin.left + index * bucketWidth + bucketWidth / 2;
        const buyHeight = maxVolume ? (bucket.buy / maxVolume) * (volumeHeight / 2 - 4) : 0;
        const sellHeight = maxVolume ? (bucket.sell / maxVolume) * (volumeHeight / 2 - 4) : 0;
        if (buyHeight > 0) {
            ctx.fillStyle = hexToRgba(tokens.green, 0.65);
            ctx.fillRect(x - barWidth / 2, volumeBase - buyHeight, barWidth, buyHeight);
        }
        if (sellHeight > 0) {
            ctx.fillStyle = hexToRgba(tokens.red, 0.6);
            ctx.fillRect(x - barWidth / 2, volumeBase, barWidth, sellHeight);
        }
    });
    ctx.fillStyle = tokens.dim;
    ctx.font = `8px ${tokens.mono}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText("BUY", margin.left, volumeTop);
    ctx.textBaseline = "bottom";
    ctx.fillText("SELL", margin.left, volumeTop + volumeHeight);

    const geometry = {
        market,
        x0: margin.left,
        x1: margin.left + plotWidth,
        top: margin.top,
        priceHeight,
        volumeTop,
        volumeHeight,
        bucketWidth,
        count: buckets.length,
        priceMin,
        priceMax,
        bins,
        maxHeat,
    };
    return geometry;
}

function tooltipHtml(market, index, priceValue, priceBin, tokens, formatTime) {
    const bucket = market.buckets[index];
    if (!bucket) return "";
    const time = formatTime(market.start_ms + index * market.bucket_ms);
    const rows = [];
    rows.push(`<div class="re-tooltip-title">${time}</div>`);
    if (bucket.close === null) {
        rows.push(`<div class="re-tooltip-row"><span>No trades</span></div>`);
    } else {
        rows.push(
            `<div class="re-tooltip-row"><span>Open</span><strong>${fmtMoney(bucket.open)}</strong></div>`,
            `<div class="re-tooltip-row"><span>High</span><strong>${fmtMoney(bucket.high)}</strong></div>`,
            `<div class="re-tooltip-row"><span>Low</span><strong>${fmtMoney(bucket.low)}</strong></div>`,
            `<div class="re-tooltip-row"><span>Close</span><strong>${fmtMoney(bucket.close)}</strong></div>`,
            `<div class="re-tooltip-row"><span>Volume</span><strong>${fmtInt(bucket.volume)}</strong></div>`,
            `<div class="re-tooltip-row"><span>Buy / Sell</span><strong>${fmtInt(bucket.buy)} / ${fmtInt(bucket.sell)}</strong></div>`
        );
    }
    if (priceBin !== null && Number.isFinite(priceBin)) {
        const quantity = bucket.heat?.[priceBin] || 0;
        if (quantity > 0) {
            const step = (market.price_max - market.price_min) / market.price_bins;
            const from = market.price_min + priceBin * step;
            const to = from + step;
            rows.push(
                `<div class="re-tooltip-row"><span>${fmtMoney(from)}–${fmtMoney(to)}</span><strong>${fmtInt(quantity)}</strong></div>`
            );
        }
    }
    return rows.join("");
}

export function mountMarketChart({
    canvas,
    tooltip,
    emptyText = "No trades yet.",
    timeMode = "local",
}) {
    if (!canvas) return null;
    const wrap = canvas.parentElement;
    const formatTime = timeMode === "utc" ? fmtShortTimeUTC : fmtShortTime;
    let currentMarket = null;
    let geometry = null;

    const crosshair = document.createElement("div");
    crosshair.className = "re-chart-crosshair is-hidden";
    wrap.appendChild(crosshair);

    function hideHover() {
        if (tooltip) tooltip.classList.add("is-hidden");
        crosshair.classList.add("is-hidden");
    }

    function draw(market) {
        currentMarket = market;
        geometry = drawMarketCanvas(canvas, market, emptyText, formatTime);
        hideHover();
    }

    function onPointerMove(event) {
        if (!geometry || !currentMarket || !tooltip) return;
        const rect = wrap.getBoundingClientRect();
        const x = event.clientX - rect.left;
        const y = event.clientY - rect.top;
        const bottom = geometry.volumeTop + geometry.volumeHeight;
        if (x < geometry.x0 || x > geometry.x1 || y < geometry.top || y > bottom) {
            hideHover();
            return;
        }
        const index = clamp(
            Math.floor((x - geometry.x0) / geometry.bucketWidth),
            0,
            geometry.count - 1
        );
        const bucketX =
            geometry.x0 + index * geometry.bucketWidth + geometry.bucketWidth / 2;
        let priceBin = null;
        if (y >= geometry.top && y <= geometry.top + geometry.priceHeight) {
            const price =
                geometry.priceMax -
                ((y - geometry.top) / geometry.priceHeight) *
                    (geometry.priceMax - geometry.priceMin);
            priceBin = clamp(
                Math.floor(
                    ((price - currentMarket.price_min) /
                        (currentMarket.price_max - currentMarket.price_min)) *
                        currentMarket.price_bins
                ),
                0,
                currentMarket.price_bins - 1
            );
        }
        crosshair.style.left = `${bucketX}px`;
        crosshair.style.top = `${geometry.top}px`;
        crosshair.style.height = `${geometry.priceHeight + 14 + geometry.volumeHeight}px`;
        crosshair.classList.remove("is-hidden");

        tooltip.innerHTML = tooltipHtml(
            currentMarket,
            index,
            null,
            priceBin,
            themeTokens(),
            formatTime
        );
        tooltip.classList.remove("is-hidden");
        const tooltipWidth = 190;
        let left = x + 16;
        if (left + tooltipWidth > rect.width) left = x - tooltipWidth - 16;
        tooltip.style.left = `${Math.max(8, left)}px`;
        tooltip.style.top = `${Math.max(8, y - 10)}px`;
    }

    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerleave", hideHover);
    canvas.addEventListener("pointercancel", hideHover);

    const observer = new ResizeObserver(() => {
        if (currentMarket) draw(currentMarket);
    });
    observer.observe(wrap);

    onThemeChange(() => {
        if (currentMarket) draw(currentMarket);
    });

    return {
        draw,
        clear() {
            currentMarket = null;
            geometry = null;
            drawMarketCanvas(canvas, null, emptyText, formatTime);
            hideHover();
        },
        redraw() {
            if (currentMarket) draw(currentMarket);
        },
        get market() {
            return currentMarket;
        },
    };
}

export function renderMarketTable(container, market, { timeMode = "local" } = {}) {
    if (!container) return;
    const formatTime = timeMode === "utc" ? fmtShortTimeUTC : fmtShortTime;
    if (!market || !market.buckets?.length) {
        container.textContent = "No trades yet.";
        return;
    }
    const rows = market.buckets.filter((bucket) => bucket.close !== null);
    if (!rows.length) {
        container.textContent = "No trades yet.";
        return;
    }
    const table = document.createElement("table");
    table.className = "re-market-data-table";
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Time", "Open", "High", "Low", "Close", "Volume", "Buy", "Sell"].forEach((label) => {
        const th = document.createElement("th");
        th.textContent = label;
        headRow.appendChild(th);
    });
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    rows.forEach((bucket) => {
        const tr = document.createElement("tr");
        const ms = market.start_ms + bucket.i * market.bucket_ms;
        [
            formatTime(ms),
            fmtMoney(bucket.open),
            fmtMoney(bucket.high),
            fmtMoney(bucket.low),
            fmtMoney(bucket.close),
            fmtInt(bucket.volume),
            fmtInt(bucket.buy),
            fmtInt(bucket.sell),
        ].forEach((value, index) => {
            const td = document.createElement("td");
            td.textContent = value;
            if (index >= 1) td.className = "re-num";
            tr.appendChild(td);
        });
        body.appendChild(tr);
    });
    table.appendChild(body);
    container.replaceChildren(table);
}
