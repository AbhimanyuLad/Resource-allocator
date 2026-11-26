export function createSocket({ onMessage, onStatus }) {
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${protocol}://${window.location.host}/ws/exchange/`;

    let socket = null;
    let retries = 0;
    let retryTimer = null;
    let closedByUser = false;

    function open() {
        if (closedByUser) return;
        onStatus("connecting");

        try {
            socket = new WebSocket(url);
        } catch (error) {
            scheduleReconnect();
            return;
        }

        socket.addEventListener("open", () => {
            retries = 0;
            onStatus("connected");
        });

        socket.addEventListener("message", (event) => {
            let payload;
            try {
                payload = JSON.parse(event.data);
            } catch (error) {
                return;
            }
            onMessage(payload);
        });

        socket.addEventListener("close", () => {
            onStatus("disconnected");
            scheduleReconnect();
        });

        socket.addEventListener("error", () => {
            // The close event follows; keep the status handling in one place.
        });
    }

    function scheduleReconnect() {
        if (closedByUser) return;
        const delay = Math.min(1000 * 2 ** Math.min(retries, 4), 10000);
        retries += 1;
        clearTimeout(retryTimer);
        retryTimer = setTimeout(open, delay);
    }

    function send(payload) {
        if (!socket || socket.readyState !== WebSocket.OPEN) return false;
        socket.send(JSON.stringify(payload));
        return true;
    }

    open();

    return {
        send,
        close() {
            closedByUser = true;
            clearTimeout(retryTimer);
            if (socket) socket.close();
        },
    };
}
