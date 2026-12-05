import { MinHeap } from "./heap.js?v=20261205-2";
import { LiveMarketData } from "./market.js?v=20261205-2";

/**
 * Browser-side replay of a processed session.
 *
 * The server has already decided every match. This class turns the compact
 * timeline back into the same state the matching engine had after each order:
 *
 *   - one max-heap of resting buys and one min-heap of resting sells per
 *     resource, keyed exactly like the Python engine;
 *   - the latest trade tape;
 *   - a progressive Market Map.
 *
 * Event format (one JSON array per line after the header):
 *
 *   [timeMs, customerIndex, resourceIndex, sideBit, quantity, price,
 *    executed, remaining, [[buySeq, sellSeq, qty, price], ...]]
 *
 * ``sideBit`` is 1 for BUY and 0 for SELL. ``seq`` is the order's 1-based
 * position in the timeline, which is also the id shown in the UI.
 */

function round2(value) {
    return Math.round((Number(value) + Number.EPSILON) * 100) / 100;
}

// A bid max-heap: the highest price wins. Ties go to the earlier timestamp,
// then to the earlier arrival sequence — the same key as library/engine.py.
function compareBids(a, b) {
    if (a.price !== b.price) return b.price - a.price;
    if (a.time !== b.time) return a.time - b.time;
    return a.seq - b.seq;
}

// An ask min-heap: the lowest price wins, then timestamp, then sequence.
function compareAsks(a, b) {
    if (a.price !== b.price) return a.price - b.price;
    if (a.time !== b.time) return a.time - b.time;
    return a.seq - b.seq;
}

function statusFor(executed, remaining, quantity) {
    if (remaining <= 0) return "FILLED";
    if (executed > 0 || remaining < quantity) return "PARTIALLY_FILLED";
    return "PENDING";
}

export class ReplayEngine {
    constructor(header, options = {}) {
        this.header = header;
        this.resourceNames = header.resources || [];
        this.customerNames = header.customers || [];
        this.bucketCount = Math.max(1, options.bucketCount || 120);
        this.priceBins = Math.max(1, options.priceBins || 28);
        this.reset();
    }

    /** Return to the empty book at the start of the session. */
    reset() {
        this.books = new Map();
        for (const name of this.resourceNames) {
            this.books.set(name, this.#newBook(name));
        }

        this.cursor = 0;
        this.simTime = this.header.start_ms || 0;
        this.heapOps = 0;
        this.tradeTotal = 0;
        this.tradeVolume = 0;
        this.tape = [];
        this.lastOrder = null;
        this.lastTrades = [];

        const duration = Math.max(
            1,
            (this.header.end_ms || 0) - (this.header.start_ms || 0)
        );
        const bucketMs = Math.max(250, duration / this.bucketCount);
        this.market = new LiveMarketData({
            startMs: this.header.start_ms || 0,
            bucketMs,
            bucketCount: this.bucketCount,
            priceBins: this.priceBins,
        });
    }

    #newBook(resource) {
        return {
            resource,
            bids: new MinHeap(compareBids),
            asks: new MinHeap(compareAsks),
            // sequence -> heap node, so a fill can find the resting order.
            resting: new Map(),
            lastTrade: null,
        };
    }

    book(resource) {
        let book = this.books.get(resource);
        if (!book) {
            book = this.#newBook(resource);
            this.books.set(resource, book);
        }
        return book;
    }

