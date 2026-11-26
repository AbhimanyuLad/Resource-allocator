# Resource Exchange

**Resource Exchange** is a single-page live matching-engine lab and a synthetic
market-data workbench. It replays timestamped order workbooks against a
price-time priority exchange, streams the book and process telemetry to the
browser, and can generate and batch-analyse 100,000–200,000 orders in the Data
Lab.

The project is deliberately small: Django + Channels + vanilla JavaScript, no
Node build step, no Redis, and no Celery. It is a data-structures demonstration
first and a production exchange second. The About page is a written engineering
report on why the exchange is built around heaps:

- Live: `/`
- Data Lab: `/?view=lab`
- About / report: `/about/`

---

## What it does

1. **Live Exchange.** Drop a small `.xlsx` workbook into the browser. SheetJS
   validates and stages the rows in a **min-heap keyed by timestamp**; a
   simulation clock streams them through `/ws/exchange/` at 0.5x–20x. The
   server matches each order against per-resource heaps and persists runs,
   orders, fills, and trades in MySQL.
2. **Data Lab.** Generate a synthetic workbook with participant profiles,
   bursty arrivals, volatility regimes, and price shocks, or upload an existing
   workbook. The server matches 1–2 lakh orders in memory with the same engine,
   without per-order database writes. The result includes the Market Map,
   analytics report, generated workbook, and Excel exports.
3. **Automatic routing.** The live uploader detects large workbooks (more than
   5,000 orders or 2 MB by default), explains why, and switches to the Data Lab
   automatically. The URL becomes `?view=lab`; the threshold is configurable.
4. **Market Map.** A third order-book view: OHLC candles over a traded-volume
   heatmap, buy/sell volume bars, adaptive time buckets, a table view, and an
   info panel explaining the marks.
5. **Analytics report.** Run and process consumption: orders, trades, fill
   rate, latency percentiles, heap operations, RSS, Python heap, CPU time,
   threads, uptime, per-resource activity, and time-series charts. Live runs
   persist telemetry samples; Data Lab jobs sample their generation/analysis.
6. **Exports.** The trade tape and Data Lab exports download all trades as an
   Excel workbook. The analytics report can also be exported.
7. **Light/dark theme, sticky top bar, scrollable work areas, and info “i”
   buttons** throughout the dashboard and lab.

---

## Architecture

### Live Exchange

```
 Excel workbook
      │  SheetJS (browser)
      ▼
 staging min-heap (timestamp)
      │  simulation clock: play / pause / step / speed / reset
      ▼
 WebSocket /ws/exchange/  ───────────►  Channels consumer
                                            │ database_sync_to_async
                                            ▼
                                   ExchangeService
                                    ├─ per-resource OrderBooks
                                    │   ├─ buy max-heap
                                    │   └─ sell min-heap
                                    ├─ MatchStats + Metrics
                                    └─ Run / Order / Trade / TelemetrySample
                                            │
          ack {order, fills, book, heap, metrics}
          telemetry {RSS, Py heap, CPU, ops, ...}
                                            ▼
                              single-page dashboard
```

The browser owns the live clock, the staged queue, and the playback controls.
The server re-validates every order. The clock is clamped to the in-flight order
so the displayed time never runs ahead of the orders actually processed.

### Data Lab

```
 presets + parameters
      │
      ▼
 generator ──► synthetic .xlsx (XlsxWriter) ──► download / upload
      │
      ▼
 in-memory batch matcher (same OrderBook engine)
      ├─ fills + trades
      ├─ OHLC / volume / heatmap buckets
      ├─ latency percentiles + histogram
      ├─ process samples (RSS, Py heap, CPU)
      └─ report + trade export
      │
      ▼
 full-screen lab UI: Market Map · analytics · events · downloads
```

The Data Lab avoids per-order database writes. That is what makes 1–2 lakh
orders viable: the matching engine is fast, and the expensive part becomes
generating the workbook and rendering the aggregate charts, not 200,000
WebSocket round trips.

### Why the clock and thresholds matter

The live path measured roughly 7–8 acknowledged orders/second in a headless
browser (it is intentionally per-order and database-backed). 100,000 orders
through that path would take hours. The live limit defaults to 5,000 rows; large
workbooks are routed to the Data Lab. Set `EXCHANGE_LIVE_ROW_LIMIT` and
`EXCHANGE_LIVE_FILE_SIZE_MB` in `.env` to tune the split.

---

## Data structures

`library/engine.py` is pure Python with no Django imports.

