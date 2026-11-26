const moneyFormatter = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

const intFormatter = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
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

export function fmtMoney(value) {
    const number = Number(value);
    return Number.isFinite(number) ? moneyFormatter.format(number) : "—";
}

export function fmtInt(value) {
    const number = Number(value);
    return Number.isFinite(number) ? intFormatter.format(number) : "0";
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
