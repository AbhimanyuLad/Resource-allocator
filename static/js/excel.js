import { fmtClock, todayLocalISO } from "./utils.js";

/**
 * Order-file parser.
 *
 * Expected header row (case-insensitive, any column order):
 *   timestamp | customer_code | resource | side | quantity | price
 *
 * Only timestamp, side, quantity and price are strictly required. A missing
 * resource falls back to the value in the dashboard's "Default resource"
 * field; a missing customer code becomes `C-<row>`.
 */

const ALIASES = {
    timestamp: [
        "timestamp", "time", "datetime", "date", "order_time", "sim_time",
        "order_timestamp", "executed_at", "created_at",
    ],
    customer_code: [
        "customer_code", "customer", "customer_id", "user_id", "user",
        "account", "client", "client_code", "trader",
    ],
    resource: [
        "resource", "resource_name", "symbol", "instrument", "asset",
        "commodity", "market",
    ],
    side: [
        "side", "type", "action", "order_type", "buy_sell", "direction",
    ],
    quantity: [
        "quantity", "qty", "amount", "volume", "size", "units",
    ],
    price: [
        "price", "unit_price", "rate", "value", "limit_price",
    ],
};

const REQUIRED_COLUMNS = ["timestamp", "side", "quantity", "price"];

function normaliseHeader(value) {
    return String(value ?? "")
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "");
}

function sessionBase(sessionDate) {
    const iso = sessionDate || todayLocalISO();
    return new Date(`${iso}T00:00:00`);
}

function addTimeOfDay(baseDate, milliseconds) {
    return new Date(
        baseDate.getFullYear(),
        baseDate.getMonth(),
        baseDate.getDate()
    ).getTime() + milliseconds;
}

