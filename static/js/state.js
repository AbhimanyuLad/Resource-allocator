export const MAX_TAPE_ROWS = 80;
export const MAX_CHART_POINTS = 90;

export const state = {
    // connection / run
    connection: "connecting",
    socket: null,
    connectionWasLost: false,
    busy: false,
    runId: null,
    runStatus: "idle",

    // file + staging
    file: null,
    fileName: "",
    sheetName: "",
    rows: [],
    staging: null,
    stagingMeta: null,
    errors: [],
    resources: [],
    selectedResource: "",

    // simulation
    currentRow: null,
    inFlight: false,
    started: false,
    playing: false,
    finished: false,
    finishing: false,
    speed: 1,
    simTime: 0,
    lastReal: performance.now(),
    processed: 0,
    totalRows: 0,
    rowErrors: 0,
    tradeTotal: 0,
    trades: [],

    // server snapshots
    books: new Map(),
    heaps: new Map(),
    market: null,
    telemetry: null,
    history: [],
    lastTelemetryAt: 0,
    lastTelemetryTrades: 0,
    tps: 0,
};
