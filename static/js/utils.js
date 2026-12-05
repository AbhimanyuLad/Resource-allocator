const moneyFormatter = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

const intFormatter = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
});

const compactFormatter = new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
});

export function pad(value, width = 2) {
    return String(value).padStart(width, "0");
}

export function fmtClock(ms) {
    const value = Number(ms);
    if (!Number.isFinite(value)) return "—";
    const d = new Date(value);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(
        d.getMilliseconds(),
        3
    )}`;
}

export function fmtShortTime(ms) {
    const value = Number(ms);
    if (!Number.isFinite(value)) return "—";
    const d = new Date(value);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/* Session timelines use wall-clock epochs (the server treats workbook
 * timestamps as UTC). Formatting with getUTC* keeps the displayed clock
 * identical to the source workbook on every machine. */
export function fmtClockUTC(ms) {
    const value = Number(ms);
    if (!Number.isFinite(value)) return "—";
    const d = new Date(value);
    return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(
        d.getUTCSeconds()
    )}.${pad(d.getUTCMilliseconds(), 3)}`;
}

export function fmtShortTimeUTC(ms) {
    const value = Number(ms);
    if (!Number.isFinite(value)) return "—";
    const d = new Date(value);
    return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(
        d.getUTCSeconds()
    )}`;
}


export function fmtMoney(value) {
    const number = Number(value);
    return Number.isFinite(number) ? moneyFormatter.format(number) : "—";
}

export function fmtInt(value) {
    const number = Number(value);
    return Number.isFinite(number) ? intFormatter.format(number) : "0";
}

export function fmtCompact(value) {
    const number = Number(value);
    return Number.isFinite(number) ? compactFormatter.format(number) : "0";
}

export function fmtSeconds(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return "—";
    if (number < 1) return `${(number * 1000).toFixed(0)} ms`;
    if (number < 60) return `${number.toFixed(2)} s`;
    const minutes = Math.floor(number / 60);
    const seconds = Math.round(number % 60);
    return `${minutes}m ${seconds}s`;
}

export function fmtCompactMb(value) {
    const number = Number(value);
    return Number.isFinite(number) ? `${number.toFixed(1)} MB` : "—";
}

export function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => {
        switch (character) {
            case "&": return "&amp;";
            case "<": return "&lt;";
            case ">": return "&gt;";
            case '"': return "&quot;";
            case "'": return "&#39;";
            default: return character;
        }
    });
}

export function hexToRgba(hex, alpha = 1) {
    const value = String(hex || "").trim().replace("#", "");
    let normalized = value;
    if (value.length === 3) {
        normalized = value.split("").map((part) => part + part).join("");
    }
    if (!/^[0-9a-f]{6}$/i.test(normalized)) {
        return `rgba(0, 0, 0, ${alpha})`;
    }
    const red = parseInt(normalized.slice(0, 2), 16);
    const green = parseInt(normalized.slice(2, 4), 16);
    const blue = parseInt(normalized.slice(4, 6), 16);
    return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
}

export function toDateTimeLocal(date) {
    const d = date instanceof Date ? date : new Date(date);
    if (Number.isNaN(d.getTime())) return "";
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
        d.getHours()
    )}:${pad(d.getMinutes())}`;
}

export function fmtMb(value) {
    const number = Number(value);
    return Number.isFinite(number) ? `${number.toFixed(1)} MB` : "—";
}

export function fmtPct(value) {
    const number = Number(value);
    return Number.isFinite(number) ? `${number.toFixed(1)}%` : "—";
}

export function todayLocalISO() {
    const now = new Date();
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

let toastTimer = null;

export function toast(message, kind = "info", duration = 4200) {
    const element = document.getElementById("toast");
    if (!element) return;
    element.textContent = message;
    element.className = "re-toast is-visible";
    if (kind === "error") element.classList.add("is-error");
    if (kind === "success") element.classList.add("is-success");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
        element.className = "re-toast";
    }, duration);
}