function parseTimestamp(value, sessionDate) {
    if (value instanceof Date) {
        return Number.isNaN(value.getTime()) ? null : value.getTime();
    }

    if (typeof value === "number" && Number.isFinite(value) && value > 0) {
        // A bare fraction is an Excel time-of-day; use the session date.
        if (value < 1) {
            const ms = Math.round(value * 86400000);
            return addTimeOfDay(sessionBase(sessionDate), ms);
        }
        // A full Excel serial (e.g. 46000.5).
        if (window.XLSX?.SSF?.parse_date_code) {
            const parts = window.XLSX.SSF.parse_date_code(value);
            if (parts) {
                const fraction = value - Math.floor(value);
                const ms = Math.round(fraction * 86400000);
                const base = new Date(parts.y, parts.m - 1, parts.d);
                return addTimeOfDay(base, ms);
            }
        }
        // Fallback: 1899-12-30 epoch, rendered in local time.
        return new Date(1899, 11, 30).getTime() + Math.round(value * 86400000);
    }

    if (typeof value === "string") {
        const text = value.trim();
        if (!text) return null;

        const timeOnly = text.match(
            /^(\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?\s*(AM|PM)?$/i
        );
        if (timeOnly) {
            let hours = Number(timeOnly[1]);
            const minutes = Number(timeOnly[2]);
            const seconds = Number(timeOnly[3] || 0);
            const millis = Number((timeOnly[4] || "0").padEnd(3, "0"));
            const meridiem = (timeOnly[5] || "").toUpperCase();
            if (meridiem) {
                if (hours === 12) hours = 0;
                if (meridiem === "PM") hours += 12;
            }
            if (hours > 23 || minutes > 59 || seconds > 59) return null;
            return addTimeOfDay(
                sessionBase(sessionDate),
                ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis
            );
        }

        let parsed = Date.parse(text.replace(" ", "T"));
        if (Number.isNaN(parsed)) parsed = Date.parse(text);
        return Number.isNaN(parsed) ? null : parsed;
    }

    return null;
}

function normaliseSide(value) {
    const text = String(value ?? "").trim().toUpperCase();
    if (["BUY", "B", "BID", "BIDDING"].includes(text)) return "BUY";
    if (["SELL", "S", "ASK", "OFFER", "OFFERING"].includes(text)) return "SELL";
    return null;
}

function parseNumber(value) {
    if (typeof value === "number") return value;
    if (typeof value === "string") {
        const cleaned = value.replace(/[^0-9.+-]/g, "");
        if (!cleaned) return NaN;
        return Number(cleaned);
    }
    return NaN;
}

export function parseOrdersWorkbook(
    arrayBuffer,
    { fileName = "orders.xlsx", defaultResource = "", sessionDate = "" } = {}
) {
    const errors = [];
    const rows = [];
    const fallbackResource = String(defaultResource || "").trim().toUpperCase();
    const meta = {
        fileName,
        sheetName: "",
        totalRows: 0,
        validRows: 0,
        resources: [],
        start: null,
        end: null,
        columns: {},
    };

    if (!window.XLSX) {
        errors.push({ row: 0, message: "SheetJS failed to load. Check your connection." });
        return { rows, errors, meta };
    }

    let workbook;
    try {
        workbook = window.XLSX.read(new Uint8Array(arrayBuffer), {
            type: "array",
            cellDates: true,
        });
    } catch (error) {
        errors.push({ row: 0, message: "Could not read the workbook. Is it a valid .xlsx file?" });
        return { rows, errors, meta };
    }

    const sheetName = workbook.SheetNames[0];
    if (!sheetName) {
        errors.push({ row: 0, message: "The workbook has no sheets." });
        return { rows, errors, meta };
    }
    meta.sheetName = sheetName;

    const matrix = window.XLSX.utils.sheet_to_json(workbook.Sheets[sheetName], {
        header: 1,
        defval: null,
        blankrows: false,
        raw: true,
    });

    if (!matrix.length) {
        errors.push({ row: 0, message: "The first sheet is empty." });
        return { rows, errors, meta };
    }

    const headerRow = matrix[0];
    const columns = {};
    for (const [field, aliases] of Object.entries(ALIASES)) {
        for (let index = 0; index < headerRow.length; index += 1) {
            if (aliases.includes(normaliseHeader(headerRow[index]))) {
                columns[field] = index;
                break;
            }
        }
    }
    meta.columns = columns;

    const missing = REQUIRED_COLUMNS.filter((field) => columns[field] === undefined);
    if (missing.length) {
        errors.push({
            row: 0,
            message: `Missing column(s): ${missing.join(", ")}. Expected timestamp, customer_code, resource, side, quantity, price.`,
        });
        return { rows, errors, meta };
    }

    meta.totalRows = Math.max(matrix.length - 1, 0);

    for (let index = 1; index < matrix.length; index += 1) {
        const cells = matrix[index] || [];
        const rowNumber = index + 1;
        const isBlank = cells.every(
            (cell) => cell === null || cell === undefined || String(cell).trim() === ""
        );
        if (isBlank) continue;

        const value = (field) => {
            const column = columns[field];
            return column === undefined ? null : cells[column];
        };

        const timestampMs = parseTimestamp(value("timestamp"), sessionDate);
        if (timestampMs === null) {
            errors.push({ row: rowNumber, message: "timestamp is missing or invalid" });
            continue;
        }

        const side = normaliseSide(value("side"));
        if (!side) {
            errors.push({ row: rowNumber, message: "side must be BUY or SELL" });
            continue;
        }

        const quantity = Number(value("quantity"));
        if (!Number.isInteger(quantity) || quantity <= 0) {
            errors.push({ row: rowNumber, message: "quantity must be a positive whole number" });
            continue;
        }

        const price = parseNumber(value("price"));
        if (!Number.isFinite(price) || price <= 0) {
            errors.push({ row: rowNumber, message: "price must be greater than zero" });
            continue;
        }

        let resource = String(value("resource") ?? "").trim().toUpperCase();
        if (!resource) resource = fallbackResource;
        if (!resource) {
            errors.push({
                row: rowNumber,
                message: "resource is missing (add a resource column or set a default)",
            });
            continue;
        }

        let customerCode = String(value("customer_code") ?? "").trim();
        if (!customerCode) customerCode = `C-${rowNumber}`;

        rows.push({
            rowNumber,
            timestampMs,
            timeLabel: fmtClock(timestampMs),
            customerCode,
            resource,
            side,
            quantity,
            price: Math.round((price + Number.EPSILON) * 100) / 100,
        });
    }

    rows.sort(
        (a, b) => a.timestampMs - b.timestampMs || a.rowNumber - b.rowNumber
    );

    meta.validRows = rows.length;
    meta.resources = [...new Set(rows.map((row) => row.resource))].sort();
    meta.start = rows.length ? rows[0].timestampMs : null;
    meta.end = rows.length ? rows[rows.length - 1].timestampMs : null;

    if (!rows.length && !errors.length) {
        errors.push({ row: 0, message: "No order rows found below the header." });
    }

    return { rows, errors, meta };
}
