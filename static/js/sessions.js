import { csrfToken } from "./config.js?v=20261205-2";
import { jsonFetch } from "./api.js?v=20261205-2";
import { todayLocalISO, toast } from "./utils.js?v=20261205-2";
import "./theme.js";
import "./info.js";

/**
 * Session library page.
 *
 * Uploading is done with XMLHttpRequest instead of fetch because only XHR
 * reports upload progress. Once the server responds with a session URL, we
 * navigate straight to it; the session page polls its own processing status.
 */

const byId = (id) => document.getElementById(id);

const el = {
    form: byId("sessionUploadForm"),
    dropzone: byId("sessionDropzone"),
    fileInput: byId("sessionFileInput"),
    fileName: byId("sessionFileName"),
    name: byId("sessionName"),
    defaultResource: byId("sessionDefaultResource"),
    sessionDate: byId("sessionDate"),
    uploadBtn: byId("sessionUploadBtn"),
    uploadHint: byId("sessionUploadHint"),
    progress: byId("sessionUploadProgress"),
    bar: byId("sessionUploadBar"),
    text: byId("sessionUploadText"),
    pct: byId("sessionUploadPct"),
    error: byId("sessionUploadError"),
    errorMessage: byId("sessionUploadErrorMessage"),
};

const state = {
    file: null,
    uploading: false,
};

function init() {
    if (!el.form) return;
    el.sessionDate.value = todayLocalISO();
    wireFilePicker();
    wireForm();

    const processingCards = document.querySelectorAll(
        '.re-session-card[data-status="PROCESSING"]'
    );
    if (processingCards.length) {
        setInterval(pollProcessingCards, 2000);
    }
}

/* ==========================================================================
   File picker
   ========================================================================== */

function wireFilePicker() {
    el.fileInput?.addEventListener("change", () => {
        const file = el.fileInput.files?.[0];
        if (file) selectFile(file);
    });

    for (const eventName of ["dragenter", "dragover"]) {
        el.dropzone?.addEventListener(eventName, (event) => {
            event.preventDefault();
            el.dropzone.classList.add("is-dragover");
        });
    }
    for (const eventName of ["dragleave", "dragend"]) {
        el.dropzone?.addEventListener(eventName, () => {
            el.dropzone.classList.remove("is-dragover");
        });
    }
    el.dropzone?.addEventListener("drop", (event) => {
        event.preventDefault();
        event.stopPropagation();
        el.dropzone.classList.remove("is-dragover");
        const file = event.dataTransfer?.files?.[0];
        if (file) selectFile(file);
    });
}

function selectFile(file) {
    if (!/\.xlsx$/i.test(file.name)) {
        showError("Sessions accept .xlsx workbooks. Save .xls files as .xlsx first.");
        state.file = null;
        updateButtons();
        return;
    }
    state.file = file;
    if (el.fileName) {
        el.fileName.textContent = `${file.name} · ${formatBytes(file.size)}`;
        el.fileName.classList.remove("is-hidden");
    }
    if (el.uploadHint) {
        el.uploadHint.textContent = "Ready to process. The server will match every order.";
    }
    clearError();
    updateButtons();
    // Clear the native input so choosing the same file again still fires a
    // change event. The File object itself is kept in state.
    if (el.fileInput) el.fileInput.value = "";
}

function updateButtons() {
    if (el.uploadBtn) el.uploadBtn.disabled = !state.file || state.uploading;
}

/* ==========================================================================
   Upload
   ========================================================================== */

function wireForm() {
    el.form?.addEventListener("submit", (event) => {
        event.preventDefault();
        if (!state.file || state.uploading) return;
        upload();
    });
}

function upload() {
    const form = new FormData();
    form.append("file", state.file);
    form.append("name", el.name?.value || "");
    form.append("default_resource", el.defaultResource?.value || "DEFAULT");
    form.append("session_date", el.sessionDate?.value || todayLocalISO());

    state.uploading = true;
    updateButtons();
    clearError();
    el.progress?.classList.remove("is-hidden");
    el.form?.classList.add("is-uploading");
    setProgress(0, "Uploading the workbook…");

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/sessions/");
    xhr.setRequestHeader("X-CSRFToken", csrfToken());
    xhr.setRequestHeader("Accept", "application/json");

    xhr.upload.addEventListener("progress", (event) => {
        if (!event.lengthComputable) return;
        const fraction = event.loaded / event.total;
        setProgress(fraction, `Uploading the workbook… ${formatBytes(event.loaded)}`);
    });

    xhr.addEventListener("load", () => {
        let payload = {};
        try {
            payload = JSON.parse(xhr.responseText || "{}");
        } catch (error) {
            payload = {};
        }
        if (xhr.status === 201 && payload.url) {
            setProgress(1, "Upload complete. Opening the session…");
            window.location.assign(`${payload.url}?autoplay=1`);
            return;
        }
        finishUploadError(
            payload.error || `Upload failed with HTTP ${xhr.status}.`
        );
    });

    xhr.addEventListener("error", () => {
        finishUploadError("The upload could not reach the server.");
    });

    xhr.send(form);
}

function setProgress(fraction, message) {
    const percent = Math.max(0, Math.min(100, Math.round(fraction * 100)));
    if (el.bar) el.bar.style.width = `${percent}%`;
    if (el.pct) el.pct.textContent = `${percent}%`;
    if (el.text && message) el.text.textContent = message;
}

function finishUploadError(message) {
    state.uploading = false;
    updateButtons();
    el.form?.classList.remove("is-uploading");
    showError(message);
    if (el.uploadHint) el.uploadHint.textContent = "Choose a workbook to try again.";
}

function showError(message) {
    if (el.errorMessage) el.errorMessage.textContent = message;
    el.error?.classList.remove("is-hidden");
    toast(message, "error", 6500);
}

function clearError() {
    el.error?.classList.add("is-hidden");
}

function formatBytes(value) {
    const bytes = Number(value) || 0;
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/* ==========================================================================
   Live cards for sessions still processing
   ========================================================================== */

async function pollProcessingCards() {
    if (state.uploading) return;
    const cards = [
        ...document.querySelectorAll('.re-session-card[data-status="PROCESSING"]'),
    ];
    if (!cards.length) return;

    let changed = false;
    for (const card of cards) {
        try {
            const payload = await jsonFetch(
                `/api/sessions/${card.dataset.sessionId}/status/`
            );
            updateCard(card, payload);
            if (payload.status !== "PROCESSING") changed = true;
        } catch (error) {
            // Keep polling; a transient failure should not break the page.
        }
    }
    if (changed) {
        setTimeout(() => window.location.reload(), 900);
    }
}

function updateCard(card, payload) {
    card.dataset.status = payload.status;
    const pill = card.querySelector(".js-session-status");
    const text = card.querySelector(".js-session-status-text");
    if (pill) {
        pill.className = "re-pill js-session-status";
        if (payload.status === "READY") pill.classList.add("re-pill-ok");
        else if (payload.status === "FAILED") pill.classList.add("re-pill-bad");
        else pill.classList.add("re-pill-warn");
    }
    if (text) {
        text.textContent =
            payload.status.charAt(0) + payload.status.slice(1).toLowerCase();
    }

    const bar = card.querySelector(".js-session-progress-bar");
    if (bar) bar.style.width = `${payload.progress || 0}%`;
    const pct = card.querySelector(".js-session-progress-text");
    if (pct) pct.textContent = `${payload.progress || 0}%`;
    const message = card.querySelector(".js-session-message");
    if (message && payload.message) message.textContent = payload.message;
}

init();
