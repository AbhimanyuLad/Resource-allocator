/**
 * A small binary min-heap, used for the staging queue.
 *
 * The compare function decides priority. For orders it is
 * `(a, b) => a.timestampMs - b.timestampMs || a.rowNumber - b.rowNumber`,
 * so the earliest timestamp is always at the root. This mirrors the
 * price-time heaps on the server.
 */
export class MinHeap {
    constructor(compare) {
        this.items = [];
        this.compare = compare;
    }

    get size() {
        return this.items.length;
    }

    peek() {
        return this.items.length ? this.items[0] : null;
    }

    push(item) {
        this.items.push(item);
        this.#bubbleUp(this.items.length - 1);
    }

    pop() {
        if (!this.items.length) return null;
        const root = this.items[0];
        const last = this.items.pop();
        if (this.items.length) {
            this.items[0] = last;
            this.#bubbleDown(0);
        }
        return root;
    }

    clear() {
        this.items = [];
    }

    /**
     * Remove a known node and restore the heap invariant.
     *
     * The replay client normally only fills the root of the opposite heap,
     * exactly like the matching engine. This method is a defensive fallback
     * for a resting order that is not currently at the root.
     */
    remove(node) {
        const index = this.items.indexOf(node);
        if (index === -1) return false;
        const last = this.items.pop();
        if (index < this.items.length) {
            this.items[index] = last;
            this.#bubbleDown(index);
            this.#bubbleUp(index);
        }
        return true;
    }

    heapify() {
        for (let index = (this.items.length >> 1) - 1; index >= 0; index -= 1) {
            this.#bubbleDown(index);
        }
    }

    toSorted() {
        return [...this.items].sort(this.compare);
    }

    #bubbleUp(index) {
        while (index > 0) {
            const parent = (index - 1) >> 1;
            if (this.compare(this.items[index], this.items[parent]) >= 0) break;
            [this.items[index], this.items[parent]] = [
                this.items[parent],
                this.items[index],
            ];
            index = parent;
        }
    }

    #bubbleDown(index) {
        const length = this.items.length;
        while (true) {
            const left = index * 2 + 1;
            const right = left + 1;
            let smallest = index;

            if (left < length && this.compare(this.items[left], this.items[smallest]) < 0) {
                smallest = left;
            }
            if (right < length && this.compare(this.items[right], this.items[smallest]) < 0) {
                smallest = right;
            }
            if (smallest === index) break;
            [this.items[index], this.items[smallest]] = [
                this.items[smallest],
                this.items[index],
            ];
            index = smallest;
        }
    }
}
