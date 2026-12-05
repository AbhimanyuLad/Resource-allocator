import { themeTokens } from "./theme.js?v=20261205-2";
import { fmtInt, fmtMoney, hexToRgba } from "./utils.js?v=20261205-2";

/**
 * Small DOM renderers shared by the replay page.
 *
 * The ladder is rebuilt from the current heap state rather than patched with
 * deltas. At most a few dozen rows are on screen, and rebuilding makes seeking
 * backwards trivially correct.
 */

export function populateSelect(select, values, selected, emptyLabel = "No resource") {
    if (!select) return;
    select.replaceChildren();
    if (!values.length) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = emptyLabel;
        select.appendChild(option);
        select.disabled = true;
        return;
    }
    for (const value of values) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = value;
        select.appendChild(option);
    }
    select.disabled = false;
    select.value = values.includes(selected) ? selected : values[0];
}

export function renderLevels(container, levels, side, maxQuantity) {
    if (!container) return;
    container.replaceChildren();
    if (!levels.length) {
        const empty = document.createElement("div");
        empty.className = "re-empty";
        empty.textContent = `No resting ${side === "ask" ? "asks" : "bids"}.`;
        container.appendChild(empty);
        return;
    }

    const fragment = document.createDocumentFragment();
    for (const level of levels) {
        const row = document.createElement("div");
        row.className = `re-level is-${side}`;
        row.innerHTML = `
            <span class="re-level-price"></span>
            <span class="re-level-bar"><span></span></span>
            <span class="re-level-qty"></span>
            <span class="re-level-orders"></span>
        `;
        row.querySelector(".re-level-price").textContent = fmtMoney(level.price);
        row.querySelector(".re-level-qty").textContent = fmtInt(level.quantity);
        row.querySelector(".re-level-orders").textContent = fmtInt(level.orders);
        row.querySelector(".re-level-bar > span").style.width = `${Math.max(
            4,
            Math.round((level.quantity / maxQuantity) * 100)
        )}%`;
        fragment.appendChild(row);
    }
    container.appendChild(fragment);
}

const SVG_NS = "http://www.w3.org/2000/svg";
const TREE_NODES = 7;

/** Draw the first seven nodes of the raw heap array as a binary tree. */
export function renderTree(svg, nodes, side) {
    if (!svg) return;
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
        return;
    }

    const tokens = themeTokens();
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
    const yFor = (index) => top + Math.floor(Math.log2(index + 1)) * levelGap;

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
}

export function formatHeapArray(nodes, side) {
    if (!nodes.length) return "[]";
    return `[${nodes
        .map((node) => {
            // Python's heapq is a min-heap, so bids store the negated price.
            const price = side === "bid" ? -Number(node.price) : Number(node.price);
            return `(${price.toFixed(2)} #${node.order_id} ${node.remaining})`;
        })
        .join(" ")}]`;
}