    /**
     * Apply one timeline event.
     *
     * The incoming order always fills against the *root* of the opposite
     * heap. That is guaranteed by the matching engine, so a fill on a resting
     * order is a root pop or a root quantity decrement. If a dataset ever
     * produces something else, the fallback path keeps the heap consistent.
     */
    apply(event) {
        const [
            time,
            customerIndex,
            resourceIndex,
            sideBit,
            quantity,
            price,
            executed,
            remaining,
            fills = [],
        ] = event;

        const seq = this.cursor + 1;
        const side = sideBit ? "BUY" : "SELL";
        const customer = this.customerNames[customerIndex] || `C-${seq}`;
        const resource = this.resourceNames[resourceIndex] || "DEFAULT";
        const book = this.book(resource);
        const tradeRows = [];

        for (const fill of fills) {
            const [buySeq, sellSeq, qty, fillPrice] = fill;
            const restingSeq = side === "BUY" ? sellSeq : buySeq;
            const heap = side === "BUY" ? book.asks : book.bids;
            const resting = book.resting.get(restingSeq);
            const root = heap.peek();

            if (root && root.seq === restingSeq) {
                // Normal path: consume the best resting order.
                root.remaining -= qty;
                if (root.remaining <= 0) {
                    heap.pop();
                    book.resting.delete(restingSeq);
                    this.heapOps += 1;
                }
            } else if (resting) {
                // Defensive path for a non-root fill. Should not happen with
                // the price-time engine, but keep the book honest if it does.
                resting.remaining -= qty;
                if (resting.remaining <= 0) {
                    heap.remove(resting);
                    book.resting.delete(restingSeq);
                    this.heapOps += 1;
                }
            }

            const restingCustomer = resting?.customer || "";
            const buyCustomer = side === "BUY" ? customer : restingCustomer;
            const sellCustomer = side === "SELL" ? customer : restingCustomer;
            const amount = round2(qty * fillPrice);
            const trade = {
                time,
                resource,
                quantity: qty,
                price: fillPrice,
                amount,
                buy_order_id: buySeq,
                sell_order_id: sellSeq,
                buy_customer: buyCustomer,
                sell_customer: sellCustomer,
                side, // the aggressor, used to split buy/sell volume
            };
            tradeRows.push(trade);
            this.tradeTotal += 1;
            this.tradeVolume += qty;
            this.tape.push(trade);
            if (this.tape.length > 80) this.tape.shift();
            this.market.addTrade(resource, {
                timestampMs: time,
                price: fillPrice,
                quantity: qty,
                side,
            });
        }

        if (tradeRows.length) {
            book.lastTrade = tradeRows[tradeRows.length - 1].price;
        }

        // Anything left over rests on its own side of the book.
        if (remaining > 0) {
            const node = {
                seq,
                time,
                customer,
                resource,
                side,
                price,
                remaining,
            };
            const heap = side === "BUY" ? book.bids : book.asks;
            heap.push(node);
            book.resting.set(seq, node);
            this.heapOps += 1;
        }

        this.cursor = seq;
        this.simTime = time;
        this.lastOrder = {
            seq,
            time,
            customer,
            resource,
            side,
            quantity,
            price,
            executed,
            remaining,
            status: statusFor(executed, remaining, quantity),
        };
        this.lastTrades = tradeRows;
    }

    /**
     * Move the replay cursor to ``index`` events applied.
     *
     * Forward seeks apply the missing events. Backward seeks reset and replay
     * from zero; the event log is the source of truth, so this is exact and
     * needs no per-position server state.
     */
    seek(events, index) {
        const target = Math.max(0, Math.min(events.length, Math.trunc(index)));
        if (target < this.cursor) this.reset();
        while (this.cursor < target) {
            this.apply(events[this.cursor]);
        }
        if (target === 0) this.simTime = this.header.start_ms || 0;
    }

    /** Aggregate one side of a book into price levels for the ladder. */
    #levels(heap, depth) {
        const buckets = new Map();
        for (const node of heap.items) {
            if (node.remaining <= 0) continue;
            let level = buckets.get(node.price);
            if (!level) {
                level = { price: node.price, quantity: 0, orders: 0 };
                buckets.set(node.price, level);
            }
            level.quantity += node.remaining;
            level.orders += 1;
        }
        return [...buckets.values()]
            .sort((a, b) => b.price - a.price)
            .slice(0, depth);
    }

    /** A snapshot shaped like the old live book payload. */
    snapshot(resource, depth = 12) {
        const book = this.books.get(resource);
        if (!book) return null;
        const bestBid = book.bids.peek();
        const bestAsk = book.asks.peek();
        return {
            resource,
            bids: this.#levels(book.bids, depth),
            asks: this.#levels(book.asks, depth).reverse(),
            best_bid: bestBid ? bestBid.price : null,
            best_ask: bestAsk ? bestAsk.price : null,
            spread:
                bestBid && bestAsk
                    ? round2(bestAsk.price - bestBid.price)
                    : null,
            last_trade: book.lastTrade,
            book_orders: book.bids.size + book.asks.size,
        };
    }

    /** The raw heap array, root first, shaped for the tree visual. */
    heapView(resource, side, limit = 15) {
        const book = this.books.get(resource);
        if (!book) return [];
        const heap = side === "BUY" ? book.bids : book.asks;
        return heap.items.slice(0, limit).map((node) => ({
            order_id: node.seq,
            customer_code: node.customer,
            price: node.price,
            remaining: node.remaining,
            side: node.side,
        }));
    }

    get bookOrders() {
        let total = 0;
        for (const book of this.books.values()) {
            total += book.bids.size + book.asks.size;
        }
        return total;
    }
}
