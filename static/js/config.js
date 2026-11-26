let cachedConfig = null;

export function getConfig() {
    if (cachedConfig) return cachedConfig;
    const element = document.getElementById("re-config");
    cachedConfig = element ? JSON.parse(element.textContent) : {};
    return cachedConfig;
}

export function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
}