| Structure | Key | Purpose |
|---|---|---|
| Buy heap (max) | `(-price, timestamp, sequence, order_id)` | Highest bid at the root |
| Sell heap (min) | `(price, timestamp, sequence, order_id)` | Lowest ask at the root |
| Staging heap (browser) | `(timestamp, row_number)` | Earliest order at the root |

- `heapq` is a min-heap, so buys negate the price.
- `sequence` is unique, so heap comparisons never fall through to order objects.
- Peek is O(1); push/pop are O(log n); matching `k` resting orders is
  O(k log n).
- Each resource gets its own `OrderBook`, so one resource's top-of-book cannot
  block matching on another.
- Batch analysis passes `build_snapshot=False` to skip the O(n log n) book
  snapshot that the live UI needs only per acknowledgement.

The About page (`/about/`) contains the full report: what a trade is in this
system, the heap diagram, the matching loop, a worst-case comparison against
sorted/unsorted arrays, hash maps, and balanced trees, and the per-resource bug
that motivated the book map.

---

## Quick start

### 1. Prerequisites

- Python **3.12+**
- MySQL 8 (the default), or SQLite for the simplest setup

### 2. Virtual environment

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Bash:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Environment

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

Generate a secret key and put it in `DJANGO_SECRET_KEY`:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

For MySQL, create the database once:

```sql
CREATE DATABASE resource_exchange CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

For SQLite, set these in `.env`:

```env
DB_ENGINE=django.db.backends.sqlite3
DB_NAME=db.sqlite3
```

### 4. Migrate and sample data

```bash
python manage.py migrate
python manage.py generate_sample_orders --rows 240
```

The sample is written to `static/sample/sample_orders.xlsx` and linked from the
dashboard. The lab generator creates its own downloads; the CLI sample command
is a small quick-start file.

### 5. Run

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. `daphne` is first in `INSTALLED_APPS`, so
`runserver` serves the ASGI application and the WebSocket endpoint in the same
process.

### 6. Tests

```bash
python manage.py test
```

The suite covers the matching engine, price-time priority, per-resource
isolation, partial fills, persistence, WebSocket flow, generator determinism and
validity, analysis aggregates, parser round trips, Data Lab job/API uploads and
exports, live report aggregation, and the dashboard/About views.

---

## Excel format

The first sheet is read; the header row is required. Column order does not
matter and names are case-insensitive.

| timestamp | customer_code | resource | side | quantity | price |
|---|---|---|---|---|---|
| 2026-11-26 09:15:00.250 | C-001 | RICE | BUY | 20 | 101.25 |
| 2026-11-26 09:15:01.000 | C-002 | RICE | SELL | 10 | 101.50 |

- **timestamp** — Excel date, ISO datetime, `YYYY-MM-DD HH:MM:SS`, or
  `HH:MM:SS.mmm` (combined with the session date). Required.
- **customer_code** — optional; falls back to `C-<row>`.
- **resource** — optional only if a default resource is supplied. Names are
  uppercased.
- **side** — `BUY` / `B` / `BID`, or `SELL` / `S` / `ASK` / `OFFER`.
- **quantity** — positive whole number.
- **price** — positive number; currency symbols and commas are stripped.

Common aliases are accepted (`time`, `user_id`, `symbol`, `qty`, `rate`, etc.).
Invalid rows are reported with their Excel row numbers.

---

## Dashboard and Data Lab

### Live controls

| Control | Action |
|---|---|
| **Run** | Reset the server books, create a run, and start streaming |
| **Pause / Resume** | Freeze or resume the simulation clock |
| **Step** | Send exactly one due order |
| **Reset** | Clear the current run and re-stage the same file |
| **0.5x / 1x / 4x / 20x** | Simulation speed multiplier |
| **Ladder / Heap tree / Market map** | Switch the order-book visualisation |
| **Report** | Open the analytics report for the current run |
| **Export** | Download all trades from the run as Excel |
| `Space` | Start, pause, or resume |
| `S` | Step one order |
| `R` | Reset |

### Data Lab

Open `Data Lab` in the header (or `/?view=lab`).

**Generate & analyze** builds a synthetic workbook and matches it in memory.
**Generate only** produces the workbook without analysis. **Analyze workbook**
accepts an existing `.xlsx` on the server.

Presets:

- **Balanced market** — steady two-sided flow and a healthy participant mix.
- **Volatile open** — more volatility and aggressive flow.
- **Illiquid book** — fewer market makers, wider passive quotes, thinner fills.
- **Bursty event** — clustered news bursts and directional shocks.

Parameters include total orders, duration, start, seed, resources and base
prices, arrival model (Poisson / uniform / U-shaped / bursty), volatility,
tick size, buy bias, aggressive share, round-number bias, cross-resource
correlation, order-size median and sigma, and the market-maker / retail /
institution mix. Info “i” buttons explain every group.

The generator reproduces a session from the seed and writes a Read Me sheet with
the parameters, participant legend, and simulated event windows. Events include
liquidity bursts (sometimes directionally biased), volatility regimes, and price
jumps.

### Market Map

The Market Map aggregates trades into adaptive time buckets:

- **Candles** — open, high, low, close of trade prices in each bucket.
- **Heatmap** — traded volume at each price, on a continuous single-hue scale.
- **Volume bars** — buy-initiated volume above the baseline, sell-initiated below.
- **Table** — the exact bucket values, for readers who do not want to hover.
- **Info** — what each mark means; no dual-axis is used.

Price and volume have separate panels sharing one time axis. The heatmap uses a
perceptual log-normalised opacity so sparse and dense sessions both remain
readable.

### Analytics report

The live Report button (and the Data Lab report section) shows:

- Orders, trades, volume, fill rate, duration, orders/sec, trades/sec
- Matching average, p50, p95, p99, max latency, heap operations, book size
- Process RSS now/peak, Python heap now/peak, CPU time, average CPU, threads,
  uptime, sample count
- Memory, CPU, latency (or latency distribution for batch jobs), and cumulative
  order/trade charts
- Per-resource activity and simulated events (lab)
- Excel export of the report and all trades

Live process metrics come from `psutil` and `tracemalloc`; live samples are
stored in `TelemetrySample` roughly once per second. The Data Lab samples while
generating and matching. The report distinguishes current vs peak and process
lifetime vs this run.

### Theme, layout, and help

- Light/dark toggle in the header; the choice is remembered in `localStorage`.
- Fixed top bar with independently scrolling live/lab work areas.
- Small “i” buttons open a field-guide dialog explaining the staging heap,
  clock, order book, heap tree, Market Map, telemetry, tape/export, report, and
  every generator parameter.
- The About page is the longer written report, with diagrams and the author’s
  LinkedIn profile.

---

## WebSocket protocol

Endpoint: `ws://<host>/ws/exchange/`

