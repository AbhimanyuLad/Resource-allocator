let currentView = "live";

export function getView() {
    return currentView;
}

function viewFromUrl() {
    const value = new URLSearchParams(window.location.search).get("view");
    return value === "lab" ? "lab" : "live";
}

function applyView(view, { push = true } = {}) {
    currentView = view === "lab" ? "lab" : "live";
    document.body.dataset.view = currentView;

    document.querySelectorAll("[data-view-panel]").forEach((panel) => {
        const isActive = panel.dataset.viewPanel === currentView;
        panel.classList.toggle("is-hidden", !isActive);
        if (isActive) panel.scrollTop = 0;
    });

    document.querySelectorAll("[data-view-link]").forEach((link) => {
        link.classList.toggle("is-active", link.dataset.viewLink === currentView);
    });

    if (push) {
        const url = new URL(window.location.href);
        url.searchParams.set("view", currentView);
        url.hash = "";
        window.history.pushState({ view: currentView }, "", url);
    }

    document.dispatchEvent(
        new CustomEvent("re:viewchange", { detail: { view: currentView } })
    );
}

export function setView(view, options = {}) {
    applyView(view, options);
}

window.addEventListener("popstate", () => {
    applyView(viewFromUrl(), { push: false });
});

document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-view-link]");
    if (!link) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    setView(link.dataset.viewLink);
});

applyView(viewFromUrl(), { push: false });
