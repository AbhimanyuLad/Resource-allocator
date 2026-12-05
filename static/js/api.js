import { csrfToken } from "./config.js?v=20261205-2";

/**
 * Small fetch wrapper used by the session and tool pages.
 *
 * It turns a non-2xx response into a JavaScript Error carrying the server's
 * ``error`` message, so callers can show one useful toast instead of parsing
 * HTTP codes themselves.
 */
export async function jsonFetch(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            Accept: "application/json",
            ...(options.headers || {}),
        },
    });
    let payload = {};
    try {
        payload = await response.json();
    } catch (error) {
        payload = {};
    }
    if (!response.ok) {
        const message =
            payload.error ||
            payload.message ||
            `Request failed with HTTP ${response.status}.`;
        const error = new Error(message);
        error.status = response.status;
        error.payload = payload;
        throw error;
    }
    return payload;
}

export function postJson(url, body) {
    return jsonFetch(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken(),
        },
        body: JSON.stringify(body),
    });
}