Client → server:

```json
{"type": "start", "file_name": "orders.xlsx", "total_rows": 240}
{"type": "order", "row": 12, "order": {
  "customer_code": "C-001", "resource": "RICE", "side": "BUY",
  "quantity": 20, "price": 101.25,
  "timestamp": "2026-11-26T09:15:01.250Z"}}
{"type": "book", "resource": "RICE"}
{"type": "finish"}
{"type": "reset"}
{"type": "ping"}
```

Server → client:

```json
{"type": "connected", "service": "Resource Exchange", "telemetry_interval_ms": 500}
{"type": "run_started", "run": {"id": 1, "total_rows": 240, "status": "RUNNING"}}
{"type": "ack", "row": 12,
 "order": {"id": 42, "status": "FILLED", "remaining_quantity": 0},
 "trades": [{"buy_order_id": 42, "sell_order_id": 41, "quantity": 20,
             "price": 101.25, "amount": 2025.0}],
 "book": {"resource": "RICE", "bids": [], "asks": [], "best_bid": null,
          "best_ask": 101.5, "spread": null, "last_trade": 101.25},
 "heap": {"resource": "RICE", "bids": [], "asks": []},
 "metrics": {"elapsed_ms": 0.05, "pushes": 1, "pops": 1, "cumulative": {}},
 "run": {"processed_rows": 12}}
{"type": "telemetry", "rss_mb": 84.5, "py_current_mb": 5.6, "py_peak_mb": 5.7,
 "cpu_percent": 3.0, "orders": 240, "trades": 215, "volume": 3473,
 "match_ms_avg": 0.06, "heap_ops": 268, "book_orders": 11, "books": {}}
{"type": "run_finished", "run": {"status": "COMPLETED"}}
{"type": "error", "row": 12, "message": "quantity must be a positive integer"}
```

### HTTP endpoints

| Method | URL | Purpose |
|---|---|---|
| GET | `/` | Live dashboard (`?view=lab` opens the lab) |
| GET | `/about/` | Heap engineering report |
| POST | `/api/lab/jobs/` | Generate + analyze (JSON parameters) |
| POST | `/api/lab/upload/` | Analyze an uploaded `.xlsx` |
| GET | `/api/lab/jobs/<id>/` | Job progress/status |
| GET | `/api/lab/jobs/<id>/result/` | Full lab result |
| GET | `/api/lab/jobs/<id>/orders.xlsx` | Generated or source workbook |
| GET | `/api/lab/jobs/<id>/trades.xlsx` | All lab trades |
| GET | `/api/lab/jobs/<id>/report.xlsx` | Lab report |
| POST | `/api/lab/jobs/<id>/cancel/` | Cancel a running job |
| GET | `/api/runs/<id>/report/` | Live run report JSON |
| GET | `/api/runs/<id>/report.xlsx` | Live report export |
| GET | `/api/runs/<id>/trades.xlsx` | All live trades |
| GET | `/health/` | Health check |

