let cachedConfig = null;
let cachedId = null;

/**
 * Read the page's JSON config block.
 *
 * The old single-page dashboard used ``re-config``. The new pages each carry
 * their own block (``re-session-config``, ``re-tool-config``), so the caller
 * names the element it expects.
 */
export function getConfig(elementId = "re-config") {
    if (cachedConfig && cachedId === elementId) return cachedConfig;
    const element = document.getElementById(elementId);
    cachedConfig = element ? JSON.parse(element.textContent) : {};
    cachedId = elementId;
    return cachedConfig;
}

export function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
}
