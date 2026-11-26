const STORAGE_KEY = "re-theme";

export function getTheme() {
    return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

export function setTheme(theme, { persist = true } = {}) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    if (persist) {
        try {
            localStorage.setItem(STORAGE_KEY, next);
        } catch (error) { /* private mode */ }
    }
    updateToggles();
    document.dispatchEvent(
        new CustomEvent("re:themechange", { detail: { theme: next } })
    );
}

export function themeTokens() {
    const style = getComputedStyle(document.documentElement);
    const value = (name) => style.getPropertyValue(name).trim();
    return {
        surface: value("--re-panel") || "#0d131c",
        panel: value("--re-panel-2") || "#111a25",
        text: value("--re-text") || "#e7eef7",
        muted: value("--re-muted") || "#8093a8",
        dim: value("--re-dim") || "#5a6b7e",
        border: value("--re-border") || "#1d2a3a",
        grid: value("--re-grid") || "#1d2a3a",
        green: value("--re-green") || "#31e6a8",
        red: value("--re-red") || "#ff5f7e",
        amber: value("--re-amber") || "#ffc857",
        cyan: value("--re-cyan") || "#5bd7ff",
        violet: value("--re-violet") || "#a78bfa",
        heatRgb: value("--re-heat-rgb") || "91, 215, 255",
        font: value("--re-font") || "Inter, sans-serif",
        mono: value("--re-mono") || "monospace",
    };
}

export function onThemeChange(callback) {
    document.addEventListener("re:themechange", callback);
}

function updateToggles() {
    const theme = getTheme();
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
        const icon = button.querySelector("i");
        if (icon) {
            icon.className = theme === "light" ? "bi bi-sun" : "bi bi-moon-stars";
        }
        button.setAttribute(
            "aria-label",
            theme === "light" ? "Switch to dark theme" : "Switch to light theme"
        );
        button.setAttribute(
            "title",
            theme === "light" ? "Switch to dark theme" : "Switch to light theme"
        );
    });
}

function initTheme() {
    updateToggles();
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
            setTheme(getTheme() === "light" ? "dark" : "light");
        });
    });
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTheme);
} else {
    initTheme();
}