---

## Project layout

```
Resource-Exchange/
├── manage.py
├── requirements.txt
├── .env.example
├── resource_exchange/          # Django project config (settings, ASGI, URLs)
├── exchange/
│   ├── consumers.py            # Channels consumer
│   ├── services.py             # live matching + persistence + samples
│   ├── telemetry.py            # psutil / tracemalloc snapshots
│   ├── analytics.py            # live run report aggregation
│   ├── exports.py              # Excel exports (openpyxl + XlsxWriter)
│   ├── models.py               # Run, Resource, Order, Trade, TelemetrySample
│   ├── lab/
│   │   ├── generator.py        # synthetic orders + XlsxWriter workbook
│   │   ├── parser.py           # server-side upload parser
│   │   ├── analysis.py         # in-memory batch matcher + aggregates
│   │   ├── jobs.py             # progress/cancel/result/temp-file manager
│   │   └── presets.py
│   ├── tests/                  # engine, service, consumer, lab, report, views
│   └── management/commands/    # generate_sample_orders
├── library/engine.py           # pure-Python per-resource order books
├── templates/
│   ├── partials/nav.html
│   ├── exchange/dashboard.html # live + Data Lab SPA
│   └── exchange/about.html     # long-form heap report
├── static/
│   ├── css/app.css
│   ├── css/enhancements.css    # shell, theme, lab, Market Map, report, dialogs
│   ├── css/about.css
│   ├── js/                     # state, heap, excel, socket, charts, market,
│   │                           # render, report, lab, theme, info, view, app
│   ├── favicon.svg
│   └── sample/sample_orders.xlsx
└── .venv/                      # local only, ignored
```

---

## Performance notes

Measured on this machine with the pure Python pipeline:

| Stage | 20,000 orders | 200,000 orders |
|---|---|---|
| Generate synthetic rows | ~3 s | ~52 s |
| Write `.xlsx` (XlsxWriter) | ~2 s | ~28 s |
| Match + aggregate | ~2 s | ~26 s |
| Peak RSS during the pipeline | ~80 MB | ~530 MB |

The live browser job includes polling, result rendering, and browser overhead;
a 20k lab job completes in roughly 15 s in the development server. A 150k job
measured around 3–4 minutes end-to-end, and large trade export (over 100k rows)
can take about a minute the first time because it is written to the job
directory. The progress panel reports each stage.

The batch matcher intentionally calls `build_snapshot=False`: the live path
needs a book snapshot per acknowledgement, but the lab only needs fills and
stats. That removes a quadratic cost from large runs.

---

## Notes and limitations

- The demo runs **one active live simulation** at a time, uses an in-memory
  channel layer, and keeps books in a single Daphne process. Scale-out would
  need a shared channel layer and session-scoped books.
- Live orders, fills, and trades are persisted. The **Data Lab does not write
  per-order rows**; results live in the job process and in downloadable files.
  That is deliberate for 1–2 lakh rows.
- Live in-memory books are rebuilt empty on server restart. Reset/replay is the
  intended demo flow.
- **PyMySQL** is used as the MySQL driver. On this Windows machine the native
  `mysqlclient` DLL is blocked by an Application Control policy;
  `resource_exchange/__init__.py` calls `pymysql.install_as_MySQLdb()`. On
  another machine you can switch to `mysqlclient` if you prefer.
- At 20x the live browser may spend more time waiting for acknowledgements than
  advancing the clock. The clock is clamped to the in-flight order so the
  displayed time remains truthful. Use 1x/4x for a smoother visual replay, or
  the Data Lab for large files.
- Data Lab jobs run in a background thread in the Django process. For production
  workloads, use a real worker queue.
- There is no authentication, rate limiting, settlement, margin, cancellation
  flow, or market-order type. Cancellations and market orders are natural next
  features; the generator currently emits limit orders only.
- This is a teaching/demo project, not production trading software.

---

## Author

**Abhimanyu Lad** — [LinkedIn](https://www.linkedin.com/in/abhimanyu-lad/)

The About page is the project’s engineering report: what a trade means here, why
the matching engine is two heaps, how a trade is executed, and what the same
system would cost with a sorted array, an unsorted list, a hash map, or a
balanced tree instead.
